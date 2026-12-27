cmake_minimum_required(VERSION 3.16)
project(EONCardio0D VERSION 0.1.0 LANGUAGES CXX)
include(CTest)

option(EON_CORE_ONLY "Build only the C++ solver, without file parsers or CLI" OFF)
option(EON_FETCH_DEPS "Build the pinned static yaml-cpp and JsonCpp sources" ${WIN32})
option(EON_WINDOWS_APP "Compile the self-contained x64 Windows GUI and ZIP target" OFF)
option(EON_GUI_TESTS "Include the Python GUI service in CTest" OFF)

if(MSVC)
  # Keep MSVC from contracting floating-point expressions across RK stages.
  add_compile_options(/utf-8 /fp:strict)
  add_compile_definitions(NOMINMAX)
  if(EON_FETCH_DEPS AND NOT EON_CORE_ONLY)
    # Keep the CLI portable and link every target against the same runtime.
    set(CMAKE_MSVC_RUNTIME_LIBRARY "MultiThreaded$<$<CONFIG:Debug>:Debug>")
  endif()
endif()

# Compile once and put the same objects in both archives. Existing users
# link libeoncardio0d.a directly, so the full archive must stay self-contained.
add_library(eoncardio0d_objects OBJECT
  src/model.cpp src/replacement.cpp src/network.cpp src/mynard.cpp
  src/coronary.cpp src/rk4.cpp src/simulation.cpp src/rcr.cpp src/energy.cpp)
target_compile_features(eoncardio0d_objects PRIVATE cxx_std_17)
target_include_directories(eoncardio0d_objects PRIVATE include)
add_library(eoncardio0d_core STATIC $<TARGET_OBJECTS:eoncardio0d_objects>)
add_library(EON::Core ALIAS eoncardio0d_core)
target_compile_features(eoncardio0d_core PUBLIC cxx_std_17)
target_include_directories(eoncardio0d_core PUBLIC include)

add_executable(compose_cardio examples/compose.cpp)
target_link_libraries(compose_cardio PRIVATE EON::Core)
add_executable(eon-trace tools/trace_diagnostics.cpp)
target_link_libraries(eon-trace PRIVATE EON::Core)
add_executable(benchmark_networks EXCLUDE_FROM_ALL tools/benchmark_networks.cpp)
target_link_libraries(benchmark_networks PRIVATE EON::Core)
add_executable(eon-kung2014 EXCLUDE_FROM_ALL validation/literature-refresh/kung2014/closed.cpp)
target_link_libraries(eon-kung2014 PRIVATE EON::Core)
add_executable(eon-zenker2007 EXCLUDE_FROM_ALL validation/literature-refresh/zenker2007/forward.cpp)
target_compile_features(eon-zenker2007 PRIVATE cxx_std_17)
target_include_directories(eon-zenker2007 PRIVATE experimental/zencur-meanloop)
set(CURCIO_STUDY validation/literature-refresh/curcio2020)
add_executable(eon-curcio2020 EXCLUDE_FROM_ALL ${CURCIO_STUDY}/forward.cpp)
target_compile_features(eon-curcio2020 PRIVATE cxx_std_17)
target_include_directories(eon-curcio2020 PRIVATE experimental/zencur-meanloop)
add_executable(eon-tlalka2026 EXCLUDE_FROM_ALL validation/literature-refresh/tlalka2026/forward.cpp)
target_compile_features(eon-tlalka2026 PRIVATE cxx_std_17)
target_include_directories(eon-tlalka2026 PRIVATE experimental/tlalka-baroreflex)
set(ROSALIA_STUDY validation/literature-refresh/rosalia2021)
add_executable(eon-rosalia2021 EXCLUDE_FROM_ALL ${ROSALIA_STUDY}/forward.cpp)
target_link_libraries(eon-rosalia2021 PRIVATE EON::Core)
if(BUILD_TESTING)
  add_executable(test_tlalka tests/test_tlalka.cpp)
  target_link_libraries(test_tlalka PRIVATE EON::Core)
  target_include_directories(test_tlalka PRIVATE experimental/tlalka-baroreflex)
  add_test(NAME cardio_tlalka COMMAND test_tlalka)
  add_executable(test_meanloop tests/test_meanloop.cpp)
  target_compile_features(test_meanloop PRIVATE cxx_std_17)
  target_include_directories(test_meanloop PRIVATE experimental/zencur-meanloop)
  add_test(NAME cardio_meanloop COMMAND test_meanloop)
  add_executable(test_curcio tests/test_curcio.cpp)
  target_compile_features(test_curcio PRIVATE cxx_std_17)
  target_include_directories(test_curcio PRIVATE experimental/zencur-meanloop ${CURCIO_STUDY})
  add_test(NAME cardio_curcio COMMAND test_curcio)
  add_test(NAME cardio_composition COMMAND compose_cardio)
  foreach(test IN ITEMS model diagnostics transient boundaries tree pressure_law hydraulic energy)
    add_executable(test_${test} tests/test_${test}.cpp)
    target_link_libraries(test_${test} PRIVATE EON::Core)
    add_test(NAME cardio_${test} COMMAND test_${test})
  endforeach()
