@echo off
setlocal
if "%~1"=="" exit /b 2
set "OUT=%~f1"
set "SDK=%OUT%\sdk\nvidia"
if not exist "%SDK%\cuda_cupti\include\cupti_activity.h" exit /b 2
if not exist "%SDK%\cuda_nvcc\include\crt\host_defines.h" exit /b 2
if not exist "%SDK%\cuda_runtime\include\cuda.h" exit /b 2
call "C:\Program Files\Microsoft Visual Studio\2022\Community\VC\Auxiliary\Build\vcvars64.bat" >nul 2>&1
if errorlevel 1 exit /b 3
pushd "%OUT%"
cl.exe /nologo /std:c++17 /O2 /EHsc /LD /I"%SDK%\cuda_cupti\include" /I"%SDK%\cuda_nvcc\include" /I"%SDK%\cuda_runtime\include" "%~dp0gpu_activity.cpp" /link /OUT:gpu_activity.dll
set status=%errorlevel%
popd
exit /b %status%
