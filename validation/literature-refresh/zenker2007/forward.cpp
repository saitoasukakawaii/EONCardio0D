// Deterministic mean-flow protocols, Zenker et al. (2007) Figs. 3-9.
// EON implementation from the equations, 2019 correction and Text S1 inputs.
#include "equilibrium.hpp"
#include <charconv>
#include <iomanip>
#include <iostream>
#include <sstream>
#include <string>
#include <string_view>

namespace {
using namespace eon::cardio::experimental::meanloop;

State initial(double total, Parameters parameters) {
    const auto v0=calibration(parameters).v0;
    // Only Va and Vv are reservoirs. ES and ED are beat descriptors.
    return {2*v0,3*v0,total*700/3600,total*2900/3600,.5,0,0};
}

struct Ledger {
    double maximum=0;
    void check(const State& x,double total,double external) {
        maximum=std::max({maximum,std::abs(x[2]+x[3]-total-external),
                         std::abs(x[5]-external),std::abs(x[6])});
    }
};

void emit(const Model& model,const State& x,double total,double logc,double time,
          const Ledger& ledger,bool steady=false) {
    const auto o=model.observe(x);
    const auto d=model.rhs(x,0);
    const double sv=x[1]-x[0];
    // A discrete next-cycle prediction evaluated on this continuous state.
    const double predicted=sv+(d[1]-d[0])/o.hz;
    std::cout<<total<<','<<logc<<','<<time;
    for(double v:x) std::cout<<','<<v;
    for(double v:{o.pa,o.pv,60*o.hz,o.co,sv,predicted,o.cap,ledger.maximum})
        std::cout<<','<<v;
    if(steady) {
        double rate=0;
        for(double v:d) rate=std::max(rate,std::abs(v));
        std::cout<<','<<model.feedback<<','<<rate;
    }
    std::cout<<'\n';
}

void steady_curves(Model m) {
    auto sample=[&](double total,double logc) {
        m.contractility_scale=std::pow(10.,logc);
        const State x=equilibrium(m,total);
        Ledger balance;
        balance.check(x,total,0);
        emit(m,x,total,logc,0,balance,true);
    };
    for(bool feedback:{false,true}) {
        m.feedback=feedback;
        for(int j=-4;j<=1;++j)
            for(int ml=3000;ml<=8000;ml+=100)
                sample(ml,.5*j);
    }
    sample(4825,0);
    sample(3825,0);
}

void curves(Model m,int n) {
    m.feedback=false;
    for(int j=-4;j<=1;++j) {
        const double logc=.5*j;
        m.contractility_scale=std::pow(10.,logc);
        for(int ml=3000;ml<=8000;ml+=100) {
            State x=initial(ml,m.parameters);
            Ledger balance;
            for(int i=0;i<600*n;++i) {
                x=rk4(m,x,1./n,0);
                balance.check(x,ml,0);
            }
            emit(m,x,ml,logc,600,balance);
        }
    }
}

void withdrawal(Model m,int n) {
    constexpr double total=4825.;
    State x=initial(total,m.parameters);
    Ledger balance;
    emit(m,x,total,0,0,balance);
    // Keep forcing constant over each full step, including its two limits.
    for(int i=0;i<3600*n;++i) {
        const double rate=i>=600*n && i<1600*n ? -1. : i>=2000*n && i<3000*n ? 1. : 0.;
        x=rk4(m,x,1./n,rate);
        const double time=static_cast<double>(i+1)/n;
        const double external=std::clamp(time-2000.,0.,1000.)-std::clamp(time-600.,0.,1000.);
        balance.check(x,total,external);
        if((i+1)%(n/10)==0) emit(m,x,total,0,time,balance);
    }
}

// Text S1, do2dsim.m and do3dsim_hp.m. Both observations belong to the same
// continuous trajectory. Keep the algebraic predictions in separate columns.
void challenge(Model m,int n,bool scaled) {
    std::string line;
    std::size_t count=0;
    while(std::getline(std::cin,line)) {
        ++count;
        std::istringstream input(line);
        double ml=0,c=0,r=1;
        std::string extra;
        if(!(input>>ml>>c) || (scaled && !(input>>r)) || input>>extra ||
           !std::isfinite(ml) || !std::isfinite(c) || !std::isfinite(r) ||
           ml<=0 || c<=0 || r<=0)
            throw std::invalid_argument(std::string(scaled?"expected total_ml c r":"expected total_ml and c")+
                                        " on line "+std::to_string(count));
        m.contractility_scale=c;
        m.resistance_scale=r;
        Ledger balance;
        StepStats steps;
        State x=initial(ml,m.parameters);
        double before=0;
        for(int i=0;i<480*n;++i) {
            const double q=i>=240*n && i<360*n ? 12.5 : 0.;
            x=rk4(m,x,1./n,q,&steps);
            balance.check(x,ml,12.5*std::clamp(i+1-240*n,0,120*n)/n);
            if(i+1==240*n) before=m.observe(x).pa;
        }
        const double after=m.observe(x).pa;
        const double first=m.observe(equilibrium(m,ml)).pa;
        const double second=m.observe(equilibrium(m,ml+1500)).pa;
        if(count==1) {
            std::cout<<"initial_ml,c,"<<(scaled?"r,":"")
                     <<"pa_240,pa_480,steady_before,steady_after,splits,max_depth,"
                     <<(scaled?"vascular_splits,max_pair_defect_ml,":"")<<"max_residual_ml\n";
        }
        std::cout<<ml<<','<<c<<',';
        if(scaled) std::cout<<r<<',';
        std::cout<<before<<','<<after<<','<<first<<','<<second<<','
                 <<steps.splits<<','<<steps.max_depth<<',';
        if(scaled) std::cout<<steps.vascular_splits<<','<<steps.max_pair_defect<<',';
        std::cout<<balance.maximum<<'\n';
    }
    if(!count || !std::cin.eof())
        throw std::invalid_argument(scaled?"expected parameter triples on stdin":
                                           "expected parameter pairs on stdin");
}

} // namespace

