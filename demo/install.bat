@echo off
rem ScreenGuard Live Lab: install everything the demo needs on Windows.
rem Double-click this file, or run in a terminal:  demo\install.bat
rem It finds Python (or offers to install Python 3.12 with winget) and runs demo\install.py.
setlocal
cd /d "%~dp0.."
call :findpy
if defined PY goto run
echo Python 3 was not found on this computer.
where winget >nul 2>nul
if errorlevel 1 goto manual
echo Installing Python 3.12 for this user with winget ...
winget install -e --id Python.Python.3.12 --scope user --accept-source-agreements --accept-package-agreements
call :findpy
if not defined PY goto manual

:run
%PY% demo\install.py %*
set "CODE=%ERRORLEVEL%"
goto end

:manual
echo.
echo Please install 64-bit Python 3.12 from https://www.python.org/downloads/windows/
echo and tick "Add python.exe to PATH" in the installer. Then run demo\install.bat again.
set "CODE=1"
goto end

:findpy
set "PY="
py -3 -c "import sys; sys.exit(0 if sys.version_info >= (3, 8) else 1)" >nul 2>nul
if not errorlevel 1 (set "PY=py -3" & goto :eof)
python -c "import sys; sys.exit(0 if sys.version_info >= (3, 8) else 1)" >nul 2>nul
if not errorlevel 1 (set "PY=python" & goto :eof)
for %%V in (312 311 313 310 314) do if exist "%LOCALAPPDATA%\Programs\Python\Python%%V\python.exe" (set PY="%LOCALAPPDATA%\Programs\Python\Python%%V\python.exe" & goto :eof)
goto :eof

:end
rem pause only when the file was double-clicked, so the window stays open to read
if defined SG_NO_PAUSE exit /b %CODE%
echo "%CMDCMDLINE%" | findstr /i /c:"%~nx0" >nul && pause
exit /b %CODE%
