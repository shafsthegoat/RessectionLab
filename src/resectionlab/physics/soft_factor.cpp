#include "soft_factor.hpp"
#include <algorithm>
#include <chrono>
#include <cmath>
#include <numeric>

namespace resectionlab::physics::softsolve {
namespace {
// Fixed reduction order, including fringe lanes. Library GEMV, TRSM and
// GEMM paths gave different low bits on identical buffers on the M2 Pro.
// Column-major C -= A B^T. A and B may alias each other but not C.
// Accumulate a small tile in registers, always in increasing source order.
template<int H, int W>
inline void update_tile(double* dst, int ld, const double* a, int lda, const double* b, int ldb, int k) {
    double tile[W][H];
    for (int j=0; j<W; ++j)
        for (int i=0; i<H; ++i) tile[j][i]=dst[j*ld+i];
    for (int p=0; p<k; ++p) {
        for (int j=0; j<W; ++j)
            for (int i=0; i<H; ++i) tile[j][i]-=a[p*lda+i]*b[p*ldb+j];
    }
    for (int j=0; j<W; ++j)
        for (int i=0; i<H; ++i) dst[j*ld+i]=tile[j][i];
}

void update_block(double* dst, int ld, const double* a, int lda, const double* b, int ldb,
                  int rows, int cols, int k, bool lower=false) {
    for (int j=0; j<cols; j+=4) {
        int i=lower ? j : 0;
        if (j+4<=cols) {
            for (; i+8<=rows; i+=8)
                update_tile<8,4>(dst+j*ld+i,ld,a+i,lda,b+j,ldb,k);
        }
        for (int l=j; l<std::min(j+4,cols); ++l) {
            int h=i;
            for (; h+8<=rows; h+=8)
                update_tile<8,1>(dst+l*ld+h,ld,a+h,lda,b+l,ldb,k);
            for (; h<rows; ++h)
                update_tile<1,1>(dst+l*ld+h,ld,a+h,lda,b+l,ldb,k);
        }
    }
}

// Retain the first w columns of the front. The trailing Schur complement
// goes to its parent in the dissection. Only the lower half is read.
bool eliminate(double* a, int m, int w) {
    for (int start=0; start<w; start+=32) {
        const int end=std::min(start+32,w);
        for (int k=start; k<end; ++k) {
            double* d=a+k*m;
            if (!(d[k]>0.) || !std::isfinite(d[k])) return false;
            d[k]=std::sqrt(d[k]);
            for (int i=k+1; i<m; ++i) d[i]/=d[k];
            for (int j=k+1; j<end; ++j)
                for (int i=j; i<m; ++i) a[j*m+i]-=d[i]*d[j];
        }
        if (end<m) update_block(a+end*m+end,m,a+start*m+end,m,a+start*m+end,m,
                                m-end,m-end,end-start,true);
    }
    return true;
}

// A fixed eight-lane reduction retains SIMD without a target-dependent
// horizontal sum or a runtime alignment decision.
double product(const double* a, const double* b, int n) {
    double s[8]={};
    int i=0;
    for (; i+8<=n; i+=8) for (int j=0; j<8; ++j) s[j]+=a[i+j]*b[i+j];
    double v=((s[0]+s[1])+(s[2]+s[3]))+((s[4]+s[5])+(s[6]+s[7]));
    for (; i<n; ++i) v+=a[i]*b[i];
    return v;
}
struct Update {
    std::vector<int> nodes;
    std::vector<double> values;
};
}

void FactorJob::launch() {
    result = std::async(std::launch::async, [a=input]() -> std::shared_ptr<const Factor> {
        return std::make_shared<Factor>(*a);
    });
}

void FactorSchedule::save(Writer& w) const {
    w.u32(phase);
    for (auto* job : {&live,&pending}) {
        w.boolean(bool(job->input));
        if (!job->input) continue;
        const auto& a = *job->input;
        w.u64(a.val.size());
        for (double v : a.val) w.f64(v);
        for (auto f : a.fixed) w.boolean(f);
    }
}

void FactorSchedule::load(Reader& r, std::size_t nodes) {
    *this = {};
    phase = r.u32();
    for (auto* job : {&live,&pending}) if (r.boolean()) {
        auto& a = *(job->input = std::make_shared<Matrix>());
        auto n = r.count(8);
        if (!nodes || n%9 || n<9*nodes || n>9*64*nodes)
            throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: tangent dimensions");
        a.val.resize(n);
        for (auto& v : a.val) {
            v = r.f64();
            if (!std::isfinite(v)) throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: tangent");
        }
        a.fixed.resize(3*nodes);
        for (auto& f : a.fixed) f = r.boolean();
    }
    if (phase>=period || bool(pending.input)!=(phase>0 && phase<=lag) || (phase>lag && !live.input))
        throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: factor schedule");
}

// A cut invalidates even a numerically similar tangent. Never use the
// partial front of a cancelled job. Waiting for its exit costs tick time.
void FactorSchedule::invalidate(FactorStats& stats) {
    using namespace std::chrono;
    if (pending.result.valid()) {
        ++stats.discarded;
        pending.input->cancelled.store(true);
        const auto start=steady_clock::now();
        const bool waited=pending.result.wait_for(seconds(0))!=std::future_status::ready;
        stats.ms+=pending.result.get()->ms;
        if (waited) {
            ++stats.waits;
            stats.waitMs+=duration<double,std::milli>(steady_clock::now()-start).count();
        }
    }
    *this={};
}

const Factor* FactorSchedule::advance(const MatrixView& a, FactorStats& stats) {
    using namespace std::chrono;
    for (auto* job : {&live,&pending}) if (job->input) {
        auto& b = *job->input;
        if (a.fixed!=b.fixed || a.val.size()!=b.val.size()) { invalidate(stats); break; }
        if (!job->result.valid()) {
            b.pos=a.pos; b.ptr=a.ptr; b.col=a.col; b.component=a.component;
            job->launch();
        }
    }
    if (phase==0) {
        auto& b=*(pending.input=std::make_shared<Matrix>());
        b.pos=a.pos; b.ptr=a.ptr; b.col=a.col; b.component=a.component;
        b.val=a.val; b.fixed=a.fixed;
        pending.launch();
        ++stats.launches;
    }
    const bool swap = phase==lag;
    phase=(phase+1)%period;
    if (swap) live=std::move(pending);
    if (!live.input) return nullptr;
    const auto start=steady_clock::now();
    const bool waited=live.result.wait_for(seconds(0))!=std::future_status::ready;
    const auto& f=*live.result.get();
    if (waited) {
        ++stats.waits;
        stats.waitMs+=duration<double,std::milli>(steady_clock::now()-start).count();
    }
    if (swap) stats.ms+=f.ms;
    stats.bytes=f.bytes;
    return f.valid() ? &f : nullptr;
}

Factor::Factor(const Matrix& a)
    : Factor(MatrixView{a.pos,a.ptr,a.col,a.component,a.val,a.fixed}, &a.cancelled) {}

Factor::Factor(const MatrixView& a, const std::atomic<bool>* cancelled) {
    const auto start = std::chrono::steady_clock::now();
    const int n = static_cast<int>(a.pos.size());
    std::vector<int> slot(n,-1);
    std::vector<bool> done(n);
    bool ok = true;
    auto build = [&](auto& recurse, std::vector<int> nodes) -> Update {
        if (cancelled && cancelled->load()) ok=false;
        if (nodes.empty() || !ok) return {};
        Update left, right;
        if (nodes.size() > 16) {
            auto lo = a.pos[nodes[0]], hi = lo;
            for (int i : nodes) for (int k=0; k<3; ++k) {
                lo[k] = std::min(lo[k],a.pos[i][k]);
                hi[k] = std::max(hi[k],a.pos[i][k]);
            }
            int d = 0;
            for (int k=1; k<3; ++k) if (hi[k]-lo[k] > hi[d]-lo[d]) d=k;
            if (hi[d]-lo[d] >= 2) {
                const auto mid = lo[d]+(hi[d]-lo[d])/2;
                std::vector<int> l,r,s;
                for (int i : nodes) (a.pos[i][d]<mid ? l : a.pos[i][d]>mid ? r : s).push_back(i);
                left = recurse(recurse,std::move(l));
                right = recurse(recurse,std::move(r));
                nodes.swap(s);
                if (!ok) return {};
            }
        }
        const int count = static_cast<int>(nodes.size());
        for (int i=0; i<count; ++i) slot[nodes[i]]=i;
        const auto append = [&](int j) {
            if (slot[j]<0 && !done[j]) {
                slot[j]=static_cast<int>(nodes.size());
                nodes.push_back(j);
            }
        };
        for (int i=0; i<count; ++i)
            for (int k=a.ptr[nodes[i]]; k<a.ptr[nodes[i]+1]; ++k) append(a.col[k]);
        for (auto* child : {&left,&right}) for (int i : child->nodes) append(i);
        const int m=3*static_cast<int>(nodes.size()), w=3*count;
        // Refuse excessive fill and non-positive pivots. The caller retains the full multigrid solve.
        if (m>8192 || bytes + sizeof(double)*m*w > (1ull<<30)) { ok=false; return {}; }
        std::vector<double> f(std::size_t(m)*m,0.);
        for (int i=0; i<count; ++i) {
            const int p=nodes[i];
            for (int k=a.ptr[p]; k<a.ptr[p+1]; ++k) {
                const int q=a.col[k], j=slot[q];
                if (j<i) continue;
                for (int u=0; u<3; ++u) for (int v=0; v<3; ++v)
                    f[(3*i+u)*m+3*j+v] = a.fixed[3*p+u] || a.fixed[3*q+v]
                        ? double(p==q && u==v) : a.val[9*k+3*u+v];
            }
        }
        for (auto* child : {&left,&right}) {
            const int b=3*static_cast<int>(child->nodes.size());
            for (int j=0; j<b; ++j) {
                const int y=3*slot[child->nodes[j/3]]+j%3;
                for (int i=j; i<b; ++i) {
                    const int x=3*slot[child->nodes[i/3]]+i%3;
                    f[std::min(x,y)*m+std::max(x,y)] += child->values[j*b+i];
                }
            }
        }
        for (int i : nodes) slot[i]=-1;
        for (int i=0; i<count; ++i) done[nodes[i]]=true;
        if (w) {
            if (!eliminate(f.data(),m,w)) { ok=false; return {}; }
            Panel panel{{},w,{f.begin(),f.begin()+w*m}};
            panel.index.reserve(m);
            for (int i : nodes) for (int j=0; j<3; ++j) panel.index.push_back(3*i+j);
            bytes += sizeof(double)*m*w + sizeof(int)*m;
            panels.push_back(std::move(panel));
        }
        Update out;
        out.nodes.assign(nodes.begin()+count,nodes.end());
        out.values.resize((m-w)*(m-w));
        for (int i=w; i<m; ++i)
            std::copy_n(f.data()+i*m+w,m-w,out.values.data()+(i-w)*(m-w));
        return out;
    };
    std::vector<std::vector<int>> groups(n);
    for (int i=0; i<n; ++i) groups[a.component[i]].push_back(i);
    for (auto& group : groups) if (!group.empty()) build(build,std::move(group));
    if (!ok) { panels.clear(); bytes=0; }
    ms = std::chrono::duration<double,std::milli>(std::chrono::steady_clock::now()-start).count();
}

void Factor::apply(const std::vector<double>& rhs, std::vector<double>& out, const Compliance* dual) const {
    out = rhs;
    sweep(out,false);
    if (dual) dual->correct(out);
    sweep(out,true);
}

void Factor::sweep(std::vector<double>& out, bool reverse) const {
    std::vector<double> x;
    auto sweep = [&](const Panel& p, bool back) {
        const int m=static_cast<int>(p.index.size()), w=p.width;
        x.resize(m);
        for (int j=0; j<m; ++j) x[j]=out[p.index[j]];
        const auto* a=p.lower.data();
        if (back) for (int j=w-1; j>=0; --j) {
            x[j]-=product(a+j*m+j+1,x.data()+j+1,m-j-1);
            x[j]/=a[j*m+j];
        } else for (int j=0; j<w; ++j) {
            x[j]/=a[j*m+j];
            for (int i=j+1; i<m; ++i) x[i]-=a[j*m+i]*x[j];
        }
        for (int j=0; j<(back?w:m); ++j) out[p.index[j]]=x[j];
    };
    if (!reverse) for (const auto& p : panels) sweep(p,false);
    else for (auto p=panels.rbegin(); p!=panels.rend(); ++p) sweep(*p,true);
}

// Courtecuisse et al., Algorithm 1 in Cholesky form. Z = L^-1 J^T.
// Pack only the panels reached by a source. The front's other rows already
// contain contributions from previously eliminated subtrees.
void Factor::forward_columns(std::vector<double>& z, int n) const {
    std::vector<double> pack;
    for (const auto& p : panels) {
        const int m=static_cast<int>(p.index.size()), w=p.width;
        bool hit=false;
        for (int i=0; i<w && !hit; ++i) {
            const auto* row=z.data()+std::size_t(p.index[i])*n;
            hit=std::any_of(row,row+n,[](double a){return a!=0.;});
        }
        if (!hit) continue;
        const double* a=p.lower.data();
        pack.resize(std::size_t(m)*n);
        for (int i=0; i<m; ++i) std::copy_n(z.data()+std::size_t(p.index[i])*n,n,pack.data()+i*n);
        for (int j=0; j<w; ++j) {
            for (int k=0; k<n; ++k) pack[j*n+k]/=a[j*m+j];
            for (int i=j+1; i<w; ++i)
                for (int k=0; k<n; ++k) pack[i*n+k]-=a[j*m+i]*pack[j*n+k];
        }
        if (m>w) update_block(pack.data()+w*n,n,pack.data(),n,a+w,m,n,m-w,w);
        for (int i=0; i<m; ++i) std::copy_n(pack.data()+i*n,n,z.data()+std::size_t(p.index[i])*n);
    }
}

// W + K^-1 preserves the original finite row stiffness. Its active principal
// submatrix also supplies the Woodbury correction for preconditioning the
// *current* primal tangent A + J_active^T K J_active.
int Compliance::project(const Factor& factor, std::vector<double>& x, std::vector<double>& gap,
                        const std::vector<double>& k, std::vector<double>& force, const std::vector<double>& old, double tolerance, bool project) {
    const int n=static_cast<int>(gap.size()), d=static_cast<int>(x.size());
    if (!n) return 0;
    factor.forward_columns(z,n);
    std::vector<double> w(std::size_t(n)*n);
    // Omit unreachable columns of Z^T before forming its Gram matrix.
    // Preserve the DOF order for both products.
    std::vector<double> reached;
    for (int i=0; i<d; ++i) {
        const auto* row=z.data()+i*n;
        if (std::any_of(row,row+n,[](double v) { return v!=0.; }))
            reached.insert(reached.end(),row,row+n);
    }
    if (!reached.empty()) {
        update_block(w.data(),n,reached.data(),n,reached.data(),n,n,n,static_cast<int>(reached.size()/n),true);
        for (auto& v : w) v=-v;
    }
    for (int i=0; i<n; ++i) {
        for (int j=0; j<i; ++j) w[i*n+j]=w[j*n+i];
    }
    for (int i=0; i<n; ++i) {
        for (int j=0; j<n; ++j) gap[i]-=w[i*n+j]*old[j];
        w[i*n+i]+=1./k[i];
    }
    if (!project) {
        // The motion already includes the last correction. Use this
        // principal block for the exact active-tangent PCG correction.
        lower=std::move(w);
        if (eliminate(lower.data(),n,n)) width=n;
        return 0;
    }
    // The dual iterate is a predictor. The primal correction below and
    // all-row sign and true residual tests decide acceptance, even if the
    // sweeps stagnate on nearly coincident rows.
    int sweeps=0;
    while (sweeps<64) {
        ++sweeps;
        double change=0.;
        for (int i=0; i<n; ++i) {
            const double slack=gap[i]+product(w.data()+i*n,force.data(),n);
            const double next=std::max(0.,force[i]-slack/w[i*n+i]);
            change=std::max(change,std::abs(next-force[i])*w[i*n+i]);
            force[i]=next;
        }
        if (change<=tolerance) break;
    }
    std::vector<int> active;
    for (int i=0; i<n; ++i) if (force[i]>0.) active.push_back(i);
    const int count=static_cast<int>(active.size());

    std::vector<double> correction(d);
    for (int i=0; i<d; ++i) for (int j=0; j<n; ++j)
        correction[i]+=z[i*n+j]*(force[j]-old[j]);
    for (int i=0; i<d; ++i) for (int j=0; j<count; ++j) {
        const double v=z[i*n+active[j]];
        z[i*count+j]=v;
    }
    z.resize(std::size_t(d)*count);
    factor.sweep(correction,true);
    for (int i=0; i<d; ++i) x[i]+=correction[i];
    if (!count) return sweeps;
    lower.resize(count*count);
    for (int i=0; i<count; ++i) for (int j=0; j<count; ++j)
        lower[i*count+j]=w[active[i]*n+active[j]];
    if (eliminate(lower.data(),count,count)) width=count;
    return sweeps;
}

void Compliance::correct(std::vector<double>& y) const {
    const int n=width, d=static_cast<int>(y.size());
    if (!n) return;
    std::vector<double> t(n);
    for (int i=0; i<d; ++i) for (int j=0; j<n; ++j) t[j]+=z[i*n+j]*y[i];
    for (int i=0; i<n; ++i) {
        for (int j=0; j<i; ++j) t[i]-=lower[j*n+i]*t[j];
        t[i]/=lower[i*n+i];
    }
    for (int i=n-1; i>=0; --i) {
        for (int j=i+1; j<n; ++j) t[i]-=lower[i*n+j]*t[j];
        t[i]/=lower[i*n+i];
    }
    for (int i=0; i<d; ++i) y[i]-=product(z.data()+i*n,t.data(),n);
}
}
