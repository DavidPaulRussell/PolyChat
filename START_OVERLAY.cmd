@echo off
rem PolyChat Studio Overlay - Photon/VEC1 desktop shell launcher
setlocal
cd /d "%~dp0"
where py >nul 2>nul
if errorlevel 1 goto use_python
py -3 -B photon_overlay.py %*
goto done
:use_python
python -B photon_overlay.py %*
:done
set "RC=%errorlevel%"
endlocal & exit /b %RC%
