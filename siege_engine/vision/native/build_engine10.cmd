@echo off
setlocal
if "%~1"=="" exit /b 2
set "OUT=%~f1"
set "SDK=%OUT%\sdk"
if not exist "%SDK%\tensorrt10\NvInferRuntime.h" exit /b 2
if not exist "%SDK%\nvidia\cuda_runtime\include\cuda_runtime_api.h" exit /b 2
if not exist "%SDK%\nvidia\cuda_nvcc\include\crt\host_defines.h" exit /b 2
call "C:\Program Files\Microsoft Visual Studio\2022\Community\VC\Auxiliary\Build\vcvars64.bat" >nul 2>&1
if errorlevel 1 exit /b 3
pushd "%OUT%"
lib.exe /NOLOGO /MACHINE:X64 /DEF:"%~dp0nvinfer_10.def" /OUT:nvinfer_10.lib
if errorlevel 1 exit /b 4
cl.exe /nologo /std:c++17 /O2 /EHsc /LD /MD /utf-8 /guard:cf /I"%SDK%\tensorrt10" /I"%SDK%\nvidia\cuda_nvcc\include" /I"%SDK%\nvidia\cuda_runtime\include" "%~dp0engine10.cpp" nvinfer_10.lib /link /OUT:studio_trt10.dll /guard:cf /Brepro /DYNAMICBASE /NXCOMPAT
set status=%errorlevel%
popd
exit /b %status%
