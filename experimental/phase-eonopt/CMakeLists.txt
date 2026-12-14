cmake_minimum_required(VERSION 3.18)
project(EONPhaseEONOpt LANGUAGES CXX)
include(CTest)
set(EONOPT_SOURCE_DIR "" CACHE PATH "Explicit local EONOpt source tree")
if(NOT EXISTS "${EONOPT_SOURCE_DIR}/include/eonopt/core.hpp")
  message(FATAL_ERROR "Set EONOPT_SOURCE_DIR to the qualified EONOpt source checkout")
endif()
# This opt-in project links the actual EONOpt core, with all optional
# third-party backends and unrelated tests disabled in its child scope.
function(add_native_eonopt)
  set(BUILD_TESTING OFF)
  set(EONOPT_BUILD_EXAMPLES OFF)
  set(EONOPT_INSTALL_PYTHON_TOOLS OFF)
  foreach(backend IN ITEMS NLOPT CERES OPENTURNS IPOPT PAGMO PETSC SACADO SUNDIALS)
    set(EONOPT_WITH_${backend} OFF)
  endforeach()
  add_subdirectory("${EONOPT_SOURCE_DIR}" "${CMAKE_CURRENT_BINARY_DIR}/eonopt" EXCLUDE_FROM_ALL)
endfunction()
add_native_eonopt()
add_library(eon_phase_eonopt INTERFACE)
add_library(EON::PhaseEONOpt ALIAS eon_phase_eonopt)
target_compile_features(eon_phase_eonopt INTERFACE cxx_std_17)
target_include_directories(eon_phase_eonopt INTERFACE
  "${CMAKE_CURRENT_SOURCE_DIR}/include"
  "${CMAKE_CURRENT_SOURCE_DIR}/../phase-inverse/include"
  "${CMAKE_CURRENT_SOURCE_DIR}/../phase-adjoint/include"
  "${CMAKE_CURRENT_SOURCE_DIR}/../phase-tangent/include"
  "${CMAKE_CURRENT_SOURCE_DIR}/../../include")
target_link_libraries(eon_phase_eonopt INTERFACE EONOpt::core)
if(BUILD_TESTING)
  add_executable(test_phase_eonopt test_phase_eonopt.cpp)
  target_link_libraries(test_phase_eonopt PRIVATE EON::PhaseEONOpt)
  if(MSVC)
    target_compile_options(test_phase_eonopt PRIVATE /W4 /WX /fp:strict /utf-8)
  else()
    target_compile_options(test_phase_eonopt PRIVATE -Wall -Wextra -Wpedantic -Wconversion -Wshadow -Werror)
  endif()
  add_test(NAME test_phase_eonopt COMMAND test_phase_eonopt)
endif()
