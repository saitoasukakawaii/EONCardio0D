#include "cli_output.hpp"

#include <eoncardio0d/cardio.hpp>
#include <eoncardio0d/rcr.hpp>

#ifdef EON_HAS_SPDLOG
#include <spdlog/logger.h>
#include <spdlog/sinks/stdout_sinks.h>
#include <cstdlib>
#include <memory>
#endif
#include <charconv>
#include <filesystem>
#include <iostream>
#include <limits>
#include <stdexcept>
#include <string>
#include <string_view>

namespace {
namespace fs = std::filesystem;
using namespace eon::cardio;

constexpr auto usage =
    "Usage: eon-cardio0d CASE.yaml|CASE.yml|CASE.json [--out DIR] [--steps N] [--cycles N]\n"
    "                            [--replace-rcr BED RESERVOIR] [--diagnostics] [--pv-work] [--energy]\n"
    "                            [--boundaries WAVES.yaml|WAVES.json] [--rcr-periodic-init]\n"
    "Writes <case>.csv and <case>.json to DIR (default results).\n"
    "For a fixed time course set duration_s, total_steps and optional sample_every/first_sample.\n"
    "Exit codes: 0 periodic or completed transient, 1 error, 2 cycle limit reached.\n";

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
    fs::path waves;
    bool with_diagnostics = false;
    bool with_pv_work = false;
    bool with_energy = false;
    bool periodic_init = false;
    for (int i = 2; i < argc; ++i) {
        const auto arg = argument(argv[i]);
        if (cfg.time_course && (arg == "--steps" || arg == "--cycles" || arg == "--diagnostics" ||
                                arg == "--pv-work" || arg == "--rcr-periodic-init"))
            throw std::invalid_argument("Periodic option unavailable for a fixed time course: " + arg);
        auto next = [&]() {
            if (++i >= argc) throw std::invalid_argument("Missing value for " + arg);
            return argv[i];
        };
        if (arg == "--out") dir = next();
        else if (arg == "--boundaries" || arg == "--studio-boundaries") {
            if (!waves.empty() || !cfg.boundaries.empty())
                throw std::invalid_argument("Use a single boundary source");
            waves = next();
            cfg.boundaries = load_boundaries(waves);
        }
        else if (arg == "--steps") cfg.steps_per_cycle = count(argument(next()), arg);
        else if (arg == "--cycles") cfg.max_cycles = count(argument(next()), arg);
        else if (arg == "--diagnostics") with_diagnostics = true;
        else if (arg == "--pv-work") with_pv_work = true;
        else if (arg == "--energy") with_energy = true;
        else if (arg == "--rcr-periodic-init") periodic_init = true;
        else if (arg == "--replace-rcr") {
            const auto bed = argument(next());
            replace_rcr_with_r(cfg, bed, argument(next()));
        } else throw std::invalid_argument("Unknown option " + arg);
    }

    if (periodic_init) initialize_periodic_rcr(cfg);
    const cli::OutputFiles output(input, dir, cfg, waves, periodic_init);

    // The CLI stdout is a machine-readable result. Only the GUI asks for
    // tagged records, and log formatting never changes the result schema.
#ifdef EON_HAS_SPDLOG
    const bool diagnostics = std::getenv("EON_GUI_LOG") != nullptr;
    spdlog::logger log("0D",std::make_shared<spdlog::sinks::stderr_sink_mt>());
    log.set_pattern("EON_RUN %v");
    if (diagnostics && cfg.time_course)
        log.info("fixed duration={} s, steps={}",cfg.time_course->duration_s,cfg.time_course->total_steps);
    else if (diagnostics)
        log.info("solver={}  steps/cycle={}  max_cycles={}",cfg.rk4?"RK4":"backward_euler",
                 cfg.steps_per_cycle,cfg.max_cycles);
#endif
    std::string text;
    bool converged = false;
    if (cfg.time_course) {
        text = output.run_time_course(with_energy);
    } else if (cfg.cuff_protocol) {
        if (with_diagnostics || with_pv_work || with_energy)
            throw std::invalid_argument("Periodic diagnostics unavailable for cuff runs");
        const double duration = cfg.max_cycles*(60./cfg.hr);
        if (duration < cfg.cuff_protocol->end()) throw std::invalid_argument("Increase --cycles to cover cuff release");
        const auto cycles = static_cast<std::size_t>(cfg.max_cycles);
        if (std::size_t(cfg.steps_per_cycle) > std::numeric_limits<std::size_t>::max()/cycles)
            throw std::invalid_argument("Cuff step count overflow");
        text = output.run_cuff(duration, std::size_t(cfg.steps_per_cycle)*cycles);
    } else {
        const auto result = simulate(cfg);
        converged = result.converged;
        text = output.write_periodic(result, with_diagnostics, with_pv_work, with_energy);
    }
#ifdef EON_HAS_SPDLOG
    if (diagnostics) {
        if (cfg.time_course) log.info("time course and summary written");
        else if (cfg.cuff_protocol) log.info("cuff waveform and summary written");
        else log.info("waveform and summary written, converged={}", converged);
    }
#endif
    std::cout << text;
    if (!cfg.cuff_protocol && !cfg.time_course && !converged) {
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
