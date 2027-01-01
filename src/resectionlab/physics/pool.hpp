// A small worker pool for the deterministic parallel loops of the resident world (unit U2b).
//
// ``run(tasks, f)`` calls f(t) once for every task index t in [0, tasks) and returns when all are done; the calling
// thread works too. Callers make results independent of the worker count and of the order tasks run in: every task
// writes only its own outputs, task boundaries are fixed by the data (never by the worker count) and reductions sum
// per-task partials in task order. ``set_permuted(true)`` hands tasks out in reversed order, so a test can show that
// the bytes do not depend on it. Workers are plain std::threads that never touch Python; between runs they spin
// briefly, then sleep. A single owner calls run and changes settings between runs. Callbacks must
// return normally and may not call run on the same pool.
#pragma once

#include <algorithm>
#include <atomic>
#include <condition_variable>
#include <cstddef>
#include <cstdint>
#include <cstdlib>
#include <deque>
#include <future>
#include <mutex>
#include <string>
#include <thread>
#include <type_traits>
#include <vector>

#if defined(__APPLE__)
#include <pthread.h>
#endif

namespace resectionlab::physics {

// Someone watches the calling thread's work in real time: macOS then prefers the fast cores and does not queue it behind
// default-priority work. It decides when a thread runs, never what it computes.
inline void interactive_thread([[maybe_unused]] bool on) {
#if defined(__APPLE__)
    pthread_set_qos_class_self_np(on ? QOS_CLASS_USER_INTERACTIVE : QOS_CLASS_DEFAULT, 0);
#endif
}

class Pool {
public:
    explicit Pool(int workers = 1) {
        if (const char* paths = std::getenv("RESECTIONLAB_REFERENCE_PATHS")) {
            std::string names = "," + std::string(paths) + ",";
            names.erase(std::remove(names.begin(), names.end(), ' '), names.end());
            perTaskCompletion_ = names.find(",pool-per-task-completion,") != std::string::npos;
            lockedDispatch_ = names.find(",pool-locked-dispatch,") != std::string::npos;
            yieldOnly_ = names.find(",pool-yield,") != std::string::npos;
        }
        set_workers(workers);
    }
    ~Pool() {
        stop();
        {
            std::lock_guard<std::mutex> lock(backgroundMutex_);
            closing_ = true;
        }
        available_.notify_one();
        if (background_.joinable()) background_.join();
    }
    Pool(const Pool&) = delete;
    Pool& operator=(const Pool&) = delete;

    // A serial preparation lane, separate from the synchronous run() barrier. Tasks own their inputs,
    // never call run() on this pool and cannot starve a solve (even with a single solve worker).
    template<class F>
    auto prepare(F f) {
        using Result = std::invoke_result_t<F>;
        std::packaged_task<Result()> task(std::move(f));
        auto result = task.get_future();
        {
            std::lock_guard<std::mutex> lock(backgroundMutex_);
            if (!background_.joinable()) background_ = std::thread([this] {
                std::unique_lock<std::mutex> lock(backgroundMutex_);
                for (;;) {
                    available_.wait(lock, [&] { return closing_ || !queue_.empty(); });
                    if (queue_.empty()) return;
                    auto next = std::move(queue_.front());
                    queue_.pop_front();
                    lock.unlock();
                    next();
                    lock.lock();
                }
            });
            queue_.emplace_back(std::move(task));
        }
        available_.notify_one();
        return result.share();
    }

    int workers() const { return workers_; }
    void set_workers(int workers) {
        if (workers < 1) workers = 1;
        if (workers > 64) workers = 64;
        if (workers == workers_ && static_cast<int>(threads_.size()) == workers - 1) return;
        stop();
        workers_ = workers;
        quit_ = false;
        for (int i = 1; i < workers_; ++i) threads_.emplace_back([this] { loop(); });
    }
    // The workers of a paced world run as its stepping thread does (interactive_thread).
    void set_interactive(bool on) { interactive_.store(on, std::memory_order_relaxed); }
    bool permuted() const { return permuted_; }
    void set_permuted(bool on) { permuted_ = on; }

