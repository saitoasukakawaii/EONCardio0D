#include <eoncardio0d/cardio.hpp>
#include <json/json.h>
#include <yaml-cpp/yaml.h>

#include <charconv>
#include <cctype>

#include <algorithm>
#include <cmath>
#include <fstream>
#include <initializer_list>
#include <memory>
#include <sstream>
#include <stdexcept>
#include <utility>

namespace eon::cardio {
namespace {

// JsonCpp allows implicit conversions. Check the actual JSON types instead.
struct Object {
    const Json::Value& data;
    std::string location;

    [[noreturn]] void fail(const std::string& reason) const {
        throw std::invalid_argument(location + ": " + reason);
    }

    void fields(std::initializer_list<const char*> keys) const {
        if (!data.isObject()) fail("expected an object");
        for (const auto& key : data.getMemberNames()) {
            if (std::find(keys.begin(), keys.end(), key) == keys.end())
                fail("unknown field '" + key + "'");
        }
    }

    std::string text(const char* key) const {
        if (!data.isObject() || !data[key].isString())
            fail(std::string(key) + " must be a string");
        auto s = data[key].asString();
        if (s.empty() || s.find('\0') != std::string::npos)
            fail(std::string(key) + " must be nonempty without NUL characters");
        return s;
    }

    double number(const char* key) const {
        if (!data[key].isNumeric() || !std::isfinite(data[key].asDouble()))
            fail(std::string(key) + " must be a finite number");
        return data[key].asDouble();
    }

    double optional(const char* key) const {
        return data.isMember(key) ? number(key) : 0.0;
    }

    int count(const char* key, int fallback, int minimum = 2) const {
        if (!data.isMember(key)) return fallback;
        const auto& v = data[key];
        if (!v.isInt() || v.type() == Json::realValue || v.asInt() < minimum)
            fail(std::string(key) + " must be an integer >= " + std::to_string(minimum));
        return v.asInt();
    }
};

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
        m.fields({"type","name","from","to","heart","wall","depth","alpha",
                  "C1","C2","V1","V2","Ptm1","Ptm2","R1","Rm","R2"});
        add_coronary_layer(cfg, {name, m.text("from"), m.text("to"), m.text("heart"), m.text("wall"),
            m.number("depth"), m.number("alpha"), m.number("C1"), m.number("C2"),
            m.number("V1"), m.number("V2"), m.number("Ptm1"), m.number("Ptm2"),
            m.number("R1"), m.number("Rm"), m.number("R2")});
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
                          "start","rise","fall"});
                n.start = m.number("start");
                n.rise = m.number("rise");
                n.fall = m.number("fall");
                n.passive_amplitude = m.number("A");
                n.passive_exponent = m.number("B");
            } else if (activation == "cosine_exp") {
                m.fields({"type","name","activation","Ees","A","B","Pext","V0","Vinit",
                          "start","Tmax","transition","tau"});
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
    else if (type == "RL" || type == "Valve")
        m.fields({"type","name","from","to","R","L","K","Qinit"});
    else m.fail("unknown module type '" + type + "'");

    Branch b{name, m.text("from"), m.text("to"), m.number("R")};
    b.valve = type == "Valve";
    b.l = m.optional("L");
    if ((rcl || type == "RL") && b.l <= 0) m.fail("L must be positive");
    b.k = m.optional("K");
    b.qinit = m.optional("Qinit");
    cfg.branches.push_back(b);
}

// One schema for both encodings. Only the top-level modules sequence may
// introduce nesting. This also bounds alias traversal in YAML documents.
Json::Value yaml_map(const YAML::Node& map, bool top) {
    if (!map.IsMap()) throw std::invalid_argument("expected a YAML mapping");
    Json::Value result(Json::objectValue);
    for (const auto& pair : map) {
        if (!pair.first.IsScalar()) throw std::invalid_argument("expected a scalar key");
        const auto key = pair.first.Scalar();
        const auto& v = pair.second;
        auto fail = [&](const std::string& reason) {
            throw std::invalid_argument("YAML line " + std::to_string(pair.first.Mark().line+1)
                                        + ", " + key + ": " + reason);
        };
        if (result.isMember(key)) fail("duplicate key");
        if (top && key == "modules") {
            if (!v.IsSequence()) fail("expected a sequence");
            auto& modules = result[key] = Json::Value(Json::arrayValue);
            for (const auto& entry : v) modules.append(yaml_map(entry, false));
            continue;
        }
        if (!v.IsScalar()) fail("expected a scalar");
        const auto& raw = v.Scalar();
        if (key == "name" || key == "title" || key == "type" || key == "activation" ||
            key == "from" || key == "to" || key == "atrium" || key == "ventricle" ||
            key == "heart" || key == "wall" ||
            key == "la" || key == "lv" || key == "ra" || key == "rv" ||
            key == "integrator" || key == "cycle_norm" || key == "leaflet_contact") {
            result[key] = raw;
        } else if (v.Tag() == "!" || v.Tag() == "tag:yaml.org,2002:str") {
            fail("expected an unquoted number");
        } else if (key == "steps_per_cycle" || key == "max_cycles" || key == "min_cycles" || key == "stable_cycles") {
            int x = 0;
            const auto end = raw.data()+raw.size();
            const auto parsed = std::from_chars(raw.data(), end, x);
            if (parsed.ec != std::errc{} || parsed.ptr != end) fail("expected a decimal integer");
            result[key] = x;
        } else {
            const double x = v.as<double>();
            if (!std::isfinite(x)) fail("expected a finite number");
            result[key] = x;
        }
    }
    return result;
}

