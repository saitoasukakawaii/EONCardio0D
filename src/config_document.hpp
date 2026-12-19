#pragma once

#include <functional>
#include <initializer_list>
#include <map>
#include <optional>
#include <string>
#include <vector>

namespace eon::cardio::detail {

// A plain YAML scalar such as 007 can be a name, a real or a count.
// Preserve each valid interpretation until the schema requests one.
struct Scalar {
    std::optional<std::string> text;
    std::optional<double> number;
    std::optional<int> integer;
};

struct Object {
    std::string location;
    std::map<std::string, Scalar, std::less<>> data;

    [[noreturn]] void fail(const std::string& reason) const;
    void fields(std::initializer_list<const char*> keys) const;
    bool has(const char* key) const { return data.count(key) != 0; }
    std::string text(const char* key) const;
    double number(const char* key) const;
    double optional(const char* key) const { return has(key) ? number(key) : 0.0; }
    int count(const char* key, int fallback, int minimum = 2) const;
};

// Only the top-level modules list introduces nesting.
struct ConfigDocument {
    Object top{"configuration", {}};
    std::vector<Object> modules;
};

ConfigDocument read_json(const std::string& json);
ConfigDocument read_yaml(const std::string& yaml);

} // namespace eon::cardio::detail