    template <class F>
    void run(std::size_t tasks, F&& f) {
        if (!tasks) return;
        if (workers_ == 1 || tasks == 1 || tasks > 0xffffffffu) {
            for (std::size_t t = 0; t < tasks; ++t) f(permuted_ ? tasks - 1 - t : t);
            return;
        }
        using Fn = std::remove_reference_t<F>;
        Job job{const_cast<void*>(static_cast<const void*>(&f)), [](void* fn, std::size_t t) { (*static_cast<Fn*>(fn))(t); }, tasks, 0};
        bool notify;
        {
            std::lock_guard<std::mutex> lock(mutex_);
            job.generation = generation_.load(std::memory_order_relaxed) + 1;
            job_ = job;
            done_.store(0, std::memory_order_relaxed);
            // The ticket carries the generation: workers never need to read job_ to check for work.
            next_.store((job.generation << 32) | tasks, std::memory_order_release);
            notify = lockedDispatch_ || sleepers_ != 0;
            generation_.store(job.generation, std::memory_order_release);
        }
        if (notify) wake_.notify_all();
        work(job.generation);
        unsigned spins = 0;
        while (done_.load(std::memory_order_acquire) != tasks)
            if (yieldOnly_ || ++spins >= 4096) std::this_thread::yield();
    }

private:
    struct Job {
        void* fn = nullptr;
        void (*call)(void*, std::size_t) = nullptr;
        std::size_t tasks = 0;
        std::uint64_t generation = 0;
    };

    // The low word counts unclaimed tasks. Acquire a ticket before
    // reading even the size of job_. Its outstanding completion pins
    // the callback until the last access, including in per-task mode.
    void work(std::uint64_t generation) {
        const std::uint64_t tag = generation & 0xffffffffu;
        std::size_t completed = 0;
        auto v = next_.load(std::memory_order_acquire);
        while ((v >> 32) == tag && (v & 0xffffffffu)) {
            if (!next_.compare_exchange_weak(v, v - 1, std::memory_order_acq_rel)) continue;
            const auto left = static_cast<std::size_t>(v & 0xffffffffu);
            job_.call(job_.fn, permuted_ ? left - 1 : job_.tasks - left);
            if (perTaskCompletion_) done_.fetch_add(1, std::memory_order_acq_rel);
            else ++completed;
            v = next_.load(std::memory_order_acquire);
        }
        // An outstanding ticket keeps run() and its callback alive. Publish all of this worker's
        // writes together at the barrier. A late worker with no tickets must never touch the next job.
        if (completed) done_.fetch_add(completed, std::memory_order_acq_rel);
    }

    void loop() {
        std::uint64_t seen = generation_.load(std::memory_order_acquire);
        bool interactive = false;
        for (;;) {
            if (const bool on = interactive_.load(std::memory_order_relaxed); on != interactive) interactive_thread(interactive = on);
            // Spin briefly for the next run (a solve issues many short ones), then sleep.
            int spins = 0;
            while (generation_.load(std::memory_order_acquire) == seen && !quit_.load(std::memory_order_acquire)) {
                // Adjacent solver passes can arrive before a scheduler yield
                // returns. Poll briefly, then yield and park between solves.
                ++spins;
                if (!yieldOnly_ && spins < 8192) continue;
                if (spins < (yieldOnly_ ? 20000 : 8448)) {
                    std::this_thread::yield();
                    continue;
                }
                std::unique_lock<std::mutex> lock(mutex_);
                ++sleepers_;
                wake_.wait(lock, [&] { return generation_.load(std::memory_order_acquire) != seen || quit_.load(); });
                --sleepers_;
            }
            if (quit_.load(std::memory_order_acquire)) return;
            if (lockedDispatch_) {
                std::lock_guard<std::mutex> lock(mutex_);
                seen = generation_.load(std::memory_order_acquire);
            } else {
                seen = generation_.load(std::memory_order_acquire);
            }
            work(seen);
        }
    }

    void stop() {
        {
            std::lock_guard<std::mutex> lock(mutex_);
            quit_ = true;
        }
        wake_.notify_all();
        for (auto& t : threads_) t.join();
        threads_.clear();
    }

    std::thread background_;
    std::mutex backgroundMutex_;
    std::condition_variable available_;
    std::deque<std::packaged_task<void()>> queue_;
    bool closing_ = false;

    int workers_ = 0;
    std::atomic<bool> interactive_{false};
    bool permuted_ = false;
    bool perTaskCompletion_ = false;
    bool yieldOnly_ = false;
    bool lockedDispatch_ = false;
    unsigned sleepers_ = 0;  // under mutex_
    std::vector<std::thread> threads_;
    std::mutex mutex_;
    std::condition_variable wake_;
    Job job_;
    // Separate the read-mostly spin flags, claimed tickets and completion barrier even on
    // machines with 128-byte cache lines. The solver issues many short jobs in succession.
    alignas(128) std::atomic<std::uint64_t> generation_{0};
    std::atomic<bool> quit_{false};
    alignas(128) std::atomic<std::uint64_t> next_{0};
    alignas(128) std::atomic<std::size_t> done_{0};
};

}  // namespace resectionlab::physics
