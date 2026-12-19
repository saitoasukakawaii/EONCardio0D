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
        if (top && key == "modules") continue;
        const auto& v = map[key];
        auto& field = object.data[key];
        if (v.isString()) field.text = v.asString();
        if (v.isNumeric()) field.number = v.asDouble();
        // JsonCpp considers 2.0 convertible to int. Counts require integer syntax.
        if (v.type() != Json::realValue && v.isInt()) field.integer = v.asInt();
    }
}

Scalar yaml_scalar(const YAML::Node& v) {
    const auto& raw = v.Scalar();
    const auto& tag = v.Tag();
    Scalar field;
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

// Traverse a fixed number of levels, including for aliases to ancestor maps.
void yaml_object(const YAML::Node& map, Object& object, std::vector<Object>* modules = nullptr) {
    if (!map.IsMap()) object.fail("expected a YAML mapping");
    bool found_modules = false;
    for (const auto& pair : map) {
        if (!pair.first.IsScalar()) object.fail("expected a scalar key");
        const auto& key = pair.first.Scalar();
        const auto& v = pair.second;
        auto fail = [&](const std::string& reason) {
            object.fail("YAML line " + std::to_string(pair.first.Mark().line + 1) +
                        ", " + key + ": " + reason);
        };
        if (modules && key == "modules") {
            if (found_modules) fail("duplicate key");
            found_modules = true;
            if (!v.IsSequence()) fail("expected a sequence");
            for (const auto& entry : v) {
                Object module{module_location(modules->size()), {}};
                yaml_object(entry, module);
                modules->push_back(std::move(module));
            }
            continue;
        }
        if (!v.IsScalar()) fail("expected a scalar");
        if (!object.data.emplace(key, yaml_scalar(v)).second) fail("duplicate key");
    }
}

} // namespace

ConfigDocument read_json(const std::string& json) {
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
    ConfigDocument doc;
    json_object(root, doc.top, true);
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
    if (yaml.find('\0') != std::string::npos) throw std::invalid_argument("NUL in YAML");
    try {
        const auto docs = YAML::LoadAll(yaml);
        if (docs.size() != 1) throw std::invalid_argument("expected exactly one YAML document");
        ConfigDocument doc;
        yaml_object(docs.front(), doc.top, &doc.modules);
        return doc;
    } catch (const YAML::Exception& e) {
        throw std::invalid_argument(std::string("invalid YAML: ") + e.what());
    }
}

} // namespace detail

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

} // namespace eon::cardio
