@echo off
setlocal
chcp 65001 >nul
set "PYTHONPATH=%~dp0.."
set "PYTHONUTF8=1"
set "FORM3D_LAUNCHER=1"
cd /d "%~dp0.."
python -X utf8 -B -m form3d studio serve %*
if errorlevel 1 (
  if not defined NYXIE_BATCH pause
  exit /b 1
)
