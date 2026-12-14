// A small worker pool for the deterministic parallel loops of the resident world (unit U2b).
//
// ``run(tasks, f)`` calls f(t) once for every task index t in [0, tasks) and returns when all are done; the calling
// thread works too. Callers make results independent of the worker count and of the order tasks run in: every task
// writes only its own outputs, task boundaries are fixed by the data (never by the worker count) and reductions sum
// per-task partials in task order. ``set_permuted(true)`` hands tasks out in reversed order, so a test can show that
// the bytes do not depend on it. Workers are plain std::threads that never touch Python; between runs they spin
// briefly, then sleep.
#pragma once

#include <atomic>
#include <condition_variable>
#include <cstddef>
#include <cstdint>
#include <deque>
#include <future>
#include <mutex>
#include <thread>
#include <type_traits>
#include <vector>

namespace resectionlab::physics {

class Pool {
public:
    explicit Pool(int workers = 1) { set_workers(workers); }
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
    bool permuted() const { return permuted_; }
    void set_permuted(bool on) { permuted_ = on; }

    template <class F>
    void run(std::size_t tasks, F&& f) {
        if (!tasks) return;
        if (workers_ == 1 || tasks == 1) {
            for (std::size_t t = 0; t < tasks; ++t) f(permuted_ ? tasks - 1 - t : t);
            return;
        }
        using Fn = std::remove_reference_t<F>;
        Job job{const_cast<void*>(static_cast<const void*>(&f)), [](void* fn, std::size_t t) { (*static_cast<Fn*>(fn))(t); }, tasks, 0};
        {
            std::lock_guard<std::mutex> lock(mutex_);
            job.generation = generation_.load(std::memory_order_relaxed) + 1;
            job_ = job;
            done_.store(0, std::memory_order_relaxed);
            // The ticket carries the generation: a worker still holding an older job can never claim these tasks.
            next_.store((job.generation & 0xffffffffu) << 32, std::memory_order_release);
            generation_.store(job.generation, std::memory_order_release);
        }
        wake_.notify_all();
        work(job);
        while (done_.load(std::memory_order_acquire) != tasks) std::this_thread::yield();
    }

private:
    struct Job {
        void* fn = nullptr;
        void (*call)(void*, std::size_t) = nullptr;
        std::size_t tasks = 0;
        std::uint64_t generation = 0;
    };

    void work(const Job& job) {
        const std::uint64_t tag = job.generation & 0xffffffffu;
        for (;;) {
            std::uint64_t v = next_.load(std::memory_order_acquire);
            std::size_t k = 0;
            for (;;) {
                if ((v >> 32) != tag) return;
                k = static_cast<std::size_t>(v & 0xffffffffu);
                if (k >= job.tasks) return;
                if (next_.compare_exchange_weak(v, v + 1, std::memory_order_acq_rel)) break;
            }
            job.call(job.fn, permuted_ ? job.tasks - 1 - k : k);
            done_.fetch_add(1, std::memory_order_acq_rel);
        }
    }

    void loop() {
        std::uint64_t seen = generation_.load(std::memory_order_acquire);
        for (;;) {
            // Spin briefly for the next run (a solve issues many short ones), then sleep.
            int spins = 0;
            while (generation_.load(std::memory_order_acquire) == seen && !quit_.load(std::memory_order_acquire)) {
                if (++spins < 20000) {
                    std::this_thread::yield();
                    continue;
                }
                std::unique_lock<std::mutex> lock(mutex_);
                wake_.wait(lock, [&] { return generation_.load(std::memory_order_acquire) != seen || quit_.load(); });
            }
            if (quit_.load(std::memory_order_acquire)) return;
            Job job;
            {
                std::lock_guard<std::mutex> lock(mutex_);
                job = job_;
                seen = generation_.load(std::memory_order_acquire);
            }
            work(job);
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
    bool permuted_ = false;
    std::vector<std::thread> threads_;
    std::mutex mutex_;
    std::condition_variable wake_;
    Job job_;
    std::atomic<std::uint64_t> generation_{0};
    std::atomic<std::uint64_t> next_{0};
    std::atomic<std::size_t> done_{0};
    std::atomic<bool> quit_{false};
};

}  // namespace resectionlab::physics
