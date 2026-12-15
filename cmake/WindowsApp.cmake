# The application is self-contained. No host Python is used to assemble it.
if(NOT WIN32 OR NOT CMAKE_SIZEOF_VOID_P EQUAL 8 OR
   CMAKE_GENERATOR_PLATFORM MATCHES "[Aa][Rr][Mm]" OR
   CMAKE_SYSTEM_PROCESSOR MATCHES "^(arm64|ARM64|aarch64)$" AND NOT CMAKE_GENERATOR_PLATFORM STREQUAL "x64")
  message(FATAL_ERROR "The Windows GUI bundle needs an x64 target. Use -A x64 with Visual Studio.")
endif()
if(NOT EON_FETCH_DEPS)
  message(FATAL_ERROR "Enable EON_FETCH_DEPS for a static solver in the portable package")
endif()

set(EON_WINDOWS_CACHE "${CMAKE_BINARY_DIR}/redist" CACHE PATH
    "Download cache for python.zip and yaml.whl (hash-checked, may be preseeded)")
add_executable(EONCardio0D-GUI tools/windows/launcher.cpp)
target_compile_features(EONCardio0D-GUI PRIVATE cxx_std_17)
target_compile_definitions(EONCardio0D-GUI PRIVATE _WIN32_WINNT=0x0A00 WIN32_LEAN_AND_MEAN)
if(MINGW)
  target_link_options(EONCardio0D-GUI PRIVATE -municode -static)
endif()
# The same transient CLI source, using the already configured static EON
# dependencies. Do not recursively add its standalone CMake project.
add_executable(eon-transient experimental/transient-api/main.cpp)
target_include_directories(eon-transient PRIVATE
  experimental/transient-api/include experimental/hybrid-time/include
  experimental/hybrid/include experimental/dae/include
  experimental/cvsim21-events/include experimental/cvsim21/include
  experimental/heldt-reflex/include experimental/bound-feedback/include experimental/hybrid-feedback/include)
target_link_libraries(eon-transient PRIVATE EON::Cardio0D ${YAML_TARGET})
target_compile_features(eon-transient PRIVATE cxx_std_17)
if(MSVC)
  target_compile_options(eon-transient PRIVATE /W4 /WX /fp:strict /utf-8)
  target_compile_definitions(eon-transient PRIVATE NOMINMAX)
  set_property(TARGET eon-transient PROPERTY MSVC_RUNTIME_LIBRARY "MultiThreaded$<$<CONFIG:Debug>:Debug>")
elseif(MINGW)
  target_link_options(eon-transient PRIVATE -municode -static)
endif()

# All run-time files, including the standalone examples, live in one tree.
# Separate configurations so a Debug build cannot overwrite a Release package.
set(app_dir "${CMAKE_CURRENT_BINARY_DIR}/portable/$<CONFIG>/EONCardio0D")
set(EON_WINDOWS_MULTISCALE_PAYLOAD "" CACHE PATH "Optional operator-provided, hash-listed native Windows x64 multiscale payload")
set(multiscale_archive_members)
if(EON_WINDOWS_MULTISCALE_PAYLOAD)
  list(APPEND multiscale_archive_members EONCardio0D/multiscale)
endif()

set_target_properties(EONCardio0D-GUI eon-cardio0d eon-transient eon-smith2004 eon-tonini2025 eon-mynard2012 eon-valves2012 eon-bjordalsbakke PROPERTIES RUNTIME_OUTPUT_DIRECTORY "${app_dir}")
add_subdirectory(gui/plot)
set_target_properties(eon-plot PROPERTIES RUNTIME_OUTPUT_DIRECTORY "${app_dir}")
configure_file("${CMAKE_CURRENT_BINARY_DIR}/gui/plot/Matplot++.txt" "${CMAKE_CURRENT_BINARY_DIR}/licenses/Matplot++.txt" COPYONLY)
add_custom_target(windows-resources
  COMMAND "${CMAKE_COMMAND}"
    "-DAPP=${app_dir}" "-DSOURCE=${CMAKE_CURRENT_SOURCE_DIR}"
    "-DCACHE_DIR=${EON_WINDOWS_CACHE}" "-DLICENSES=${CMAKE_CURRENT_BINARY_DIR}/licenses"
    -P "${CMAKE_CURRENT_SOURCE_DIR}/cmake/StageWindows.cmake"
  COMMAND "${CMAKE_COMMAND}" "-DAPP=${app_dir}" "-DPAYLOAD=${EON_WINDOWS_MULTISCALE_PAYLOAD}"
    -P "${CMAKE_CURRENT_SOURCE_DIR}/cmake/StageWindowsMultiscale.cmake"
  VERBATIM)
add_dependencies(EONCardio0D-GUI eon-plot windows-resources eon-cardio0d eon-transient eon-smith2004 eon-tonini2025 eon-mynard2012 eon-valves2012 eon-bjordalsbakke)
add_custom_target(windows-package
  COMMAND "${CMAKE_COMMAND}" -E chdir "${app_dir}/.."
          "${CMAKE_COMMAND}" -E tar cf EONCardio0D-windows-x64.zip --format=zip
          EONCardio0D/EONCardio0D-GUI.exe EONCardio0D/eon-plot.exe EONCardio0D/eon-cardio0d.exe EONCardio0D/eon-transient.exe
          EONCardio0D/eon-smith2004.exe EONCardio0D/eon-tonini2025.exe EONCardio0D/eon-mynard2012.exe EONCardio0D/eon-valves2012.exe
          EONCardio0D/eon-bjordalsbakke.exe
          EONCardio0D/gui EONCardio0D/examples EONCardio0D/runtime
          EONCardio0D/licenses EONCardio0D/START.txt ${multiscale_archive_members}
  DEPENDS EONCardio0D-GUI VERBATIM)
if(BUILD_TESTING AND EON_GUI_TESTS AND NOT CMAKE_CROSSCOMPILING)
  add_test(NAME windows_portable COMMAND "${Python3_EXECUTABLE}" -B
    "${CMAKE_CURRENT_SOURCE_DIR}/tools/windows/smoke.py" --bundle "${app_dir}")
  set_tests_properties(windows_portable PROPERTIES TIMEOUT 180)
  add_test(NAME windows_portable_transient COMMAND "${Python3_EXECUTABLE}" -B
    "${CMAKE_CURRENT_SOURCE_DIR}/tools/windows/smoke_transient.py" --bundle "${app_dir}")
  set_tests_properties(windows_portable_transient PROPERTIES TIMEOUT 180)
  if(EON_WINDOWS_MULTISCALE_PAYLOAD)
    add_test(NAME windows_portable_multiscale COMMAND "${Python3_EXECUTABLE}" -B
      "${CMAKE_CURRENT_SOURCE_DIR}/tools/windows/smoke_multiscale.py" --bundle "${app_dir}")
    set_tests_properties(windows_portable_multiscale PROPERTIES TIMEOUT 180)
  endif()
endif()
