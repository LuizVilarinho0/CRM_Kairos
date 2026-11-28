"""Conversas: chat interno da equipe (migração 037).

Quem lê o quê é decidido no banco: só quem participa da conversa (gestor e admin não leem as dos outros).

As LEITURAS (novidades, lista, mensagens, marcar como lida) usam só o cookie da sessão, sem passar pelo
"eu": o site pergunta sozinho a cada poucos segundos e isso não pode segurar viva uma sessão parada (a regra
de 1 hora sem uso). As ESCRITAS (enviar, editar, criar grupo...) passam pelo "eu" e contam como uso.

Se o banco ainda não tem a migração 037, as novidades respondem "indisponível" e o menu só não mostra o aviso.

Avisos no celular (Web Push, migração 038, kairos/push.py): depois de cada mensagem, já com a resposta enviada,
a API pede ao banco os aparelhos das outras pessoas da conversa e manda o aviso cifrado para cada um.
Sem a PUSH_CHAVE_PRIVADA configurada, não há avisos (o resto funciona igual).
"""
import logging
from datetime import datetime

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Path, Query, Request
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field

from .. import armazenamento, push
from ..banco import ErroCRM, SessaoExpirada, chamar
from ..config import CFG
from .sessao import token_da_sessao, usuario_logado

log = logging.getLogger("kairos.conversas")
rotas = APIRouter(prefix="/api/chat", tags=["conversas"])
ID = Path(ge=1, le=10**15)


def _ler(funcao, token, status=400, **p):
    """Leitura: erro de "conversa não encontrada" vira 404 (a tela volta para a lista)."""
    try:
        return chamar(funcao, token, **p)
    except SessaoExpirada:
        raise
    except ErroCRM as e:
        raise HTTPException(status, str(e)) from None


class Texto(BaseModel):
    model_config = ConfigDict(extra="forbid")
    texto: str = Field(min_length=1, max_length=4000)


