cmake_minimum_required(VERSION 3.16)
project(FrostRlc LANGUAGES CXX)
add_subdirectory("${CMAKE_CURRENT_LIST_DIR}/../../.." "${CMAKE_CURRENT_BINARY_DIR}/eon")
add_executable(frost_rlc native.cpp)
target_link_libraries(frost_rlc PRIVATE EON::Cardio0D)

# The production subdirectory sets its own CRT in a child CMake scope.
# Apply the same static CRT to this wrapper target when fetching dependencies.
if(MSVC AND EON_FETCH_DEPS)
  set_property(TARGET frost_rlc PROPERTY MSVC_RUNTIME_LIBRARY "MultiThreaded$<$<CONFIG:Debug>:Debug>")
endif()
