@echo off
setlocal
cd /d "%~dp0"
where pythonw >nul 2>nul && (start "" pythonw "%~dp0app.pyw" & exit /b 0)
where pyw >nul 2>nul && (start "" pyw "%~dp0app.pyw" & exit /b 0)
echo Python was not found. Install Python 3.10 or newer from python.org
echo and tick "Add python.exe to PATH" during setup.
pause