endif()
if(EON_CORE_ONLY)
  return()
endif()

if(EON_FETCH_DEPS)
  include(cmake/Dependencies.cmake)
else()
  find_package(yaml-cpp CONFIG REQUIRED)
  if(TARGET yaml-cpp::yaml-cpp)
    set(YAML_TARGET yaml-cpp::yaml-cpp)
  else()
    set(YAML_TARGET yaml-cpp)
  endif()

  find_package(jsoncpp CONFIG QUIET)
  if(TARGET JsonCpp::JsonCpp)
    set(JSON_TARGET JsonCpp::JsonCpp)
  elseif(TARGET jsoncpp_lib)
    set(JSON_TARGET jsoncpp_lib)
  elseif(TARGET jsoncpp_static)
    set(JSON_TARGET jsoncpp_static)
  else()
    find_package(PkgConfig REQUIRED)
    pkg_check_modules(JSONCPP REQUIRED IMPORTED_TARGET jsoncpp)
    set(JSON_TARGET PkgConfig::JSONCPP)
  endif()
endif()

add_library(eoncardio0d STATIC src/config.cpp src/config_document.cpp $<TARGET_OBJECTS:eoncardio0d_objects>)
add_library(EON::Cardio0D ALIAS eoncardio0d)
target_compile_features(eoncardio0d PUBLIC cxx_std_17)
target_include_directories(eoncardio0d PUBLIC include)
target_link_libraries(eoncardio0d PRIVATE ${JSON_TARGET} ${YAML_TARGET})

add_executable(eon-cardio0d src/main.cpp src/cli_output.cpp)
target_link_libraries(eon-cardio0d PRIVATE EON::Cardio0D ${JSON_TARGET})
add_executable(benchmark_solver EXCLUDE_FROM_ALL tools/benchmark_solver.cpp)
target_link_libraries(benchmark_solver PRIVATE EON::Cardio0D)
set(EON_SPDLOG_SOURCE_DIR "" CACHE PATH "Optional spdlog checkout for native GUI run diagnostics")
if(EON_SPDLOG_SOURCE_DIR)
  target_include_directories(eon-cardio0d SYSTEM PRIVATE "${EON_SPDLOG_SOURCE_DIR}/include")
  target_compile_definitions(eon-cardio0d PRIVATE EON_HAS_SPDLOG=1)
  configure_file("${EON_SPDLOG_SOURCE_DIR}/LICENSE" "${CMAKE_CURRENT_BINARY_DIR}/licenses/spdlog.txt" COPYONLY)
endif()

