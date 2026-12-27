#include <eoncardio0d/transient.hpp>

#include <algorithm>
#include <cmath>
#include <iostream>
#include <random>
#include <stdexcept>
#include <string>

namespace {
using namespace eon::cardio;

void require(bool ok, const char* why) {
    if (!ok) throw std::runtime_error(why);
}

double max_difference = 0, max_residual = 0;
void compare(double x, double y) {
    const double e = std::abs(x-y);
    require(e < 1e-8, "Tree and dense results disagree");
    max_difference = std::max(max_difference,e);
}

void compare(const State& a, const State& b) {
    for (auto member : {&State::p, &State::v, &State::q, &State::qmean, &State::qforward}) {
        const auto& x = a.*member;
        const auto& y = b.*member;
        require(y.size() == x.size()+((member==&State::p || member==&State::v) ? 1u : 0u),
                "Wrong dense control size");
        for (std::size_t i=0; i<x.size(); ++i) compare(x[i], y[i]);
    }
}

// Grow two independent components with a prescribed pressure, a valve,
// junctions, dynamic storage, and mixed branch orientations.
Config circuit(unsigned count, unsigned seed) {
    std::mt19937 engine(seed);
    Config c;
    c.hr = 60;
    c.nodes = {{"drive",Activation::pressure}, {"a",Activation::passive,1,0,80},
               {"b",Activation::passive,1,0,75}, {"J",Activation::junction},
               {"closed",Activation::passive,2,0,38}, {"tank",Activation::passive,1,0,77}};
    c.nodes[0].pext = 72;
    c.branches = {{"valve","drive","a",.45,0,.004,0,true},
                  {"cross","b","a",.6,.001,.002,-2},
                  {"pump","b","J",.3,0,.002}, {"loop","closed","tank",1}};
    for (unsigned i=6; i<count; ++i) {
        const auto name = std::to_string(i);
        if (i%19==0) {
            c.nodes.push_back({name,Activation::pressure});
            c.nodes.back().pext = 78;
        } else if (i%11==0) {
            c.nodes.push_back({name,Activation::junction});
        } else {
            const double e = 1+.03*static_cast<double>(engine()%13);
            c.nodes.push_back({name,Activation::passive,e,0,(70+static_cast<double>(i%9))/e});
        }
        const auto parent = engine()%i;
        const bool plain = c.nodes[parent].ep==0 || c.nodes.back().ep==0;
        Branch b{name,name,c.nodes[parent].name,.25+.01*static_cast<double>(engine()%25)};
        b.k = .0001*static_cast<double>(i%6);
        if (!plain && i%4==0) b.l=.005;
        if (!plain && i%5==0) b.valve=true;
        if (engine()%2) std::swap(b.from,b.to);
        c.branches.push_back(b);
    }
    c.boundaries = {
        {"drive",BoundaryKind::pressure,{{0,72},{.031,110},{.083,60},{1,72}}},
        {"J",BoundaryKind::flow,{{0,1},{.065,-2},{1,1}}},
        {"b",BoundaryKind::reference,{{0,0},{.064,4},{1,0}}},
        {"tank",BoundaryKind::injection,{{0,-.5},{.047,1.5},{1,-.5}}}
    };
    std::shuffle(c.nodes.begin(),c.nodes.end(),engine);
    std::shuffle(c.branches.begin(),c.branches.end(),engine);
    return c;
}

void compare_with_dense(Config c) {
    require(Network(c).uses_tree_solver(),"Missed a valid forest");
    auto dense = c;
    // A disconnected viscous storage node selects the general solver
    // without adding a single edge to the comparison network.
    dense.nodes.push_back({"control",Activation::passive,1,0,7,0,0,.2});
    require(!Network(dense).uses_tree_solver(),"Viscous row used tree solver");
    const std::vector<TransientSegment> protocol{{.113,32,{}}};
    const auto a = simulate_transient(c,protocol);
    const auto b = simulate_transient(dense,protocol);
    compare(a.initial,b.initial);
    const auto valve = std::find_if(c.branches.begin(),c.branches.end(),
        [](const Branch& branch){return branch.name=="valve";});
    const auto index = static_cast<std::size_t>(valve-c.branches.begin());
    bool opened=false, closed=false;
    for (std::size_t i=0; i<a.samples.size(); ++i) {
        const auto& x=a.samples[i];
        compare(x.state,b.samples.at(i).state);
        compare(x.external_net_ml,b.samples[i].external_net_ml);
        if (x.state.q.at(index)>0) opened=true;
        else if (opened) closed=true;
    }
    require(opened && closed,"Missing valve transition");
    for (double e : {a.volume_max_residual_ml,b.volume_max_residual_ml}) {
        require(e<1e-7,"Tree volume drift");
        max_residual=std::max(max_residual,e);
    }
}

void selection() {
    require(!Network(circuit(63,1)).uses_tree_solver(),"Small network switched solvers");
    auto c = circuit(64,1);
    // Join two components and close two circuits with ideal sources.
    // The pressure matrix still has the original forest structure.
    auto driven = c;
    for (const auto& from : {"a","b","closed"}) {
        const auto name = std::string("source_")+from;
        driven.branches.push_back({name,from,"tank"});
        driven.branches.back().prescribed_flow = true;
        driven.boundaries.push_back({name,BoundaryKind::transfer,{{0,.1},{.035,-.2},{1,.1}}});
    }
    compare_with_dense(driven);
    c.rk4=true;
    require(!Network(c).uses_tree_solver(),"RK4 switched solvers");
    c.rk4=false;
    c.branches.push_back({"parallel","b","a",.7});
    require(!Network(c).uses_tree_solver(),"Parallel edge missed");
    c.branches.back().from="drive";
    c.branches.back().to="b";
    require(!Network(c).uses_tree_solver(),"Cycle missed in disconnected network");
    c.branches.back().to="tank";
    require(Network(c).uses_tree_solver(),"Connecting two trees created a cycle");
}

void symmetric_tree() {
    // Closed form independent of the dense solver. A prescribed root
    // flux Q splits evenly at each level, with all tips held at 80 mmHg.
    Config c;
    c.hr=60;
    for (int i=1; i<128; ++i) {
        const auto name=std::to_string(i);
        c.nodes.push_back({name,i<64 ? Activation::junction : Activation::pressure});
        if (i>=64) c.nodes.back().pext=80;
        if (i>1) c.branches.push_back({name,std::to_string(i/2),name,2});
    }
    c.boundaries={{"1",BoundaryKind::flow,{{0,16},{.25,-32},{1,16}}}};
    const Network net(c);
    require(net.uses_tree_solver(),"Junction tree selected a dense matrix");
    const auto check=[](const State& state,double q) {
        for (int width=1; width<=64; width*=2) {
            const double p=80+2*q*(1./width-1./64);
            for (int i=width; i<2*width; ++i) {
                require(std::abs(state.p.at(i-1)-p)<1e-10,"Incorrect pressure in symmetric tree");
                if (i>1) require(std::abs(state.q.at(i-2)-q/width)<1e-10,
                                 "Incorrect flow in symmetric tree");
            }
        }
    };
    const auto initial=net.initial();
    check(initial,16);
    const auto reverse=net.step(.25,.25,initial);
    check(reverse,-32);
    check(net.step(1,.75,reverse),16);
}

void deep_chain() {
    // A recursive traversal or a dense n*n allocation is unnecessary.
    Config c;
    c.nodes = {{"source",Activation::pressure}};
    c.nodes.front().pext=100;
    for (int i=1; i<12000; ++i) {
        const auto name=std::to_string(i);
        c.branches.push_back({name,c.nodes.back().name,name,.2});
        c.nodes.push_back({name,Activation::passive,1,0,80});
    }
    const Network net(c);
    require(net.uses_tree_solver(),"Large chain selected a dense matrix");
    const auto y=net.step(.01,.01,net.initial());
    compare(y.p.back(),80);
    require(y.p[1]>80 && y.p[1]<100,"Wrong chain response");
    double increase=0;
    for (std::size_t i=1;i<y.v.size();++i) increase+=y.v[i]-80;
    compare(increase,.01*y.q.front());
}
} // namespace

int main() try {
    selection();
    symmetric_tree();
    for (unsigned i=0;i<12;++i) compare_with_dense(circuit(64+i*7,1701+i));
    deep_chain();
    std::cout<<"Tree vs dense: max absolute difference "<<max_difference
             <<", max volume residual "<<max_residual<<" mL\n";
} catch (const std::exception& e) {
    std::cerr<<e.what()<<'\n';
    return 1;
}
