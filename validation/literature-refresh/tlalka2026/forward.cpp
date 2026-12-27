// Independent numerical experiment. See protocol.md for endpoint choices.
#include "integration.hpp"
#include <filesystem>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <locale>
#include <string>

namespace {
using namespace eon::cardio::experimental::tlalka;
namespace fs=std::filesystem;

void format(std::ostream& out) {
    out.imbue(std::locale::classic());
    out.exceptions(std::ios::failbit|std::ios::badbit);
    out<<std::setprecision(std::numeric_limits<double>::max_digits10);
}

struct Sampler {
    int n,index=0;
    std::ofstream out;
    Sampler(int count,const fs::path& path):n(count),out(path) {
        format(out);
        out<<"t_s,lv_ml,ao_mmhg,period_s\n";
    }
    double time() const { return 220.+520.*index/(n-1); }

    void sample(const Snapshot& a,const Snapshot& b) {
        while(index<n && time()<=b.t) {
            const double t=time();
            if(!(a.t<=t && a.t<b.t)) throw std::logic_error("invalid sampling interval");
            const double w=(t-a.t)/(b.t-a.t);
            const auto lerp=[&](double l,double r){return l+(r-l)*w;};
            const double cycle=t<b.t?a.beat.period:b.beat.period;
            out<<t<<','<<lerp(a.x[LV],b.x[LV])<<','
               <<lerp(a.read.pressure[Ao],b.read.pressure[Ao])<<','<<cycle<<'\n';
            ++index;
        }
    }
};

struct Extrema {
    double lo=std::numeric_limits<double>::infinity(),hi=-lo,tlo=0,thi=0;
    void take(double t,double value) {
        if(value<lo) {lo=value; tlo=t;}
        if(value>hi) {hi=value; thi=t;}
    }
};

struct Beats {
    Beat clock;
    Extrema lv,ao;
    double initial=0;
    Transport total,at_low,at_high;
    std::ofstream out;
    explicit Beats(const fs::path& path):out(path) {
        format(out);
        out<<"beat,t_s,period_s,hr_bpm,elv,erv,lv0_ml,lv1_ml,lv_min,lv_max,lv_tmin,lv_tmax,"
              "ao_min,ao_max,ao_tmin,ao_tmax,ao_mean,av_ml,av_back_ml,mv_ml,mv_back_ml,lv_error_ml,"
              "av_drain_ml,av_drain_back_ml,mv_drain_ml,mv_drain_back_ml\n";
    }
    void sample(const Snapshot& e) {
        total+=e.moved;
        if(e.x[LV]<lv.lo) at_low=total;
        if(e.x[LV]>lv.hi) at_high=total;
        lv.take(e.t,e.x[LV]); ao.take(e.t,e.read.pressure[Ao]);
        if(e.t==0) {initial=e.x[LV];return;}
        if(e.beat.index==clock.index) return;
        if(e.beat.index!=clock.index+1) throw std::logic_error("lost a beat");
        const double defect=e.x[LV]-initial-total.mv+total.av;
        // On [maximum,minimum], wrapping across a nonperiodic beat
        // requires an explicit end-to-start correction in the balance.
        Transport drain=at_low;
        if(lv.tlo<lv.thi) drain+=total;
        out<<clock.index<<','<<clock.start<<','<<clock.period<<','<<60/clock.period<<','
           <<clock.left_peak<<','<<clock.right_peak<<','<<initial<<','<<e.x[LV]<<','
           <<lv.lo<<','<<lv.hi<<','<<lv.tlo<<','<<lv.thi<<','
           <<ao.lo<<','<<ao.hi<<','<<ao.tlo<<','<<ao.thi<<','
           <<total.pressure_time/clock.period<<','<<total.av<<','<<total.av_back<<','
           <<total.mv<<','<<total.mv_back<<','<<defect<<','
           <<drain.av-at_high.av<<','<<drain.av_back-at_high.av_back<<','
           <<drain.mv-at_high.mv<<','<<drain.mv_back-at_high.mv_back<<'\n';
        clock=e.beat;
        initial=e.x[LV];
        total={}; at_low={}; at_high={}; lv={}; ao={};
        lv.take(e.t,e.x[LV]); ao.take(e.t,e.read.pressure[Ao]);
    }
};

void simulate(const Model& model,int hz,const fs::path& dir,double cap,bool crossings) {
    if(!fs::create_directory(dir)) throw std::invalid_argument("output folder already exists");
    Beats pulses(dir/"beats.csv");
    Sampler coarse(40000,dir/"samples-40000.csv"),fine(80000,dir/"samples-80000.csv");
    Snapshot last{};
    const auto bal=run(model,hz,700.,[&](const Snapshot& s){
        pulses.sample(s);
        if(s.t>=220.) {coarse.sample(last,s);fine.sample(last,s);}
        last=s;
    },cap,crossings);
    coarse.out.close(); fine.out.close(); pulses.out.close();
    std::ofstream log(dir/"balance.csv");
    format(log);
    log<<"hz,cap,beats,n40,n80,v0_ml,max_drift_ml,upper_peak_ml,lower_peak_ml,"
         "limit_ml,splits,valve_splits,max_depth,last_start_s\n";
    log<<hz<<','<<cap<<','<<last.beat.index<<','<<coarse.index<<','<<fine.index<<','
       <<inventory(model.start)<<','<<bal.drift<<','<<bal.upper<<','<<bal.lower<<','
       <<limit(model.law)<<','<<bal.splits<<','<<bal.valve_splits<<','
       <<bal.max_depth<<','<<last.beat.start<<'\n';
    log.close();
}

// Keep the first complete beat starting at or after each anchor. The
// right-continuous clock in the last sample belongs to the next beat.
void loops(const Model& model,int hz,bool crossings) {
    format(std::cout);
    std::cout<<"anchor_s,beat,t_s,phase,lv_ml,lv_mmhg,av_ml_s,mv_ml_s,av_ml,mv_ml,"
               "ao_mmhg,upper_ml,lower_ml,upper_mmhg,lower_mmhg\n";
    constexpr std::array<double,2> anchors{220.,500.};
    std::size_t next=0;
    Beat active;
    Transport total;
    bool started=false;
    run(model,hz,525.,[&](const Snapshot& s){
        if(next==anchors.size()) return;
        if(!started) {
            if(s.beat.start<anchors[next]) return;
            active=s.beat;
            started=true;
            total={};
        } else total+=s.moved;
        const auto& p=s.read.pressure;
        const auto& q=s.read.flow;
        const bool end=s.beat.index!=active.index;
        std::cout<<anchors[next]<<','<<active.index<<','<<s.t<<','
                 <<(end?1.:active.phase(s.t))<<','<<s.x[LV]<<','<<p[LV]<<','
                 <<q[0]<<','<<q[11]<<','<<total.av<<','<<total.mv<<','<<p[Ao]<<','
                 <<s.x[UpperV]-s.x[UpperTone]<<','<<s.x[LowerV]-s.x[LowerTone]<<','
                 <<p[UpperV]<<','<<p[LowerV]<<'\n';
        if(end) { ++next; started=false; }
    },1.6,crossings);
    if(next!=anchors.size()) throw std::runtime_error("missing complete loop");
}

// Stressed volumes, pressures, signed path flows, and controller state.
void probe(const Model& model,int hz,bool crossings) {
    format(std::cout);
    std::cout<<"t_s,beat,start_s,period_s,elv,erv";
    for(const auto key:{"p","v","q"}) {
        const int n=(key[0]=='q'?12:11);
        for(int i=0;i<n;++i) std::cout<<','<<key<<i;
    }
    std::cout<<",afferent,sym_period,upper_r,lower_r,left_peak,right_peak,vag_period,"
                "upper_tone,lower_tone\n";
    int i=0;
    run(model,hz,10.,[&](const Snapshot& s){
        if(!s.on_grid || (i++%(hz/200))!=0) return;
        std::cout<<s.t<<','<<s.beat.index<<','<<s.beat.start<<','<<s.beat.period<<','
                 <<s.beat.left_peak<<','<<s.beat.right_peak;
        for(double x:s.read.pressure) std::cout<<','<<x;
        for(std::size_t k=0;k<=LA;++k) {
            double v=s.x[k];
            if(k==UpperV) v-=s.x[UpperTone];
            if(k==LowerV) v-=s.x[LowerTone];
            std::cout<<','<<v;
        }
        for(double x:s.read.flow) std::cout<<','<<x;
        std::cout<<','<<s.read.afferent;
        for(std::size_t k=SymPeriod;k<Count;++k) std::cout<<','<<s.x[k];
        std::cout<<'\n';
    },1.6,crossings);
}
}

