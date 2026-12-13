@echo off
setlocal EnableExtensions DisableDelayedExpansion
pushd "%~dp0" || exit /b 1
where cmake.exe >nul 2>&1
if not errorlevel 1 goto configure
set "FINDER=%ProgramFiles(x86)%\Microsoft Visual Studio\Installer\vswhere.exe"
if not exist "%FINDER%" goto missing
for /f "usebackq delims=" %%P in (`"%FINDER%" -latest -products * -requires Microsoft.VisualStudio.Component.VC.CMake.Project -property installationPath`) do set "VSROOT=%%P"
set "PATH=%VSROOT%\Common7\IDE\CommonExtensions\Microsoft\CMake\CMake\bin;%PATH%"
where cmake.exe >nul 2>&1
if errorlevel 1 goto missing

:configure
where git.exe >nul 2>&1
if errorlevel 1 goto missing
cmake -S . -B build-windows -A x64 -DEON_FETCH_DEPS=ON -DEON_WINDOWS_APP=ON -DBUILD_TESTING=ON %*
if errorlevel 1 goto failed
cmake --build build-windows --config Release --parallel 4
if errorlevel 1 goto failed
ctest --test-dir build-windows -C Release --output-on-failure --no-tests=error
if errorlevel 1 goto failed
cmake --build build-windows --config Release --target windows-package
if errorlevel 1 goto failed
echo.
echo Built build-windows\portable\Release\EONCardio0D-windows-x64.zip
echo Run Start-GUI.cmd to open the application.
popd
exit /b 0

:missing
echo Install Git, Visual Studio 2022 Desktop development with C++, and CMake 3.21 or later.
:failed
echo Windows build failed. See the error above.
if not defined CI pause
popd
exit /b 1
