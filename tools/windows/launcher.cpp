// Native x64 launcher for the local GUI. Use only the private embedded runtime.
// Run in this console so that Ctrl+C and terminating the launcher stop the server.
#include <windows.h>
#include <filesystem>
#include <iostream>
#include <string>
#include <vector>

namespace fs = std::filesystem;

int wmain(int argc, wchar_t** argv) {
    std::wstring own(32768, L'\0');
    const auto length = GetModuleFileNameW(nullptr, own.data(), static_cast<DWORD>(own.size()));
    if (!length || length >= own.size()) return 1;
    own.resize(length);
    const auto root = fs::path(own).parent_path();
    const auto runtime = root / L"runtime";
    const auto server = root / L"gui" / L"server.py";
    const auto solver = root / L"eon-cardio0d.exe";
    if (!fs::is_regular_file(server) || !fs::is_regular_file(solver) ||
        !fs::is_regular_file(runtime / L"python313._pth")) {
        std::cerr << "Incomplete EONCardio0D folder. Extract the entire ZIP before launching.\n";
        return 1;
    }

    const auto lib = LoadLibraryExW((runtime / L"python313.dll").c_str(), nullptr,
        LOAD_LIBRARY_SEARCH_DLL_LOAD_DIR | LOAD_LIBRARY_SEARCH_SYSTEM32);
    using PyMain = int (__cdecl *)(int, wchar_t**);
    const auto python = lib ? reinterpret_cast<PyMain>(GetProcAddress(lib, "Py_Main")) : nullptr;
    if (!python) {
        std::cerr << "Cannot load the bundled Python runtime (Windows error "
                  << GetLastError() << "). Extract the entire x64 folder.\n";
        return 1;
    }

    std::vector<std::wstring> args{own, L"-I", L"-B", L"-X", L"utf8", server.native(),
                                   L"--eon", solver.native()};
    args.insert(args.end(), argv + 1, argv + argc);
    std::vector<wchar_t*> pointers;
    for (auto& arg : args) pointers.push_back(arg.data());
    pointers.push_back(nullptr);
    return python(static_cast<int>(args.size()), pointers.data());
}