int main(int argc,char** argv) try {
    constexpr auto usage="usage: eon-zenker2007 starling|fluid text_s1|table steps_per_second\n"
                         "       eon-zenker2007 challenge text_s1|table steps_per_second < pairs.txt\n"
                         "       eon-zenker2007 challenge3 text_s1|table steps_per_second < triples.txt\n"
                         "       eon-zenker2007 equilibrium text_s1|table";
    if(argc<3) throw std::invalid_argument(usage);
    const std::string_view protocol(argv[1]), source(argv[2]);
    Model model;
    if(source=="text_s1") model.parameters=Parameters::text_s1;
    else if(source!="table") throw std::invalid_argument(usage);
    const bool steady=protocol=="equilibrium";
    if(steady ? argc!=3 : argc!=4 ||
       (protocol!="starling" && protocol!="fluid" && protocol!="challenge" && protocol!="challenge3"))
        throw std::invalid_argument(usage);
    int n=0;
    if(!steady) {
        const std::string_view steps(argv[3]);
        const auto parsed=std::from_chars(steps.data(),steps.data()+steps.size(),n);
        if(parsed.ec!=std::errc() || parsed.ptr!=steps.data()+steps.size() || n<10 || n>400 || n%10)
            throw std::invalid_argument("steps_per_second must be a multiple of 10 in [10,400]");
    }
    std::cout<<std::setprecision(17);
    if(protocol=="challenge" || protocol=="challenge3") challenge(model,n,protocol=="challenge3");
    else {
        std::cout<<"initial_ml,logc,time_s,ES_ml,ED_ml,Va_ml,Vv_ml,S,external_ml,refill_ml,"
                   "Pa_mmHg,Pv_mmHg,HR_bpm,CO_ml_s,SV_ml,predicted_SV_ml,cap_ml_s,max_residual_ml";
        if(steady) std::cout<<",feedback,max_rate";
        std::cout<<'\n';
        if(steady) steady_curves(model);
        else if(protocol=="starling") curves(model,n);
        else withdrawal(model,n);
    }
    std::cout.flush();
    if(!std::cout) throw std::runtime_error("failed to write results");
    return 0;
} catch(const std::exception& e) {
    std::cerr<<e.what()<<'\n';
    return 1;
}
