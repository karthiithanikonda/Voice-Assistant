@echo off
setlocal
rem Double-click to start the voice assistant. The first start installs what it needs and takes a few minutes.
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" goto :install
set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY where python >nul 2>nul && set "PY=python"
if not defined PY goto :nopython
%PY% -c "import sys; sys.exit(sys.version_info < (3, 11))"
if errorlevel 1 goto :nopython
echo Preparing the voice assistant for the first start...
%PY% -m venv .venv
if errorlevel 1 goto :failed
:install
fc /b requirements.txt .venv\installed.txt >nul 2>nul
if not errorlevel 1 goto :run
echo Installing. Please wait...
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -q -r requirements.txt
if errorlevel 1 goto :failed
rem The bar needs PyAudio for the microphone. The page works without it.
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -q --only-binary=:all: PyAudio==0.2.14
if errorlevel 1 echo PyAudio could not be installed, so the bar cannot listen. The page still can.
copy /y requirements.txt .venv\installed.txt >nul
:run
rem It runs without a window, so closing this one does not stop it.
start "" ".venv\Scripts\pythonw.exe" voice_assistant.py %*
echo.
echo  The voice assistant is starting. Your browser opens in a few seconds.
echo  You can close this window.
timeout /t 6 >nul
goto :eof
:nopython
echo Python 3.11 or newer was not found. Install it from https://www.python.org/downloads/ and tick "Add python.exe to PATH".
pause
goto :eof
:failed
echo.
echo Installation did not finish. Check the internet connection and start this file again.
pause
