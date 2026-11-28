@echo off
title Kairos - Popular a demonstracao
cd /d "%~dp0"
rem Enche o banco com a empresa ficticia da demonstracao (rodar UMA vez, depois do configurar_banco.bat).
rem Pede a Service URI do Aiven (avnadmin), que NAO fica gravada.
if not exist "api\.venv\Scripts\python.exe" (
    echo Preparando a API pela primeira vez...
    py -3 -m venv api\.venv || python -m venv api\.venv
    api\.venv\Scripts\python.exe -m pip install -q -r api\requirements.txt
)
api\.venv\Scripts\python.exe banco\popular_demo.py %*
pause
