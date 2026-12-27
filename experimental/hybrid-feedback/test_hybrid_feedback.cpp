#include <eoncardio0d/experimental/hybrid_feedback.hpp>
#include <iostream>
#include <iomanip>
using namespace eon::cardio;
using namespace eon::cardio::experimental;
void check(bool ok,const char* why){if(!ok)throw std::runtime_error(why);}
void near(double a,double b,double tol,const char* why){
    if(!std::isfinite(a)||std::abs(a-b)>tol){
        std::cerr<<std::setprecision(17)<<why<<" "<<a<<" versus "<<b<<'\n';throw std::runtime_error(why);
    }
}
void port(){
    auto cfg=parse_yaml("hr: 60\nmodules:\n - {type: Pressure, name: S, P: 10}\n - {type: C, name: A, C: 2, Vinit: 1}\n - {type: R, name: feed, from: S, to: A, R: 3}\n");
    HybridFeedbackControls c;c.control_dt=.125;c.max_dt=.01;
    HybridResistanceBinding r{"r","S","feed",12,.1,.5,.5,.25,.5,3};
    HybridFeedbackNetwork n(cfg,{r},c);
    auto a=n.clone(),b=n.clone();
    const double pressure=HybridFeedbackNetwork::pressure_pa_per_mmhg();
    const auto va=a->advance_ports(0,.25,{"S"},{10*pressure});
    const auto vb=b->advance_ports(0,.25,{"S"},{20*pressure});
    check(va[0]>0&&vb[0]>va[0],"Inward sign and pressure response");
    near(va[0],(a->inventory_ml()-1)*1e-6,1e-13,"SI port inventory");
    near(vb[0],(b->inventory_ml()-1)*1e-6,1e-13,"SI port inventory B");
    near(n.time_s(),0,0,"Clone clock");near(n.inventory_ml(),1,0,"Clone volume");
    auto repeat=n.clone();const auto vr=repeat->advance_ports(0,.25,{"S"},{10*pressure});
    near(vr[0],va[0],0,"Deterministic clone");check(repeat->state().value.x==a->state().value.x,"Clone state mismatch");
    a->advance(.75);repeat->advance(.75);
    near(a->scale("r"),repeat->scale("r"),0,"Controller history clone");
    check(a->state().value.x==repeat->state().value.x,"Accepted history mismatch");
    const auto before=n.state().value.x;
    bool bad=false;try{n.advance_ports(0,.25,{"A"},{10*pressure});}catch(const std::invalid_argument&){bad=true;}
    check(bad&&n.state().value.x==before&&n.time_s()==0,"Bad port mutated state");
    bad=false;try{n.advance_ports(0,.25,{"S","S"},{10*pressure,20*pressure});}catch(const std::invalid_argument&){bad=true;}
    check(bad&&n.state().value.x==before,"Duplicate port mutated state");
    c.attempt_budget=1;HybridFeedbackNetwork limited(cfg,{},c);
    const auto old=limited.state().value.x;
    bad=false;try{limited.advance_ports(0,.25,{"S"},{20*pressure});}catch(const SolveFailure&){bad=true;}
    check(bad&&limited.state().value.x==old&&limited.time_s()==0,"Partial trial rollback");
    std::cout<<std::setprecision(17)<<"Port SI inward "<<va[0]<<" / "<<vb[0]<<" rollback passed\n";
}
void leaf(){
    auto cfg=parse_yaml(R"YAML(hr: 60
integrator: rk4
modules:
 - {type: Chamber, name: LV, Vinit: 50, Ep: 0.1, Ea: 1.0, activation: cosine, start: 0, rise: 0.3, fall: 0.2}
 - {type: C, name: A, Vinit: 100, C: 4}
 - {type: Leaflet, name: AV, from: LV, to: A, CQ: 25, Kp: 150, Kf: 20, Kb: 0, Kv: 0, max_deg: 75, ref_deg: 75}
 - {type: R, name: ret, from: A, to: LV, R: 2}
)YAML");
    HybridResistanceBinding r{"r","A","ret",30,.1,.01,.15,.03,.5,2};
    HybridFeedbackNetwork n(cfg,{r});
    n.advance(2.);
    check(n.stats().ticks==200&&n.stats().events>=4,"Dynamic valve events or cadence not exercised");
    check(std::abs(n.scale("r")-1)>1e-4,"No feedback response");
    near(n.inventory_ml(),150,1e-7,"Leaf inventory");
    near(n.stats().remap_error,0,0,"Leaf differential reset");
    near(n.state().value.x[n.dof("V_A")]-100,n.transport_ml()[0]-n.transport_ml()[1],1e-7,"Leaf signed incidence");
    for(const auto& e:n.events())if(e.kind.find("impact")!=std::string::npos)near(e.after,0,1e-8,"Leaf impact");
    std::cout<<"Leaf events "<<n.stats().events<<" control "<<n.scale("r")<<" balance "<<n.stats().mass_error<<'\n';
}
void coronary(){
    Config cfg;cfg.hr=75;
    for(const auto* name:{"LA","RA","LV","RV"}){
        Node n;n.name=name;n.activation=Activation::mynard;n.vinit=100;n.v0=10;
        n.ep=n.name=="LV"?1.:.5;n.kappa=2;n.tau1=.2;n.tau2=.36;n.m1=1.32;n.m2=21.9;
        cfg.nodes.push_back(n);
    }
    cfg.hearts.push_back({"H","LA","LV","RA","RV",.5,500,40,100});
    Node a;a.name="A";a.activation=Activation::pressure;a.pext=100;
    Node v;v.name="V";v.activation=Activation::pressure;v.pext=5;cfg.nodes.push_back(a);cfg.nodes.push_back(v);
    const double pl=(68.+(.5+270./7.)/4.)/(1-1./28.),q=95./59.4;
    const double pim=.15*.5+.85*pl+8.2*pl/90.;
    add_coronary_layer(cfg,{"CLV","A","V","H","LV",.85,8.2,.02,.05,.834,2.667,
        100-26.4*q-pim,5+11*q-pim,26.4,22,11});
    HybridFeedbackControls c;c.control_dt=.125;c.max_dt=.005;
    HybridResistanceBinding r{"cor","A","CLV.mid",120,.1,.05,.5,.25,.5,3};
    HybridFeedbackNetwork n(cfg,{r},c);
    n.advance(1.);
    const double scale=2-std::exp(-(.625)/.5);
    near(n.scale("cor"),scale,1e-12,"Coronary exact delayed response");
    near(n.config().coronary[0].rm,22*scale,1e-10,"Coronary owner resistance");
    near(n.config().branches[1].r,22*scale,1e-10,"Expanded resistance sync");
    const auto& x=n.state().value.x;
    const double va=x[n.dof("V_CLV.a")],vv=x[n.dof("V_CLV.v")];
    check(va>0&&vv>0,"Coronary volume");
    const double expected=(x[n.dof("P_CLV.a")]-x[n.dof("P_CLV.v")])/
        (22*scale*(.75*std::pow(.834/va,2)+.25*std::pow(2.667/vv,2)));
    near(x[n.dof("Q_CLV.mid")],expected,1e-7,"Independent coronary law");
    near(va-.834,n.transport_ml()[0]-n.transport_ml()[1],1e-7,"Arterial incidence");
    near(vv-2.667,n.transport_ml()[1]-n.transport_ml()[2],1e-7,"Venous incidence");
    near(n.stats().remap_error,0,0,"Coronary conserved reset");
    cfg.coronary[0].fixed_resistance=true;
    HybridFeedbackNetwork fixed(cfg,{r},c);
    bool bad=false;
    try{fixed.restore_checkpoint(n.checkpoint());}catch(const std::invalid_argument&){bad=true;}
    check(bad,"Restored a volume-dependent checkpoint with a different bed law");
    fixed.advance(1.);
    const auto& y=fixed.state().value.x;
    const double qfix=(y[fixed.dof("P_CLV.a")]-y[fixed.dof("P_CLV.v")])/(22*scale);
    near(y[fixed.dof("Q_CLV.mid")],qfix,1e-7,"Fixed coronary resistance with feedback");
    std::cout<<"Coronary scale "<<scale<<" mid flow "<<expected<<" balance "<<n.stats().mass_error<<'\n';
}
void effectors(){
    const auto cfg=parse_yaml(R"YAML(hr: 60
modules:
 - {type: Pressure, name: S, P: 80}
 - {type: C, name: A, C: 2, Vinit: 10, V0: 5}
 - {type: Chamber, name: LV, Vinit: 50, V0: 5, Ep: 0.1, Ea: 1, activation: cosine, start: 0, rise: 0.3, fall: 0.2}
 - {type: R, name: feed, from: S, to: A, R: 3}
 - {type: R, name: ret, from: A, to: LV, R: 5}
)YAML");
    HybridFeedbackControls ctl;ctl.control_dt=.125;ctl.max_dt=.005;
    const HybridFeedbackBinding e{"e","S","LV",HybridEffector::elastance_scale,100,.1,.05,.5,.25,.5,3};
    const HybridFeedbackBinding v{"v","S","A",HybridEffector::unstressed_volume,100,.1,-.1,.5,.25,0,10};
    auto n=HybridFeedbackNetwork::with_effectors(cfg,{e,v},ctl);
    n.advance(.875);auto copy=n.clone();
    const double previous=2-std::exp(-1.);
    near(n.channels()[0].command,previous,1e-12,"Inotropy command before latch");
    near(n.applied("e"),1,0,"No systolic update");
    near(n.applied("v"),5-2*(1-std::exp(-1.)),1e-12,"Passive V0 response");
    n.advance(1.);copy->advance(1.);
    near(n.applied("e"),previous,1e-12,"Latch old command at coincident tick");
    near(n.channels()[0].command,2-std::exp(-1.25),1e-12,"New command pending");
    check(n.state().value.x==copy->state().value.x,"Multi-effector clone");
    check(n.stats().latch_count==1&&n.events().size()==1,"Actual latch event");
    near(n.events()[0].t,1,1e-14,"Latch event time");
    near(n.events()[0].before,1,0,"Latch old applied value");
    near(n.events()[0].after,previous,1e-12,"Latch new applied value");
    n.advance(1.125);
    const auto& x=n.state().value.x;const double f=.5*(1-std::cos(3.14159265358979323846*.125/.3));
    near(x[n.dof("P_LV")],(.1+previous*f)*(x[n.dof("V_LV")]-5),1e-7,"Active pressure law");
    near(x[n.dof("P_A")],(x[n.dof("V_A")]-n.applied("v"))/2,1e-7,"V0 pressure law");
    near(x[n.dof("V_A")]-10,n.transport_ml()[0]-n.transport_ml()[1],1e-7,"V0 incidence");
    near(x[n.dof("V_LV")]-50,n.transport_ml()[1],1e-7,"Inotropy incidence");
    near(n.stats().remap_error,0,0,"Differential continuity");
    near(n.stats().max_latch_pressure_jump,0,1e-7,"Relaxed pressure continuity");
    bool rejected=false;auto bad=e;bad.target="A";
    try{(void)HybridFeedbackNetwork::with_effectors(cfg,{bad},ctl);}catch(const std::invalid_argument&){rejected=true;}
    check(rejected,"Passive inotropy accepted");
    rejected=false;bad=v;bad.target="LV";
    try{(void)HybridFeedbackNetwork::with_effectors(cfg,{bad},ctl);}catch(const std::invalid_argument&){rejected=true;}
    check(rejected,"Active V0 target accepted");
    rejected=false;bad=e;bad.name="duplicate";
    try{(void)HybridFeedbackNetwork::with_effectors(cfg,{e,bad},ctl);}catch(const std::invalid_argument&){rejected=true;}
    check(rejected,"Duplicate inotropy accepted");
    // Noncoincident control/beat: use only the last completed controller
    // sample, not the future one. Clone retains the beat and delay queues.
    ctl.control_dt=.12;
    auto noncoincident=HybridFeedbackNetwork::with_effectors(cfg,{e},ctl);
    noncoincident.advance(.96);
    const double command=noncoincident.channels()[0].command;
    auto trial=noncoincident.clone();
    noncoincident.advance(1.);trial->advance(1.);
    near(noncoincident.applied("e"),command,1e-12,"Noncoincident latch");
    check(noncoincident.stats().ticks==8&&noncoincident.stats().latch_count==1,"No future tick");
    check(noncoincident.state().value.x==trial->state().value.x,"Noncoincident clone");
    std::cout<<"EON_HYBRID_EFFECTORS latch "<<previous<<" V0 "<<n.applied("v")
             <<" jump "<<n.stats().max_latch_pressure_jump<<" balance "<<n.stats().mass_error<<'\n';
}
void variable_rate(){
    const auto cfg=parse_yaml(R"YAML(hr: 60
integrator: rk4
modules:
 - {type: Pressure, name: S, P: 80}
 - {type: Chamber, name: LV, Vinit: 50, Ep: 0.1, Ea: 1.0, activation: cosine, start: 0, rise: 0.3, fall: 0.2}
 - {type: C, name: A, Vinit: 100, C: 4}
 - {type: Leaflet, name: AV, from: LV, to: A, CQ: 25, Kp: 150, Kf: 20, Kb: 0, Kv: 0, max_deg: 75, ref_deg: 75}
 - {type: R, name: ret, from: A, to: LV, R: 2}
)YAML");
    HybridFeedbackControls ctl;ctl.control_dt=.125;ctl.max_dt=.001;
    const HybridFeedbackBinding h{"hr","S","heart_rate",HybridEffector::heart_rate,100,.1,1.,.5,.25,40,120};
    auto n=HybridFeedbackNetwork::with_effectors(cfg,{h},ctl);
    const auto expected_hr=[](double t){return 60.+20.*(-std::expm1(-std::max(0.,t-.375)/.5));};
    double cycles=0.,old_hr=60.,phase_error=0.,pressure_error=0.;
    std::vector<double> roots;
    for(int i=1;i<=24;++i){
        const double t=i*.125,start=t-.125,next_cycles=cycles+.125*old_hr/60.;
        const double next_integer=std::floor(cycles)+1.;
        if(next_integer<=next_cycles)roots.push_back(start+(next_integer-cycles)*60./old_hr);
        cycles=next_cycles;
        auto trial=n.clone();n.advance(t);trial->advance(t);
        check(n.state().value.x==trial->state().value.x&&n.cardiac_phase()==trial->cardiac_phase(),"Variable-rate clone");
        const double phase=cycles-std::floor(cycles);
        phase_error=std::max(phase_error,std::abs(n.cardiac_phase()-phase));
        near(n.cardiac_phase(),phase,1e-11,"Independent phase integral");
        near(n.heart_rate(),expected_hr(t),1e-11,"Causal HR response");
        check(n.beat_count()==roots.size()&&n.stats().ticks==static_cast<std::size_t>(i),"Exact rate/beat cadence");
        const double a=phase<.3?.5*(1-std::cos(3.14159265358979323846*phase/.3)):
            phase<.5?.5*(1+std::cos(3.14159265358979323846*(phase-.3)/.2)):0.;
        const auto& x=n.state().value.x;
        const double expected=(.1+a)*x[n.dof("V_LV")];
        pressure_error=std::max(pressure_error,std::abs(x[n.dof("P_LV")]-expected));
        near(x[n.dof("P_LV")],expected,1e-7,"Nominal phase pressure law");
        near(x[n.dof("V_A")]-100,n.transport_ml()[0]-n.transport_ml()[1],1e-7,"Variable-rate incidence");
        near(n.inventory_ml(),150,1e-7,"Variable-rate inventory");
        old_hr=expected_hr(t);
    }
    std::size_t count=0,leaf_events=0;
    for(const auto& e:n.events()){
        if(e.kind=="phase_reset"){
            check(count<roots.size(),"Extra phase reset");
            near(e.t,roots[count++],1e-10,"Independent beat timestamp");
        }else if(e.branch=="AV")++leaf_events;
    }
    check(count==roots.size()&&leaf_events>=4,"Phase and valve events not exercised");
    near(n.stats().max_latch_pressure_jump,0,1e-7,"Beat pressure continuity");
    near(n.config().hr,60,0,"Nominal rate unchanged");
    // Exercise exact physical phase sampling with nonaligned controller
    // times in the same active leaflet fixture. The independent root
    // list above was integrated only from the analytic sampled HR law.
    auto phase_model=HybridFeedbackNetwork::with_effectors(cfg,{h},ctl);
    double phase_error2=0.;std::size_t visited_ticks=0;
    for(std::size_t i=0;i<roots.size();++i){
        for(unsigned j=1;j<=12;++j){
            const double goal=static_cast<double>(j)/12.;
            for(;;){
                const auto old=phase_model.stats().ticks;
                const bool reached=phase_model.advance_phase_or_tick(goal);
                visited_ticks+=phase_model.stats().ticks-old;
                if(reached)break;
            }
            const double expected=j==12?0.:goal;
            phase_error2=std::max(phase_error2,std::abs(phase_model.cardiac_phase()-expected));
            near(phase_model.cardiac_phase(),expected,1e-10,"Exact phase target");
        }
        near(phase_model.time_s(),roots[i],1e-10,"Phase sampler actual beat timestamp");
    }
    check(visited_ticks==phase_model.stats().ticks&&phase_model.beat_count()==roots.size(),"Phase sampler clock");
    near(phase_model.inventory_ml(),150,1e-7,"Phase sampler inventory");
    std::cout<<std::setprecision(17)<<"EON_HYBRID_PHASE_SAMPLER phase_error "<<phase_error2
             <<" controller_ticks "<<visited_ticks<<" mass "<<phase_model.stats().mass_error<<'\n';
    auto invalid=cfg;for(auto& a:invalid.nodes)if(a.name=="LV")a.activation=Activation::ventricle;
    bool bad=false;try{(void)HybridFeedbackNetwork::with_effectors(invalid,{h},ctl);}catch(const std::invalid_argument&){bad=true;}
    check(bad,"Unqualified activation accepted for rate warp");
    auto duplicate=h;duplicate.name="hr2";
    bad=false;try{(void)HybridFeedbackNetwork::with_effectors(cfg,{h,duplicate},ctl);}catch(const std::invalid_argument&){bad=true;}
    check(bad,"Duplicate global HR accepted");
    // Combined rate and elastance: actual variable-phase reset, not t=T.
    const HybridFeedbackBinding e{"e","S","LV",HybridEffector::elastance_scale,100,.1,.05,.5,.25,.5,3};
    auto both=HybridFeedbackNetwork::with_effectors(cfg,{h,e},ctl);
    both.advance(.875);near(both.applied("e"),1,0,"No premature variable-HR latch");
    both.advance(1.);
    const double previous=2-std::exp(-1.);
    near(both.applied("e"),previous,1e-12,"Variable-HR relaxed latch");
    bool matched=false;
    for(const auto& event:both.events())if(event.kind=="elastance_latch"){
        near(event.t,roots.front(),1e-10,"Latch follows variable beat");matched=true;
    }
    check(matched,"Missing variable-rate elastance event");
    std::cout<<std::setprecision(17)<<"EON_HYBRID_VARIABLE_RATE phase_error "<<phase_error
             <<" pressure_error "<<pressure_error<<" beats "<<count<<" leaf_events "<<leaf_events
             <<" final_hr "<<n.heart_rate()<<" mass "<<n.stats().mass_error<<'\n';
}
void zero_area_feedback(){
    // The isolated valve has prescribed physical pressures; no unknown
    // pressure adjustment is used in its independent opening solution.
    auto cfg=parse_yaml(R"YAML(hr: 60
integrator: rk4
modules:
 - {type: Pressure, name: S, P: 0}
 - {type: Pressure, name: D, P: 2}
 - {type: C, name: C, C: 2, Vinit: 1}
 - {type: R, name: feed, from: D, to: C, R: 3}
 - {type: MynardValve, name: AV, from: S, to: D, Amax: 2, Amin: 0, length: 1, rho: 1.06, Kvo: 0.0002, Kvc: 0.0003, zeta0: 0, Qinit: 0}
)YAML");
    HybridFeedbackControls ctl;ctl.control_dt=.125;ctl.max_dt=.005;
    HybridResistanceBinding r{"r","D","feed",12,.1,.05,.5,.05,.5,3};
    HybridFeedbackNetwork n(cfg,{r},ctl);
    n.advance(.25);
    const auto z=n.dof("zeta_AV"),q=n.dof("Q_AV");
    near(n.state().value.x[z],0,1e-12,"Sealed opening");
    near(n.state().value.x[q],0,1e-10,"Sealed flow");
    near(n.transport_ml()[1],0,1e-10,"No artificial leakage");
    const double pa=HybridFeedbackNetwork::pressure_pa_per_mmhg();
    auto repeat=n.clone();
    const auto a=n.advance_ports(.25,.25,{"S"},{5*pa});
    const auto b=repeat->advance_ports(.25,.25,{"S"},{5*pa});
    check(a==b&&n.state().value.x==repeat->state().value.x,"Zero area clone");
    const double opened=-std::expm1(-.25*1333.22*.0002*3);
    near(n.state().value.x[z],opened,1e-9,"Independent reopening");
    check(n.state().value.x[q]>0&&a[0]>0,"Reopened forward flow");
    n.advance_ports(.5,.25,{"S"},{0.});
    const double closed=opened*std::exp(-.25*1333.22*.0003*2);
    near(n.state().value.x[z],closed,1e-9,"Independent exponential closing");
    check(n.state().value.x[z]>0,"Artificial finite area floor or threshold");
    near(n.stats().max_zero_area_history_error,0,0,"Zero-area history exact remap");
    check(n.stats().zero_area_remaps>=6,"Zero-area remap path not exercised");
    near(n.inventory_ml()-1,n.transport_ml()[0],1e-7,"Isolated valve reservoir ledger");
    // Short coupled dynamic valve: vary both HR and resistance while the
    // original endpoint graph remains responsible for valve dynamics.
    auto coupled=parse_yaml(R"YAML(hr: 60
integrator: rk4
modules:
 - {type: Pressure, name: S, P: 80}
 - {type: Chamber, name: LV, Vinit: 50, Ep: 0.1, Ea: 1.0, activation: cosine, start: 0, rise: 0.3, fall: 0.2}
 - {type: C, name: A, Vinit: 100, C: 4}
 - {type: MynardValve, name: AV, from: LV, to: A, Amax: 0.7, Amin: 0, length: 1, rho: 1.06, Kvo: 0.0002, Kvc: 0.0003, zeta0: 0, Qinit: 0}
 - {type: R, name: ret, from: A, to: LV, R: 2}
)YAML");
    ctl.control_dt=.01;ctl.max_dt=.0005;
    const HybridFeedbackBinding h{"h","S","heart_rate",HybridEffector::heart_rate,100,.1,.5,.5,.02,40,120};
    const HybridFeedbackBinding rr{"r","A","ret",HybridEffector::resistance_scale,30,.1,.01,.15,.03,.5,2};
    auto m=HybridFeedbackNetwork::with_effectors(coupled,{h,rr},ctl);
    double forward=0.,reverse=0.,last=0.;
    for(int i=1;i<=200;++i){
        m.advance(i*.01);const auto& x=m.state().value.x;
        const double zeta=x[m.dof("zeta_AV")];
        check(zeta>= -1e-12&&zeta<=1.+1e-12,"Opening bounds");
        near(x[m.dof("V_A")]-100,m.transport_ml()[0]-m.transport_ml()[1],1e-7,"Coupled zero-area incidence");
        near(m.inventory_ml(),150,1e-7,"Closed zero-area inventory");
        const double dv=m.transport_ml()[0]-last;last=m.transport_ml()[0];
        forward+=std::max(dv,0.);reverse+=std::max(-dv,0.);
    }
    check(forward>0&&reverse>0&&m.beat_count()>=2,"Coupled zero-area dynamics");
    near(m.stats().max_zero_area_history_error,0,0,"Coupled valve history");
    std::cout<<std::setprecision(17)<<"EON_ZERO_AREA_FEEDBACK sealed 0 reopening "<<opened
             <<" closing "<<closed<<" remaps "<<m.stats().zero_area_remaps
             <<" forward "<<forward<<" reverse "<<reverse<<" mass "<<m.stats().mass_error<<'\n';
}
void adaptive_feedback(){
    auto cfg=parse_yaml(R"YAML(hr: 60
modules:
 - {type: Pressure, name: S, P: 10}
 - {type: C, name: A, C: 2, Vinit: 1}
 - {type: R, name: feed, from: S, to: A, R: 3}
)YAML");
    HybridFeedbackControls ctl;ctl.adaptive=true;ctl.control_dt=.125;ctl.max_dt=.125;
    ctl.relative=.01;ctl.absolute_factor=.0001;
    HybridFeedbackNetwork loose(cfg,{},ctl);loose.advance(2.);
    const double exact=20.-19.*std::exp(-2./6.);
    const double e1=std::abs(loose.inventory_ml()-exact);
    ctl.relative=1e-7;ctl.absolute_factor=1e-9;
    HybridFeedbackNetwork tight(cfg,{},ctl);tight.advance(2.);
    const auto& s=tight.stats();
    const double e2=std::abs(tight.inventory_ml()-exact);
    check(s.bdf2>0&&s.be>0&&s.rejected>0&&s.restarts>=16&&s.max_accepted_estimate<=1.,
          "Adaptive order/defect counters");
    check(e2<e1&&e2<1e-4,"Adaptive RC analytic accuracy");
    near(tight.inventory_ml()-1,tight.transport_ml()[0],1e-7,"BDF2 incidence");
    check(s.ticks==16,"Controller cadence independent of adaptive steps");
    auto limited_ctl=ctl;limited_ctl.attempt_budget=1;
    HybridFeedbackNetwork limited(cfg,{},limited_ctl);auto old=limited.state().value.x;
    bool failed=false;try{limited.advance(.125);}catch(const SolveFailure&){failed=true;}
    check(failed&&limited.time_s()==0&&limited.state().value.x==old,"Adaptive trial rollback");
    auto zero=parse_yaml(R"YAML(hr: 60
integrator: rk4
modules:
 - {type: Pressure, name: S, P: 0}
 - {type: Pressure, name: D, P: 2}
 - {type: C, name: C, C: 2, Vinit: 1}
 - {type: R, name: feed, from: D, to: C, R: 3}
 - {type: MynardValve, name: AV, from: S, to: D, Amax: 2, Amin: 0, length: 1, rho: 1.06, Kvo: 0.0002, Kvc: 0.0003, zeta0: 0, Qinit: 0}
)YAML");
    ctl.max_dt=.005;ctl.relative=1e-3;ctl.absolute_factor=1e-5;
    HybridResistanceBinding r{"r","D","feed",12,.1,.05,.5,.05,.5,3};
    HybridFeedbackNetwork fallback(zero,{r},ctl);
    fallback.advance(.25);
    near(fallback.transport_ml()[1],0,1e-10,"Adaptive sealed transport");
    fallback.advance_ports(.25,.25,{"S"},{5*HybridFeedbackNetwork::pressure_pa_per_mmhg()});
    near(fallback.state().value.x[fallback.dof("zeta_AV")],-std::expm1(-.25*1333.22*.0002*3),1e-8,
         "Adaptive zero-area reopening");
    check(fallback.stats().bdf2==0&&fallback.stats().zero_area_be==fallback.stats().be&&fallback.stats().be>0,
          "Zero-area network must use only guarded BE");
    near(fallback.stats().max_zero_area_history_error,0,0,"Adaptive valve history");
    std::cout<<std::setprecision(17)<<"EON_HYBRID_ADAPTIVE loose_error "<<e1<<" tight_error "<<e2
             <<" BE "<<s.be<<" BDF2 "<<s.bdf2<<" rejected "<<s.rejected<<" restarts "<<s.restarts
             <<" zero_area_BE "<<fallback.stats().zero_area_be<<'\n';
}
int main(){port();leaf();coronary();effectors();variable_rate();zero_area_feedback();adaptive_feedback();}
