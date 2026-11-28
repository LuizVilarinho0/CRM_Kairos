"""Linha do tempo do cliente (comentários, notas e tarefas) com o banco simulado.  Rodar: testar.bat"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from fastapi.testclient import TestClient  # noqa: E402

import banco_falso  # noqa: E402
import banco_falso_atividades  # noqa: E402
from kairos.principal import app  # noqa: E402

banco_falso_atividades.instalar()
banco_falso.USUARIOS["bruna"] = {"id": 11, "login": "bruna", "nome": "Bruna Reis", "senha": "x", "perfil": "vendedor",
                                 "nome_perfil": "Só metas", "cor_perfil": None, "foto": None, "trocar_senha": False,
                                 "telas": ["metas"]}
URL = "http://localhost:8080"
H = {"Origin": URL, "X-Kairos": "1"}
falhas = 0


def ok(cond, msg):
    global falhas
    print(("OK    " if cond else "FALHA ") + msg)
    falhas += 0 if cond else 1


def cliente(login, token):
    banco_falso.SESSOES[token] = {"login": login, "pendente": False}
    c = TestClient(app, base_url=URL)
    c.cookies.set("kairos_sessao", token)
    return c


vend, gest, sem = cliente("beatriz", "a" * 64), cliente("helena", "b" * 64), cliente("bruna", "e" * 64)
B = "/api/clientes/555937/atividades"

ok(TestClient(app, base_url=URL).get(B).status_code == 401, "sem sessão -> 401")
ok(sem.get(B).status_code == 403, "sem tela de clientes -> 403")
op = vend.get("/api/atividades/opcoes").json()
ok(not op["gestor"] and len(op["usuarios"]) == 1, "opções do vendedor")
ok(vend.post(B, json={"tipo": "nota", "titulo": "x"}).status_code == 403, "sem o cabeçalho anti-CSRF -> 403")
r = vend.post(B, headers=H, json={"tipo": "tarefa", "titulo": "Enviar catálogo", "prazo": "2026-12-01", "prioridade": "Alta"})
tarefa = r.json()["id"]
ok(r.status_code == 200, "cria tarefa")
ok(vend.post(B, headers=H, json={"tipo": "comentario", "texto": "Ligar terça"}).status_code == 200, "cria comentário")
ok(vend.post(B, headers=H, json={"tipo": "nota", "titulo": "Visita", "texto": "ok"}).status_code == 200, "cria nota")
ok(vend.post(B, headers=H, json={"titulo": "sem tipo"}).status_code == 400, "sem tipo -> 400")
ok(vend.post(B, headers=H, json={"tipo": "mudanca"}).status_code == 422, "tipo inválido -> 422")
ok(vend.post(B, headers=H, json={"tipo": "nota", "titulo": "x", "invasor": 1}).status_code == 422, "campo desconhecido -> 422")
ok(vend.post(B, headers=H, json={"tipo": "comentario"}).status_code == 400, "comentário vazio -> 400")
ok(vend.post(f"{B}/{tarefa}", headers=H, json={"situacao": "Concluída"}).status_code == 200, "conclui a tarefa")
ok(vend.post(f"{B}/{tarefa}", headers=H, json={"tipo": "nota"}).status_code == 400, "tipo não muda")
ok(vend.post(f"{B}/{tarefa}", headers=H, json={}).status_code == 400, "alterar sem nada -> 400")
at = vend.get(B).json()
t = next(x for x in at if x["id"] == tarefa)
ok(len(at) == 3 and t["situacao"] == "Concluída" and t["titulo"] == "Enviar catálogo" and t["pode_editar"],
   "lista com alteração parcial")
ok(vend.get("/api/clientes/1/atividades").status_code == 404, "cliente inexistente -> 404")
ok(vend.post(B, headers=H, json={"tipo": "tarefa", "titulo": "x", "responsavel_id": 5}).status_code == 400,
   "vendedor não dá tarefa a outro")
ok(gest.post(B, headers=H, json={"tipo": "tarefa", "titulo": "Cobrar", "responsavel_id": 2}).status_code == 200,
   "gestor dá tarefa ao vendedor")
outra = next(x for x in vend.get(B).json() if x["titulo"] == "Cobrar")
ok(outra["pode_editar"] and not outra["pode_excluir"], "responsável altera, mas não exclui")
ok(vend.post(f"/api/atividades/{outra['id']}/excluir", headers=H).status_code == 400, "excluir é de quem escreveu")
ok(gest.post(f"/api/atividades/{tarefa}/excluir", headers=H).status_code == 200, "gestor exclui")
ok(len(vend.get(B).json()) == 3, "e some da lista")
print("\nTUDO CERTO" if not falhas else f"\n{falhas} FALHA(S)")
sys.exit(1 if falhas else 0)
