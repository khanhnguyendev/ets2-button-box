@echo off
rem Builds build\ets2_buttonbox.dll (x64, static CRT) with the MSVC command-line tools.
setlocal
cd /d "%~dp0"

set "VSWHERE=%ProgramFiles(x86)%\Microsoft Visual Studio\Installer\vswhere.exe"
if not exist "%VSWHERE%" (
  echo vswhere.exe not found. Install Visual Studio with "Desktop development with C++".
  exit /b 1
)
for /f "usebackq delims=" %%i in (`"%VSWHERE%" -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath`) do set "VSDIR=%%i"
if not defined VSDIR (
  echo MSVC x64 tools not found. Add the "Desktop development with C++" workload.
  exit /b 1
)
call "%VSDIR%\VC\Auxiliary\Build\vcvars64.bat" >nul 2>&1 || exit /b 1

if not exist build mkdir build
cl /nologo /O2 /MT /EHsc /W4 /WX /std:c++17 /Isrc /I..\third_party\scs-sdk\include ^
   /Fobuild\ /Fdbuild\ src\ets2_buttonbox.cpp ^
   /LD /link /DEF:src\ets2_buttonbox.def /OUT:build\ets2_buttonbox.dll /IMPLIB:build\ets2_buttonbox.lib /MACHINE:X64 || exit /b 1

echo.
echo Built %CD%\build\ets2_buttonbox.dll
