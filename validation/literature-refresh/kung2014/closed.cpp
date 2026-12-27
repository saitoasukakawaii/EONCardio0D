// Kung et al. 2014, doi:10.1115/1.4027271. Closed-loop, equation-based
// reconstruction. Inputs are body size, MET, time step and model choices.
// No measured or published pressure/flow traces enter the calculation.
#include <eoncardio0d/transient.hpp>
#include <algorithm>
#include <array>
#include <cmath>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <stdexcept>
#include <string>

namespace {
using namespace eon::cardio;
constexpr double turn = 6.2831853071795864769;
constexpr double pulmonary = (.020+.100)/2;

double parallel(double a, double b) { return a*b/(a+b); }

// Static reduction of Fig. 1 and Table 2 with conducting diodes. Transform
// the triangle between thoracic aorta, abdominal aorta and liver to a star.
// All values before body scaling. Independently checked by circuit.py.
double systemic(double aorta, double leg) {
    const double a = aorta*.517, l = 7.154, i = 11.048+.201, sum = a+l+i;
    const double to_leg = a*i/sum+leg*(1.269+3+.699)+.050;
    const double to_liver = l*i/sum+.045;
    const double lower = parallel(5.039+.472, a*l/sum+parallel(to_leg,to_liver));
    return parallel(.573+2+.050, .068*aorta+lower+.025);
}

struct Scales {
    double bsa, hr, body, lungs, aorta, leg, init;
};

Scales scales(bool small, int m) {
    const double kg = small ? 50 : 75, cm = small ? 150 : 180;
    const double area = std::sqrt(kg*cm/3600);
    const double hr = 212.4*std::pow(m,.3016)/std::pow(kg,.25);
    const double reference = systemic(1,1);
    const double body = (.06*33/area)/(reference+pulmonary);
    const double tvr = 1-8.882*std::log(m)/33;
    const double lungs = 1+.4329*std::log(tvr);
    const double goal = (reference+pulmonary)*tvr-pulmonary*lungs;
    const double aorta = goal/reference;
    double low = 0, high = 1.01;
    if (systemic(aorta,low) >= goal || systemic(aorta,high) <= goal)
        throw std::domain_error("Cannot bracket leg resistance");
    for (int j = 0; j < 55; ++j) {
        const double x = .5*(low+high);
        if (systemic(aorta,x) < goal) low=x;
        else high=x;
    }
    return {area,hr,body,lungs,aorta,.5*(low+high),.058*m+.942};
}

// Coefficients from Appendix A, p. 081007-11. Complex Horner evaluation
// of Re(sum((Cr+i Ci) exp(i k theta))) uses one sine and cosine per stage.
double normalized(double fraction) {
    static constexpr double real[] = {
         .22379, .041054,-.23140, .017515, .013159,-.047293,-.0013394,-.000039917,
        -.012594,-.0011214, .0016008,-.0029655, .00044509, .00095826, .0000041644,
         .000041503,-.000014608,-.000094191,-.000035561,-.00013225};
    static constexpr double imag[] = {
         0,-.40948,-.026814, .085190,-.050110, .00021048, .022155,-.0059333,
         .0024557, .0091653, .00055933, .0016101, .0034309, .00040949, .00055756,
         .00021745, .00033081, .00017029, .00019828, .00014701};
    const double c = std::cos(turn*fraction), s = std::sin(turn*fraction);
    double x = real[19], y = imag[19];
    for (int k = 18; k >= 0; --k) {
        const double old = x;
        x = x*c-y*s+real[k];
        y = old*s+y*c+imag[k];
    }
    return x;
}

struct Heart {
    double period, systole, emax, offset, v0, baseline, amplitude;
    Heart(const Scales& f, int m) :
        period(60/f.hr), systole((.5-.2/60*std::max(0.,120-f.hr))*period),
        emax(f.bsa*(.326*m+1.32)), offset(.215-.016*m), v0(67*f.bsa-100),
        baseline(1.92*(m-1)-3.7), amplitude(-3.9*m) {}

