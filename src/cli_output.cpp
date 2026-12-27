#include "cli_output.hpp"

#include <eoncardio0d/diagnostics.hpp>
#include <eoncardio0d/energy.hpp>
#include <eoncardio0d/pressure_volume.hpp>
#include <eoncardio0d/rcr.hpp>
#include <eoncardio0d/sampled_signal.hpp>
#include <eoncardio0d/transient.hpp>
#include <json/json.h>

#include <algorithm>
#include <fstream>
#include <iomanip>
#include <set>
#include <stdexcept>
#include <unordered_map>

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
    for (const auto& b : cfg.branches) if (b.stage_only_contact)
        names.push_back("Raw_" + flow_column(b));
    for (const auto& heart : cfg.hearts) names.push_back("Ppc_" + heart.name);
    if (cfg.time_course) names.front() = "time_s";
    if (cfg.rk4 || !cfg.boundaries.empty() || cfg.time_course)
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

// A writer owns a per-case directory on the destination filesystem. No
// target is opened for truncation while solving or serializing the pair.
bool existing_file(const fs::path& path) {
    const auto status = fs::symlink_status(path);
    if (status.type() == fs::file_type::not_found) return false;
    if (!fs::is_regular_file(status))
        throw std::invalid_argument("Expected a regular output file: " + path.u8string());
    return true;
}

class StagedOutput {
    const fs::path csv_, json_, stage_, wave_, report_, old_csv_, old_json_;
    std::ofstream out_;

public:
    StagedOutput(const fs::path& csv, const fs::path& json)
        : csv_(csv), json_(json), stage_(fs::path(csv) += ".writing"),
          wave_(stage_/"wave.csv"), report_(stage_/"summary.json"),
          old_csv_(stage_/"previous.csv"), old_json_(stage_/"previous.json") {
        if (csv_.has_parent_path()) fs::create_directories(csv_.parent_path());
        if (!fs::create_directory(stage_))
            throw std::runtime_error("Output staging directory already exists: " + stage_.u8string());
    }

    ~StagedOutput() {
        if (out_.is_open()) out_.close();
        std::error_code ec;
        fs::remove(wave_, ec);
        fs::remove(report_, ec);
        // Never remove unrecovered backups or a directory containing them.
        fs::remove(stage_, ec);
    }

    void header(const std::vector<std::string>& names) {
        out_.open(wave_);
        if (!out_) throw std::runtime_error("Cannot write " + wave_.u8string());
        for (std::size_t i = 0; i < names.size(); ++i) {
            if (i) out_ << ',';
            csv_header(out_, names[i]);
        }
        out_ << '\n' << std::setprecision(17);
    }

    void row(const Config& cfg, const State& y, double t) {
        out_ << t;
        for (auto member : {&State::p, &State::v, &State::q, &State::motion, &State::ppc, &State::qmean})
            for (double x : y.*member) out_ << ',' << x;
        if (cfg.cuff_protocol) {
            const double ml = cuff_displacement(cfg,y.v);
            const double p = cfg.cuff_protocol->pressure(t,ml);
            out_ << ',' << cfg.cuff_protocol->command(t) << ',' << p << ',' << ml;
            for (std::size_t j=0; j<cfg.nodes.size(); ++j) {
                const auto& n = cfg.nodes[j];
                if (n.cuff_wall) out_ << ',' << y.p[j]-n.pext-n.cuff_wall->transmission*p;
            }
        }
        out_ << '\n';
        if (!out_) throw std::runtime_error("Write failed for " + wave_.u8string());
    }

