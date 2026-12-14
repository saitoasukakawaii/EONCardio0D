cmake_minimum_required(VERSION 3.18)
project(EONPhaseMatrixFreeTrust LANGUAGES CXX)
include(CTest)
set(EONOPT_SOURCE_DIR "" CACHE PATH "Explicit EONOpt source checkout")
if(NOT EXISTS "${EONOPT_SOURCE_DIR}/include/eonopt/trust_newton.hpp")
  message(FATAL_ERROR "Set EONOPT_SOURCE_DIR to the qualified EONOpt source checkout")
endif()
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
add_library(eon_phase_matrix_free_trust INTERFACE)
add_library(EON::PhaseMatrixFreeTrust ALIAS eon_phase_matrix_free_trust)
target_compile_features(eon_phase_matrix_free_trust INTERFACE cxx_std_17)
target_include_directories(eon_phase_matrix_free_trust INTERFACE
  "${CMAKE_CURRENT_SOURCE_DIR}/include"
  "${CMAKE_CURRENT_SOURCE_DIR}/../phase-observation-operator/include"
  "${CMAKE_CURRENT_SOURCE_DIR}/../phase-inverse/include"
  "${CMAKE_CURRENT_SOURCE_DIR}/../phase-identifiability/include"
  "${CMAKE_CURRENT_SOURCE_DIR}/../phase-adjoint/include"
  "${CMAKE_CURRENT_SOURCE_DIR}/../phase-tangent/include"
  "${CMAKE_CURRENT_SOURCE_DIR}/../../include")
target_link_libraries(eon_phase_matrix_free_trust INTERFACE EONOpt::core)
if(BUILD_TESTING)
  add_executable(test_phase_matrix_free_trust test_phase_matrix_free_trust.cpp)
  target_link_libraries(test_phase_matrix_free_trust PRIVATE EON::PhaseMatrixFreeTrust)
  if(MSVC)
    target_compile_options(test_phase_matrix_free_trust PRIVATE /W4 /WX /fp:strict /utf-8)
  else()
    target_compile_options(test_phase_matrix_free_trust PRIVATE -Wall -Wextra -Wpedantic -Wconversion -Wshadow -Werror)
  endif()
  add_test(NAME test_phase_matrix_free_trust COMMAND test_phase_matrix_free_trust)
endif()
