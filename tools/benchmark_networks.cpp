// Synthetic passive networks. Compile this same file against each core library.
// Measures construction, integration and history, excluding parsing and CSV I/O.
#include <eoncardio0d/transient.hpp>

#include <algorithm>
#include <array>
#include <chrono>
#include <cmath>
#include <iomanip>
#include <iostream>
#include <stdexcept>
#include <string>

using namespace eon::cardio;

namespace {
Config model(std::size_t count, bool branching) {
    Config c;
    c.nodes = {{"drive", Activation::pressure}};
    c.nodes.front().pext = 100;
    for (std::size_t i = 1; i < count; ++i) {
        const auto name = "n"+std::to_string(i);
        const auto& parent = c.nodes[branching ? (i-1)/2 : i-1].name;
        c.branches.push_back({name, parent, name, .1, .001});
        c.nodes.push_back({name, Activation::passive, 10, 0, 8});
    }
    return c;
}

void measure(std::size_t n, bool branching) {
    const Config c = model(n, branching);
    const auto run = [&] {
        const auto r = simulate_transient(c, {{.016, 16, {}}});
        const auto& last = r.samples.back();
        if (r.samples.size()!=16 || !std::isfinite(r.volume_max_residual_ml) ||
            r.volume_max_residual_ml>1e-7 || !(last.external_net_ml>0))
            throw std::runtime_error("Network balance check failed");
        return last.external_net_ml;
    };
    const double exchange = run();
    std::array<double, 5> ms{};
    for (auto& value : ms) {
        const auto start = std::chrono::steady_clock::now();
        if (run() != exchange) throw std::runtime_error("Non-reproducible solution");
        value = std::chrono::duration<double,std::milli>(std::chrono::steady_clock::now()-start).count();
    }
    std::sort(ms.begin(), ms.end());
    std::cout << (branching ? "binary" : "chain") << ',' << n << ',' << ms.front() << ','
              << ms[ms.size()/2] << ',' << ms.back() << ',' << std::setprecision(17) << exchange
              << std::setprecision(7) << std::endl;
}
} // namespace

int main() {
    std::cout << "shape,nodes,min_ms,median_ms,max_ms,exchange_ml\n";
    for (bool branching : {false, true})
        for (std::size_t n : {16u,32u,64u,128u,256u,512u}) measure(n, branching);
}
