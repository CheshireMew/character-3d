@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0.."
set "PYTHONPATH=%CD%"
set "PYTHONUTF8=1"
set "PY=python"
if exist "D:\Tools\Python310\python.exe" set "PY=D:\Tools\Python310\python.exe"
if /i "%~x1"==".f3d" (
  "%PY%" -B -X utf8 -m form3d designer --db "%~f1"
) else (
  "%PY%" -B -X utf8 -m form3d designer %*
)
if errorlevel 1 pause
