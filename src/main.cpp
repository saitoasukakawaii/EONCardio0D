#include "cli_output.hpp"

#include <eoncardio0d/cardio.hpp>
#include <eoncardio0d/transient.hpp>

#ifdef EON_HAS_SPDLOG
#include <spdlog/logger.h>
#include <spdlog/sinks/stdout_sinks.h>
#include <cstdlib>
#include <memory>
#endif
#include <charconv>
#include <filesystem>
#include <iostream>
#include <stdexcept>
#include <string>
#include <string_view>

namespace {
namespace fs = std::filesystem;
using namespace eon::cardio;

constexpr auto usage =
    "Usage: eon-cardio0d CASE.yaml|CASE.yml|CASE.json [--out DIR] [--steps N] [--cycles N]\n"
    "                            [--replace-rcr BED RESERVOIR] [--diagnostics]\n"
    "Writes <case>.csv and <case>.json to DIR (default results).\n"
    "Exit codes: 0 periodic or completed cuff transient, 1 error, 2 cycle limit reached.\n";

int count(std::string_view value, const std::string& option) {
    int n = 0;
    auto end = value.data() + value.size();
    const auto parsed = std::from_chars(value.data(), end, n);
    if (parsed.ec != std::errc{} || parsed.ptr != end || n < 2)
        throw std::invalid_argument(option + " requires an integer >= 2");
    return n;
}

// Keep paths in the native filesystem encoding. Options and model identifiers
// are UTF-8 to match the strings from YAML/JSON, including --replace-rcr names.
std::string argument(const fs::path::value_type* value) {
#ifdef _WIN32
    return fs::path(value).u8string();
#else
    return value;
#endif
}

int run(int argc, fs::path::value_type** argv) {
    if (argc < 2 || argument(argv[1]) == "--help" || argument(argv[1]) == "-h") {
        std::cout << usage;
        return argc < 2 ? 1 : 0;
    }
    const fs::path input = argv[1];
    Config cfg = load_config(input);
    fs::path dir = "results";
    bool with_diagnostics = false;
    for (int i = 2; i < argc; ++i) {
        const auto arg = argument(argv[i]);
        auto next = [&]() {
            if (++i >= argc) throw std::invalid_argument("Missing value for " + arg);
            return argv[i];
        };
        if (arg == "--out") dir = next();
        else if (arg == "--steps") cfg.steps_per_cycle = count(argument(next()), arg);
        else if (arg == "--cycles") cfg.max_cycles = count(argument(next()), arg);
        else if (arg == "--diagnostics") with_diagnostics = true;
        else if (arg == "--replace-rcr") {
            const auto bed = argument(next());
            replace_rcr_with_r(cfg, bed, argument(next()));
        } else throw std::invalid_argument("Unknown option " + arg);
    }

    const cli::OutputFiles output(input, dir, cfg);

    // The CLI stdout is a machine-readable result. Only the GUI asks for
    // tagged records, and log formatting never changes the result schema.
#ifdef EON_HAS_SPDLOG
    const bool diagnostics = std::getenv("EON_GUI_LOG") != nullptr;
    spdlog::logger log("0D",std::make_shared<spdlog::sinks::stderr_sink_mt>());
    log.set_pattern("EON_RUN %v");
    if (diagnostics)
        log.info("solver={}  steps/cycle={}  max_cycles={}",cfg.rk4?"RK4":"backward_euler",
                 cfg.steps_per_cycle,cfg.max_cycles);
#endif
    std::string text;
    bool converged = false;
    if (cfg.cuff_protocol) {
        if (with_diagnostics) throw std::invalid_argument("Periodic diagnostics unavailable for cuff runs");
        const double duration = cfg.max_cycles*(60./cfg.hr);
        if (duration < cfg.cuff_protocol->end()) throw std::invalid_argument("Increase --cycles to cover cuff release");
        const std::size_t steps = std::size_t(cfg.steps_per_cycle)*cfg.max_cycles;
        text = output.write_cuff(simulate_transient(cfg, {{duration,steps,{}}}));
    } else {
        const auto result = simulate(cfg);
        converged = result.converged;
        text = output.write_periodic(result, with_diagnostics);
    }
#ifdef EON_HAS_SPDLOG
    if (diagnostics) {
        if (cfg.cuff_protocol) log.info("cuff waveform and summary written");
        else log.info("waveform and summary written, converged={}", converged);
    }
#endif
    std::cout << text;
    if (!cfg.cuff_protocol && !converged) {
        std::cerr << "Cycle limit reached before convergence. Saved the last beat.\n";
        return 2;
    }
    return 0;
}
} // namespace

#ifdef _WIN32
int wmain(int argc, wchar_t** argv) {
#else
int main(int argc, char** argv) {
#endif
    try {
        return run(argc, argv);
    } catch (const std::exception& e) {
        std::cerr << "eon-cardio0d: " << e.what() << '\n';
        return 1;
    }
}
