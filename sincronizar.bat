@echo off
title Kairos - Sincronizar com o ERP
cd /d "%~dp0"
rem Sincroniza o ERP com o CRM (papel crm_servico). Configuracao em api\herdado\servico.env (ver servico.env.exemplo).
rem Opcoes: --sem-receita   --limpar-simulado   --loop 30
if not exist "api\.venv\Scripts\python.exe" (
    echo Preparando a API pela primeira vez...
    py -3 -m venv api\.venv || python -m venv api\.venv
    api\.venv\Scripts\python.exe -m pip install -q -r api\requirements.txt
)
api\.venv\Scripts\python.exe api\herdado\sincronizador.py %*
pause
