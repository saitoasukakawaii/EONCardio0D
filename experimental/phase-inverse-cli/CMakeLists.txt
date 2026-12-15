cmake_minimum_required(VERSION 3.16)
project(EONPhaseInverseCLI LANGUAGES CXX)
include(CTest)
option(EON_FETCH_DEPS "Build the repository-pinned yaml-cpp and JsonCpp" ${WIN32})
if(MSVC)
  add_compile_definitions(NOMINMAX)
  add_compile_options(/utf-8 /fp:strict)
  if(EON_FETCH_DEPS)
    set(CMAKE_MSVC_RUNTIME_LIBRARY "MultiThreaded$<$<CONFIG:Debug>:Debug>")
  endif()
endif()
if(EON_FETCH_DEPS)
  include("${CMAKE_CURRENT_SOURCE_DIR}/../../cmake/Dependencies.cmake")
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
add_executable(eon-phase-inverse main.cpp)
find_package(Threads REQUIRED)
target_link_libraries(eon-phase-inverse PRIVATE Threads::Threads)
target_compile_features(eon-phase-inverse PRIVATE cxx_std_17)
target_include_directories(eon-phase-inverse PRIVATE
  "${CMAKE_CURRENT_SOURCE_DIR}/../phase-inverse/include"
  "${CMAKE_CURRENT_SOURCE_DIR}/../phase-adjoint/include"
  "${CMAKE_CURRENT_SOURCE_DIR}/../phase-identifiability/include"
  "${CMAKE_CURRENT_SOURCE_DIR}/../phase-inverse-diagnostics/include"
  "${CMAKE_CURRENT_SOURCE_DIR}/../phase-tangent/include"
  "${CMAKE_CURRENT_SOURCE_DIR}/../../include")
target_link_libraries(eon-phase-inverse PRIVATE ${YAML_TARGET} ${JSON_TARGET})

option(EON_PHASE_CLI_EONOPT "Enable native EONOpt pattern, explicit and matrix-free trust backends" OFF)
if(EON_PHASE_CLI_EONOPT)
  set(EONOPT_SOURCE_DIR "" CACHE PATH "Explicit EONOpt source checkout")
  set(EONOPT_PATTERN_INCLUDE_DIR "${CMAKE_CURRENT_SOURCE_DIR}/../phase-eonopt/include")
  set(EONOPT_TRUST_INCLUDE_DIR "${CMAKE_CURRENT_SOURCE_DIR}/../phase-eonopt-trust/include")
  set(EONOPT_MATRIX_FREE_INCLUDE_DIR "${CMAKE_CURRENT_SOURCE_DIR}/../phase-matrix-free-trust/include")
  set(PHASE_OBSERVATION_INCLUDE_DIR "${CMAKE_CURRENT_SOURCE_DIR}/../phase-observation-operator/include")
  if(NOT EXISTS "${EONOPT_SOURCE_DIR}/include/eonopt/trust_newton.hpp" OR
     NOT EXISTS "${EONOPT_PATTERN_INCLUDE_DIR}/eoncardio0d/experimental/phase_eonopt.hpp" OR
     NOT EXISTS "${EONOPT_TRUST_INCLUDE_DIR}/eoncardio0d/experimental/phase_eonopt_trust.hpp" OR
     NOT EXISTS "${EONOPT_MATRIX_FREE_INCLUDE_DIR}/eoncardio0d/experimental/phase_matrix_free_trust.hpp" OR
     NOT EXISTS "${PHASE_OBSERVATION_INCLUDE_DIR}/eoncardio0d/experimental/phase_observation_operator.hpp" OR
     NOT EXISTS "${PHASE_OBSERVATION_INCLUDE_DIR}/eoncardio0d/experimental/phase_cached_adjoint.hpp")
    message(FATAL_ERROR "EONOpt CLI requires explicit EONOpt source and all in-tree Cardio0D adapters")
  endif()
  function(add_native_cli_eonopt)
    set(BUILD_TESTING OFF)
    set(EONOPT_BUILD_EXAMPLES OFF)
    set(EONOPT_INSTALL_PYTHON_TOOLS OFF)
    foreach(backend IN ITEMS NLOPT CERES OPENTURNS IPOPT PAGMO PETSC SACADO SUNDIALS)
      set(EONOPT_WITH_${backend} OFF)
    endforeach()
    add_subdirectory("${EONOPT_SOURCE_DIR}" "${CMAKE_CURRENT_BINARY_DIR}/eonopt" EXCLUDE_FROM_ALL)
  endfunction()
  add_native_cli_eonopt()
  target_link_libraries(eon-phase-inverse PRIVATE EONOpt::core)
  target_compile_definitions(eon-phase-inverse PRIVATE EON_PHASE_CLI_EONOPT=1)
  target_include_directories(eon-phase-inverse PRIVATE
    "${EONOPT_PATTERN_INCLUDE_DIR}"
    "${EONOPT_TRUST_INCLUDE_DIR}"
    "${EONOPT_MATRIX_FREE_INCLUDE_DIR}"
    "${PHASE_OBSERVATION_INCLUDE_DIR}")
endif()

if(MSVC)
  target_compile_options(eon-phase-inverse PRIVATE /W4)
else()
  target_compile_options(eon-phase-inverse PRIVATE -Wall -Wextra -Wpedantic -Wconversion -Wshadow)
endif()
if(BUILD_TESTING)
  find_package(Python3 REQUIRED COMPONENTS Interpreter)
  add_test(NAME phase_inverse_cli COMMAND "${Python3_EXECUTABLE}" -B
    "${CMAKE_CURRENT_SOURCE_DIR}/test_cli.py"
    "$<TARGET_FILE:eon-phase-inverse>" "${CMAKE_CURRENT_SOURCE_DIR}/example.yaml")
  add_test(NAME phase_inverse_backends COMMAND "${Python3_EXECUTABLE}" -B
    "${CMAKE_CURRENT_SOURCE_DIR}/test_backends.py"
    "$<TARGET_FILE:eon-phase-inverse>" "${EON_PHASE_CLI_EONOPT}")
endif()
if(BUILD_TESTING)
  add_test(NAME phase_inverse_bootstrap COMMAND "${Python3_EXECUTABLE}" -B
    "${CMAKE_CURRENT_SOURCE_DIR}/test_bootstrap.py"
    "$<TARGET_FILE:eon-phase-inverse>" "${CMAKE_CURRENT_SOURCE_DIR}/example.yaml")
  add_test(NAME phase_inverse_spread COMMAND "${Python3_EXECUTABLE}" -B
    "${CMAKE_CURRENT_SOURCE_DIR}/test_spread.py"
    "$<TARGET_FILE:eon-phase-inverse>" "${CMAKE_CURRENT_SOURCE_DIR}/example.yaml")
endif()
