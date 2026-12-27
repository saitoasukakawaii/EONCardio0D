#include <eoncardio0d/experimental/hydraulic_step.hpp>
#include <algorithm>
#include <iostream>

namespace {
using namespace eon::cardio::experimental::hydraulic;
constexpr Properties nominal{.044,.07,.01,2.2e9,.005,1.4};
constexpr double k=1e-6;

void near(double a,double b,double abs,double rel=0) {
    if(!(std::isfinite(a) && std::isfinite(b) && std::abs(a-b)<=abs+rel*std::abs(b))) {
        std::cerr.precision(17);
        std::cerr<<"got "<<a<<", expected "<<b<<'\n';
        throw std::runtime_error("hydraulic mismatch");
    }
}
template<class Op> void rejects(Op op) {
    try { op(); } catch(const std::domain_error&) { return; }
    throw std::runtime_error("invalid hydraulic value accepted");
}

void coefficients() {
    const Chamber c(nominal);
    const auto m=c.coefficients({0,0});
    const double pi=std::acos(-1.);
    near(m.volume_m3,pi*.022*.022*.07,1e-19);
    near(m.area_m2,pi*.022*.07,1e-18);
    near(m.compressibility_pa_inv,(1./2.2e9+.005/(1.4*101325))/1.005,1e-22);
    for(double p:{-20000.,-1500.,0.,1500.,18000.}) {
        const State x{p,.002};
        const auto v=c.coefficients(x);
        const auto plus=c.coefficients({p+1,.002}), minus=c.coefficients({p-1,.002});
        near((plus.compressibility_pa_inv-minus.compressibility_pa_inv)*.5,
             v.derivative_pa_inv2,0,5e-10);
        for(double dp:{-30000.,0.,40000.}) {
            const auto a=c.at_pressure_rate(x,k,dp);
            near(a.extension_rate_m_s,(k*p-.002)/.01,1e-15);
            const auto b=c.at_flow(x,k,a.inflow_m3_s());
            near(b.pressure_rate_pa_s,dp,2e-6);
            near(a.wall_m3_s,b.wall_m3_s,0);
            near(a.inflow_m3_s(),v.volume_m3*v.compressibility_pa_inv*dp+
                 v.area_m2*(1+p*v.compressibility_pa_inv)*a.extension_rate_m_s,1e-17);
        }
    }
    auto pure=nominal;
    pure.air_ratio=0;
    const Chamber u(pure);
    const auto f=u.coefficients({12000,.003});
    near(f.derivative_pa_inv2,0,0);
    near(f.compressibility_pa_inv,1./pure.liquid_bulk_pa,0);
    // Exact derivative of the compressed inventory for a pure liquid.
    const auto y=u.at_pressure_rate({12000,.003},k,-2300);
    const double dV=pi*.047*.07*.5*(.012-.003)/.01;
    near(y.inflow_m3_s(),dV+(12000*dV-2300*f.volume_m3)/2.2e9,1e-17);
}

void relaxation() {
    // Constant pressure following an imposed jump. Integrate only the
    // smooth relaxation, without folding the jump into the wall term.
    const Chamber c(nominal);
    const double p=8500, tau=nominal.relaxation_s, h=6*tau/1024;
    double q=0;
    for(int i=0;i<=1024;i++) {
        const double u=std::exp(-i*h/tau);
        const auto a=c.at_pressure_rate({p,k*p*(1-u)},k,0.);
        near(a.extension_rate_m_s,k*p*u/tau,4e-16);
        near(a.liquid_m3_s,0,0);
        q+=a.inflow_m3_s()*(i==0 || i==1024 ? 1 : i%2 ? 4 : 2);
    }
    const auto a=c.coefficients({p,0}), b=c.coefficients({p,k*p*(1-std::exp(-6.))});
    near(q*h/3,(b.volume_m3-a.volume_m3)*(1+p*a.compressibility_pa_inv),2e-15);
}

void closed_path() {
    // Manufacture a positive k(t) from a closed p(t),e(t) ellipse.
    // Reversing that path reverses the variable-bulk integral.
    for(double air:{0.,.005}) for(double sign:{1.,-1.}) {
        auto prop=nominal;
        prop.air_ratio=air;
        const Chamber c(prop);
        const double w=2*std::acos(-1.);
        double net=0, geometry=0, correction=0;
        for(int i=0;i<256;i++) {
            const double t=i*w/256, dp=-2000*w*std::sin(t), de=sign*.002*w*std::cos(t);
            const State x{8000+2000*std::cos(t),.008+sign*.002*std::sin(t)};
            const double input=(x.extension_m+prop.relaxation_s*de)/x.pressure_pa;
            const auto m=c.coefficients(x);
            const auto a=c.at_pressure_rate(x,input,dp);
            near(a.extension_rate_m_s,de,5e-16);
            net+=a.inflow_m3_s()/256;
            geometry+=m.area_m2*de/256;
            correction-=m.volume_m3*x.pressure_pa*m.derivative_pa_inv2*dp/256;
        }
        near(geometry,0,2e-19);
        near(net,correction,2e-19);
        near(net*1e6,air ? -sign*.0002762807012945 : 0.,2e-12);
    }
}

void dynamics() {
    const Chamber c(nominal);
    const auto zero=[](double){ return Port{k,0}; };
    auto quiet=step(c,{0,0},0,1.,zero);
    near(quiet.state.pressure_pa,0,0);
    near(quiet.state.extension_m,0,0);
    near(quiet.transport.net_m3(),0,0);

    // A signed input and reverse flow across a pressure reference.
    const Port drive{k,-1.e-6,5e-8,500.};
    const State initial{0,0};
    auto out=step(c,initial,0,.003,[&](double){ return drive; });
    if(!(out.state.pressure_pa>0 && out.state.extension_m>0 &&
         out.transport.outlet_m3<0 && out.transport.net_m3()>0))
        throw std::runtime_error("load orientation");
    near(out.transport.source_m3,-3.e-9,1e-23);
    near(out.transport.residual_m3(),0,2e-21);
    double last=-1;
    const auto graded=step_after_change(c,initial,0,.003,[&](double time) {
        if(!(time>last)) throw std::runtime_error("nonincreasing substep");
        last=time;
        return drive;
    });
    near(last,.003,1e-18);
    near(graded.transport.source_m3,-3.e-9,1e-23);
    near(graded.transport.residual_m3(),0,1e-20);
    if(graded.substeps<2) throw std::runtime_error("initial layer was skipped");
    const auto tiny=step_after_change(c,initial,0,1e-8,zero);
    if(tiny.substeps!=1) throw std::runtime_error("extra refinement");

    // Differentiate the actual stage residual, including current geometry,
    // pressure-dependent bulk and the eliminated wall displacement.
    const State base{7000,.003};
    const auto f=[&](double p){return detail::trial(c,base,.002,drive,p);};
    near(f(7800).gradient,(f(7799).transport.residual_m3()-f(7801).transport.residual_m3())*.5,
         0,1e-10);

    const auto l=c.linearize(6000,k);
    const auto eq=l.elements("chamber","filtered","wall");
    near(eq.port.vinit+eq.wall.vinit,std::acos(-1.)*.025*.025*.07*1e6,1e-13);
    near(eq.dashpot.r/eq.wall.ep,.01,1e-16);
    eon::cardio::Config cfg;
    cfg.nodes={eq.port,eq.wall};
    cfg.branches={eq.dashpot};
    const eon::cardio::Network net(cfg);
    const auto begin=net.initial();
    const auto end=net.step(.1,.1,begin);
    near(end.p.at(0)*133.322,6000,1e-11);
    near(end.p.at(1),end.p.at(0),1e-11);
    near(end.q.at(0),0.,1e-14);
}

void domains() {
    const double inf=std::numeric_limits<double>::infinity();
    const double nan=std::numeric_limits<double>::quiet_NaN();
    for(auto field:{&Properties::diameter_m,&Properties::length_m,&Properties::atmosphere_pa,
                    &Properties::liquid_bulk_pa,&Properties::heat_ratio,&Properties::relaxation_s,
                    &Properties::air_ratio}) {
        for(double v:{-1.,inf,nan,0.}) {
            if(v==0 && field==&Properties::air_ratio) continue;
            auto bad=nominal;
            bad.*field=v;
            rejects([&]{ (void)Chamber(bad); });
        }
    }
    const Chamber c(nominal);
    for(State x: {State{-101325,0},State{-101324,0},State{0,-.044},State{nan,.1},State{0,inf}})
        rejects([&]{ (void)c.coefficients(x); });
    rejects([&]{ c.at_flow({0,0},0,0); });
    rejects([&]{ c.at_flow({0,0},k,nan); });
    rejects([&]{ c.at_pressure_rate({0,0},k,inf); });
    rejects([&]{ c.linearize(0,-1); });

    for(double h:{0.,-1.,inf,nan,1.e-20})
        rejects([&]{ step(c,{0,0},1,h,[](double){return Port{k,0};}); });
    rejects([&]{ step_after_change(c,{0,0},0,1.,[](double){return Port{k,0,1e10};}); });
    int n=0;
    State x{500,.0005};
    for(Port bad:{Port{0,1},Port{k,inf},Port{k,0,-1},Port{k,0,1,nan}}) {
        n=0;
        rejects([&]{ step(c,x,0,.001,[&](double){return ++n==1 ? Port{k,1e-6} : bad;}); });
        if(n!=2) throw std::runtime_error("missing stage");
        near(x.pressure_pa,500,0);
        near(x.extension_m,.0005,0);
    }
}
}
int main() {
    coefficients();
    relaxation();
    closed_path();
    dynamics();
    domains();
}
