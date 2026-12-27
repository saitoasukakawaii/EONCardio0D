#pragma once

#include <eoncardio0d/core.hpp>
#include <filesystem>

namespace eon::cardio {

Config parse_config(const std::string& json);
Config parse_yaml(const std::string& yaml);
Config load_config(const std::filesystem::path& path);
// Standalone array with the same schema as the top-level boundaries field.
std::vector<PeriodicBoundary> load_boundaries(const std::filesystem::path& path);

} // namespace eon::cardio
