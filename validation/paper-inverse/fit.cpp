// Standalone calibration. No archived YAML, thresholds or evidence are modified.
#include <eoncardio0d/cardio.hpp>
#include <eonopt/core.hpp>
#include <algorithm>
#include <array>
#include <cmath>
#include <filesystem>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <numeric>
#include <sstream>
#include <stdexcept>
using namespace eon::cardio;
using eonopt::Vector;
namespace fs = std::filesystem;

static void check(bool ok, const char* what) {
    if (!ok) throw std::runtime_error(what);
}
static std::ofstream output(const fs::path& path) {
    std::ofstream f(path);
    f.exceptions(std::ios::badbit | std::ios::failbit);
    f << std::setprecision(17);
    return f;
}

struct Search {
    std::ofstream trials, fits;
    explicit Search(const fs::path& out)
        : trials(output(out/"trials.csv")), fits(output(out/"fits.csv")) {
        trials << "model,evaluation,x1,x2,x3,loss\n";
        fits << "model,parameter,start,lower,upper,estimate,loss,calls,stop\n";
    }
    Vector fit(const std::string& model, std::vector<eonopt::Parameter> vars,
               Vector start, const eonopt::ScalarModel& objective, double tol) {
        std::size_t calls = 0;
        auto score = [&](const Vector& x) {
            double loss = objective(x);
            check(std::isfinite(loss) && loss >= 0, "invalid loss");
            trials << model << ',' << ++calls << ',' << x.at(0) << ',';
            if (x.size()>=2) trials << x[1];
            trials << ',';
            if (x.size()==3) trials << x[2];
            trials << ',' << loss << '\n';
            return loss;
        };
        auto result = eonopt::pattern_search(eonopt::ParameterSpace(vars),score,start,{3000,.25,tol});
        check(result.stop==eonopt::StopReason::converged && calls==result.evaluations,"search failed");
        for (std::size_t i=0; i<vars.size(); ++i) {
            fits << model << ',' << vars[i].name << ',' << start[i] << ',' << vars[i].lower
                 << ',' << vars[i].upper << ',' << result.parameters[i] << ',' << result.objective
                 << ',' << calls << ',' << eonopt::to_string(result.stop) << '\n';
        }
        fits.flush();
        trials.flush();
        return result.parameters;
    }
};

// Reproduce the original 30 s grid and average only the last ten complete beats.
struct Beat {
    double pmin=1e10,pmax=-1e10,vmin=1e10,vmax=-1e10,sum=0;
    int count=0;
    void sample(double p,double v) {
        pmin=std::min(pmin,p); pmax=std::max(pmax,p);
        vmin=std::min(vmin,v); vmax=std::max(vmax,v);
        sum+=p; ++count;
    }
};
static Vector simulate(Config cfg,double r6,int stride,std::ostream* trace=nullptr) {
    check(cfg.nodes.at(0).name=="AO" && cfg.nodes.at(7).name=="LV" &&
          cfg.branches.at(5).name=="Qpa" && cfg.branches[5].r==.003761,"unexpected Varanis input");
    cfg.branches[5].r=r6;
    Network net(cfg);
    auto y=net.initial();
    auto volume=[&]{return std::accumulate(y.v.begin(),y.v.end(),0.);};
    double initial=volume();
    std::array<Beat,10> beats{};
    int n=29999*stride;
    double h=30./n;
    for(int i=1;i<=n;++i) {
        const double t=i*h;
        y=net.step(t,h,y);
        check(std::abs(volume()-initial)<1e-7,"volume imbalance");
        if(i%stride) continue;
        int beat=int(t/.8);
        if(beat<27 || beat>=37) continue;
        beats.at(beat-27).sample(y.p[0],y.v[7]);
        if(trace) *trace << t << ',' << y.p[0] << ',' << y.v[7] << '\n';
    }
    Vector result(6);
    for(const auto& b:beats) {
        check(b.count>=799 && b.count<=801,"incomplete beat");
        double sv=b.vmax-b.vmin;
        Vector values{b.pmax,b.pmin,b.sum/b.count,b.pmax-b.pmin,sv,.075*sv};
        for(int i=0;i<6;++i) result[i]+=values[i]/10;
    }
    return result;
}
static double sq(double x) {return x*x;}
static void varanis(Search& opt,const fs::path& out) {
    const fs::path inputs="validation/replay/arteries/native";
    const auto nominal=load_config(inputs/"nominal.yaml");
    auto x=opt.fit("varanis",{{"R6",.001,.08}},{.003761},[&](const Vector& v){
        auto y=simulate(nominal,v[0],4);
        return sq(y[0]-113.79)+sq(y[1]-68.63)+sq(y[4]-61.92);
    },1e-6);
    auto results=output(out/"varanis.csv");
    results << "case,stride,SBP,DBP,MAP,PP,SV,CO\n";
    for(std::string name:{"nominal","linear","compliant","stiff","reflux","arteriosclerosis"}) {
        const auto cfg=load_config(inputs/(name+".yaml"));
        for(int stride:{4,8}) {
            auto trace=output(out/(name+"-"+std::to_string(stride)+".csv"));
            trace << "time_s,pressure,lv_volume\n";
            auto y=simulate(cfg,x[0],stride,&trace);
            results << name << ',' << stride;
            for(double a:y) results << ',' << a;
            results << '\n';
        }
    }
}

