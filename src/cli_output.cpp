#include "cli_output.hpp"

#include <eoncardio0d/diagnostics.hpp>
#include <eoncardio0d/transient.hpp>
#include <json/json.h>

#include <algorithm>
#include <fstream>
#include <iomanip>
#include <set>
#include <stdexcept>

namespace eon::cardio::cli {
namespace fs = std::filesystem;
namespace {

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

const State& sample_state(const State& state) { return state; }
const State& sample_state(const TransientSample& sample) { return sample.state; }

// The CLI uses a uniform right-endpoint grid for both output modes. Read
// transient states in place instead of materializing a second vector of states.
template<class Sample>
void write_waveform(const fs::path& path, const std::vector<std::string>& names,
                    const Config& cfg, const std::vector<Sample>& samples, double dt) {
    if (path.has_parent_path()) fs::create_directories(path.parent_path());
    std::ofstream out(path);
    if (!out) throw std::runtime_error("Cannot write " + path.u8string());
    for (std::size_t i = 0; i < names.size(); ++i) {
        if (i) out << ',';
        csv_header(out, names[i]);
    }
    out << '\n' << std::setprecision(17);
    for (std::size_t i = 0; i < samples.size(); ++i) {
        const auto& y = sample_state(samples[i]);
        const double t = static_cast<double>(i + 1) * dt;
        out << t;
        for (auto member : {&State::p, &State::v, &State::q, &State::motion, &State::ppc, &State::qmean})
            for (double x : y.*member) out << ',' << x;
        if (cfg.cuff_protocol) {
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

void write_summary(const fs::path& path, const std::string& text) {
    std::ofstream out(path);
    out << text;
    out.close();
    if (!out) throw std::runtime_error("Cannot write " + path.u8string());
}

Json::Value diagnostics(const Config& cfg, const Result& r) {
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
    return report;
}

std::string summary(const Config& cfg, const Result& r, bool with_diagnostics,
                    const std::vector<std::string>& names) {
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
    if (r.beat_error > 0) data["beat_error_channel"] = names.at(1 + r.worst_channel);
    data["volume_initial_ml"] = r.volume_initial;
    data["volume_max_drift_ml"] = r.volume_max_drift;
    for (const auto& node : cfg.nodes)
        if (node.activation == Activation::pressure || node.qsource != 0) {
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
    if (with_diagnostics) data["diagnostics"] = diagnostics(cfg, r);
    Json::StreamWriterBuilder writer;
    writer["indentation"] = "  ";
    return Json::writeString(writer, data) + "\n";
}

} // namespace

OutputFiles::OutputFiles(const fs::path& input, const fs::path& directory, const Config& cfg)
    : cfg_(cfg), csv_(directory / input.filename().replace_extension(".csv")),
      json_(directory / input.filename().replace_extension(".json")), names_(columns(cfg)) {
    for (const auto& target : {csv_, json_}) {
        if (fs::exists(target) && fs::equivalent(input, target))
            throw std::invalid_argument("Output would overwrite the input. Use another --out DIR");
    }
    if (fs::exists(csv_) && fs::exists(json_) && fs::equivalent(csv_, json_))
        throw std::invalid_argument("CSV and JSON outputs refer to the same file");
}

std::string OutputFiles::write_periodic(const Result& result, bool with_diagnostics) const {
    auto text = summary(cfg_, result, with_diagnostics, names_);
    write_waveform(csv_, names_, cfg_, result.beat, result.dt);
    write_summary(json_, text);
    return text;
}

std::string OutputFiles::write_cuff(const TransientResult& result) const {
    if (result.samples.empty()) throw std::invalid_argument("Empty cuff waveform");
    const double duration = result.samples.back().time_s;
    const double dt = duration / static_cast<double>(result.samples.size());
    Json::Value data(Json::objectValue);
    data["mode"] = "cuff_transient";
    data["duration_s"] = duration;
    data["dt_s"] = dt;
    data["volume_max_residual_ml"] = result.volume_max_residual_ml;
    auto text = data.toStyledString();
    write_waveform(csv_, names_, cfg_, result.samples, dt);
    write_summary(json_, text);
    return text;
}

} // namespace eon::cardio::cli
