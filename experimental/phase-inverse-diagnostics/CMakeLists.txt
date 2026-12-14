cmake_minimum_required(VERSION 3.16)
project(EONPhaseInverseDiagnostics LANGUAGES CXX)
include(CTest)
add_library(eon_phase_inverse_diagnostics INTERFACE)
add_library(EON::PhaseInverseDiagnostics ALIAS eon_phase_inverse_diagnostics)
target_compile_features(eon_phase_inverse_diagnostics INTERFACE cxx_std_17)
target_include_directories(eon_phase_inverse_diagnostics INTERFACE
  "${CMAKE_CURRENT_SOURCE_DIR}/include"
  "${CMAKE_CURRENT_SOURCE_DIR}/../phase-inverse/include"
  "${CMAKE_CURRENT_SOURCE_DIR}/../phase-identifiability/include"
  "${CMAKE_CURRENT_SOURCE_DIR}/../phase-adjoint/include"
  "${CMAKE_CURRENT_SOURCE_DIR}/../phase-tangent/include"
  "${CMAKE_CURRENT_SOURCE_DIR}/../../include")
if(BUILD_TESTING)
  add_executable(test_phase_inverse_diagnostics test_phase_inverse_diagnostics.cpp)
  target_link_libraries(test_phase_inverse_diagnostics PRIVATE EON::PhaseInverseDiagnostics)
  if(MSVC)
    target_compile_options(test_phase_inverse_diagnostics PRIVATE /W4 /WX /fp:strict /utf-8)
  else()
    target_compile_options(test_phase_inverse_diagnostics PRIVATE -Wall -Wextra -Wpedantic -Wconversion -Wshadow -Werror)
  endif()
  add_test(NAME test_phase_inverse_diagnostics COMMAND test_phase_inverse_diagnostics)
endif()