    double chest(double t) const {
        return baseline + .5*amplitude*(1-std::cos(turn*t/(4*period)));
    }
    WallResponse ventricular(double t, double v) const {
        const double age = std::fmod(t,period)/systole;
        const double e = offset + (age < 3.33 ? emax*normalized(.3*age) : 0.);
        return {chest(t)+e*(v-v0), e};
    }
    WallResponse atrial(double t, double v) const {
        const double phase = std::fmod(t,period);
        const double end = .2*period, length = .9*systole;
        const double age = phase-end+length-(phase > end ? period : 0);
        const double active = age >= 0 ? .5*(1-std::cos(turn*age/length))/.75 : 0.;
        const double delta = v-15;
        const double passive = .35*std::expm1(.225*delta);
        return {chest(t)+active*delta+passive, active+.225*(passive+.35)};
    }
};

// Two identical pulmonary R-C-R paths have equal pressures. Combine their
// capacitances in parallel. Other indices follow the storage rows of Table 2.
enum Vessel { svc, ub, ao, tha, aba, lega, legv, abv, thv, liver, kidney, gut, lung, sa, sv, pul };
enum Link { uba, ubv, rtha, raba, rlega, legc, rlegv, rabv, ivc, la, lv, ka, kv, ia, iv, pa, pv, rsvc, av, aortic };

Config circuit(const Scales& f, const Heart& h, bool signed_ventricle) {
    Config cfg;
    cfg.rk4 = true;
    cfg.hr = f.hr;
    const double base = std::pow(f.body,-4./3.);
    const double large = std::pow(f.aorta,-.75);
    auto vessel = [&](const char* name, double c, double pressure, bool thoracic=false, double scale=1) {
        const double compliance = c*base*scale;
        Node n;
        n.name = name;
        n.vinit = (pressure*f.init-(thoracic ? h.chest(0) : 0.))*compliance;
        if (thoracic) {
            n.activation = Activation::pressure_law;
            n.pressure_law = [h, compliance](double t, double v) {
                return WallResponse{h.chest(t)+v/compliance,1/compliance};
            };
        } else n.ep = 1/compliance;
        cfg.nodes.push_back(n);
    };
    vessel("svc", 2, 13.2, true);
    vessel("ub", 4.30, 79.4);
    vessel("ao", .70, 94.4, true);
    vessel("tha", .21, 92.6, true, large);
    vessel("aba", .44, 92.6, false, large);
    vessel("lega", 1.96, 66.2);
    vessel("legv", 10, 22.1);
    vessel("abv", 9, 13.2);
    vessel("thv", 1, 13.2, true);
    vessel("l", 6.05, 9.7);
    vessel("k", 2.52, 17.6);
    vessel("i", 1.51, 9.7);
    vessel("p", 4, 7.9, true, std::pow(f.lungs,-.75));
    cfg.nodes.push_back({"sa", Activation::pressure_law, 0, 0, 12.2*f.init});
    cfg.nodes.back().pressure_law = [h](double t, double v) {return h.atrial(t,v);};
    cfg.nodes.push_back({"sv", Activation::pressure_law, 0, 0, 105.4*f.init});
    cfg.nodes.back().pressure_law = [h](double t, double v) {return h.ventricular(t,v);};
    // Eq. 8 plus Appendix A crosses zero in B, 6 MET. Retain the
    // published law for that case and quantify the interval explicitly.
    cfg.nodes.back().allow_negative_tangent = signed_ventricle;
    cfg.nodes.push_back({"pul", Activation::junction});

    auto edge = [&](const char* name, Vessel a, Vessel b, double r, double l=0., bool valve=false) {
        cfg.branches.push_back({name,cfg.nodes.at(a).name,cfg.nodes.at(b).name,r*f.body,l,0.,0.,valve});
    };
    edge("uba", ao, ub, .573, .000548);
    edge("ubv", ub, svc, 2);
    edge("tha", ao, tha, .068*f.aorta, .00133);
    edge("aba", tha, aba, .517*f.aorta, .00133);
    edge("lega", aba, lega, 1.269*f.leg, .00133);
    edge("legc", lega, legv, 3*f.leg);
    edge("legv", legv, abv, .699*f.leg, 0., true);
    edge("abv", abv, thv, .05);
    edge("ivc", thv, pul, .025);
    edge("la", tha, liver, 7.154);
    edge("lv", liver, thv, .045);
    edge("ka", tha, kidney, 5.039);
    edge("kv", kidney, thv, .472);
    edge("ia", aba, gut, 11.048);
    edge("iv", gut, liver, .201);
    edge("pa", pul, lung, .01*f.lungs);
    edge("pv", lung, sa, .05*f.lungs);
    edge("svc", svc, pul, .05);
    edge("av", sa, sv, 0., .00001, true);
    cfg.branches.back().k = 2.3e-5;
    edge("ao", sv, ao, 0.);
    cfg.branches.back().cq = 1/std::sqrt(1.15e-5);
    return cfg;
}

struct Metrics {
    double pao=0, psa=0, ppul=0, qao=0, qsvc=0, qivc=0;
    std::array<double,4> peak{}, low{{1e9,1e9,1e9,1e9}};
    std::size_t samples=0, negative=0;
    double minimum_e=1e9;
    void add(const State& y, double t, const Heart& h) {
        const double remaining_beats=(12-t)/h.period;
        if (remaining_beats >= 4) return;
        const double e=h.ventricular(t,y.v[sv]).tangent_mmhg_per_ml;
        if (e < 0) ++negative;
        minimum_e=std::min(minimum_e,e);
        const auto beat = 3-static_cast<int>(remaining_beats);
        peak[beat] = std::max(peak[beat],y.v[sv]);
        low[beat] = std::min(low[beat],y.v[sv]);
        pao += y.p[ao]; psa += y.p[sa]; ppul += y.p[pul];
        qao += y.q[aortic]; qsvc += y.q[rsvc]; qivc += y.q[ivc];
        ++samples;
    }
    void print(const Scales& f, const TransientSummary& result) const {
        double span=0, ef=0;
        for (int j = 0; j < 4; ++j) {
            if (!(peak[j] > low[j])) throw std::runtime_error("Incomplete cardiac window");
            span += (peak[j]-low[j])/4;
            ef += (peak[j]-low[j])/peak[j]/4;
        }
        const double rate=.06/samples;
        std::cout << std::setprecision(17)
                  << "bsa,hr_bpm,body_scale,pvr_scale,sys_scale,leg_scale,volume_ml,drift_ml,"
                     "samples,min_e_mmhg_ml,negative_samples,co_l_min,sv_ml,ef,pao_mmhg,psa_mmhg,ppul_mmhg,svc_l_min,ivc_l_min\n"
                  << f.bsa << ',' << f.hr << ',' << f.body << ',' << f.lungs << ',' << f.aorta
                  << ',' << f.leg << ',' << result.volume_initial_ml << ',' << result.volume_max_residual_ml
                  << ',' << samples << ',' << minimum_e << ',' << negative
                  << ',' << qao*rate << ',' << span << ',' << ef << ',' << pao/samples
                  << ',' << psa/samples << ',' << ppul/samples << ',' << qsvc*rate << ',' << qivc*rate << '\n';
    }
};

void record(std::ostream& out, double t, const State& y, const Heart& h) {
    out << t << ',' << y.p[ao] << ',' << y.p[sa] << ',' << y.p[sv] << ',' << y.p[pul]
        << ',' << h.chest(t) << ',' << y.v[sa] << ',' << y.v[sv] << ',' << y.q[av] << ','
        << y.q[aortic] << ',' << y.q[ivc] << ',' << y.q[rsvc] << '\n';
}
} // namespace