class Lida(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ate: int = Field(ge=0, le=10**15)


class Direta(BaseModel):
    model_config = ConfigDict(extra="forbid")
    usuario_id: int = Field(ge=1, le=10**15)


class Grupo(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    nome: str = Field(min_length=1, max_length=60)
    membros: list[int] | None = Field(None, max_length=200)


class Silenciar(BaseModel):
    model_config = ConfigDict(extra="forbid")
    silenciar: bool


class Aparelho(BaseModel):
    model_config = ConfigDict(extra="forbid")
    endpoint: str = Field(min_length=20, max_length=1000)
    p256dh: str = Field(min_length=80, max_length=100, pattern=r"^[A-Za-z0-9_-]+$")
    auth: str = Field(min_length=16, max_length=30, pattern=r"^[A-Za-z0-9_-]+$")
    aparelho: str | None = Field(None, max_length=100)


class SoEndereco(BaseModel):
    model_config = ConfigDict(extra="forbid")
    endpoint: str = Field(min_length=20, max_length=1000)


def chave_push() -> str:
    return CFG.push_chave


def avisar_celulares(token: str, mensagem_id: int):
    """Em segundo plano, depois da resposta: avisa os aparelhos das outras pessoas da conversa."""
    chave = chave_push()
    if not chave:
        return
    try:
        d = chamar("chat_push_destinos", token, m=("BIGINT", mensagem_id))
    except ErroCRM as e:   # banco sem a migração 038, sessão que acabou...
        log.warning("push: sem destinos (%s)", e)
        return
    # cada mensagem é um aviso próprio no celular (etiqueta única): um não substitui o outro
    dados = {"titulo": d.get("titulo"), "texto": d.get("texto"), "url": f"/conversas/{d.get('conversa_id')}",
             "conversa": d.get("conversa_id"), "tag": f"kairos-msg-{d.get('mensagem_id') or mensagem_id}"}
    for a in d.get("aparelhos") or []:
        try:
            status = push.enviar(a, dados, chave)
        except Exception:  # noqa: BLE001 - um aparelho com problema não impede os outros
            log.exception("push: falha ao avisar um aparelho")
            continue
        if status in (404, 410):
            try:
                chamar("push_recusado", token, e=("TEXT", a["endpoint"]))
            except ErroCRM:
                pass


# ---------------------------------------------------------------- leitura (não contam como uso)
@rotas.get("/novidades")
def novidades(conversa: int | None = Query(None, ge=1, le=10**15), depois: int | None = Query(None, ge=0, le=10**15),
              desde: datetime | None = None, olhando: bool = False, token: str = Depends(token_da_sessao)):
    """olhando = a conversa está aberta e na tela: enquanto isso, essa pessoa não recebe aviso no celular dela
    (migração 040)."""
    args = dict(c=("BIGINT", conversa), d=("BIGINT", depois), s=("TIMESTAMPTZ", desde.isoformat() if desde else None))
    try:
        try:
            return chamar("chat_novidades", token, **args, o=("BOOLEAN", olhando))
        except SessaoExpirada:
            raise
        except ErroCRM as e:
            if "atualizado" not in str(e):
                raise
            return chamar("chat_novidades", token, **args)   # banco ainda sem a 040
    except SessaoExpirada:
        raise
    except ErroCRM as e:   # servidor sem a migração 037: o menu só não mostra o aviso
        log.warning("chat_novidades indisponível: %s", e)
        return {"disponivel": False, "nao_lidas": 0, "conversas": 0, "ultima": 0}


@rotas.get("/conversas")
def conversas(token: str = Depends(token_da_sessao)):
    return _ler("chat_conversas", token)


@rotas.get("/pessoas")
def pessoas(token: str = Depends(token_da_sessao)):
    return _ler("chat_pessoas", token)


@rotas.get("/conversas/{ident}/mensagens")
def mensagens(ident: int = ID, antes: int | None = Query(None, ge=1, le=10**15), token: str = Depends(token_da_sessao)):
    return _ler("chat_mensagens", token, 404, c=("BIGINT", ident), a=("BIGINT", antes))


@rotas.post("/conversas/{ident}/lida")
def lida(dados: Lida, ident: int = ID, token: str = Depends(token_da_sessao)):
    _ler("chat_lida", token, 404, c=("BIGINT", ident), a=("BIGINT", dados.ate))
    return {"ok": True}


# ---------------------------------------------------------------- escrita (contam como uso)
@rotas.post("/conversas/{ident}/mensagens")
def enviar(dados: Texto, req: Request, segundo_plano: BackgroundTasks, ident: int = ID, u: dict = Depends(usuario_logado)):
    m = chamar("chat_enviar", req.state.token, c=("BIGINT", ident), t=("TEXT", dados.texto))
    if chave_push():
        segundo_plano.add_task(avisar_celulares, req.state.token, m["id"])
    return m


@rotas.post("/mensagens/{ident}")
def editar(dados: Texto, req: Request, ident: int = ID, u: dict = Depends(usuario_logado)):
    return chamar("chat_mensagem_editar", req.state.token, i=("BIGINT", ident), t=("TEXT", dados.texto))


@rotas.post("/mensagens/{ident}/apagar")
def apagar(req: Request, segundo_plano: BackgroundTasks, ident: int = ID, u: dict = Depends(usuario_logado)):
    m = chamar("chat_mensagem_apagar", req.state.token, i=("BIGINT", ident))
    segundo_plano.add_task(armazenamento.limpar_lixo)   # arquivo da mensagem: sai do R2 também
    return m


@rotas.post("/direta")
def direta(dados: Direta, req: Request, u: dict = Depends(usuario_logado)):
    return {"id": chamar("chat_direta", req.state.token, u=("BIGINT", dados.usuario_id))}


@rotas.post("/grupos")
def criar_grupo(dados: Grupo, req: Request, u: dict = Depends(usuario_logado)):
    if not dados.membros:
        raise HTTPException(400, "Escolha pelo menos uma pessoa para o grupo.")
    return {"id": chamar("chat_grupo_salvar", req.state.token, i=("BIGINT", None), n=("TEXT", dados.nome),
                         m=("BIGINT[]", dados.membros))}


@rotas.post("/grupos/{ident}")
def alterar_grupo(dados: Grupo, req: Request, ident: int = ID, u: dict = Depends(usuario_logado)):
    return {"id": chamar("chat_grupo_salvar", req.state.token, i=("BIGINT", ident), n=("TEXT", dados.nome),
                         m=("BIGINT[]", dados.membros))}


class FotoGrupo(BaseModel):
    model_config = ConfigDict(extra="forbid")
    foto: str | None = Field(None, max_length=410_000)   # JPEG/PNG em base64 (até 300 KB); null = tirar


class Apelido(BaseModel):
    model_config = ConfigDict(extra="forbid")
    usuario_id: int = Field(ge=1, le=10**15)
    apelido: str | None = Field(None, max_length=60)   # vazio = tirar


@rotas.post("/grupos/{ident}/foto")
def grupo_foto(dados: FotoGrupo, req: Request, ident: int = ID, u: dict = Depends(usuario_logado)):
    chamar("chat_grupo_foto", req.state.token, c=("BIGINT", ident), f=("TEXT", dados.foto))
    return {"ok": True}


@rotas.get("/conversas/{ident}/foto")
def grupo_foto_ver(ident: int = ID, token: str = Depends(token_da_sessao)):
    """A foto do grupo. O endereço leva a versão (?v=...): o navegador guarda e só busca de novo quando muda."""
    dados = _ler("chat_grupo_foto_dados", token, 404, c=("BIGINT", ident))
    if not dados:
        raise HTTPException(404, "Grupo sem foto.")
    dados = bytes(dados)
    tipo = "image/png" if dados.startswith(b"\x89PNG") else "image/jpeg"
    return Response(dados, media_type=tipo, headers={"Cache-Control": "private, max-age=31536000",
                                                     "Content-Security-Policy": "default-src 'none'"})


@rotas.post("/apelidos")
def apelido(dados: Apelido, req: Request, u: dict = Depends(usuario_logado)):
    """Apelido de um colega: só quem deu vê (migração 044)."""
    chamar("chat_apelido_definir", req.state.token, u=("BIGINT", dados.usuario_id), a=("TEXT", dados.apelido))
    return {"ok": True}


@rotas.post("/conversas/{ident}/sair")
def sair(req: Request, segundo_plano: BackgroundTasks, ident: int = ID, u: dict = Depends(usuario_logado)):
    chamar("chat_sair", req.state.token, c=("BIGINT", ident))
    segundo_plano.add_task(armazenamento.limpar_lixo)   # grupo que acabou: os arquivos saem do R2
    return {"ok": True}


@rotas.post("/conversas/{ident}/silenciar")
def silenciar(dados: Silenciar, req: Request, ident: int = ID, u: dict = Depends(usuario_logado)):
    chamar("chat_silenciar", req.state.token, c=("BIGINT", ident), s=("BOOLEAN", dados.silenciar))
    return {"ok": True}


# ---------------------------------------------------------------- avisos no celular (migração 038)
@rotas.get("/push")
def push_chave(token: str = Depends(token_da_sessao)):
    """A chave pública para o navegador autorizar (null = o servidor não manda avisos)."""
    chave = chave_push()
    return {"chave": push.chave_publica(chave) if chave else None}


def _conferir_aparelho(dados: Aparelho):
    if not chave_push():
        raise HTTPException(400, "Os avisos no celular ainda não foram ligados no servidor.")
    if not push.endereco_aceito(dados.endpoint):
        raise HTTPException(400, "Este navegador usa um serviço de avisos que o Kairos não reconhece.")


@rotas.post("/push/inscrever")
def push_inscrever(dados: Aparelho, token: str = Depends(token_da_sessao)):
    """Endereço antigo (service worker de antes da migração 039): autoriza sem o "confiar neste dispositivo"."""
    _conferir_aparelho(dados)
    _ler("push_inscrever", token, e=("TEXT", dados.endpoint), p=("TEXT", dados.p256dh), a=("TEXT", dados.auth),
         d=("TEXT", dados.aparelho))
    return {"ok": True, "guardado": False}


# Fica em /api/sessao porque o cookie do "confiar neste dispositivo" só vai para esse caminho.
rotas_sessao = APIRouter(prefix="/api/sessao", tags=["conversas"])


@rotas_sessao.post("/avisos")
def avisos_inscrever(dados: Aparelho, req: Request, token: str = Depends(token_da_sessao)):
    """Liga (ou atualiza) os avisos neste aparelho. guardado = aparelho confiável: recebe com o app fechado.
    Senão, recebe só enquanto a sessão valer (migração 039)."""
    _conferir_aparelho(dados)
    args = dict(e=("TEXT", dados.endpoint), p=("TEXT", dados.p256dh), a=("TEXT", dados.auth), d=("TEXT", dados.aparelho))
    try:
        guardado = chamar("push_inscrever", token, **args, k=("TEXT", req.cookies.get(CFG.cookie_dispositivo)))
    except SessaoExpirada:
        raise
    except ErroCRM as e:
        if "atualizado" not in str(e):   # outro erro (dados inválidos...): mostra
            raise HTTPException(400, str(e)) from None
        _ler("push_inscrever", token, **args)   # banco ainda sem a 039: liga do jeito antigo
        guardado = False
    return {"ok": True, "guardado": bool(guardado)}


@rotas.post("/push/remover")
def push_remover(dados: SoEndereco, token: str = Depends(token_da_sessao)):
    _ler("push_remover", token, e=("TEXT", dados.endpoint))
    return {"ok": True}
