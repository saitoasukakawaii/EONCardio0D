#include <eoncardio0d/transient.hpp>
#include <cmath>
#include <iostream>
#include <stdexcept>
using namespace eon::cardio;
void close(double a, double b, double tol) {
    if (!std::isfinite(a) || std::abs(a-b)>tol) throw std::runtime_error("Transient comparison failed");
}
int main() {
    // Reservoir -> R -> C; exact two-stage analytic pressure response.
    Config c;
    Node p, v;
    p.name="reservoir"; p.activation=Activation::pressure; p.pext=10;
    v.name="storage"; v.ep=0.5; v.vinit=0;
    c.nodes={p,v};
    Branch b; b.name="R"; b.from=p.name; b.to=v.name; b.r=2;
    c.branches={b};
    for (bool rk : {false,true}) {
        c.rk4=rk;
        auto x=simulate_transient(c, {{1,1000,{}},{2,2000,{{"reservoir",2}}}});
        close(x.samples[999].time_s,1,1e-15);
        close(x.samples.back().time_s,3,1e-15);
        const double p1=10*(1-std::exp(-.25));
        const double p2=2+(p1-2)*std::exp(-.5);
        close(x.samples[999].state.p[1],p1,rk?1e-11:0.001);
        close(x.samples.back().state.p[1],p2,rk?1e-11:0.001);
        close(x.samples.back().external_net_ml,2*p2,rk?1e-10:0.002);
        close(x.volume_max_residual_ml,0,1e-8);
    }
    // Direct signed infusion and removal via a zero-storage junction (BE).
    c.rk4=false;
    c.nodes[0].activation=Activation::junction; c.nodes[0].pext=0;
    c.nodes[0].qsource=3;
    auto x=simulate_transient(c,{{.5,10,{}},{.25,5,{{"reservoir",-2}}},{.5,10,{{"reservoir",0}}}});
    close(x.samples[9].state.v[1],1.5,1e-9);
    close(x.samples.back().state.v[1],1,1e-9);
    close(x.samples.back().external_net_ml,1,1e-9);
    close(x.volume_max_residual_ml,0,1e-8);
    bool rejected=false;
    try { (void)simulate_transient(c,{{1,5,{{"storage",2}}}}); }
    catch(const std::invalid_argument&) { rejected=true; }
    if(!rejected) throw std::runtime_error("Accepted a non-boundary intervention");
    std::cout << "Absolute-time transient RC response, infusion/removal and mass ledger passed\n";
}