int main(int argc, char** argv) try {
    const bool clock5=argc==6 && std::string(argv[5])=="clock5";
    if (argc != 5 && !clock5)
        throw std::invalid_argument("Usage: eon-kung2014 A|B 1..6 20|10|5 waveform.csv [clock5]");
    const std::string body=argv[1], exercise=argv[2], resolution=argv[3];
    if ((body != "A" && body != "B") || exercise.size()!=1 || exercise < "1" || exercise > "6" ||
        (resolution!="20" && resolution!="10" && resolution!="5"))
        throw std::invalid_argument("Expected A|B, MET 1..6, dt 20|10|5 microseconds");
    const int met=std::stoi(exercise);
    const std::size_t per_ms=1000/std::stoi(resolution);
    auto f=scales(body=="A",met);
    if (clock5) {
        // Exploratory timing hypothesis. Do not use for the main comparison.
        const double places=f.hr<100 ? 1000. : 100.;
        f.hr=std::round(f.hr*places)/places;
    }
    const Heart h(f,met);
    const auto cfg=circuit(f,h,body=="B" && met==6);
    const auto initial=Network(cfg).initial();
    std::ofstream out(argv[4]);
    out.exceptions(std::ios::badbit|std::ios::failbit);
    out << std::setprecision(17) << "time_s,pao,psa,psv,ppul,pith,vsa,vsv,qav,qao,qivc,qsvc\n";
    if (!clock5) record(out,0,initial,h);
    Metrics metrics;
    std::size_t index=0;
    const std::size_t advance=clock5 ? 20/std::stoi(resolution) : 0;
    const auto result=stream_transient(cfg, {{12.,12000*per_ms,{}}}, [&](const auto& sample) {
        metrics.add(sample.state,sample.time_s,h);
        if ((++index+advance)%per_ms == 0) record(out,sample.time_s,sample.state,h);
    });
    out.close();
    metrics.print(f,result);
    return result.volume_max_residual_ml < 1e-6 ? 0 : 2;
} catch (const std::exception& e) {
    std::cerr << e.what() << '\n';
    return 1;
}