int main(int argc,char** argv) try {
    const char* usage="usage: eon-tlalka2026 (probe|fixed|loops|run) "
        "(source|rounded|eq10|slope6|eq6|crossings|seed) (0|1|2) (2000|4000|8000|16000) "
        "[NEW_DIRECTORY [strict]]";
    if(argc<5 || argc>7) throw std::invalid_argument(usage);
    const std::string action=argv[1],name=argv[2],id=argv[3],freq=argv[4];
    if((action=="run")?(argc<6 || (argc==7 && std::string(argv[6])!="strict")):
       (argc!=5 || (action!="probe" && action!="fixed" && action!="loops")))
        throw std::invalid_argument(usage);
    if((id!="0" && id!="1" && id!="2") ||
       (freq!="2000" && freq!="4000" && freq!="8000" && freq!="16000"))
        throw std::invalid_argument(usage);
    const bool crossings=name=="crossings";
    const bool seed=name=="seed";
    if(seed && id!="0") throw std::invalid_argument(usage);
    const Law law=(name=="source" || name=="rounded" || crossings || seed)?Law::supplement:
        name=="eq10"?Law::eq10:name=="slope6"?Law::slope6:name=="eq6"?Law::eq6:
        throw std::invalid_argument(usage);
    Gains params=sets.at(static_cast<std::size_t>(id[0]-'0'));
    if(seed) {
        params.exponent=std::round(100*params.exponent)/100;
        params.venous=std::round(params.venous);
    }
    const Model model(law,params,action!="fixed",name=="rounded" || seed);
    if(action=="run") simulate(model,std::stoi(freq),fs::path(argv[5]),argc==7?.4:1.6,crossings);
    else if(action=="loops") loops(model,std::stoi(freq),crossings);
    else probe(model,std::stoi(freq),crossings);
    return 0;
} catch(const std::exception& e) {
    std::cerr<<"eon-tlalka2026: "<<e.what()<<'\n';
    return 1;
}
