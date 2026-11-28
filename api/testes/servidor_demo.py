"""Servidor de DEMONSTRAÇÃO com o banco simulado (para ver as telas sem o PostgreSQL).

    python testes/servidor_demo.py            tela de login (entre com beatriz / Cafe-com-leite-9h)
    python testes/servidor_demo.py --logado helena   já entra como a gestora Helena (para ver o Dashboard)
    python testes/servidor_demo.py --logado helena --fim-em 12   a sessão "termina" em 12 min (ver o aviso)

NUNCA use em produção: o modo --logado pula o login.
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import uvicorn  # noqa: E402
from fastapi import Request  # noqa: E402

import banco_falso  # noqa: E402
import banco_falso_leads  # noqa: E402  (todas as telas + administração + leads do OpenBot)
from kairos.principal import app  # noqa: E402
from kairos.rotas import sessao  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--logado", choices=list(banco_falso.USUARIOS))
ap.add_argument("--porta", type=int, default=8080)
ap.add_argument("--fim-em", type=int, help="minutos até o fim do horário de acesso (simula o fim do expediente)")
a = ap.parse_args()
banco_falso.FIM_EM_MIN = a.fim_em
banco_falso_leads.instalar(com_exemplos=True)   # todas as telas, a administração e os leads, com exemplos


def semear_agenda(login: str):
    """Algumas tarefas da pessoa (atrasada, de hoje e dos próximos dias) para a Home "Meu dia" ficar cheia."""
    from datetime import date, timedelta

    import banco_falso_atividades as ba
    import banco_falso_clientes as bc
    u = banco_falso.USUARIOS[login]
    codigos = list(bc.CLIENTES)
    hoje = date.today()
    for i, (titulo, dias, prioridade) in enumerate([
        ("Enviar proposta revisada com prazo de 15 dias", -2, "Alta"),
        ("Ligar para confirmar a visita técnica", 0, "Média"),
        ("Conferir medidas da resistência tubular", 0, "Média"),
        ("Retomar orçamento de coleiras para extrusora", 2, "Média"),
        ("Mandar catálogo de cartuchos por e-mail", 4, "Baixa"),
    ]):
        ba._salvar(u, codigos[i % len(codigos)], None, {"tipo": "tarefa", "titulo": titulo, "prioridade": prioridade,
                                                        "prazo": (hoje + timedelta(days=dias)).isoformat()})


if a.logado:
    semear_agenda(a.logado)
    import banco_falso_chat
    banco_falso_chat.semear(a.logado)   # conversas de exemplo (chat interno)
    TOKEN = "d" * 64
    banco_falso.SESSOES[TOKEN] = {"login": a.logado, "pendente": False}

    def logado(req: Request):
        req.state.token = TOKEN
        return banco_falso._json(banco_falso.USUARIOS[a.logado])

    app.dependency_overrides[sessao.usuario_logado] = logado
    app.dependency_overrides[sessao.token_da_sessao] = lambda: TOKEN
uvicorn.run(app, host="127.0.0.1", port=a.porta, log_level="warning")
