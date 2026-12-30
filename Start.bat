@echo off
setlocal
pushd "%~dp0" || goto failed
where git.exe >nul 2>&1
if errorlevel 1 (
    echo Git for Windows was not found on PATH. Install it and reopen Start.bat.
    goto failed_here
)
if not exist ".venv\Scripts\python.exe" (
    where py.exe >nul 2>&1
    if errorlevel 1 (
        python -m venv .venv
    ) else (
        py -3 -m venv .venv
    )
    if errorlevel 1 goto failed_here
)
".venv\Scripts\python.exe" -c "from PySide6 import QtWidgets" >nul 2>&1
if errorlevel 1 (
    echo Installing the UI library into this folder. Internet required once.
    ".venv\Scripts\python.exe" -m pip --disable-pip-version-check install -r requirements.txt
    if errorlevel 1 goto failed_here
)
".venv\Scripts\python.exe" app.py
if errorlevel 1 goto failed_here
popd
exit /b 0
:failed_here
popd
:failed
echo.
echo Could not start RepoDesk. Check the messages above and the guide (README_EN.txt / README_AR.txt).
pause
exit /b 1
