@echo off
title Kairos web - testes
cd /d "%~dp0"
echo === API (banco simulado) ===
pushd api
for %%t in (teste_api teste_horario teste_recuperar teste_clientes teste_oportunidades teste_vendas teste_campanhas teste_atividades teste_admin teste_leads teste_whatsapp teste_spc teste_fiscal teste_hoje teste_funil teste_pessoas_anexos teste_claude teste_chat teste_chat_arquivos teste_push teste_configurar) do .venv\Scripts\python.exe testes\%%t.py 2>nul
popd
echo.
echo === Site: tipos (TypeScript) ===
pushd web & call npx tsc -b && echo OK & popd
echo.
echo === Falhas conhecidas nas bibliotecas ===
pushd web & call npm audit --omit=dev & popd
pushd api & .venv\Scripts\python.exe -m pip_audit -r requirements.txt 2>nul || echo (instale com: api\.venv\Scripts\python.exe -m pip install -r requirements-testes.txt) & popd
pause
