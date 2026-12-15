#include <eoncardio0d/transient.hpp>
#include <eoncardio0d/diagnostics.hpp>
#include <json/json.h>

#ifdef EON_HAS_SPDLOG
#include <spdlog/logger.h>
#include <spdlog/sinks/stdout_sinks.h>
#include <cstdlib>
#endif
#include <algorithm>
#include <charconv>
#include <filesystem>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <set>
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

std::string flow_column(const Branch& branch) {
    return branch.name.rfind("Q_", 0) == 0 ? branch.name : "Q_" + branch.name;
}

std::vector<std::string> columns(const Config& cfg) {
    std::vector<std::string> names{"phase_s"};
    for (const auto& node : cfg.nodes) names.push_back("P_" + node.name);
    for (const auto& node : cfg.nodes) names.push_back("V_" + node.name);
    for (const auto& branch : cfg.branches) names.push_back(flow_column(branch));
    for (const auto& b : cfg.branches) if (b.kp > 0) {
        names.push_back("Theta_rad_" + b.name);
        names.push_back("Omega_rad_s_" + b.name);
    }
    for (const auto& d : cfg.diaphragms) {
        names.push_back("KG_m_" + d.name);
        names.push_back("KG_m_s_" + d.name);
    }
    for (const auto& b : cfg.branches) if (b.dynamic_valve)
        names.push_back("Zeta_" + b.name);
    for (const auto& heart : cfg.hearts) names.push_back("Ppc_" + heart.name);
    if (cfg.rk4)
        for (const auto& b : cfg.branches) names.push_back("Mean_" + flow_column(b));
    if (cfg.cuff_protocol) {
        names.front() = "time_s";
        names.insert(names.end(), {"command_mmhg", "cuff_mmhg", "displacement_ml"});
        for (const auto& n : cfg.nodes) if (n.cuff_wall) names.push_back("Ptm_"+n.name);
    }
    if (std::set<std::string>(names.begin(), names.end()).size() != names.size())
        throw std::invalid_argument("Duplicate output column after handling Q_ prefixes");
    return names;
}

void csv_header(std::ostream& out, const std::string& name) {
    if (name.find_first_of(",\"\r\n") == std::string::npos) {
        out << name;
        return;
    }
    out << '"';
    for (char c : name) {
        if (c == '"') out << '"';
        out << c;
    }
    out << '"';
}

void write_waveform(const fs::path& path, const std::vector<std::string>& names,
                    const Result& result, const Config& cfg) {
    std::ofstream out(path);
    if (!out) throw std::runtime_error("Cannot write " + path.u8string());
    for (std::size_t i = 0; i < names.size(); ++i) {
        if (i) out << ',';
        csv_header(out, names[i]);
    }
    out << '\n' << std::setprecision(17);
    for (std::size_t i = 0; i < result.beat.size(); ++i) {
        const auto& y = result.beat[i];
        out << static_cast<double>(i + 1) * result.dt;
        for (auto member : {&State::p, &State::v, &State::q, &State::motion, &State::ppc, &State::qmean})
            for (double x : y.*member) out << ',' << x;
        if (cfg.cuff_protocol) {
            const double t = (i+1)*result.dt;
            const double ml = cuff_displacement(cfg,y.v);
            const double p = cfg.cuff_protocol->pressure(t,ml);
            out << ',' << cfg.cuff_protocol->command(t) << ',' << p << ',' << ml;
            for (std::size_t j=0; j<cfg.nodes.size(); ++j) {
                const auto& n = cfg.nodes[j];
                if (n.cuff_wall) out << ',' << y.p[j]-n.pext-n.cuff_wall->transmission*p;
            }
        }
        out << '\n';
    }
    out.close();
    if (!out) throw std::runtime_error("Write failed for " + path.u8string());
}