if(BUILD_TESTING)
  add_executable(test_cardio tests/test_cardio.cpp)
  target_link_libraries(test_cardio PRIVATE EON::Cardio0D)
  add_test(NAME cardio_unit COMMAND test_cardio "${CMAKE_CURRENT_SOURCE_DIR}/examples")
  add_executable(test_config tests/test_config.cpp)
  target_link_libraries(test_config PRIVATE EON::Cardio0D)
  add_test(NAME cardio_config COMMAND test_config)
  add_executable(test_cuff tests/test_cuff.cpp)
  target_link_libraries(test_cuff PRIVATE EON::Cardio0D)
  add_test(NAME cardio_cuff COMMAND test_cuff "${CMAKE_CURRENT_SOURCE_DIR}/examples/cuff")
  add_test(NAME cli_cuff COMMAND eon-cardio0d "${CMAKE_CURRENT_SOURCE_DIR}/examples/cuff/cuff_wrist.yaml" --out cuff_run)
endif()

# Standalone examples with model-specific constitutive laws.
add_executable(eon-mynard2012 validation/replay/mynard2012/replay.cpp)
target_link_libraries(eon-mynard2012 PRIVATE EON::Cardio0D)
add_executable(eon-valves2012 validation/replay/mynard-diagnosis/replay.cpp)
target_link_libraries(eon-valves2012 PRIVATE EON::Cardio0D)
add_executable(eon-bjordalsbakke validation/replay/forward-expansion/forward.cpp)
target_link_libraries(eon-bjordalsbakke PRIVATE EON::Cardio0D)
add_executable(eon-smith2004 validation/replay/disease/smith.cpp)
target_link_libraries(eon-smith2004 PRIVATE EON::Cardio0D)
add_executable(eon-tonini2025 validation/replay/inverse/forward.cpp)
target_link_libraries(eon-tonini2025 PRIVATE EON::Cardio0D ${YAML_TARGET})
if(BUILD_TESTING)
  foreach(example IN ITEMS mixed mixed_r liang_biv liang_fontan)
    add_test(NAME cli_${example} COMMAND eon-cardio0d
             "${CMAKE_CURRENT_SOURCE_DIR}/examples/${example}.yaml"
             --out "${CMAKE_CURRENT_BINARY_DIR}/test_results")
  endforeach()
endif()

if(MINGW)
  if(EON_FETCH_DEPS)
    foreach(target IN ITEMS eon-cardio0d eon-trace compose_cardio test_cardio eon-smith2004 eon-tonini2025 eon-mynard2012 eon-valves2012 eon-bjordalsbakke)
      if(TARGET ${target})
        target_link_options(${target} PRIVATE -static)
      endif()
    endforeach()
  endif()
  target_link_options(eon-cardio0d PRIVATE -municode)
  if(BUILD_TESTING)
    target_link_options(test_cardio PRIVATE -municode)
    target_link_options(test_cuff PRIVATE -municode)
  endif()
endif()

# The transient study uses the production JSON loader as well as the solver.
set(THIEL_STUDY validation/literature-refresh/thiel2026)
add_executable(eon-thiel2026 EXCLUDE_FROM_ALL ${THIEL_STUDY}/forward.cpp)
target_link_libraries(eon-thiel2026 PRIVATE EON::Cardio0D)
if(MINGW AND EON_FETCH_DEPS)
  target_link_options(eon-thiel2026 PRIVATE -static)
endif()

# Multi-configuration builds put the executable in Debug/ or Release/.
# Pass the actual target path instead of guessing the active configuration.
if(EON_GUI_TESTS)
  find_package(Python3 REQUIRED COMPONENTS Interpreter)
else()
  find_package(Python3 QUIET COMPONENTS Interpreter)
