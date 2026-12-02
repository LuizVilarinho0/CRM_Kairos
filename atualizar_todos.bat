@echo off
title Kairos - Atualizar o banco de todos os clientes
cd /d "%~dp0"
rem Aplica as migracoes novas em todos os bancos de banco\clientes\clientes.txt (fora do Git).
rem Opcao: --conferir   (so mostra o que falta, nao muda nada)
if not exist "api\.venv\Scripts\python.exe" (
    echo Preparando a API pela primeira vez...
    py -3 -m venv api\.venv || python -m venv api\.venv
    api\.venv\Scripts\python.exe -m pip install -q -r api\requirements.txt
)
api\.venv\Scripts\python.exe banco\atualizar_todos.py %*
pause
