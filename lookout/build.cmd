@echo off
rem One step of Lookout's build, for lookout.job.json: `configure` or `build`.
rem Run the whole of it with
rem
rem     bin\drover.cmd run lookout\lookout.job.json
rem
rem It finds Visual Studio 18 by itself, and uses the CMake and the ninja that come with it:
rem that ninja is 1.13, which takes its width from Drover.
setlocal
set "VS="
set "PATH=%PATH%;%ProgramFiles(x86)%\Microsoft Visual Studio\Installer"
for /f "usebackq delims=" %%i in (`vswhere.exe -version "[18.0,19.0)" -products * -latest -property installationPath`) do set "VS=%%i"
if not defined VS echo build.cmd: no Visual Studio 18 on this machine& exit /b 2
call "%VS%\VC\Auxiliary\Build\vcvars64.bat" >nul
if errorlevel 1 echo build.cmd: vcvars64.bat failed& exit /b 2
set "CMAKE_DIR=%VS%\Common7\IDE\CommonExtensions\Microsoft\CMake"
set "NINJA=%CMAKE_DIR%\Ninja\ninja.exe"
cd /d "%~dp0"
if "%~1"=="configure" goto configure
if "%~1"=="build" goto build
if "%~1"=="test-asan" goto asan
echo usage: build.cmd configure ^| build ^| test-asan
exit /b 2

:configure
"%CMAKE_DIR%\CMake\bin\cmake.exe" -S . -B build -G Ninja -DCMAKE_BUILD_TYPE=RelWithDebInfo "-DCMAKE_MAKE_PROGRAM=%NINJA%"
exit /b %ERRORLEVEL%

:build
"%NINJA%" -C build
exit /b %ERRORLEVEL%

:asan
rem The tests under the address sanitizer. Its runtime is beside the compiler, which
rem vcvars64.bat put on PATH.
.\build\lookout_tests_asan.exe tests
exit /b %ERRORLEVEL%