// Half-sine periodic solution. A separately compiled native RK4 driver checks each fit.
static Vector extrema(double r,double c,double rp,double period=.7,double start=-1) {
    const double a=1/(r*c), w=std::acos(-1.)/(.4*period), k=207.49/c/(a*a+w*w);
    const double impulse=k*w*(1+std::exp(-a*.4*period));
    double initial=start>=0 ? start : impulse*std::exp(-a*.6*period)/(-std::expm1(-a*period));
    double lo=initial,hi=initial;
    for(int i=1;i<=2240;++i) {
        double t=period*i/2240, u=std::min(t,.4*period);
        double p=initial*std::exp(-a*t)+k*(a*std::sin(w*u)-w*std::cos(w*u)
                    +w*std::exp(-a*u))*std::exp(-a*(t-u))+rp*207.49*std::sin(w*u);
        lo=std::min(lo,p); hi=std::max(hi,p);
    }
    return {hi,lo};
}
// Exploratory first-beat protocol after observing poor periodic transfer.
// Keep a single starting pressure across all rates, and Rp fixed.
static void rates(Search& opt) {
    const std::array<double,5> upper{131.34,115.77,106.05,99.45,94.62};
    const std::array<double,5> lower{58.77,61.95,63.16,63.75,64.10};
    opt.fit("rate_start",{{"R",.1,1.9},{"C",.1,1.9},{"P0",55,75}},
            {1.812621,.550099,65},[&](const Vector& x){
        double loss=0;
        for(int i=0;i<5;++i) {
            auto p=extrema(x[0],x[1],.05,60./(50+20*i),x[2]);
            loss+=sq(p[0]-upper[i])+sq(p[1]-lower[i]);
        }
        return loss/10;
    },1e-7);
}
static void bandola(Search& opt) {
    for(double rp:{0.,.05}) {
        opt.fit(rp==0?"rc":"rcr",{{"R",.1,1.9},{"C",.1,1.9}},{1.812621,.550099},
            [rp](const Vector& x){
                auto p=extrema(x[0],x[1],rp);
                return sq(p[0]-114.60)+sq(p[1]-62.12);
            },1e-8);
    }
}

// Valve state under imposed pressure is independent of Amax. Integrate once,
// fit Mst to the positive-gradient segment, then replay the native valve.
static void mynard(Search& opt,const fs::path& out) {
    std::ifstream input("validation/replay/mynard2012/fig4.csv");
    Vector pressure,area,zeta{0};
    std::string line;
    int last=0;
    constexpr int n=64;
    constexpr double h=2*.2/148/n;
    while(std::getline(input,line)) {
        if(line.rfind("severe,",0)!=0) continue;
        std::replace(line.begin(),line.end(),',',' ');
        std::istringstream row(line);
        std::string label;
        int pixel;
        double dp,obs;
        check(bool(row>>label>>pixel>>dp>>obs) && std::isfinite(dp) && std::isfinite(obs)
              && (!last || pixel==last+2),"bad Fig 4 sample");
        last=pixel;
        pressure.push_back(dp); area.push_back(obs);
    }
    check(area.size()==204,"incomplete Fig 4");
    auto midpoint=[&](int i,int j){return pressure[i-1]+(pressure[i]-pressure[i-1])*(j+.5)/n;};
    for(int i=1;i<204;++i) {
        double z=zeta.back();
        for(int j=0;j<n;++j) {
            double dp=midpoint(i,j), target=dp>=0?1:0;
            z=target+(z-target)*std::exp(-std::abs(dp)*1333.22*.0002*h);
        }
        zeta.push_back(z);
    }
    auto split=std::find_if(pressure.begin(),pressure.end(),[](double p){return p<0;})-pressure.begin();
    check(split>1 && split<204,"no closure interval");
    auto x=opt.fit("mynard",{{"Mst",.05,.3}},{.15},[&](const Vector& v){
        double loss=0;
        for(int i=0;i<split;++i) loss+=sq(v[0]*6.8*zeta[i]-area[i]);
        return loss/split;
    },1e-9);
    Config cfg;
    cfg.rk4=true;
    Node up,down;
    up.name="up"; down.name="down";
    up.activation=down.activation=Activation::pressure;
    cfg.nodes={up,down};
    Branch av;
    av.name="AV"; av.from="up"; av.to="down";
    av.dynamic_valve=MynardValve{6.8*x[0],0,1,.0002,.0002,1.06,0};
    cfg.branches={av};
    State y=Network(cfg).initial();
    auto f=output(out/"mynard.csv");
    f << "index,role,dp,observed,native,exact\n";
    for(int i=0;i<204;++i) {
        if(i) for(int j=0;j<n;++j) {
            cfg.nodes[0].pext=midpoint(i,j);
            y=Network(cfg).step(((i-1)*n+j+1)*h,h,y);
        }
        f << i << ',' << (i<split?"fit":"holdout") << ',' << pressure[i] << ',' << area[i]
          << ',' << 6.8*x[0]*y.motion.at(0) << ',' << 6.8*x[0]*zeta[i] << '\n';
    }
}
int main(int argc,char** argv) {
    check(argc==2 && fs::create_directories(argv[1]),"need a new output directory");
    Search opt(argv[1]);
    rates(opt);
    bandola(opt);
    mynard(opt,argv[1]);
    varanis(opt,argv[1]);
}
