#pragma once

#include <eoncardio0d/core.hpp>
#include <filesystem>

namespace eon::cardio {

Config parse_config(const std::string& json);
Config parse_yaml(const std::string& yaml);
Config load_config(const std::filesystem::path& path);

} // namespace eon::cardio
