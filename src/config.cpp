#include <eoncardio0d/cardio.hpp>
#include <eoncardio0d/stenosis.hpp>
#include <eoncardio0d/vessel.hpp>

#include "config_document.hpp"

#include <cmath>
#include <utility>

namespace eon::cardio {
namespace {
using detail::Object;

constexpr double turn = 6.2831853071795864769;

struct ExternalPressure {
    double offset, amplitude, period;
    double operator()(double t) const {
        if (amplitude == 0) return offset;
        return offset+.5*amplitude*(1-std::cos(turn*(std::fmod(t,period)/period)));
    }
};

ExternalPressure external_pressure(const Config& cfg, const Object& m) {
    if (!m.has("Pext_amp") && !m.has("Pext_period_s"))
        return {m.optional("Pext"),0.,1.};
    const double period=m.number("Pext_period_s");
    if (!(period>0)) m.fail("Pext_period_s must be positive");
    const double ratio=(60./cfg.hr)/period;
    if (!cfg.time_course &&
        (!std::isfinite(ratio) || ratio<.5 || std::abs(ratio-std::round(ratio))>1e-10))
        m.fail("Pext_period_s must be positive and divide the cardiac cycle, or use duration_s");
    return {m.optional("Pext"),m.number("Pext_amp"),period};
}

// Analytic wall data are numeric only. A fixed duration allows the external
// pressure to have its own period. The cardiac clock remains 60/hr.
Node analytic_storage(const Config& cfg, const Object& m, const std::string& activation) {
    if (!cfg.rk4) m.fail("analytic pressure laws require RK4");
    Node n;
    n.name=m.text("name");
    n.activation=Activation::pressure_law;
    n.vinit=m.number("Vinit");
    const double v0=m.optional("V0");
    const auto exterior=external_pressure(cfg,m);
    if (activation=="compliance") {
        m.fields({"type","name","C","V0","Vinit","Pext","Pext_amp","Pext_period_s"});
        const double c=m.number("C");
        if (!(c>0) || !std::isfinite(1/c) || v0<0) m.fail("invalid C or V0");
        n.pressure_law=[=](double t,double v) {
            return WallResponse{exterior(t)+(v-v0)/c,1/c};
        };
        return n;
    }
    const double period=60./cfg.hr, ea=m.number("Ea");
    if (!(ea>0)) m.fail("Ea must be positive");
    if (activation=="additive_cosine") {
        m.fields({"type","name","activation","Ea","A","B","V0","Vinit","start","duration_s",
                  "Pext","Pext_amp","Pext_period_s"});
        const double a=m.number("A"), b=m.number("B");
        const double start=m.number("start"), length=m.number("duration_s");
        if (!(a>0 && b>0 && v0>=0 && start>=0 && start<period && length>0 && length<=period))
            m.fail("invalid additive_cosine coefficients or timing");
        n.pressure_law=[=](double t,double v) {
            double age=std::fmod(t,period)-start;
            if (age<0) age+=period;
            const double active=age<length ? .5*ea*(1-std::cos(turn*(age/length))) : 0.;
            const double delta=v-v0, passive=a*std::expm1(b*delta);
            return WallResponse{exterior(t)+active*delta+passive,active+b*(passive+a)};
        };
    } else {
        m.fields({"type","name","activation","Ep","Ea","V0","Vinit","wave_period_s","cutoff_s",
                  "harmonics","tangent","Pext","Pext_amp","Pext_period_s"});
        const double offset=m.number("Ep"), wave=m.number("wave_period_s");
        const double cutoff=m.has("cutoff_s") ? m.number("cutoff_s") : period;
        if (!(wave>0 && cutoff>0 && offset>=0 && std::isfinite(period/wave)))
            m.fail("invalid Fourier offset or timing");
        if (!m.has("harmonics")) m.fail("missing harmonics");
        const auto& terms=m.data.at("harmonics").harmonics;
        if (terms.empty() || terms.front()[1]!=0) m.fail("constant term requires [a0, 0]");
        for (const auto& pair:terms)
            if (!std::isfinite(pair[0]) || !std::isfinite(pair[1])) m.fail("nonfinite coefficient");
        if (m.has("tangent")) {
            const auto mode=m.text("tangent");
            if (mode!="signed" && mode!="nonnegative") m.fail("unknown tangent mode");
            n.allow_negative_tangent=mode=="signed";
        }
        // V0 is a fitted volume intercept here and may be negative. The
        // evolving physical volume is still subject to the ordinary guards.
        n.pressure_law=[=](double t,double v) {
            const double age=std::fmod(t,period);
            double e=offset;
            if (age<=cutoff) {
                const double theta=turn*(std::fmod(age,wave)/wave);
                const double c=std::cos(theta), s=std::sin(theta);
                double x=0, y=0;
                for (auto it=terms.rbegin(); it!=terms.rend(); ++it) {
                    const double previous=x;
                    x=x*c-y*s+(*it)[0];
                    y=previous*s+y*c-(*it)[1];
                }
                e+=ea*x;
            }
            return WallResponse{exterior(t)+e*(v-v0),e};
        };
    }
    return n;
}

void expand(Config& cfg, const Object& m) {
    const auto type = m.text("type");
    if (type == "Cuff") {
        m.fields({"type","start_s","inflate_s","hold_s","deflate_s","peak_mmhg","air_ml"});
        if (cfg.cuff_protocol) m.fail("only one shared cuff is supported");
        cfg.cuff_protocol = cuff::Protocol{m.number("start_s"), m.number("inflate_s"),
            m.number("hold_s"), m.number("deflate_s"), m.number("peak_mmhg"), m.optional("air_ml")};
        cfg.cuff_protocol->validate();
        return;
    }
    const auto name = m.text("name");
    if (type=="C" && (m.has("Pext_amp") || m.has("Pext_period_s"))) {
        cfg.nodes.push_back(analytic_storage(cfg,m,"compliance"));
        return;
    }
    if (type=="Chamber") {
        const auto activation=m.text("activation");
        if (activation=="fourier" || activation=="additive_cosine") {
            cfg.nodes.push_back(analytic_storage(cfg,m,activation));
            return;
        }
    }
    if (type == "Stenosis") {
        m.fields({"type","name","from","to","length_m","diameter_m","diameter_reduction",
                  "density_kg_m3","viscosity_pa_s","R_series","Qinit"});
        const auto v = stenosis_parameters({m.number("length_m"), m.number("diameter_m"),
            m.number("diameter_reduction"), m.number("density_kg_m3"), m.number("viscosity_pa_s")});
        const double series = m.optional("R_series");
        if (series < 0 || !std::isfinite(series+v.resistance)) m.fail("invalid R_series");
        cfg.branches.push_back({name, m.text("from"), m.text("to"), series+v.resistance,
                                v.inertance, v.quadratic_loss, m.optional("Qinit")});
        return;
    }
    if (type == "UniformVessel") {
        m.fields({"type","name","from","to","length_m","radius_m","wall_m","young_pa",
                  "density_kg_m3","viscosity_pa_s","Pref","Pinit","Pext","Qinit"});
        const auto v = vessel_parameters({m.number("length_m"), m.number("radius_m"),
            m.number("wall_m"), m.number("young_pa"), m.number("density_kg_m3"),
            m.number("viscosity_pa_s")});
        // Use the same inlet compliance convention as RCL. Pref is the
        // transmural pressure of the measured radius, Pinit is intraluminal.
        Node n;
        n.name = m.text("from");
        n.ep = 1/v.compliance;
        n.pext = m.optional("Pext");
        n.v0 = v.reference_volume_ml - m.optional("Pref")*v.compliance;
        n.vinit = n.v0 + (m.number("Pinit")-n.pext)*v.compliance;
        if (!std::isfinite(n.ep) || !std::isfinite(n.v0) || !std::isfinite(n.vinit) ||
            n.v0 < 0 || n.vinit <= 0)
            m.fail("invalid vessel volume or compliance at supplied pressures");
        cfg.nodes.push_back(n);
        cfg.branches.push_back({name, n.name, m.text("to"), v.resistance, v.inertance, 0,
                                m.optional("Qinit")});
        return;
    }
    if (type == "CuffSegment") {
        m.fields({"type","name","from","to","V0","Pinit","Pext","R","a","b","transmission"});
        Node n;
        n.name = name;
        n.v0 = m.number("V0");
        n.pext = m.optional("Pext");
        n.cuff_wall = cuff::Wall{m.number("a"), m.number("b"), m.number("transmission")};
        n.cuff_wall->validate();
        n.ep = 1./(n.cuff_wall->a*n.v0);
        n.vinit = n.v0*n.cuff_wall->ratio(m.number("Pinit") - n.pext);
        cfg.nodes.push_back(n);
        Branch inlet{name+"_in", m.text("from"), name};
        Branch outlet{name+"_out", name, m.text("to")};
        inlet.r = outlet.r = 0.5*m.number("R");
        inlet.cuff_resistor = outlet.cuff_resistor = true;
        cfg.branches.push_back(inlet);
        cfg.branches.push_back(outlet);
        return;
    }
    if (type == "CoronaryLayer") {
        m.fields({"type","name","from","to","heart","wall","ventricle","outlet","R_source",
                  "resistance","depth","alpha","C1","C2","V1","V2","Ptm1","Ptm2","R1","Rm","R2"});
        CoronaryLayer d{name, m.text("from"), m.text("to"), {}, {},
            m.number("depth"), m.number("alpha"), m.number("C1"), m.number("C2"),
            m.number("V1"), m.number("V2"), m.number("Ptm1"), m.number("Ptm2"),
            m.number("R1"), m.number("Rm"), m.number("R2")};
        if (m.has("ventricle")) {
            if (m.has("heart") || m.has("wall")) m.fail("ventricle replaces heart and wall");
            if (m.has("outlet") != m.has("R_source")) m.fail("supply outlet and R_source together");
            d.drive = VentricularDrive{m.text("ventricle"), m.has("outlet") ? m.text("outlet") : "",
                                       m.optional("R_source")};
        } else {
            if (m.has("outlet") || m.has("R_source")) m.fail("outlet requires ventricle");
            d.heart = m.text("heart");
            d.wall = m.text("wall");
        }
        if (m.has("resistance")) {
            const auto law = m.text("resistance");
            if (law != "fixed" && law != "volume") m.fail("resistance must be fixed or volume");
            d.fixed_resistance = law == "fixed";
        }
        add_coronary_layer(cfg, d);
        return;
    }
    if (type == "MynardHeart") {
        m.fields({"type","name","la","lv","ra","rv","Kpc","Vpc0","Phi","Vextra"});
        cfg.hearts.push_back({name, m.text("la"), m.text("lv"), m.text("ra"), m.text("rv"),
            m.number("Kpc"), m.number("Vpc0"), m.number("Phi"), m.number("Vextra")});
        return;
    }
    if (type == "MynardValve" || type == "Bed") {
        Branch b{name, m.text("from"), m.text("to")};
        if (type == "Bed") {
            m.fields({"type","name","from","to","R0","Ptm0","Pzf","Pext"});
            b.bed = Bed{m.number("R0"), m.number("Ptm0"), m.number("Pzf"), m.optional("Pext")};
        } else {
            m.fields({"type","name","from","to","Amax","Amin","length","Kvo","Kvc","rho","zeta0","Qinit"});
            b.dynamic_valve = MynardValve{m.number("Amax"), m.number("Amin"), m.number("length"),
                m.number("Kvo"), m.number("Kvc"), m.number("rho"), m.optional("zeta0")};
            b.qinit = m.optional("Qinit");
        }
        cfg.branches.push_back(b);
        return;
    }
    if (type == "Diaphragm") {
        m.fields({"type","name","atrium","ventricle","mass","area","Ke","Kf","Ksta","Kstv"});
        cfg.diaphragms.push_back({name, m.text("atrium"), m.text("ventricle"), m.number("mass"),
            m.number("area"), m.number("Ke"), m.number("Kf"), m.number("Ksta"), m.number("Kstv")});
        return;
    }
    if (type == "Orifice" || type == "Leaflet") {
        Branch b{name, m.text("from"), m.text("to")};
        b.cq = m.number("CQ");
        if (b.cq <= 0) m.fail("CQ must be positive");
        if (type == "Orifice") {
            m.fields({"type","name","from","to","CQ"});
        } else {
            m.fields({"type","name","from","to","CQ","Kp","Kf","Kb","Kv","min_deg","max_deg","ref_deg"});
            constexpr double rad = 3.14159265358979323846 / 180;
            b.kp = m.number("Kp");
            if (b.kp <= 0) m.fail("Kp must be positive");
            b.kf = m.number("Kf");
            b.kb = m.number("Kb");
            b.kv = m.number("Kv");
            b.min_angle = rad*m.optional("min_deg");
            b.stop = rad*m.number("max_deg");
            b.reference = rad*m.number("ref_deg");
        }
        cfg.branches.push_back(b);
        return;
    }
    if (type == "FlowSource") {
        m.fields({"type","name","from","to"});
        Branch b{name, m.text("from"), m.text("to")};
        b.prescribed_flow = true;
        cfg.branches.push_back(b);
        return;
    }
    if (type == "Pressure") {
        m.fields({"type", "name", "P"});
        Node n;
        n.name = name;
        n.activation = Activation::pressure;
        n.pext = m.number("P");
        cfg.nodes.push_back(n);
        return;
    }
    if (type == "Junction") {
        m.fields({"type", "name", "Qsource"});
        Node n;
        n.name = name;
        n.activation = Activation::junction;
        n.qsource = m.optional("Qsource");
        cfg.nodes.push_back(n);
        return;
    }
    const bool rc = type == "RC", rcl = type == "RCL" || type == "RLC";
    if (type == "Chamber" || type == "C" || rc || rcl || type == "RCR") {
        Node n;
        n.name = rc || rcl ? m.text("from") : name;
        n.vinit = m.number("Vinit");
        n.v0 = m.optional("V0");
        n.pext = m.optional("Pext");
        if (type == "Chamber") {
            const auto activation = m.text("activation");
            if (activation == "mixed_cosine") {
                m.fields({"type","name","activation","Ees","A","B","Pext","V0","Vinit",
                          "start","rise","fall","Pdiastolic"});
                n.start = m.number("start");
                n.rise = m.number("rise");
                n.fall = m.number("fall");
                n.passive_amplitude = m.number("A");
                n.passive_exponent = m.number("B");
            } else if (activation == "cosine_exp") {
                m.fields({"type","name","activation","Ees","A","B","Pext","V0","Vinit",
                          "start","Tmax","transition","tau","Pdiastolic"});
                n.start = m.number("start");
                n.rise = m.number("Tmax");
                n.transition = m.number("transition");
                n.relaxation = m.number("tau");
                n.passive_amplitude = m.number("A");
                n.passive_exponent = m.number("B");
            } else if (activation == "two_hill") {
                m.fields({"type","name","Ep","Ea","activation","Pext","V0","Vinit","S","Slope",
                          "start","tau1","tau2","m1","m2"});
                n.start = m.number("start");
                n.tau1 = m.number("tau1");
                n.tau2 = m.number("tau2");
                n.m1 = m.number("m1");
                n.m2 = m.number("m2");
            } else if (activation == "mynard") {
                m.fields({"type","name","Ep","Ea","activation","V0","Vinit",
                          "start","tau1","tau2","m1","m2","Ks","kappa","muAV"});
                n.start = m.number("start");
                n.tau1 = m.number("tau1");
                n.tau2 = m.number("tau2");
                n.m1 = m.number("m1");
                n.m2 = m.number("m2");
                n.ks = m.number("Ks");
                n.kappa = m.number("kappa");
                n.mu_av = m.number("muAV");
            } else if (activation == "cosine") {
                m.fields({"type","name","Ep","Ea","activation","Pext","V0","Vinit","S","Slope",
                          "start","rise","fall","Pactive"});
                n.pactive = m.optional("Pactive");
                n.start = m.number("start");
                n.rise = m.number("rise");
                n.fall = m.number("fall");
            } else {
                m.fields({"type","name","Ep","Ea","activation","Pext","V0","Vinit","S","Slope"});
            }
            if (activation == "liang_atrium") n.activation = Activation::atrium;
            else if (activation == "liang_ventricle") n.activation = Activation::ventricle;
            else if (activation == "two_hill") n.activation = Activation::two_hill;
            else if (activation == "mynard") n.activation = Activation::mynard;
            else if (activation == "cosine") n.activation = Activation::cosine;
            else if (activation == "cosine_exp") n.activation = Activation::cosine_exp;
            else if (activation == "mixed_cosine") n.activation = Activation::mixed_cosine;
            else m.fail("unknown activation '" + activation + "'");
            if (n.activation == Activation::cosine_exp || n.activation == Activation::mixed_cosine) {
                n.passive_offset = m.optional("Pdiastolic");
                n.ep = n.passive_amplitude*n.passive_exponent;
                n.ea = m.number("Ees");
            } else {
                n.ep = m.number("Ep");
                n.ea = m.number("Ea");
            }
            n.s = m.optional("S");
            n.slope = m.optional("Slope");
        } else {
            const double c = m.number("C");
            if (c <= 0 || !std::isfinite(1.0 / c)) m.fail("invalid compliance C");
            n.ep = 1.0 / c;
        }
        if (type == "C") n.beta=m.optional("beta");
        cfg.nodes.push_back(n);
        if (type == "Chamber") return;
        if (type == "C") {
            m.fields({"type","name","C","Vinit","V0","Pext","beta"});
            return;
        }
        if (type == "RCR") {
            m.fields({"type","name","C","Vinit","V0","Pext","from","to","Rp","Rd"});
            cfg.branches.push_back({name + ".in", m.text("from"), name, m.number("Rp")});
            cfg.branches.push_back({name + ".out", name, m.text("to"), m.number("Rd")});
            return;
        }
    }

    // RC/RCL own the inlet compliance. Their outlet is a regular R/RL branch.
    if (rc) m.fields({"type","name","from","to","C","Vinit","V0","Pext","R","K"});
    else if (rcl) m.fields({"type","name","from","to","C","Vinit","V0","Pext","R","L","Qinit","K"});
    else if (type == "R") m.fields({"type","name","from","to","R","K"});
    else if (type == "RL")
        m.fields({"type","name","from","to","R","L","K","Qinit"});
    else if (type == "Valve")
        m.fields({"type","name","from","to","R","L","K","Qinit","contact"});
    else m.fail("unknown module type '" + type + "'");

    Branch b{name, m.text("from"), m.text("to"), m.number("R")};
    b.valve = type == "Valve";
    b.l = m.optional("L");
    if (m.has("contact")) {
        const auto mode=m.text("contact");
        if (!cfg.rk4 || b.l<=0 || (mode!="projected" && mode!="stage_only"))
            m.fail("contact requires an inertial RK4 Valve and projected or stage_only");
        b.stage_only_contact=mode=="stage_only";
    }
    if ((rcl || type == "RL") && b.l <= 0) m.fail("L must be positive");
    b.k = m.optional("K");
    b.qinit = m.optional("Qinit");
    cfg.branches.push_back(b);
}

Config decode(detail::ConfigDocument doc) {
    const Object& top = doc.top;
    top.fields({"title","hr","steps_per_cycle","max_cycles","tol","integrator","min_cycles","stable_cycles",
                "cycle_norm","leaflet_contact","duration_s","total_steps","sample_every","first_sample",
                "rk4_substeps"});
    Config cfg;
    if (top.has("duration_s") || top.has("total_steps") || top.has("sample_every") || top.has("first_sample")) {
        for (const char* key : {"steps_per_cycle","max_cycles","min_cycles","stable_cycles","cycle_norm","tol"})
            if (top.has(key)) top.fail(std::string("time course is incompatible with ")+key);
        if (!top.has("total_steps")) top.fail("duration_s requires total_steps");
        const int stride = top.count("sample_every",1,1);
        cfg.time_course = TimeCourse{top.number("duration_s"),top.count("total_steps",0,1),
                                     stride,top.count("first_sample",stride,1)};
        cfg.time_course->validate();
    }
    if (top.has("title")) cfg.title = top.text("title");
    if (top.has("integrator")) {
        const auto method = top.text("integrator");
        if (method != "rk4" && method != "backward_euler") top.fail("unknown integrator");
        cfg.rk4 = method == "rk4";
    }
    if (top.has("rk4_substeps")) {
        if (!cfg.rk4) top.fail("rk4_substeps requires rk4");
        cfg.rk4_substeps = top.count("rk4_substeps", 1, 1);
    }
    if (top.has("leaflet_contact")) {
        const auto mode = top.text("leaflet_contact");
        if (mode != "bounded" && mode != "end_step") top.fail("unknown leaflet_contact");
        if (!cfg.rk4) top.fail("leaflet_contact requires rk4");
        cfg.bounded_leaflet = mode == "bounded";
    }
    if (top.has("cycle_norm")) {
        const auto norm = top.text("cycle_norm");
        if (norm != "peak" && norm != "relative_l2") top.fail("unknown cycle_norm");
        cfg.relative_l2 = norm == "relative_l2";
    }
    cfg.min_cycles = top.count("min_cycles", cfg.min_cycles);
    cfg.hr = top.number("hr");
    cfg.steps_per_cycle = top.count("steps_per_cycle", cfg.steps_per_cycle);
    cfg.max_cycles = top.count("max_cycles", cfg.max_cycles);
    cfg.stable_cycles = top.count("stable_cycles", cfg.stable_cycles, 1);
    if (cfg.stable_cycles >= cfg.max_cycles)
        top.fail("stable_cycles must be smaller than max_cycles");
    if (top.has("tol")) cfg.tol = top.number("tol");
    if (cfg.hr <= 0 || !(0 < cfg.tol && cfg.tol < 1))
        top.fail("require hr > 0 and 0 < tol < 1");
    if (doc.modules.empty()) top.fail("modules must be a nonempty array");
    for (const auto& module : doc.modules) expand(cfg, module);
    if (cfg.time_course && cfg.cuff_protocol) top.fail("time course is incompatible with Cuff");
    cfg.boundaries = detail::decode_boundaries(std::move(doc.boundaries));
    return cfg;
}

} // namespace

std::vector<PeriodicBoundary> detail::decode_boundaries(std::vector<BoundaryObject> entries) {
    std::vector<PeriodicBoundary> result;
    for (auto& entry : entries) {
        const auto& fields = entry.fields;
        fields.fields({"name", "kind", "samples", "clock"});
        const auto clock = fields.has("clock") ? fields.text("clock") : "periodic";
        if (clock != "periodic" && clock != "absolute")
            fields.fail("unknown boundary clock '" + clock + "'");
        const auto key = fields.text("kind");
        BoundaryKind kind;
        if (key == "pressure") kind = BoundaryKind::pressure;
        else if (key == "flow") kind = BoundaryKind::flow;
        else if (key == "reference") kind = BoundaryKind::reference;
        else if (key == "injection") kind = BoundaryKind::injection;
        else if (key == "transfer") kind = BoundaryKind::transfer;
        else fields.fail("unknown boundary kind '" + key + "'");
        result.push_back({fields.text("name"), kind, std::move(entry.samples),
            clock == "absolute" ? BoundaryClock::absolute : BoundaryClock::periodic});
    }
    return result;
}

Config parse_config(const std::string& json) {
    return decode(detail::read_json(json));
}

Config parse_yaml(const std::string& yaml) {
    return decode(detail::read_yaml(yaml));
}

} // namespace eon::cardio
