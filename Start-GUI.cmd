@echo off
setlocal EnableExtensions DisableDelayedExpansion
pushd "%~dp0" || exit /b 1
set "APP=build-windows\portable\Release\EONCardio0D\EONCardio0D-GUI.exe"
if exist "%APP%" goto launch
call Build-Windows.cmd
if errorlevel 1 goto failed
:launch
"%APP%" %*
if errorlevel 1 goto failed
popd
exit /b 0
:failed
if not defined CI pause
popd
exit /b 1
