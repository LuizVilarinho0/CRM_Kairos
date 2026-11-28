"""Contatos (pessoas) e anexos da ficha do cliente e do lead (migração 034).

Quem vê e cadastra: quem pode abrir o cliente/lead (o banco confere). Exclui: quem cadastrou/enviou ou o gestor.

Anexos: até 10 MB, só os tipos da lista abaixo. O tipo é decidido pela extensão E conferido pelo começo do arquivo
(um .pdf tem que começar como PDF, uma imagem como imagem...). Para baixar, só PDF e imagens abrem no navegador;
o resto sempre vem como download. O arquivo chega como corpo do pedido (sem formulário multipart).
"""
import hashlib
import re
import unicodedata
from typing import Literal
from urllib.parse import quote

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Path, Query, Request
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field
from starlette.concurrency import run_in_threadpool

from .. import armazenamento
from ..banco import ErroCRM, chamar, erro_http
from .sessao import usuario_logado

rotas = APIRouter(prefix="/api", tags=["pessoas-anexos"])

MAX_ANEXO = 10 * 1024 * 1024
TIPO = {"clientes": "cliente", "leads": "lead"}
Alvo = Literal["clientes", "leads"]

# extensão -> (tipo MIME, assinatura do começo do arquivo ou None, abre no navegador?)
_OLE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
_ZIP = b"PK\x03\x04"
TIPOS: dict[str, tuple[str, tuple[bytes, ...] | None, bool]] = {
    "pdf": ("application/pdf", (b"%PDF-",), True),
    "png": ("image/png", (b"\x89PNG\r\n\x1a\n",), True),
    "jpg": ("image/jpeg", (b"\xff\xd8\xff",), True),
    "jpeg": ("image/jpeg", (b"\xff\xd8\xff",), True),
    "gif": ("image/gif", (b"GIF87a", b"GIF89a"), True),
    "webp": ("image/webp", (b"RIFF",), True),
    "heic": ("image/heic", None, False),
    "doc": ("application/msword", (_OLE,), False),
    "xls": ("application/vnd.ms-excel", (_OLE,), False),
    "ppt": ("application/vnd.ms-powerpoint", (_OLE,), False),
    "docx": ("application/vnd.openxmlformats-officedocument.wordprocessingml.document", (_ZIP,), False),
    "xlsx": ("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", (_ZIP,), False),
    "pptx": ("application/vnd.openxmlformats-officedocument.presentationml.presentation", (_ZIP,), False),
    "odt": ("application/vnd.oasis.opendocument.text", (_ZIP,), False),
    "ods": ("application/vnd.oasis.opendocument.spreadsheet", (_ZIP,), False),
    "zip": ("application/zip", (_ZIP,), False),
    "txt": ("text/plain", None, False),
    "csv": ("text/csv", None, False),
    "dwg": ("image/vnd.dwg", (b"AC10",), False),
    "dxf": ("image/vnd.dxf", None, False),
    "step": ("model/step", None, False),
    "stp": ("model/step", None, False),
}
ACEITOS = ", ".join(sorted({e.upper() for e in TIPOS}))


def _tipo(t: str) -> str:
    return TIPO[t]


def _c(funcao, req: Request, **p):
    try:
        return chamar(funcao, req.state.token, **p)
    except ErroCRM as e:
        raise erro_http(e, 404 if "não encontrad" in str(e).lower() else 400) from None


def _nome_limpo(nome: str) -> str:
    """Só o nome (sem pastas), sem caracteres de controle, até 180 caracteres mantendo a extensão."""
    nome = nome.replace("\\", "/").rsplit("/", 1)[-1]
    nome = "".join(ch for ch in unicodedata.normalize("NFC", nome) if ch.isprintable() and ch not in '<>:"|?*').strip(" .")
    if len(nome) > 180:
        base, _, ext = nome.rpartition(".")
        nome = (base[: 180 - len(ext) - 1] + "." + ext) if base else nome[:180]
    return nome


