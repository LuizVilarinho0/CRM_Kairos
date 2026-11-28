"""O que o assistente de IA (Claude, ChatGPT...) pode fazer no Kairos. Tudo passa pelas funções do banco COM A SESSÃO DA PESSOA:
o assistente vê e faz exatamente o que ela veria/faria no site (carteira, telas, horário de acesso...).

Leitura: buscar, ficha do cliente/lead, minhas tarefas, carteira, negócios, painel de vendas.
Escrita (sem apagar nada): criar tarefa, registrar nota, criar negócio, mover negócio de etapa.
"""
import json
import threading
from datetime import date
from typing import Annotated, Literal

import anyio
from pydantic import Field

from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

from .. import empresa
from ..banco import ErroCRM, SessaoExpirada, chamar
from .provedor import hash_token

INSTRUCOES = (
    f"Você está conectado ao Kairos, o CRM da {empresa.NOME} ({empresa.DESCRICAO}), "
    "com as permissões da pessoa que conectou: ela só vê os clientes da carteira dela (o gestor vê todos). "
    "Responda em português do Brasil. Valores em R$. Antes de criar tarefa, nota ou negócio, confirme com a pessoa "
    "o que vai ser criado. Não invente dados: se uma ferramenta não trouxer a informação, diga isso."
)

LEITURA = ToolAnnotations(read_only_hint=True, open_world_hint=False)
ESCRITA = ToolAnnotations(read_only_hint=False, destructive_hint=False, idempotent_hint=False, open_world_hint=False)

# token de acesso (hash) -> sessão do banco da pessoa (criada na primeira chamada; refeita se expirar)
_sessoes: dict[str, str] = {}
_trava = threading.Lock()


def _sessao(h: str, nova: bool = False) -> str:
    with _trava:
        if not nova and h in _sessoes:
            return _sessoes[h]
    s = chamar("claude_sessao", None, h=("TEXT", h))
    with _trava:
        if len(_sessoes) > 5000:
            _sessoes.clear()
        _sessoes[h] = s
    return s


def _chamar_sync(funcao: str, **p):
    tok = get_access_token()
    if tok is None:
        raise ToolError("Conexão sem autorização. Conecte o Kairos de novo no seu assistente de IA.")
    h = hash_token(tok.token)
    try:
        try:
            return chamar(funcao, _sessao(h), **p)
        except SessaoExpirada:
            return chamar(funcao, _sessao(h, nova=True), **p)   # sessão do banco caiu (1 h parada): refaz uma vez
    except ErroCRM as e:
        raise ToolError(str(e)) from None


async def _db(funcao: str, **p):
    return await anyio.to_thread.run_sync(lambda: _chamar_sync(funcao, **p))


def _so(d: dict | None, *chaves) -> dict:
    return {k: d.get(k) for k in chaves if d and d.get(k) not in (None, "", [])}