Config decode(const Json::Value& root) {
    const Object top{root, "configuration"};
    top.fields({"title","hr","steps_per_cycle","max_cycles","tol","modules","integrator","min_cycles","stable_cycles","cycle_norm","leaflet_contact"});
    Config cfg;
    if (root.isMember("title")) cfg.title = top.text("title");
    if (root.isMember("integrator")) {
        const auto method = top.text("integrator");
        if (method != "rk4" && method != "backward_euler") top.fail("unknown integrator");
        cfg.rk4 = method == "rk4";
    }
    if (root.isMember("leaflet_contact")) {
        const auto mode = top.text("leaflet_contact");
        if (mode != "bounded" && mode != "end_step") top.fail("unknown leaflet_contact");
        if (!cfg.rk4) top.fail("leaflet_contact requires rk4");
        cfg.bounded_leaflet = mode == "bounded";
    }
    if (root.isMember("cycle_norm")) {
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
    if (root.isMember("tol")) cfg.tol = top.number("tol");
    if (cfg.hr <= 0 || !(0 < cfg.tol && cfg.tol < 1))
        top.fail("require hr > 0 and 0 < tol < 1");
    const auto& modules = top.data["modules"];
    if (!modules.isArray() || modules.empty()) top.fail("modules must be a nonempty array");
    for (Json::ArrayIndex i = 0; i < modules.size(); ++i)
        expand(cfg, {modules[i], "modules[" + std::to_string(i) + "]"});
    return cfg;
}

} // namespace

Config parse_config(const std::string& json) {
    Json::CharReaderBuilder settings;
    Json::CharReaderBuilder::strictMode(&settings.settings_);
    settings["collectComments"] = false;
    settings["stackLimit"] = 32;
    std::unique_ptr<Json::CharReader> reader(settings.newCharReader());
    Json::Value root;
    Json::String error;
    if (json.find('\0') != std::string::npos ||
        !reader->parse(json.data(), json.data() + json.size(), &root, &error))
        throw std::invalid_argument("invalid JSON: " + error);

    return decode(root);
}

Config parse_yaml(const std::string& yaml) {
    if (yaml.find('\0') != std::string::npos) throw std::invalid_argument("NUL in YAML");
    try {
        const auto docs = YAML::LoadAll(yaml);
        if (docs.size() != 1) throw std::invalid_argument("expected exactly one YAML document");
        return decode(yaml_map(docs.front(), true));
    } catch (const YAML::Exception& e) {
        throw std::invalid_argument(std::string("invalid YAML: ") + e.what());
    }
}

Config load_config(const std::filesystem::path& path) {
    std::ifstream input(path, std::ios::binary);
    if (!input) throw std::runtime_error("cannot open " + path.u8string());
    std::ostringstream contents;
    contents << input.rdbuf();
    if (!contents || input.bad()) throw std::runtime_error("cannot read " + path.u8string());
    auto ext = path.extension().u8string();
    std::transform(ext.begin(), ext.end(), ext.begin(),
                   [](unsigned char c) { return static_cast<char>(std::tolower(c)); });
    try {
        if (ext == ".yaml" || ext == ".yml") return parse_yaml(contents.str());
        return parse_config(contents.str());
    } catch (const std::invalid_argument& e) {
        throw std::invalid_argument(path.u8string() + ": " + e.what());
    }
}

void replace_rcr_with_r(Config& cfg, const std::string& bed, const std::string& reservoir) {
    // Work on a copy so a failed replacement never mutates the caller's model.
    Config next = cfg;
    auto find = [](auto& list, const std::string& key) {
        auto match = [&](const auto& item) { return item.name == key; };
        if (std::count_if(list.begin(), list.end(), match) != 1)
            throw std::invalid_argument("expected exactly one '" + key + "'");
        return std::find_if(list.begin(), list.end(), match);
    };
    auto removed = find(next.nodes, bed);
    auto target = find(next.nodes, reservoir);
    auto in = find(next.branches, bed + ".in");
    auto out = find(next.branches, bed + ".out");
    auto plain_r = [](const Branch& b) {
        return b.r > 0 && b.l == 0 && b.k == 0 && b.qinit == 0 && !b.valve;
    };
    if (removed == target || removed->activation != Activation::passive ||
        target->activation == Activation::junction || target->activation == Activation::pressure ||
        target->activation == Activation::mynard ||
         !plain_r(*in) || !plain_r(*out) ||
        in->to != bed || out->from != bed || in->from == bed || out->to == bed ||
        in->from == out->to)
        throw std::invalid_argument("invalid RCR replacement for '" + bed + "'");
    for (auto it = next.branches.begin(); it != next.branches.end(); ++it) {
        if (it->name == bed || (it != in && it != out && (it->from == bed || it->to == bed)))
            throw std::invalid_argument("RCR branch conflict at '" + bed + "'");
    }
    target->vinit += removed->vinit;
    target->v0 += removed->v0;
    in->name = bed;
    in->to = out->to;
    in->r += out->r;
    if (!std::isfinite(in->r) || !std::isfinite(target->vinit) || !std::isfinite(target->v0))
        throw std::invalid_argument("RCR replacement overflow");
    next.nodes.erase(removed);
    next.branches.erase(out);
    cfg = std::move(next);
}

} // namespace eon::cardio
