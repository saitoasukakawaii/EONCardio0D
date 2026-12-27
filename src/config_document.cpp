#include "config_document.hpp"

#include <eoncardio0d/cardio.hpp>
#include <json/json.h>
#include <yaml-cpp/yaml.h>

#include <algorithm>
#include <cctype>
#include <charconv>
#include <cmath>
#include <fstream>
#include <memory>
#include <sstream>
#include <stdexcept>
#include <utility>

namespace eon::cardio {
namespace detail {

[[noreturn]] void Object::fail(const std::string& reason) const {
    throw std::invalid_argument(location + ": " + reason);
}

void Object::fields(std::initializer_list<const char*> keys) const {
    for (const auto& item : data)
        if (std::find(keys.begin(), keys.end(), item.first) == keys.end())
            fail("unknown field '" + item.first + "'");
}

std::string Object::text(const char* key) const {
    const auto it = data.find(key);
    if (it == data.end() || !it->second.text)
        fail(std::string(key) + " must be a string");
    const auto& s = *it->second.text;
    if (s.empty() || s.find('\0') != std::string::npos)
        fail(std::string(key) + " must be nonempty without NUL characters");
    return s;
}

double Object::number(const char* key) const {
    const auto it = data.find(key);
    if (it == data.end() || !it->second.number || !std::isfinite(*it->second.number))
        fail(std::string(key) + " must be a finite number");
    return *it->second.number;
}

int Object::count(const char* key, int fallback, int minimum) const {
    const auto it = data.find(key);
    if (it == data.end()) return fallback;
    const auto& x = it->second.integer;
    if (!x || *x < minimum)
        fail(std::string(key) + " must be an integer >= " + std::to_string(minimum));
    return *x;
}

namespace {

std::string module_location(std::size_t i) {
    return "modules[" + std::to_string(i) + "]";
}

void json_object(const Json::Value& map, Object& object, bool top) {
    if (!map.isObject()) object.fail("expected an object");
    for (const auto& key : map.getMemberNames()) {
        if (top && (key == "modules" || key == "boundaries")) continue;
        const auto& v = map[key];
        auto& field = object.data[key];
        if (!top && key == "harmonics") {
            if (!v.isArray() || v.empty() || v.size()>64)
                object.fail("harmonics requires 1 to 64 coefficient pairs");
            for (const auto& pair : v) {
                if (!pair.isArray() || pair.size()!=2 || !pair[0].isNumeric() || !pair[1].isNumeric())
                    object.fail("harmonics requires numeric [cosine, sine] pairs");
                field.harmonics.push_back({pair[0].asDouble(),pair[1].asDouble()});
            }
            continue;
        }
        if (v.isString()) field.text = v.asString();
        if (v.isNumeric()) field.number = v.asDouble();
        // JsonCpp considers 2.0 convertible to int. Counts require integer syntax.
        if (v.type() != Json::realValue && v.isInt()) field.integer = v.asInt();
    }
}

Field yaml_scalar(const YAML::Node& v) {
    const auto& raw = v.Scalar();
    const auto& tag = v.Tag();
    Field field;
    const bool plain = tag == "?";
    const bool integer = tag == "tag:yaml.org,2002:int";
    if (plain || tag == "!" || tag == "tag:yaml.org,2002:str") field.text = raw;
    if (plain || integer) {
        int x = 0;
        const auto end = raw.data() + raw.size();
        const bool explicit_plus = integer && !raw.empty() && raw.front() == '+';
        const auto parsed = std::from_chars(raw.data() + explicit_plus, end, x);
        if (parsed.ec == std::errc{} && parsed.ptr == end) field.integer = x;
        // An explicit !!int must not make a fraction usable as a real.
        if (integer && parsed.ptr != end) return field;
    }
    if (plain || integer || tag == "tag:yaml.org,2002:float") {
        double x = 0;
        if (YAML::convert<double>::decode(v, x)) field.number = x;
    }
    return field;
}

BoundaryObject boundary_object(std::size_t i) {
    return {{"boundaries[" + std::to_string(i) + "]", {}}, {}};
}

std::vector<BoundaryObject> json_boundaries(const Json::Value& list) {
    if (!list.isArray()) throw std::invalid_argument("boundaries must be an array");
    std::vector<BoundaryObject> entries;
    for (const auto& item : list) {
        auto entry = boundary_object(entries.size());
        json_object(item, entry.fields, false);
        const auto& points = item["samples"];
        if (!points.isArray() || points.size() < 2 || points.size() > 20001)
            entry.fields.fail("expected 2 to 20001 samples");
        for (const auto& p : points) {
            if (!p.isArray() || p.size() != 2 || !p[0].isNumeric() || !p[1].isNumeric())
                entry.fields.fail("expected numeric [time_s, value]");
            entry.samples.push_back({p[0].asDouble(), p[1].asDouble()});
        }
        entries.push_back(std::move(entry));
    }
    return entries;
}

std::vector<BoundaryObject> yaml_boundaries(const YAML::Node& list) {
    if (!list.IsSequence()) throw std::invalid_argument("boundaries must be a sequence");
    std::vector<BoundaryObject> entries;
    for (const auto& item : list) {
        auto entry = boundary_object(entries.size());
        auto& fields = entry.fields;
        if (!item.IsMap()) fields.fail("expected a mapping");
        for (const auto& pair : item) {
            if (!pair.first.IsScalar()) fields.fail("expected a scalar key");
            const auto& key = pair.first.Scalar();
            const auto& v = pair.second;
            if (fields.has(key.c_str())) fields.fail("duplicate key " + key);
            if (key != "samples") {
                if (!v.IsScalar()) fields.fail("expected a scalar " + key);
                fields.data.emplace(key, yaml_scalar(v));
                continue;
            }
            fields.data.emplace(key, Field{});
            if (!v.IsSequence() || v.size() < 2 || v.size() > 20001)
                fields.fail("expected 2 to 20001 samples");
            for (const auto& p : v) {
                if (!p.IsSequence() || p.size() != 2 || !p[0].IsScalar() || !p[1].IsScalar())
                    fields.fail("expected [time_s, value]");
                const auto time = yaml_scalar(p[0]).number, value = yaml_scalar(p[1]).number;
                if (!time || !value || !std::isfinite(*time) || !std::isfinite(*value))
                    fields.fail("expected finite numeric [time_s, value]");
                entry.samples.push_back({*time, *value});
            }
        }
        if (!fields.has("samples")) fields.fail("missing samples");
        entries.push_back(std::move(entry));
    }
    return entries;
}

// Traverse a fixed number of levels, including for aliases to ancestor maps.
void yaml_object(const YAML::Node& map, Object& object, ConfigDocument* doc = nullptr) {
    if (!map.IsMap()) object.fail("expected a YAML mapping");
    bool found_modules = false, found_boundaries = false;
    for (const auto& pair : map) {
        if (!pair.first.IsScalar()) object.fail("expected a scalar key");
        const auto& key = pair.first.Scalar();
        const auto& v = pair.second;
        auto fail = [&](const std::string& reason) {
            object.fail("YAML line " + std::to_string(pair.first.Mark().line + 1) +
                        ", " + key + ": " + reason);
        };
        if (doc && key == "boundaries") {
            if (found_boundaries) fail("duplicate key");
            found_boundaries = true;
            doc->boundaries = yaml_boundaries(v);
            continue;
        }
        if (doc && key == "modules") {
            if (found_modules) fail("duplicate key");
            found_modules = true;
            if (!v.IsSequence()) fail("expected a sequence");
            for (const auto& entry : v) {
                Object module{module_location(doc->modules.size()), {}};
                yaml_object(entry, module);
                doc->modules.push_back(std::move(module));
            }
            continue;
        }
        if (!doc && key == "harmonics") {
            if (!v.IsSequence() || v.size()==0 || v.size()>64)
                fail("expected 1 to 64 coefficient pairs");
            Field field;
            for (const auto& p : v) {
                if (!p.IsSequence() || p.size()!=2 || !p[0].IsScalar() || !p[1].IsScalar())
                    fail("expected [cosine, sine] pairs");
                const auto cosine=yaml_scalar(p[0]).number, sine=yaml_scalar(p[1]).number;
                if (!cosine || !sine || !std::isfinite(*cosine) || !std::isfinite(*sine))
                    fail("expected finite numeric Fourier coefficients");
                field.harmonics.push_back({*cosine,*sine});
            }
            if (!object.data.emplace(key,std::move(field)).second) fail("duplicate key");
            continue;
        }
        if (!v.IsScalar()) fail("expected a scalar");
        if (!object.data.emplace(key, yaml_scalar(v)).second) fail("duplicate key");
    }
}

Json::Value json_root(const std::string& json) {
    if (json.find('\0') != std::string::npos) throw std::invalid_argument("NUL in JSON");
    Json::CharReaderBuilder settings;
    Json::CharReaderBuilder::strictMode(&settings.settings_);
    settings["collectComments"] = false;
    settings["stackLimit"] = 32;
    std::unique_ptr<Json::CharReader> reader(settings.newCharReader());
    Json::Value root;
    Json::String error;
    try {
        if (!reader->parse(json.data(), json.data() + json.size(), &root, &error))
            throw std::invalid_argument("invalid JSON: " + error);
    } catch (const Json::Exception& e) {
        throw std::invalid_argument(std::string("invalid JSON: ") + e.what());
    }
    return root;
}

YAML::Node yaml_root(const std::string& yaml) {
    if (yaml.find('\0') != std::string::npos) throw std::invalid_argument("NUL in YAML");
    const auto docs = YAML::LoadAll(yaml);
    if (docs.size() != 1) throw std::invalid_argument("expected exactly one YAML document");
    return docs.front();
}

} // namespace

ConfigDocument read_json(const std::string& json) {
    const auto root = json_root(json);
    ConfigDocument doc;
    json_object(root, doc.top, true);
    if (root.isMember("boundaries")) doc.boundaries = json_boundaries(root["boundaries"]);
    const auto& modules = root["modules"];
    if (!modules.isArray()) doc.top.fail("modules must be an array");
    for (const auto& entry : modules) {
        Object module{module_location(doc.modules.size()), {}};
        json_object(entry, module, false);
        doc.modules.push_back(std::move(module));
    }
    return doc;
}

ConfigDocument read_yaml(const std::string& yaml) {
    try {
        ConfigDocument doc;
        yaml_object(yaml_root(yaml), doc.top, &doc);
        return doc;
    } catch (const YAML::Exception& e) {
        throw std::invalid_argument(std::string("invalid YAML: ") + e.what());
    }
}

} // namespace detail

namespace {
template<class Decode>
auto read_file(const std::filesystem::path& path, Decode decode) {
    std::ifstream input(path, std::ios::binary);
    if (!input) throw std::runtime_error("cannot open " + path.u8string());
    std::ostringstream contents;
    contents << input.rdbuf();
    if (!contents || input.bad()) throw std::runtime_error("cannot read " + path.u8string());
    auto ext = path.extension().u8string();
    std::transform(ext.begin(), ext.end(), ext.begin(),
                   [](unsigned char c) { return static_cast<char>(std::tolower(c)); });
    try {
        return decode(contents.str(), ext == ".yaml" || ext == ".yml");
    } catch (const YAML::Exception& e) {
        throw std::invalid_argument(path.u8string() + ": invalid YAML: " + e.what());
    } catch (const std::invalid_argument& e) {
        throw std::invalid_argument(path.u8string() + ": " + e.what());
    }
}
} // namespace

Config load_config(const std::filesystem::path& path) {
    return read_file(path, [](const std::string& text, bool yaml) {
        return yaml ? parse_yaml(text) : parse_config(text);
    });
}

std::vector<PeriodicBoundary> load_boundaries(const std::filesystem::path& path) {
    return read_file(path, [](const std::string& text, bool yaml) {
        return detail::decode_boundaries(yaml ? detail::yaml_boundaries(detail::yaml_root(text))
                                              : detail::json_boundaries(detail::json_root(text)));
    });
}

} // namespace eon::cardio
