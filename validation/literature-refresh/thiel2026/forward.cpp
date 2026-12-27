// Full-resolution, constant-memory reduction for the isolated Thiel study.
// Read the generated EON JSON on stdin. No separate circulation solver here.
#include <eoncardio0d/cardio.hpp>
#include <eoncardio0d/transient.hpp>
#include <algorithm>
#include <array>
#include <cmath>
#include <iomanip>
#include <iostream>
#include <iterator>
#include <limits>
#include <stdexcept>
#include <string>

namespace {
using namespace eon::cardio;

template<class T>
std::size_t index_of(const std::vector<T>& entries, const std::string& name) {
    for (std::size_t i = 0; i < entries.size(); ++i)
        if (entries[i].name == name) return i;
    throw std::invalid_argument("Missing model component " + name);
}

struct Window {
    double left, right;
    double lo = std::numeric_limits<double>::infinity(), hi = -lo;
    double span = 0, p = 0, ps = 0, av = 0, series = 0;

    void add(double start, double end, double p0, double p1, double s0, double s1,
             double qav, double qs) {
        const double a = std::max(left,start), b = std::min(right,end);
        if (!(a < b)) return;
        const double h = b-a;
        const double x = (a-start)/(end-start), y = (b-start)/(end-start);
        const double pa = p0+x*(p1-p0), pb = p0+y*(p1-p0);
        lo = std::min({lo,pa,pb});
        hi = std::max({hi,pa,pb});
        p += .5*h*(pa+pb);
        ps += h*(s0+.5*(x+y)*(s1-s0));
        // Use accepted step quadratures. Apportion the two fractional
        // edge cells by overlap, never substitute endpoint valve flows.
        av += h*qav;
        series += h*qs;
        span += h;
    }
    void check() const {
        if (std::abs(span-(right-left)) > 1e-9 || !(span > 0) || !(hi >= lo))
            throw std::runtime_error("Incomplete beat");
    }
};

struct Pair {
    Window first, last;
    void emit(const char* key) const {
        first.check();
        last.check();
        const double h = first.span+last.span;
        std::cout << '"' << key << "\":{\"map\":" << (first.p+last.p)/h
                  << ",\"co\":" << .06*(first.av+last.av)/h
                  << ",\"pp\":" << .5*(first.hi-first.lo+last.hi-last.lo)
                  << ",\"sart_map\":" << (first.ps+last.ps)/h
                  << ",\"sart_co\":" << .06*(first.series+last.series)/h
                  << ",\"map_change\":" << last.p/last.span-first.p/first.span
                  << ",\"co_change\":" << .06*(last.av/last.span-first.av/first.span) << '}';
    }
};

Pair window(double t, double period) {
    return {{t-2*period,t-period},{t-period,t}};
}

void run(Config cfg) {
    if (!cfg.time_course || !cfg.rk4 || cfg.nodes.size()!=10 || cfg.branches.size()!=10 ||
        cfg.boundaries.size()!=1 || cfg.boundaries[0].kind!=BoundaryKind::injection ||
        cfg.boundaries[0].name!="SVN" || cfg.boundaries[0].clock!=BoundaryClock::absolute)
        throw std::invalid_argument("Expected the generated Thiel time course");
    const auto plan = *cfg.time_course;
    plan.validate();
    cfg.time_course.reset();
    const auto init = Network(cfg).initial();
    const auto ao = index_of(cfg.nodes,"AO"), sa = index_of(cfg.nodes,"SART");
    const auto av = index_of(cfg.branches,"AV"), qa = index_of(cfg.branches,"SART");
    const std::array<const char*,4> names = {"RA","RV","LA","LV"};
    std::array<std::size_t,4> heart{};
    std::array<double,4> minimum{};
    for (std::size_t i = 0; i < names.size(); ++i) {
        heart[i] = index_of(cfg.nodes,names[i]);
        minimum[i] = init.v[heart[i]];
    }
    const double period = 60/cfg.hr;
    const auto& samples = cfg.boundaries[0].samples;
    if (samples.front().time_s < 2*period || samples.back().time_s > plan.duration_s-2*period)
        throw std::invalid_argument("Need two beats before and after the pulse");
    auto pre = window(samples.front().time_s,period);
    auto post = window(plan.duration_s,period);
    double start = 0, p = init.p[ao], s = init.p[sa];
    const auto result = stream_transient(std::move(cfg),
        {{plan.duration_s, static_cast<std::size_t>(plan.total_steps), {}}},
        [&](const TransientSample& sample) {
            const auto& y = sample.state;
            const double t = sample.time_s;
            for (std::size_t i = 0; i < minimum.size(); ++i)
                minimum[i] = std::min(minimum[i],y.v[heart[i]]);
            if ((t>pre.first.left && start<pre.last.right) || t>post.first.left) {
                for (auto w : {&pre.first, &pre.last, &post.first, &post.last})
                    w->add(start,t,p,y.p[ao],s,y.p[sa],y.qforward[av],y.qmean[qa]);
            }
            start = t;
            p = y.p[ao];
            s = y.p[sa];
        });
    std::cout << std::setprecision(17) << '{';
    pre.emit("pre");
    std::cout << ',';
    post.emit("post");
    std::cout << ",\"initial_ml\":" << result.volume_initial_ml
              << ",\"dose_ml\":" << result.last.external_net_ml
              << ",\"max_residual_ml\":" << result.volume_max_residual_ml
              << ",\"steps\":" << result.sample_count << ",\"minimum_ml\":{";
    for (std::size_t i = 0; i < names.size(); ++i)
        std::cout << (i ? ",\"" : "\"") << names[i] << "\":" << minimum[i];
    std::cout << "}}\n";
}
} // namespace

int main() try {
    const std::string data(std::istreambuf_iterator<char>(std::cin), {});
    run(eon::cardio::parse_config(data));
} catch (const std::exception& e) {
    std::cerr << e.what() << '\n';
    return 1;
}
