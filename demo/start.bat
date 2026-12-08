@echo off
rem ScreenGuard Live Lab: start the demo on Windows and open it in the browser.
rem Double-click this file, or run in a terminal:  demo\start.bat   (options go to demo\server.py)
setlocal
cd /d "%~dp0.."
set "VPY=%USERPROFILE%\.screenguard\venv\Scripts\python.exe"
if defined SCREENGUARD_VENV set "VPY=%SCREENGUARD_VENV%\Scripts\python.exe"
if exist "%VPY%" goto run
echo The demo is not installed yet. Running the installer first ...
set "SG_NO_PAUSE=1"
call "%~dp0install.bat"
set "SG_NO_PAUSE="
set "CODE=1"
if not exist "%VPY%" goto end

:run
"%VPY%" demo\start.py %*
set "CODE=%ERRORLEVEL%"

:end
rem pause only when the file was double-clicked, so the window stays open to read
echo "%CMDCMDLINE%" | findstr /i /c:"%~nx0" >nul && pause
exit /b %CODE%