    void publish(const std::string& text) {
        out_.close();
        if (!out_) throw std::runtime_error("Write failed for " + wave_.u8string());
        std::ofstream report(report_);
        report << text;
        report.close();
        if (!report) throw std::runtime_error("Cannot write " + report_.u8string());

        // Each rename is atomic. Restore both files on ordinary I/O errors.
        // Crashes may leave the .writing directory for manual recovery.
        bool saved_csv = false, saved_json = false, installed_csv = false;
        try {
            if (existing_file(csv_)) { fs::rename(csv_, old_csv_); saved_csv = true; }
            if (existing_file(json_)) { fs::rename(json_, old_json_); saved_json = true; }
            fs::rename(wave_, csv_);
            installed_csv = true;
            fs::rename(report_, json_);
        } catch (...) {
            std::error_code a, b;
            if (saved_csv) fs::rename(old_csv_, csv_, a);
            else if (installed_csv) fs::remove(csv_, a);
            if (saved_json) fs::rename(old_json_, json_, b);
            if (a || b) throw std::runtime_error("Output rollback incomplete. Inspect " + stage_.u8string());
            throw;
        }
        if (saved_csv) fs::remove(old_csv_);
        if (saved_json) fs::remove(old_json_);
    }
};

Json::Value diagnostics(const Network& net, const Result& r) {
    const auto& cfg = net.config(); // validated, with normalized waveform endpoints
    Json::Value report(Json::objectValue), valves(Json::arrayValue), branches(Json::arrayValue);
    report["event_time_basis"]="last beat accepted samples; first interval not observable";
    report["opening_relative_tolerance"]=1e-6;
    report["transport_basis"] = cfg.rk4 ? "RK4 stage means" :
        (cfg.boundaries.empty() ? "backward Euler endpoint" : "backward Euler substep means");
    if (cfg.nodes.size() == 3 && cfg.branches.size() == 2) {
        if (const auto ref = periodic_rcr(net)) {
            auto& wk = report["rcr_periodicity"];
            wk["inlet"] = cfg.nodes[ref->inlet].name;
            wk["storage"] = cfg.nodes[ref->storage].name;
            wk["tau_s"] = ref->tau_s;
            wk["tau_over_period"] = ref->tau_s/ref->period_s;
            wk["asymptotic_to_cyclic_mean_ratio"] = ref->asymptotic_to_cyclic_ratio;
            wk["periodic_volume_at_zero_ml"] = ref->storage_volume_at_zero_ml;
            wk["periodic_inlet_mean_mmhg"] = ref->inlet_mean_mmhg;
            wk["periodic_inlet_endpoint_mmhg"] = ref->inlet_pressure_at_zero_mmhg;
            const double delta = r.beat.back().p.at(ref->inlet)-ref->inlet_pressure_at_zero_mmhg;
            const auto error = ref->cycle_error(r.cycles);
            wk["inlet_endpoint_abs_error_mmhg"] = std::abs(delta);
            wk["endpoint_transient_mmhg"] = error.endpoint_transient_mmhg;
            wk["endpoint_numerical_error_mmhg"] = delta-error.endpoint_transient_mmhg;
            wk["continuous_mean_gap_mmhg"] = error.mean_gap_mmhg;
            wk["continuous_mean_change_mmhg"] = error.mean_change_mmhg;
        }
    }
    std::unordered_map<std::string, Transport> targets;
    for (const auto& wave : cfg.boundaries) if (wave.kind == BoundaryKind::transfer) {
        diagnostic::SampledSignal signal;
        for (const auto& point : wave.samples) signal.append(point.time_s, point.value);
        const auto s = signal.summary();
        targets[wave.name] = {s.positive_integral, s.negative_integral, s.integral};
    }
    if (!targets.empty() && !cfg.rk4)
        report["transport_basis"] = "backward Euler substep means; exact linear transfers";
    for (std::size_t j=0;j<cfg.branches.size();++j) {
        const auto z=diagnostic::transport(r,j);
        Json::Value item;
        item["branch"]=cfg.branches[j].name;
        item["forward_ml"]=z.forward_ml;
        item["reverse_ml"]=z.reverse_ml;
        item["net_ml"]=z.net_ml;
        if (cfg.branches[j].prescribed_flow) {
            const auto& target = targets.at(cfg.branches[j].name);
            auto& input = item["prescribed"];
            input["forward_ml"] = target.forward_ml;
            input["reverse_ml"] = target.reverse_ml;
            input["net_ml"] = target.net_ml;
            item["net_error_ml"] = z.net_ml - target.net_ml;
        }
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

Json::Value pressure_volume_report(const Config& cfg, const Result& r) {
    Json::Value report(Json::objectValue), chambers(Json::arrayValue);
    report["basis"] = "intraluminal pressure; full beat including true start; signed -integral P dV";
    report["closure"] = r.converged ? "straight chord, reported separately" : "open, cycle limit reached";
    for (std::size_t i=0; i<cfg.nodes.size(); ++i) {
        const auto& node = cfg.nodes[i];
        if (node.activation == Activation::pressure || node.activation == Activation::junction ||
            node.activation == Activation::passive) continue;
        const auto pv = diagnostic::chamber_pressure_volume(cfg, r, i);
        Json::Value entry(Json::objectValue);
        entry["node"] = node.name;
        entry["start_pressure_mmhg"] = r.beat_start.p[i];
        entry["start_volume_ml"] = r.beat_start.v[i];
        entry["pressure_min_mmhg"] = pv.pressure_min_mmhg;
        entry["pressure_max_mmhg"] = pv.pressure_max_mmhg;
        entry["volume_min_ml"] = pv.volume_min_ml;
        entry["volume_max_ml"] = pv.volume_max_ml;
        entry["volume_min_time_s"] = static_cast<double>(pv.volume_min_step)*r.dt;
        entry["volume_max_time_s"] = static_cast<double>(pv.volume_max_step)*r.dt;
        entry["volume_span_ml"] = pv.volume_span_ml;
        entry["pressure_change_mmhg"] = pv.pressure_change_mmhg;
        entry["volume_change_ml"] = pv.volume_change_ml;
        entry["path_work_j"] = pv.path_work_j;
        if (pv.loop_work_j) {
            entry["loop_work_j"] = *pv.loop_work_j;
            entry["closure_correction_j"] = *pv.closure_correction_j;
        }
        if (pv.balance) {
            const auto& b = *pv.balance;
            auto& row = entry["two_port"];
            row["inlet"] = cfg.branches[b.inlet].name;
            row["outlet"] = cfg.branches[b.outlet].name;
            row["inlet_net_ml"] = b.inflow.net_ml;
            row["outlet_net_ml"] = b.outflow.net_ml;
            row["inlet_reverse_ml"] = b.inflow.reverse_ml;
            row["outlet_reverse_ml"] = b.outflow.reverse_ml;
            row["span_minus_net_ml"] = b.span_minus_net_ml;
            row["inlet_term_ml"] = b.inlet_term_ml;
            row["outlet_term_ml"] = b.outlet_term_ml;
            row["seam_ml"] = b.seam_ml;
            row["residual_ml"] = b.residual_ml;
        }
        chambers.append(entry);
    }
    report["chambers"] = chambers;
    return report;
}

Json::Value energy_report(const Config& cfg, const diagnostic::EnergyBalance& e) {
    Json::Value report(Json::objectValue);
    report["scope"] = "hydraulic network and diaphragms, excluding leaflet mechanics";
    report["interval"] = cfg.time_course ? "entire time course" : "last beat including start";
    report["quadrature"] = cfg.rk4 ? "rk4_stages" : "backward_euler_substeps";
    report["substeps"] = static_cast<Json::UInt64>(e.substeps);
    report["evaluations"] = static_cast<Json::UInt64>(e.evaluations);
    report["duration_s"] = e.duration_s;
    report["initial_j"] = e.initial_j;
    report["final_j"] = e.final_j;
    report["stored_change_j"] = e.stored_change_j;
    report["integrated_storage_rate_j"] = e.integrated_storage_rate_j;
    report["active_j"] = e.active_j;
    report["external_j"] = e.external_j;
    report["port_j"] = e.port_j;
    report["transfer_j"] = e.transfer_j;
    report["tissue_j"] = e.tissue_j;
    report["input_j"] = e.input_j;
    report["viscous_loss_j"] = e.viscous_loss_j;
    report["hydraulic_loss_j"] = e.hydraulic_loss_j;
    report["damping_loss_j"] = e.damping_loss_j;
    report["loss_j"] = e.loss_j;
    report["interface_j"] = e.interface_j;
    report["be_damping_j"] = e.be_damping_j;
    report["be_transfer_correction_j"] = e.be_transfer_correction_j;
    report["balance_error_j"] = e.balance_error_j;
    report["accounted_error_j"] = e.accounted_error_j;
    report["max_stage_error_w"] = e.max_stage_error_w;
    report["max_cumulative_error_j"] = e.max_cumulative_error_j;
    report["nodes"] = Json::arrayValue;
    for (std::size_t i = 0; i < e.nodes.size(); ++i) {
        const auto& x = e.nodes[i];
        Json::Value item(Json::objectValue);
        item["node"] = cfg.nodes[i].name;
        item["initial_j"] = x.initial_j;
        item["final_j"] = x.final_j;
        item["active_j"] = x.active_j;
        item["external_j"] = x.external_j;
        item["port_j"] = x.port_j;
        item["viscous_loss_j"] = x.viscous_loss_j;
        report["nodes"].append(item);
    }
    report["branches"] = Json::arrayValue;
    for (std::size_t i = 0; i < e.branches.size(); ++i) {
        const auto& x = e.branches[i];
        Json::Value item(Json::objectValue);
        item["branch"] = cfg.branches[i].name;
        item["initial_j"] = x.initial_j;
        item["final_j"] = x.final_j;
        item["transfer_j"] = x.transfer_j;
        item["hydraulic_loss_j"] = x.hydraulic_loss_j;
        report["branches"].append(item);
    }
    report["diaphragms"] = Json::arrayValue;
    for (std::size_t i = 0; i < e.diaphragms.size(); ++i) {
        const auto& x = e.diaphragms[i];
        Json::Value item(Json::objectValue);
        item["diaphragm"] = cfg.diaphragms[i].name;
        item["initial_j"] = x.initial_j;
        item["final_j"] = x.final_j;
        item["tissue_j"] = x.tissue_j;
        item["damping_loss_j"] = x.damping_loss_j;
        item["fluid_sweep_j"] = x.fluid_sweep_j;
        item["pressure_force_j"] = x.pressure_force_j;
        report["diaphragms"].append(item);
    }
    return report;
}

std::string summary(const Config& cfg, const Result& r, bool with_diagnostics, bool with_pv_work,
                    bool with_energy, bool periodic_init, const std::vector<std::string>& names) {
    Json::Value data(Json::objectValue);
    data["integrator"] = cfg.rk4 ? "rk4" : "backward_euler";
    if (cfg.rk4_substeps > 1) data["rk4_substeps"] = cfg.rk4_substeps;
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
    if (periodic_init) data["rcr_periodic_initialization"] = true;
    data["volume_max_drift_ml"] = r.volume_max_drift;
    for (const auto& wave : cfg.boundaries)
        if (wave.kind == BoundaryKind::flow || wave.kind == BoundaryKind::injection)
            data["boundary_net_ml"] = r.boundary_net_ml;
    for (const auto& node : cfg.nodes)
        if (node.activation == Activation::pressure || node.qsource != 0) {
            data["boundary_net_ml"] = r.boundary_net_ml;
            break;
        }

    const double n = static_cast<double>(r.beat.size());
    for (std::size_t i = 0; i < cfg.branches.size(); ++i) {
        if (cfg.branches[i].prescribed_flow) continue; // never interpret a source as a valve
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
    if (with_diagnostics) data["diagnostics"] = diagnostics(Network(cfg), r);
    if (with_pv_work) data["pressure_volume"] = pressure_volume_report(cfg, r);
    if (with_energy) data["energy"] = energy_report(cfg, diagnostic::energy_balance(cfg, r));
    Json::StreamWriterBuilder writer;
    writer["indentation"] = "  ";
    return Json::writeString(writer, data) + "\n";
}

void prescribed_inputs(Json::Value& data, const Config& cfg, const TransientSummary& summary) {
    for (const auto& v : summary.prescribed) {
        const auto& wave = cfg.boundaries.at(v.boundary);
        Json::Value item(Json::objectValue);
        item["name"] = wave.name;
        item["kind"] = wave.kind == BoundaryKind::transfer ? "transfer" :
                       (wave.kind == BoundaryKind::flow ? "flow" : "injection");
        item["requested_positive_ml"] = v.positive_ml;
        item["requested_negative_ml"] = v.negative_ml;
        item["requested_net_ml"] = v.requested_ml;
        item["applied_net_ml"] = v.applied_ml;
        data["absolute_inputs"].append(item);
    }
}

} // namespace

OutputFiles::OutputFiles(const fs::path& input, const fs::path& directory, const Config& cfg,
                         const fs::path& waves, bool periodic_init)
    : cfg_(cfg), csv_(directory / input.filename().replace_extension(".csv")),
      json_(directory / input.filename().replace_extension(".json")), names_(columns(cfg)),
      periodic_init_(periodic_init) {
    for (const auto& target : {csv_, json_}) {
        if (existing_file(target) &&
            (fs::equivalent(input, target) || (!waves.empty() && fs::equivalent(waves, target))))
            throw std::invalid_argument("Output would overwrite the input. Use another --out DIR");
    }
    if (fs::exists(csv_) && fs::exists(json_) && fs::equivalent(csv_, json_))
        throw std::invalid_argument("CSV and JSON outputs refer to the same file");
}

std::string OutputFiles::write_periodic(const Result& result, bool with_diagnostics, bool with_pv_work,
                                        bool with_energy) const {
    auto text = summary(cfg_, result, with_diagnostics, with_pv_work, with_energy, periodic_init_, names_);
    StagedOutput output(csv_, json_);
    output.header(names_);
    for (std::size_t i = 0; i < result.beat.size(); ++i)
        output.row(cfg_, result.beat[i], static_cast<double>(i+1)*result.dt);
    output.publish(text);
    return text;
}

std::string OutputFiles::run_time_course(bool with_energy) const {
    const auto& protocol = cfg_.time_course.value();
    StagedOutput output(csv_, json_);
    output.header(names_);
    const auto result = stream_time_course(cfg_, [&](const auto& sample) {
        output.row(cfg_, sample.state, sample.time_s);
    });
    Json::Value data(Json::objectValue);
    data["mode"] = "time_course";
    data["integrator"] = cfg_.rk4 ? "rk4" : "backward_euler";
    if (cfg_.rk4_substeps > 1) data["rk4_substeps"] = cfg_.rk4_substeps;
    data["duration_s"] = protocol.duration_s;
    data["dt_s"] = protocol.duration_s/protocol.total_steps;
    data["total_steps"] = protocol.total_steps;
    data["sample_every"] = protocol.sample_every;
    data["first_sample"] = protocol.first_sample;
    data["samples"] = static_cast<Json::UInt64>(result.output_samples);
    data["last_sample_s"] = result.last_sample_s;
    data["volume_initial_ml"] = result.integration.volume_initial_ml;
    data["volume_max_residual_ml"] = result.integration.volume_max_residual_ml;
    data["boundary_net_ml"] = result.integration.last.external_net_ml;
    prescribed_inputs(data, cfg_, result.integration);
    if (with_energy) data["energy"] = energy_report(cfg_, diagnostic::energy_balance(cfg_, result));
    auto text = data.toStyledString();
    output.publish(text);
    return text;
}

std::string OutputFiles::run_cuff(double duration, std::size_t steps) const {
    const double dt = duration / static_cast<double>(steps);
    StagedOutput output(csv_, json_);
    output.header(names_);
    std::size_t index = 0;
    const auto result = stream_transient(cfg_, {{duration, steps, {}}}, [&](const TransientSample& sample) {
        // Retain the original uniform CLI grid and its rounding convention.
        output.row(cfg_, sample.state, static_cast<double>(++index)*dt);
    });
    Json::Value data(Json::objectValue);
    data["mode"] = "cuff_transient";
    data["duration_s"] = duration;
    data["dt_s"] = dt;
    data["volume_max_residual_ml"] = result.volume_max_residual_ml;
    if (!cfg_.boundaries.empty()) data["boundary_net_ml"] = result.last.external_net_ml;
    prescribed_inputs(data, cfg_, result);
    auto text = data.toStyledString();
    output.publish(text);
    return text;
}

} // namespace eon::cardio::cli
