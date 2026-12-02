@echo off
title Kairos - Configurar o banco
cd /d "%~dp0"
rem Rodar so no computador do gestor/TI. Pede a Service URI do Aiven (avnadmin), que NAO fica gravada.
rem Aplica as migracoes que faltam (banco\migracoes) e confere os papeis e o usuario admin.
rem Opcoes: --redefinir-admin   --nova-senha-site   --nova-senha-servico   --demonstracao sim/nao   --salvar-demo
if not exist "api\.venv\Scripts\python.exe" (
    echo Preparando a API pela primeira vez...
    py -3 -m venv api\.venv || python -m venv api\.venv
    api\.venv\Scripts\python.exe -m pip install -q -r api\requirements.txt
)
api\.venv\Scripts\python.exe banco\configurar.py %*
pause