def registrar(mcp) -> None:
    """Registra as ferramentas no servidor MCP."""

    @mcp.tool(annotations=LEITURA)
    async def buscar(texto: Annotated[str, Field(min_length=2, max_length=100, description="Nome, código, CNPJ/CPF, telefone, e-mail ou cidade")]) -> dict:
        """Busca clientes (do ERP) e leads (OpenBot) que a pessoa pode ver. Use para achar o código do cliente antes de abrir a ficha."""
        return await _db("busca_global", t=("TEXT", texto.strip()), l=("INTEGER", 10))

    @mcp.tool(annotations=LEITURA)
    async def ficha_cliente(codigo: Annotated[int, Field(ge=1, description="Código do cliente no ERP")]) -> dict:
        """Ficha do cliente: cadastro, compras dos últimos 2 anos, orçamentos/pedidos em aberto, últimos contatos, tarefas e notas."""
        f = await _db("cliente_abrir", c=("BIGINT", codigo))
        try:
            ativ = await _db("atividades_listar", c=("BIGINT", codigo))
        except ToolError:
            ativ = []
        c = f.get("cliente") or {}
        return {
            "cliente": _so(c, "codigo", "nome", "documento", "tipo_doc", "telefone", "email", "status", "cidade_uf", "responsavel",
                           "cnae", "situacao_receita", "vendedor", "ultima_compra", "dias_sem_comprar", "valor_12m", "compras_12m",
                           "proximo_contato", "problemas", "alertas", "categoria"),
            "em_aberto": f.get("em_aberto") or [],
            "compras_recentes": [_so(x, "tipo", "numero", "emitido_em", "valor_total") for x in (f.get("compras") or [])[:10]],
            "ultimos_contatos": [_so(x, "em", "autor", "canal", "resultado", "obs") for x in (f.get("historico") or [])[:10]],
            "tarefas_abertas": [_so(a, "id", "titulo", "prazo", "prioridade", "situacao", "responsavel") for a in ativ
                                if a.get("tipo") == "tarefa" and a.get("situacao") in ("A fazer", "Em andamento")],
            "notas_recentes": [_so(a, "titulo", "texto", "autor", "em") for a in ativ if a.get("tipo") in ("nota", "comentario")][:8],
        }

    @mcp.tool(annotations=LEITURA)
    async def ficha_lead(id: Annotated[int, Field(ge=1, description="Número do lead")]) -> dict:
        """Ficha de um lead (empresa que veio do OpenBot ou de importação): dados, pesquisa, Receita e contatos registrados."""
        lead = await _db("lead_abrir", i=("BIGINT", id))
        return {k: v for k, v in lead.items() if k not in ("acesso",)}

    @mcp.tool(annotations=LEITURA)
    async def minhas_tarefas(dias: Annotated[int, Field(ge=0, le=60, description="Quantos dias à frente")] = 7) -> dict:
        """Tarefas da pessoa (atrasadas, de hoje e dos próximos dias) e os retornos de contato que ela agendou."""
        return await _db("minhas_tarefas", d=("INTEGER", dias))

    @mcp.tool(annotations=LEITURA)
    async def carteira(filtro: Literal["prioridade", "retorno_vencido", "sem_comprar_90_dias", "novos", "contato_a_revisar"] = "prioridade",
                       limite: Annotated[int, Field(ge=1, le=100)] = 30) -> dict:
        """Clientes da carteira (o gestor vê todas), ordenados pela prioridade sugerida, com filtro opcional."""
        from ..rotas.clientes import enriquecer
        lista = [enriquecer(c) for c in (await _db("carteira", v=("BIGINT", None)) or [])]
        teste = {"prioridade": lambda c: True, "retorno_vencido": lambda c: c["marcas"]["retorno"],
                 "sem_comprar_90_dias": lambda c: c["marcas"]["parado90"], "novos": lambda c: c["marcas"]["novo"],
                 "contato_a_revisar": lambda c: c["marcas"]["revisar"]}[filtro]
        escolhidos = sorted((c for c in lista if teste(c)), key=lambda c: -c["prioridade"])
        return {"total": len(escolhidos), "clientes": [
            _so(c, "codigo", "nome", "cidade_uf", "status", "prioridade", "motivo_prioridade", "dias_sem_comprar", "valor_12m",
                "proximo_contato", "vendedor", "telefone") for c in escolhidos[:limite]]}

    @mcp.tool(annotations=LEITURA)
    async def negocios(situacao: Literal["aberto", "ganho", "perdido", "todos"] = "aberto",
                       busca: Annotated[str | None, Field(max_length=100)] = None) -> dict:
        """Negócios do Funil de vendas (o vendedor vê os dele; o gestor, todos): etapa, valor, probabilidade, previsão, dias parado."""
        f = {"situacao": situacao, **({"busca": busca.strip()} if busca and busca.strip() else {})}
        lst = await _db("negocios_listar", f=("JSONB", json.dumps(f)))
        return {"total": len(lst), "valor_total": round(sum(float(n["valor"]) for n in lst), 2), "negocios": [
            _so(n, "id", "titulo", "alvo_nome", "cliente_codigo", "lead_id", "etapa", "situacao", "valor", "probabilidade",
                "previsao", "dias_parado", "dono", "motivo_perda", "origem") for n in lst[:100]]}

    @mcp.tool(annotations=LEITURA)
    async def negocio(id: Annotated[int, Field(ge=1)]) -> dict:
        """Detalhe de um negócio do funil, com o histórico (mudanças de etapa, ganho/perda)."""
        return await _db("negocio_abrir", i=("BIGINT", id))

    @mcp.tool(annotations=LEITURA)
    async def painel_vendas(mes: Annotated[str | None, Field(pattern=r"^\d{4}-\d{2}$", description="Mês AAAA-MM; vazio = mês atual")] = None) -> dict:
        """Painel de vendas do mês: realizado, meta, projeção, funil orçamento→pedido→faturado e ranking (o vendedor vê só o dele)."""
        inicio = date.fromisoformat(f"{mes}-01") if mes else None
        d = await _db("dashboard", m=("DATE", inicio), v=("BIGINT", None))
        return {k: v for k, v in d.items() if k != "diario"}

    @mcp.tool(annotations=ESCRITA)
    async def criar_tarefa(cliente_codigo: Annotated[int, Field(ge=1)],
                           titulo: Annotated[str, Field(min_length=1, max_length=200)],
                           prazo: Annotated[date | None, Field(description="Data AAAA-MM-DD")] = None,
                           prioridade: Literal["Baixa", "Média", "Alta"] = "Média",
                           descricao: Annotated[str | None, Field(max_length=2000)] = None) -> dict:
        """Cria uma tarefa na linha do tempo do cliente, com a pessoa conectada como responsável."""
        d = {"tipo": "tarefa", "titulo": titulo.strip(), "prioridade": prioridade, "texto": (descricao or "").strip() or None,
             "prazo": prazo.isoformat() if prazo else None}
        tid = await _db("atividade_salvar", c=("BIGINT", cliente_codigo), i=("BIGINT", None), d=("JSONB", json.dumps(d)))
        return {"ok": True, "tarefa_id": tid}

    @mcp.tool(annotations=ESCRITA)
    async def registrar_nota(cliente_codigo: Annotated[int, Field(ge=1)],
                             titulo: Annotated[str, Field(min_length=1, max_length=200)],
                             texto: Annotated[str, Field(min_length=1, max_length=8000)]) -> dict:
        """Registra uma nota na linha do tempo do cliente (ex.: resumo de uma reunião ou visita)."""
        nid = await _db("atividade_salvar", c=("BIGINT", cliente_codigo), i=("BIGINT", None),
                        d=("JSONB", json.dumps({"tipo": "nota", "titulo": titulo.strip(), "texto": texto.strip()})))
        return {"ok": True, "nota_id": nid}

    @mcp.tool(annotations=ESCRITA)
    async def criar_negocio(titulo: Annotated[str, Field(min_length=1, max_length=150)],
                            cliente_codigo: Annotated[int | None, Field(ge=1)] = None,
                            lead_id: Annotated[int | None, Field(ge=1)] = None,
                            valor: Annotated[float, Field(ge=0, le=9_999_999_999)] = 0,
                            previsao: Annotated[date | None, Field(description="Previsão de fechamento AAAA-MM-DD")] = None) -> dict:
        """Cria um negócio no Funil de vendas (primeira etapa) para um cliente OU um lead."""
        if bool(cliente_codigo) == bool(lead_id):
            raise ToolError("Informe o código do cliente OU o número do lead.")
        d = {"titulo": titulo.strip(), "valor": round(valor, 2), "previsao": previsao.isoformat() if previsao else None,
             **({"cliente_codigo": cliente_codigo} if cliente_codigo else {"lead_id": lead_id})}
        nid = await _db("negocio_salvar", i=("BIGINT", None), d=("JSONB", json.dumps(d)))
        return {"ok": True, "negocio_id": nid}

    @mcp.tool(annotations=ESCRITA)
    async def mover_negocio(id: Annotated[int, Field(ge=1)],
                            etapa: Annotated[str, Field(min_length=1, max_length=40, description="Nome da etapa, ex.: Orçamento")]) -> dict:
        """Muda o negócio de etapa no funil (só etapas abertas; ganhar/perder é feito pela pessoa no Kairos)."""
        op = await _db("funil_opcoes")
        alvo = next((e for e in op["etapas"] if e["tipo"] == "aberta" and e["nome"].lower() == etapa.strip().lower()), None)
        if not alvo:
            raise ToolError("Etapa não encontrada. Etapas: " + ", ".join(e["nome"] for e in op["etapas"] if e["tipo"] == "aberta"))
        n = await _db("negocio_mover", i=("BIGINT", id), e=("BIGINT", alvo["id"]))
        return {"ok": True, "etapa": n.get("etapa")}
