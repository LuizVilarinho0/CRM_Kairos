"""Conector de IA (MCP) para o Kairos (migração 035). Vale para qualquer assistente que aceite MCP remoto com OAuth.

O assistente (Claude, ChatGPT, Copilot, Gemini...) conecta pelo endereço <site>/mcp. O login é OAuth 2.1: ele manda a
pessoa para a tela de aprovação do Kairos (/conectar-ia) (precisa estar logada, com a verificação em 2 etapas) e ela
aprova. Cada pedido do assistente vira uma sessão normal da pessoa no banco: valem as mesmas regras de sempre.

    provedor.py     OAuth: programas, códigos e tokens (no banco, só o hash)
    ferramentas.py  o que o assistente pode fazer (buscar, ficha, tarefas, funil, painel; criar tarefa/nota/negócio)
    montagem.py     liga o servidor MCP na API (rotas /mcp, /authorize, /token, /register, /revoke, .well-known)
"""
