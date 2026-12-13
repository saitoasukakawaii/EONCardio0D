// Transfer of van Osta et al. 2025 sections 2e / 3d to EON mixed_r.
// Only the EON time stepper is linked. No CircAdapt code or binaries.
#include <eoncardio0d/cardio.hpp>
#include <algorithm>
#include <array>
#include <cmath>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <numeric>
#include <stdexcept>

namespace {
using namespace eon::cardio;
constexpr double dt = .001;
constexpr int beats = 100;
struct Target { int n; double p0, q0; };
struct Seed { State s; double sp, r; };
struct ResultLV {
    Seed end;
    std::vector<double> trace;
    int completed = 0;
    double drift = 0, map = 0, vr = 0, max_la = 0;
    std::string failure;
};

template<class T>
std::size_t find(const std::vector<T>& v, const std::string& name) {
    for (std::size_t i=0; i<v.size(); ++i) if (v[i].name == name) return i;
    throw std::runtime_error("missing node or branch "+name);
}

ResultLV run(Config cfg, Target target, Seed state) {
    const auto sa=find(cfg.nodes,"SA"), sv=find(cfg.nodes,"SV");
    const auto lv=find(cfg.nodes,"LV"), la=find(cfg.nodes,"LA");
    const auto bed=find(cfg.branches,"bed"), ret=find(cfg.branches,"return");
    if (cfg.rk4 || cfg.branches[bed].from!="SA" || cfg.branches[bed].to!="SV" ||
        target.n < 600 || target.n > 1000 || !(target.p0 > 0 && target.q0 > 0))
        throw std::runtime_error("unexpected PFC configuration");
    cfg.steps_per_cycle=target.n;
    cfg.hr=60/(dt*target.n);
    auto& y=state.s;
    ResultLV out;
    out.trace.reserve(2*target.n);
    auto volume=[&]() { return std::accumulate(y.v.begin(),y.v.end(),0.0); };
    const double initial=volume();
    double exchange=0;
    try {
        for (int b=0; b<beats; ++b) {
            cfg.branches[bed].r=state.r;
            const Network net(cfg);
            double map=0, vr=0, pla=0;
            for (int j=1; j<=target.n; ++j) {
                y=net.step(j*dt,dt,y);
                // Eq. (2.3), split exactly as in validation/van_osta/steady.cpp.
                const double transfer=dt*y.q[bed], sp=state.sp;
                y.v[sa]-=transfer*(sp-1);
                y.v[sv]+=transfer*(1/sp-1);
                exchange+=transfer*(1/sp-sp);
                for (auto k: {sa,sv}) {
                    const auto& u=cfg.nodes[k];
                    y.p[k]=u.pext+u.ep*(y.v[k]-u.v0);
                }
                map+=y.p[sa]/target.n;
                vr+=y.q[ret]/target.n;
                pla+=y.p[la]/target.n;
                const double drift=std::abs(volume()-initial-exchange);
                if (!(drift<1e-5)) throw std::logic_error("volume budget violated");
                out.drift=std::max(out.drift,drift);
                if (b+1==beats) {
                    out.trace.push_back(y.v[lv]);
                    out.trace.push_back(y.p[lv]);
                }
            }
            out.map=map;
            out.vr=vr;
            out.max_la=std::max(out.max_la,pla);
            ++out.completed;
            if (!(std::isfinite(pla) && vr>0 && map>0))
                throw std::runtime_error("invalid PFC signals");
            // Eqs. (2.2), (2.4), f=1. Retain both controller states on restart.
            state.sp=map/target.p0;
            state.r*=vr/target.q0/state.sp;
        }
        out.end=std::move(state);
    } catch (const std::runtime_error& e) {
        out.failure=e.what();
        std::replace(out.failure.begin(),out.failure.end(),',',' ');
    }
    return out;
}

// The first record is the target's 100-beat run from the YAML initial
// conditions. Next: one final-beat trace per source, in source index order.
void save(int target, const ResultLV& ref, const std::vector<ResultLV>& starts, int n) {
    auto stem="output/target-"+std::to_string(target);
    std::ofstream data(stem+".f64",std::ios::binary), meta(stem+".csv");
    meta<<std::setprecision(16)
        <<"target,source,beats,map_mmHg,vr_ml_s,max_LA_mmHg,drift_ml,status\n";
    const auto emit=[&](int source,const ResultLV& r) {
        meta<<target<<','<<source<<','<<r.completed<<','<<r.map<<','<<r.vr<<','
            <<r.max_la<<','<<r.drift<<','<<(r.failure.empty()?"ok":r.failure)<<'\n';
        if (r.failure.empty() && static_cast<int>(r.trace.size())!=2*n)
            throw std::logic_error("truncated trace");
        if (r.failure.empty()) {
            data.write(reinterpret_cast<const char*>(r.trace.data()),2*n*sizeof(double));
        } else {
            const std::vector<double> empty(2*n,0.0);
            data.write(reinterpret_cast<const char*>(empty.data()),2*n*sizeof(double));
        }
    };
    emit(-1,ref);
    for (std::size_t i=0; i<starts.size(); ++i) emit(static_cast<int>(i),starts[i]);
    data.close();
    meta.close();
    if (!data || !meta) throw std::runtime_error("could not save target");
}
} // namespace

int main(int argc,char** argv) {
    if (argc!=3) throw std::invalid_argument("provide zero-based shard and shard count");
    const int shard=std::stoi(argv[1]), shards=std::stoi(argv[2]);
    const auto cfg=load_config("examples/mixed_r.yaml");
    const Seed init{Network(cfg).initial(),1,cfg.branches[find(cfg.branches,"bed")].r};
    std::vector<Target> targets;
    Target t{};
    while (std::cin>>t.n>>t.p0>>t.q0) targets.push_back(t);
    const int count=static_cast<int>(targets.size());
    if (count!=100 || shard<0 || shard>=shards || shards>count)
        throw std::invalid_argument("expected 100 seeded cases and valid shard");
    std::vector<ResultLV> ref(count);
    #pragma omp parallel for schedule(dynamic)
    for (int i=0; i<count; ++i) ref[i]=run(cfg,targets[i],init);
    for (int i=shard; i<count; i+=shards) {
        std::vector<ResultLV> results(count);
        #pragma omp parallel for schedule(dynamic)
        for (int j=0; j<count; ++j) {
            if (ref[j].failure.empty()) results[j]=run(cfg,targets[i],ref[j].end);
            else results[j].failure="source unavailable";
        }
        save(i,ref[i],results,targets[i].n);
        std::cout<<"Finished target "<<i<<std::endl;
    }
}
