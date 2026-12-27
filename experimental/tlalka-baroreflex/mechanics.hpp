#pragma once

// Delay-free circuit. Construct independently of Model::observe and its
// incidence table to check channel order and both valve conductances.
#include "model.hpp"
#include <eoncardio0d/core.hpp>
#include <string>

namespace eon::cardio::experimental::tlalka {

inline Config mechanical_circuit(Law mode) {
    Config cfg;
    cfg.title="Tlalka 2026 fixed-clock mechanical comparison";
    cfg.rk4=true;
    static constexpr double period=.83;
    cfg.hr=60/period;
    cfg.steps_per_cycle=1660;
    const auto chamber=[](const char* name,double e0,double e1,bool atrial) {
        Node n{name,Activation::cosine,e0,e1-e0,7/e0};
        n.start=(atrial?.90:0)*period;
        n.rise=(atrial?.06:.30)*period;
        n.fall=(atrial?.04:.15)*period;
        return n;
    };
    const auto elastic=[](const char* name,double c) {
        return Node{name,Activation::passive,1/c,0,7*c};
    };
    const auto vein=[mode](const char* name,double c,bool lower) {
        const double a=2000/std::acos(-1.);
        const double v0=mode==Law::eq6?a*std::atan(7*c/a):7*c;
        const auto primitive=[mode](double x) {
            const double quarter=std::acos(-1.)/4;
            const bool tangent=mode==Law::eq6 || mode==Law::slope6;
            if(!(std::abs(x)<(tangent?2:1)*quarter))
                throw std::domain_error("venous wall outside domain");
            if(tangent) return std::tan(x);
            const double secant_integral=.5*std::log(std::tan(quarter+x));
            if(mode==Law::eq10) return secant_integral;
            if(mode==Law::supplement) return 2*secant_integral-std::tan(x);
            throw std::invalid_argument("unknown venous pressure law");
        };
        const double ref=primitive(v0/a);
        Node n{name,Activation::pressure_law,0,0,v0};
        n.pressure_law=[=](double t,double v) {
            const double x=v/a,wall_load=(primitive(x)-ref)*a/c;
            double slope=1/c;
            if(mode!=Law::eq10) slope/=std::cos(x)*std::cos(x);
            if(mode==Law::eq10 || mode==Law::supplement) slope/=std::cos(2*x);
            return WallResponse{7+wall_load+(lower?bias(t):0),slope};
        };
        return n;
    };

    cfg.nodes={
        chamber("LV",.10,1.75,false),elastic("Ao",.28),
        elastic("UpperA",2.05),vein("UpperV",61.11,false),
        elastic("LowerA",1.67),vein("LowerV",50,true),
        chamber("RA",.12,.24,true),chamber("RV",.06,.52,false),
        elastic("PulmA",5.8),elastic("PulmV",25.37),chamber("LA",.27,.50,true)
    };
    cfg.branches={
        {"AV","LV","Ao",.005},{"Arch","Ao","UpperA",.01},
        {"Upper","UpperA","UpperV",2},{"Return","UpperV","RA",.038},
        {"Distal","UpperA","LowerA",.001},{"Lower","LowerA","LowerV",1.5},
        {"Venous","LowerV","RA",.016},{"TV","RA","RV",.005},
        {"PV","RV","PulmA",.005},{"Pulmonary","PulmA","PulmV",.04},
        {"PulmReturn","PulmV","LA",.0056},{"MV","LA","LV",.005}
    };
    // For dp>0 the sum of parallel conductances is 1/R. For dp<0
    // only the bidirectional 1000 R resistor carries flow.
    for(std::size_t j:{0u,6u,7u,8u,11u}) {
        Branch reverse=cfg.branches[j];
        reverse.name+="_parallel";
        reverse.r*=1000;
        cfg.branches[j].valve=true;
        cfg.branches[j].r=reverse.r/999;
        cfg.branches.push_back(reverse);
    }
    return cfg;
}
}