endif()
if(BUILD_TESTING AND Python3_Interpreter_FOUND AND NOT CMAKE_CROSSCOMPILING)
  add_dependencies(test_config eon-thiel2026)
  add_test(NAME cardio_thiel_archive COMMAND "${Python3_EXECUTABLE}" -B
    "${CMAKE_CURRENT_SOURCE_DIR}/${THIEL_STUDY}/audit_thiel.py"
    --exe "$<TARGET_FILE:eon-cardio0d>" --study "$<TARGET_FILE:eon-thiel2026>")
  add_test(NAME cli_trace COMMAND "${Python3_EXECUTABLE}" -B
    "${CMAKE_CURRENT_SOURCE_DIR}/tests/test_trace.py" "$<TARGET_FILE:eon-trace>")
  add_test(NAME cli_energy_sources COMMAND "${Python3_EXECUTABLE}" -B
    "${CMAKE_CURRENT_SOURCE_DIR}/tests/test_energy_sources.py" "$<TARGET_FILE:eon-cardio0d>")
  add_test(NAME cli_stenosis COMMAND "${Python3_EXECUTABLE}" -B
    "${CMAKE_CURRENT_SOURCE_DIR}/tests/test_stenosis.py" "$<TARGET_FILE:eon-cardio0d>")
  add_test(NAME cardio_cabg COMMAND "${Python3_EXECUTABLE}" -B
    "${CMAKE_CURRENT_SOURCE_DIR}/validation/literature-refresh/cabg2025/audit_cabg.py"
    --trace "$<TARGET_FILE:eon-trace>" --exe "$<TARGET_FILE:eon-cardio0d>")
  add_test(NAME cardio_regazzoni_energy COMMAND "${Python3_EXECUTABLE}" -B
    "${CMAKE_CURRENT_SOURCE_DIR}/validation/literature-refresh/regazzoni2022/audit_regazzoni.py"
    --trace "$<TARGET_FILE:eon-trace>" --exe "$<TARGET_FILE:eon-cardio0d>")
  add_test(NAME cardio_ozturk_graphs COMMAND "${Python3_EXECUTABLE}" -B
    "${CMAKE_CURRENT_SOURCE_DIR}/validation/literature-refresh/ozturk2022/audit_ozturk.py"
    --trace "$<TARGET_FILE:eon-trace>")
  add_test(NAME cardio_ozturk_transfer COMMAND "${Python3_EXECUTABLE}" -B
    "${CMAKE_CURRENT_SOURCE_DIR}/validation/literature-refresh/ozturk2022/replay_transfer.py"
    --exe "$<TARGET_FILE:eon-cardio0d>" --quick)
  add_test(NAME cli_contract COMMAND "${Python3_EXECUTABLE}" -B
    "${CMAKE_CURRENT_SOURCE_DIR}/tests/test_cli.py" "$<TARGET_FILE:eon-cardio0d>")
  add_test(NAME cardio_pulsatile_rcr COMMAND "${Python3_EXECUTABLE}" -B
    "${CMAKE_CURRENT_SOURCE_DIR}/validation/literature-refresh/periodic-boundaries/verify_rcr.py"
    "$<TARGET_FILE:eon-cardio0d>")
  add_test(NAME cardio_kung_archive COMMAND "${Python3_EXECUTABLE}" -B
    "${CMAKE_CURRENT_SOURCE_DIR}/validation/literature-refresh/kung2014/audit.py")
  add_test(NAME cardio_kung_generic_archive COMMAND "${Python3_EXECUTABLE}" -B
    "${CMAKE_CURRENT_SOURCE_DIR}/validation/literature-refresh/kung2014/source_audit.py")
  add_dependencies(test_meanloop eon-zenker2007)
  add_test(NAME cardio_zenker_archive COMMAND "${Python3_EXECUTABLE}" -B
    "${CMAKE_CURRENT_SOURCE_DIR}/validation/literature-refresh/zenker2007/audit.py"
    --exe "$<TARGET_FILE:eon-zenker2007>")
  add_test(NAME cardio_zenker_inverse COMMAND "${Python3_EXECUTABLE}" -B
    "${CMAKE_CURRENT_SOURCE_DIR}/validation/literature-refresh/zenker2007/inference/audit_inference.py"
    --exe "$<TARGET_FILE:eon-zenker2007>")
  add_test(NAME cardio_zenker_resistance COMMAND "${Python3_EXECUTABLE}" -B
    "${CMAKE_CURRENT_SOURCE_DIR}/validation/literature-refresh/zenker2007/resistance/audit_resistance.py"
    --exe "$<TARGET_FILE:eon-zenker2007>")
  add_dependencies(test_curcio eon-curcio2020)
  add_test(NAME cardio_curcio_archive COMMAND "${Python3_EXECUTABLE}" -B
    "${CMAKE_CURRENT_SOURCE_DIR}/${CURCIO_STUDY}/audit_curcio.py"
    --exe "$<TARGET_FILE:eon-curcio2020>")
  add_dependencies(test_tlalka eon-tlalka2026)
  add_dependencies(test_hydraulic eon-rosalia2021)
  add_test(NAME cardio_hydraulic_archive COMMAND "${Python3_EXECUTABLE}" -B
    "${CMAKE_CURRENT_SOURCE_DIR}/${ROSALIA_STUDY}/audit_hydraulic.py"
    --exe "$<TARGET_FILE:eon-rosalia2021>")
  add_test(NAME cardio_tlalka_archive COMMAND "${Python3_EXECUTABLE}" -B
    "${CMAKE_CURRENT_SOURCE_DIR}/validation/literature-refresh/tlalka2026/audit_tlalka.py"
    --exe "$<TARGET_FILE:eon-tlalka2026>")
  add_test(NAME cardio_tlalka_figures COMMAND "${Python3_EXECUTABLE}" -B
    "${CMAKE_CURRENT_SOURCE_DIR}/validation/literature-refresh/tlalka2026/figures/audit_plates.py"
    --exe "$<TARGET_FILE:eon-tlalka2026>")