std::string summary(const Config& cfg, const Result& r, bool with_diagnostics) {
    Json::Value data(Json::objectValue);
    data["integrator"] = cfg.rk4 ? "rk4" : "backward_euler";
    data["nodes"] = static_cast<Json::UInt64>(cfg.nodes.size());
    data["branches"] = static_cast<Json::UInt64>(cfg.branches.size());
    data["cycles"] = r.cycles;
    data["stable_cycles"] = r.stable_cycles;
    data["required_stable_cycles"] = cfg.stable_cycles;
    data["dt_s"] = r.dt;
    data["converged"] = r.converged;
    if (cfg.rk4) data["leaflet_contact"] = cfg.bounded_leaflet ? "bounded" : "end_step";
    data["cycle_norm"] = cfg.relative_l2 ? "relative_l2" : "peak";
    data["beat_error"] = r.beat_error;
    if (r.beat_error > 0) data["beat_error_channel"] = columns(cfg).at(1 + r.worst_channel);
    data["volume_initial_ml"] = r.volume_initial;
    data["volume_max_drift_ml"] = r.volume_max_drift;
    for (const auto& node : cfg.nodes)
        if (node.activation == Activation::pressure) {
            data["boundary_net_ml"] = r.boundary_net_ml;
            break;
        }

    const double n = static_cast<double>(r.beat.size());
    for (std::size_t i = 0; i < cfg.branches.size(); ++i) {
        const auto name = flow_column(cfg.branches[i]);
        if (name != "Q_AV" && name != "Q_PValve") continue;
        double sum = 0, forward = 0;
        for (const auto& y : r.beat) {
            sum += y.qmean.empty() ? y.q[i] : y.qmean[i];
            forward += y.qforward.empty() ? std::max(0.0, y.q[i]) : y.qforward[i];
        }
        const auto key = name.substr(2);
        data[key + "_forward_ml_per_beat"] = r.dt * forward;
        data[key + "_reverse_ml_per_beat"] = r.dt * (forward - sum);
        if (name == "Q_AV") {
            data["AV_ml_per_beat"] = r.dt * sum;
            data["CO_L_min"] = 0.06 * sum / n;
        } else {
            data["pulmonic_ml_per_beat"] = r.dt * sum;
        }
    }
    const std::set<std::string> pressures{"AO", "PA", "RA", "LA", "SVC", "IVC"};
    for (std::size_t i = 0; i < cfg.nodes.size(); ++i) {
        const auto& name = cfg.nodes[i].name;
        if (!pressures.count(name)) continue;
        double sum = 0;
        for (const auto& y : r.beat) sum += y.p[i];
        data["P_" + name + "_mean_mmHg"] = sum / n;
    }
    if (with_diagnostics) {
        Json::Value report(Json::objectValue), valves(Json::arrayValue), branches(Json::arrayValue);
        report["event_time_basis"]="last beat accepted samples; first interval not observable";
        report["opening_relative_tolerance"]=1e-6;
        report["transport_basis"]=cfg.rk4?"RK4 stage means":"backward Euler endpoint";
        for (std::size_t j=0;j<cfg.branches.size();++j) {
            const auto z=diagnostic::transport(r,j);
            Json::Value item;
            item["branch"]=cfg.branches[j].name;
            item["forward_ml"]=z.forward_ml;
            item["reverse_ml"]=z.reverse_ml;
            item["net_ml"]=z.net_ml;
            branches.append(item);
        }
        for (const auto& v:diagnostic::valves(cfg,r)) {
            Json::Value item, events(Json::arrayValue);
            item["valve"]=v.name;
            item["opening_coordinate"]=v.opening_coordinate;
            if (v.maximum_opening) item["maximum_opening"]=*v.maximum_opening;
            if (v.maximum_opening_time_s) item["maximum_opening_time_s"]=*v.maximum_opening_time_s;
            if (v.reverse_duration_sampled_s) item["reverse_duration_sampled_s"]=*v.reverse_duration_sampled_s;
            for (const auto& e:v.events) {
                Json::Value entry;
                entry["kind"]=e.kind;
                entry["time_s"]=e.time_s;
                entry["left_s"]=e.left_s;
                entry["right_s"]=e.right_s;
                events.append(entry);
            }
            item["events"]=events;
            valves.append(item);
        }
        report["valves"]=valves;
        report["branch_transport"]=branches;
        data["diagnostics"]=report;
    }
    Json::StreamWriterBuilder writer;
    writer["indentation"] = "  ";
    return Json::writeString(writer, data) + "\n";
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

    const auto names = columns(cfg);
    const fs::path csv = dir / input.filename().replace_extension(".csv");
    const fs::path json = dir / input.filename().replace_extension(".json");
    for (const auto& target : {csv, json}) {
        if (fs::exists(target) && fs::equivalent(input, target))
            throw std::invalid_argument("Output would overwrite the input. Use another --out DIR");
    }
    if (fs::exists(csv) && fs::exists(json) && fs::equivalent(csv, json))
        throw std::invalid_argument("CSV and JSON outputs refer to the same file");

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
    Result result;
    std::string text;
    if (cfg.cuff_protocol) {
        if (with_diagnostics) throw std::invalid_argument("Periodic diagnostics unavailable for cuff runs");
        const double duration = cfg.max_cycles*(60./cfg.hr);
        if (duration < cfg.cuff_protocol->end()) throw std::invalid_argument("Increase --cycles to cover cuff release");
        const std::size_t steps = std::size_t(cfg.steps_per_cycle)*cfg.max_cycles;
        auto run = simulate_transient(cfg, {{duration,steps,{}}});
        result.dt = duration/steps;
        result.beat.reserve(steps);
        for (auto& sample : run.samples) result.beat.push_back(std::move(sample.state));
        Json::Value data(Json::objectValue);
        data["mode"] = "cuff_transient";
        data["duration_s"] = duration;
        data["dt_s"] = result.dt;
        data["volume_max_residual_ml"] = run.volume_max_residual_ml;
        text = data.toStyledString();
    } else {
        result = simulate(cfg);
        text = summary(cfg, result, with_diagnostics);
    }
    fs::create_directories(dir);
    write_waveform(csv, names, result, cfg);
    std::ofstream out(json);
    out << text;
    out.close();
    if (!out) throw std::runtime_error("Cannot write " + json.u8string());
#ifdef EON_HAS_SPDLOG
    if (diagnostics) log.info("waveform and summary written, converged={}",result.converged);
#endif
    std::cout << text;
    if (!cfg.cuff_protocol && !result.converged) {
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
