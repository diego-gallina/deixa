@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    py -3.11 -m venv .venv
    if errorlevel 1 goto python_error
)
fc /b "requirements.txt" ".venv\deixa-dependencias.txt" >nul 2>&1
if errorlevel 1 (
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt
    if errorlevel 1 goto failed
    copy /y requirements.txt ".venv\deixa-dependencias.txt" >nul
)
".venv\Scripts\python.exe" painel.py
if errorlevel 1 goto failed
exit /b 0

:python_error
echo Instale o Python 3.11 com o inicializador py e abra o Deixa novamente.
:failed
pause
exit /b 1