endif()
if(EON_WINDOWS_APP)
  include(cmake/WindowsApp.cmake)
  if(NOT CMAKE_CROSSCOMPILING)
    add_custom_target(gui COMMAND "$<TARGET_FILE:EONCardio0D-GUI>"
      DEPENDS EONCardio0D-GUI USES_TERMINAL VERBATIM)
  endif()
elseif(Python3_Interpreter_FOUND AND NOT CMAKE_CROSSCOMPILING)
  add_custom_target(gui
    COMMAND "${Python3_EXECUTABLE}" -B "${CMAKE_CURRENT_SOURCE_DIR}/gui/server.py"
            --eon "$<TARGET_FILE:eon-cardio0d>"
    DEPENDS eon-cardio0d USES_TERMINAL VERBATIM)
endif()
if(BUILD_TESTING AND EON_GUI_TESTS AND NOT CMAKE_CROSSCOMPILING)
  add_test(NAME gui_service COMMAND "${CMAKE_COMMAND}" -E env
      "EON_EXE=$<TARGET_FILE:eon-cardio0d>"
      "${Python3_EXECUTABLE}" -B "${CMAKE_CURRENT_SOURCE_DIR}/gui/test_server.py")
  add_test(NAME cli_unicode COMMAND "${Python3_EXECUTABLE}" -B
      "${CMAKE_CURRENT_SOURCE_DIR}/tools/windows/smoke.py" --cli "$<TARGET_FILE:eon-cardio0d>")
endif()

# Opt in to the 100-beat timestep study without changing production targets.
add_executable(van_osta_steady EXCLUDE_FROM_ALL validation/van_osta/steady.cpp)
target_link_libraries(van_osta_steady PRIVATE EON::Cardio0D)
if(MINGW AND EON_FETCH_DEPS)
  target_link_options(van_osta_steady PRIVATE -static)
endif()

# Opt-in source-derived closed-loop 0D numerical benchmark.
add_executable(eon-frost-loop EXCLUDE_FROM_ALL validation/literature-refresh/frost-loop/native.cpp)
target_link_libraries(eon-frost-loop PRIVATE EON::Cardio0D)