# ---------------------------------------------------------------- contatos (pessoas)
class Pessoa(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    nome: str = Field(min_length=1, max_length=100)
    cargo: str | None = Field(None, max_length=80)
    telefone: str | None = Field(None, max_length=30)
    whatsapp: bool = False
    email: str | None = Field(None, max_length=120)
    obs: str | None = Field(None, max_length=500)
    principal: bool = False


@rotas.get("/{tipo}/{alvo}/pessoas")
def pessoas(req: Request, tipo: Alvo, alvo: int = Path(ge=1, le=10**12), u: dict = Depends(usuario_logado)):
    return _c("contatos_pessoas_listar", req, t=("TEXT", _tipo(tipo)), i=("BIGINT", alvo))


@rotas.post("/{tipo}/{alvo}/pessoas")
def pessoa_criar(d: Pessoa, req: Request, tipo: Alvo, alvo: int = Path(ge=1, le=10**12), u: dict = Depends(usuario_logado)):
    return _c("contato_pessoa_salvar", req, t=("TEXT", _tipo(tipo)), a=("BIGINT", alvo), i=("BIGINT", None),
              d=("JSONB", d.model_dump_json()))


@rotas.post("/{tipo}/{alvo}/pessoas/{pid}")
def pessoa_alterar(d: Pessoa, req: Request, tipo: Alvo, alvo: int = Path(ge=1, le=10**12), pid: int = Path(ge=1),
                   u: dict = Depends(usuario_logado)):
    return _c("contato_pessoa_salvar", req, t=("TEXT", _tipo(tipo)), a=("BIGINT", alvo), i=("BIGINT", pid),
              d=("JSONB", d.model_dump_json()))


@rotas.post("/pessoas/{pid}/excluir")
def pessoa_excluir(req: Request, pid: int = Path(ge=1), u: dict = Depends(usuario_logado)):
    _c("contato_pessoa_excluir", req, i=("BIGINT", pid))
    return {"ok": True}


# ---------------------------------------------------------------- anexos
@rotas.get("/anexos/espaco")
def espaco(req: Request, u: dict = Depends(usuario_logado)):
    return _c("anexos_espaco", req)


@rotas.get("/{tipo}/{alvo}/anexos")
def anexos(req: Request, tipo: Alvo, alvo: int = Path(ge=1, le=10**12), u: dict = Depends(usuario_logado)):
    return _c("anexos_listar", req, t=("TEXT", _tipo(tipo)), i=("BIGINT", alvo))


@rotas.post("/{tipo}/{alvo}/anexos")
async def anexo_enviar(req: Request, tipo: Alvo, alvo: int = Path(ge=1, le=10**12),
                       nome: str = Query(min_length=1, max_length=255), descricao: str | None = Query(None, max_length=200),
                       u: dict = Depends(usuario_logado)):
    t = _tipo(tipo)
    nome = _nome_limpo(nome)
    ext = nome.rsplit(".", 1)[-1].lower() if "." in nome else ""
    if ext not in TIPOS:
        raise HTTPException(400, f"Tipo de arquivo não aceito. Aceitos: {ACEITOS}.")
    # lê o corpo contando os bytes (o tamanho declarado pode mentir ou faltar)
    partes, total = [], 0
    async for pedaco in req.stream():
        total += len(pedaco)
        if total > MAX_ANEXO:
            raise HTTPException(413, "Arquivo maior que 10 MB.")
        partes.append(pedaco)
    dados = b"".join(partes)
    if not dados:
        raise HTTPException(400, "Arquivo vazio.")
    mime, assinaturas, _ = TIPOS[ext]
    if assinaturas and not any(dados.startswith(a) for a in assinaturas):
        raise HTTPException(400, f"O conteúdo não é de um arquivo .{ext} válido.")
    if ext == "webp" and dados[8:12] != b"WEBP":
        raise HTTPException(400, "O conteúdo não é de um arquivo .webp válido.")
    desc = (descricao or "").strip() or None
    if not armazenamento.ativo():   # sem R2: o conteúdo fica no banco
        return await run_in_threadpool(_c, "anexo_salvar", req, t=("TEXT", t), a=("BIGINT", alvo), n=("TEXT", nome),
                                       m=("TEXT", mime), d=("TEXT", desc), b=("BYTEA", dados))
    # R2: grava o conteúdo lá e registra no banco (que confere acesso e espaço); recusado, o arquivo sai do R2
    chave = armazenamento.nova_chave("anexos")
    await run_in_threadpool(armazenamento.gravar, chave, dados, mime)
    try:
        return await run_in_threadpool(_c, "anexo_salvar_r2", req, t=("TEXT", t), a=("BIGINT", alvo), n=("TEXT", nome),
                                       m=("TEXT", mime), d=("TEXT", desc), s=("INTEGER", len(dados)),
                                       h=("TEXT", hashlib.sha256(dados).hexdigest()), k=("TEXT", chave))
    except BaseException:
        await run_in_threadpool(armazenamento.apagar, [chave])
        raise


@rotas.get("/anexos/{aid}/arquivo")
def anexo_baixar(req: Request, aid: int = Path(ge=1), baixar: bool = False, u: dict = Depends(usuario_logado)):
    meta = _c("anexo_abrir", req, i=("BIGINT", aid))
    if meta.get("armazenamento") == "r2":
        dados = armazenamento.ler(meta["chave_r2"])
    else:
        dados = _c("anexo_dados", req, i=("BIGINT", aid))
    if dados is None:
        raise HTTPException(404, "Arquivo não encontrado.")
    nome = meta["nome"]
    ext = nome.rsplit(".", 1)[-1].lower() if "." in nome else ""
    mime, _, abre = TIPOS.get(ext, ("application/octet-stream", None, False))
    modo = "inline" if abre and not baixar else "attachment"
    ascii_ = re.sub(r"[^A-Za-z0-9._ -]", "_", unicodedata.normalize("NFKD", nome).encode("ascii", "ignore").decode()) or "arquivo"
    return Response(bytes(dados), media_type=mime, headers={
        "Content-Disposition": f"{modo}; filename=\"{ascii_}\"; filename*=UTF-8''{quote(nome)}",
        "Cache-Control": "private, no-store",
        # o arquivo não roda script nenhum; PDF e imagens ainda abrem no visualizador do navegador
        "Content-Security-Policy": "default-src 'none'; img-src 'self' data:; style-src 'unsafe-inline'; "
                                   "object-src 'self'; frame-ancestors 'self'",
    })


@rotas.post("/anexos/{aid}/excluir")
def anexo_excluir(req: Request, segundo_plano: BackgroundTasks, aid: int = Path(ge=1), u: dict = Depends(usuario_logado)):
    _c("anexo_excluir", req, i=("BIGINT", aid))
    segundo_plano.add_task(armazenamento.limpar_lixo)   # o arquivo sai do R2 também
    return {"ok": True}

