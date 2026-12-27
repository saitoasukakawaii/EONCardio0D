// Reproduce published coefficients, not a model fitting or decision tool.
#include "profiles.hpp"
#include "equilibrium.hpp"
#include "step_control.hpp"
#include <iomanip>
#include <iostream>
#include <string>

namespace {
using namespace study;

struct Parameter { const char* name; double Inputs::*field; };
constexpr Parameter parameters[]={
    {"rv",&Inputs::rv},{"ca",&Inputs::ca},{"cv",&Inputs::cv},{"va_zero",&Inputs::va_zero},
    {"cut",&Inputs::cut},{"sat",&Inputs::sat},{"pa_set",&Inputs::pa_set},
    {"hr_min",&Inputs::hr_min},{"hr_max",&Inputs::hr_max},
    {"work_min",&Inputs::work_min},{"work_max",&Inputs::work_max},
    {"r_min",&Inputs::r_min},{"r_max",&Inputs::r_max},
    {"vv_min",&Inputs::vv_min},{"vv_max",&Inputs::vv_max},{"refill",&Inputs::refill}
};

void perturb(Inputs& in,const std::string& mode) {
    for(const auto& p:parameters) {
        if(mode==std::string("plus_")+p.name) {
            in.*p.field*=1.1;
            return;
        }
    }
    throw std::invalid_argument("unknown mode or perturbation");
}

void run(const Case& spec,const std::string& mode,int n,int stride,bool controlled) {
    auto p=spec.inputs;
    const bool steady=mode=="equilibrium";
    const bool forced=mode!="baseline" && !steady;
    if(!forced || mode=="no_refill") p.refill=0;
    else if(mode!="nominal" && mode!="rounded" && mode!="log10") perturb(p,mode);
    auto sys=curcio::prepare(p,mode=="log10");
    auto& m=sys.model;
    State x=sys.initial;
    if(steady) x=equilibrium(m,1000*p.total);
    if(mode=="rounded") {
        x={spec.es*1000,spec.ed*1000,spec.va*1000,spec.vv*1000,spec.drive,0,0};
        m.reference_cvp=spec.pv;
    }

    // Table 3 events are exact integer ticks on all three grids. Each
    // interval uses one flow for all four stages, even at the last node.
    const int start=static_cast<int>(std::lround(spec.start*n));
    const int stop=static_cast<int>(std::lround(spec.stop*n));
    if(stop<=start || std::abs(spec.start*n-start)>1e-8 || std::abs(spec.stop*n-stop)>1e-8)
        throw std::domain_error("event is off grid");
    const double h=60./n, total=x[2]+x[3];
    const double flow=forced ? -1000*spec.loss/((stop-start)*h) : 0.;
    AccuracyStats accuracy;
    auto& stats=accuracy.safety;
    double defect=0;
    std::cout<<std::setprecision(17)
             <<"minute,es_ml,ed_ml,va_ml,vv_ml,drive,net_ml,refill_ml,pa,pv,hr,co,"
               "peripheral,refill_rate,des,ded,dva,dvv,ds,max_error_ml,splits,depth,"
               "checks,rejected,level,largest_ratio,accepted_ratio,local_error_ml\n";
    for(int i=0;i<=500*n;++i) {
        const double expected=std::clamp(i-start,0,stop-start)*h*flow;
        const double inventory=x[2]+x[3]-total;
        defect=std::max({defect,std::abs(inventory-x[5]),std::abs(x[5]-x[6]-expected),
                         std::abs(inventory-x[6]-expected)});
        if(!(defect<1e-6)) throw std::domain_error("external volume invariant");
        const double input=i>=start && i<stop ? flow : 0.;
        const bool probe=i<=n/2 || std::abs(i-start)<=n/2 || std::abs(i-stop)<=n/2;
        if(stride<0 ? (probe && i%(n/100)==0) : i%stride==0) {
            const auto o=m.observe(x);
            const auto d=m.rhs(x,input);
            std::cout<<double(i)/n;
            for(double v:x) std::cout<<','<<v;
            std::cout<<','<<o.pa<<','<<o.pv<<','<<60*o.hz<<','<<.06*o.co
                     <<','<<.06*o.cap<<','<<.06*o.refill;
            for(std::size_t j=0;j<5;++j) std::cout<<','<<60*d[j];
            std::cout<<','<<defect<<','<<stats.splits<<','<<stats.max_depth
                     <<','<<accuracy.checks<<','<<accuracy.rejected<<','<<accuracy.depth
                     <<','<<accuracy.largest_ratio<<','<<accuracy.accepted_ratio
                     <<','<<accuracy.max_ledger_error_ml<<'\n';
        }
        if(steady || i==500*n) break;
        x=controlled ? controlled_rk4(m,x,h,input,accuracy) : rk4(m,x,h,input,&stats);
    }
    if(!std::cout) throw std::runtime_error("failed writing output");
}
}

int main(int argc,char** argv) try {
    if(argc!=5) throw std::invalid_argument(
        "usage: eon-curcio2020 1|2|3|4 nominal|baseline|equilibrium|no_refill|rounded|log10|plus_FIELD "
        "100|200|400|controlled step|tenth|minute|end|probes");
    const std::string subject=argv[1], grid=argv[3], output=argv[4];
    if(subject.size()!=1 || subject[0]<'1' || subject[0]>'4')
        throw std::invalid_argument("unknown subject");
    const bool controlled=grid=="controlled";
    const int n=(grid=="100" || controlled)?100:grid=="200"?200:grid=="400"?400:0;
    const int stride=output=="step"?1:output=="tenth"?n/10:output=="minute"?n:
                     output=="end"?500*n:output=="probes"?-1:0;
    if(!stride || !n) throw std::invalid_argument("unknown step grid or output interval");
    run(cases.at(static_cast<std::size_t>(subject[0]-'1')),argv[2],n,stride,controlled);
    return 0;
} catch(const std::exception& e) {
    std::cerr<<"curcio2020: "<<e.what()<<'\n';
    return 2;
}
