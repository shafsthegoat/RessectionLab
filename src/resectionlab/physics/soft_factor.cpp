#include "soft_factor.hpp"
#include <algorithm>
#include <chrono>
#include <cmath>
#include <numeric>
#ifdef __APPLE__
#define ACCELERATE_NEW_LAPACK
#include <Accelerate/Accelerate.h>
#endif

namespace resectionlab::physics::softsolve {
namespace {
// Column-major front [D B'; B C]. Retain the first w columns of L and
// pass C - L21 L21' to the parent separator. Only the lower half is read.
bool eliminate(double* a, int m, int w) {
#ifdef __APPLE__
    int info = 0;
    dpotrf_("L", &w, a, &m, &info);
    if (info) return false;
    if (m > w) {
        cblas_dtrsm(CblasColMajor, CblasRight, CblasLower, CblasTrans, CblasNonUnit,
                    m-w, w, 1., a, m, a+w, m);
        cblas_dsyrk(CblasColMajor, CblasLower, CblasNoTrans, m-w, w, -1., a+w, m, 1., a+w*m+w, m);
    }
#else
    for (int k=0; k<w; ++k) {
        double* d = a+k*m;
        if (!(d[k] > 0.)) return false;
        d[k] = std::sqrt(d[k]);
        for (int i=k+1; i<m; ++i) d[i] /= d[k];
        for (int j=k+1; j<m; ++j)
            for (int i=j; i<m; ++i) a[j*m+i] -= d[i]*d[j];
    }
#endif
    return true;
}
struct Update {
    std::vector<int> nodes;
    std::vector<double> values;
};
}

Factor::Factor(const Matrix& a) {
    const auto start = std::chrono::steady_clock::now();
    const int n = static_cast<int>(a.pos.size());
    std::vector<int> slot(n,-1);
    std::vector<bool> done(n);
    bool ok = true;
    auto build = [&](auto& recurse, std::vector<int> nodes) -> Update {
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

void Factor::apply(const std::vector<double>& rhs, std::vector<double>& out) const {
    out = rhs;
    std::vector<double> x;
    auto sweep = [&](const Panel& p, bool back) {
        const int m=static_cast<int>(p.index.size()), w=p.width;
        x.resize(m);
        for (int j=0; j<m; ++j) x[j]=out[p.index[j]];
        const auto* a=p.lower.data();
#ifdef __APPLE__
        if (back && m>w)
            cblas_dgemv(CblasColMajor,CblasTrans,m-w,w,-1.,a+w,m,x.data()+w,1,1.,x.data(),1);
        cblas_dtrsv(CblasColMajor,CblasLower,back ? CblasTrans : CblasNoTrans,CblasNonUnit,w,a,m,x.data(),1);
        if (!back && m>w)
            cblas_dgemv(CblasColMajor,CblasNoTrans,m-w,w,-1.,a+w,m,x.data(),1,1.,x.data()+w,1);
#else
        if (back) for (int j=w-1; j>=0; --j) {
            for (int i=j+1; i<m; ++i) x[j]-=a[j*m+i]*x[i];
            x[j]/=a[j*m+j];
        } else for (int j=0; j<w; ++j) {
            x[j]/=a[j*m+j];
            for (int i=j+1; i<m; ++i) x[i]-=a[j*m+i]*x[j];
        }
#endif
        for (int j=0; j<(back?w:m); ++j) out[p.index[j]]=x[j];
    };
    for (const auto& p : panels) sweep(p,false);
    for (auto p=panels.rbegin(); p!=panels.rend(); ++p) sweep(*p,true);
}
}
