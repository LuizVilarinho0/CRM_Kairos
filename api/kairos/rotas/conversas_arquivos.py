"""Conversas: fotos, vídeos, câmera, áudio, mensagem de voz, documentos e enquetes (migração 041).

- O arquivo vem cru no corpo do pedido (como os anexos das fichas). A API confere o TIPO PELO CONTEÚDO (os
  primeiros bytes), não só pela extensão, antes de gravar. Limites: foto 5 MB, vídeo 16 MB, áudio/voz/documento
  10 MB (o banco confere de novo, e também o espaço total das conversas).
- Abrir o arquivo: só quem participa da conversa (o banco confere). Entrega em pedaços (Range): o vídeo toca no
  iPhone, que pede o arquivo aos poucos, sem o servidor ler o arquivo inteiro a cada pedaço.
- Abrir arquivo não conta como uso da sessão (como ler as mensagens).
"""
import re
import unicodedata
from typing import Literal
from urllib.parse import quote

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Path, Query, Request
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field
from starlette.concurrency import run_in_threadpool

from .. import armazenamento
from ..banco import ErroCRM, SessaoExpirada, chamar
from . import conversas
from .pessoas_anexos import TIPOS as TIPOS_DOCUMENTO
from .pessoas_anexos import _nome_limpo
from .sessao import token_da_sessao, usuario_logado

rotas = APIRouter(prefix="/api/chat", tags=["conversas"])
ID = Path(ge=1, le=10**15)
MB = 1024 * 1024
LIMITE = {"imagem": 5 * MB, "video": 16 * MB, "audio": 10 * MB, "voz": 10 * MB, "documento": 10 * MB}
PEDACO = 2 * MB   # vídeo/áudio pedidos aos pedaços: no máximo 2 MB por resposta
Categoria = Literal["imagem", "video", "audio", "voz", "documento"]


def _ftyp(d: bytes) -> bool:   # MP4, MOV, M4A, 3GP: "ftyp" a partir do 5º byte
    return d[4:8] == b"ftyp"


def _webm(d: bytes) -> bool:
    return d.startswith(b"\x1a\x45\xdf\xa3")


def _mp3(d: bytes) -> bool:
    return d.startswith(b"ID3") or (len(d) > 1 and d[0] == 0xFF and d[1] & 0xE0 == 0xE0)


# extensão -> (tipo MIME, conferência do conteúdo)
MIDIA: dict[str, dict[str, tuple[str, object]]] = {
    "imagem": {
        "jpg": ("image/jpeg", lambda d: d.startswith(b"\xff\xd8\xff")),
        "jpeg": ("image/jpeg", lambda d: d.startswith(b"\xff\xd8\xff")),
        "png": ("image/png", lambda d: d.startswith(b"\x89PNG\r\n\x1a\n")),
        "gif": ("image/gif", lambda d: d[:6] in (b"GIF87a", b"GIF89a")),
        "webp": ("image/webp", lambda d: d.startswith(b"RIFF") and d[8:12] == b"WEBP"),
    },
    "video": {
        "mp4": ("video/mp4", _ftyp), "m4v": ("video/mp4", _ftyp), "mov": ("video/quicktime", _ftyp),
        "3gp": ("video/3gpp", _ftyp), "webm": ("video/webm", _webm),
    },
    "audio": {
        "m4a": ("audio/mp4", _ftyp), "mp4": ("audio/mp4", _ftyp), "aac": ("audio/aac", lambda d: d[:2] in (b"\xff\xf1", b"\xff\xf9")),
        "mp3": ("audio/mpeg", _mp3), "ogg": ("audio/ogg", lambda d: d.startswith(b"OggS")),
        "opus": ("audio/ogg", lambda d: d.startswith(b"OggS")), "webm": ("audio/webm", _webm),
        "weba": ("audio/webm", _webm), "wav": ("audio/wav", lambda d: d.startswith(b"RIFF") and d[8:12] == b"WAVE"),
    },
}
MIDIA["voz"] = MIDIA["audio"]
ABRE_NO_NAVEGADOR = {"imagem", "video", "audio", "voz"}


def _tipo(categoria: str, nome: str, dados: bytes) -> str:
    """O tipo MIME do arquivo, se a extensão é aceita na categoria E o conteúdo bate com ela."""
    ext = nome.rsplit(".", 1)[-1].lower() if "." in nome else ""
    if categoria == "documento":
        if ext not in TIPOS_DOCUMENTO:
            aceitos = ", ".join(sorted({e.upper() for e in TIPOS_DOCUMENTO}))
            raise HTTPException(400, f"Tipo de documento não aceito. Aceitos: {aceitos}.")
        mime, assinaturas, _ = TIPOS_DOCUMENTO[ext]
        if (assinaturas and not any(dados.startswith(a) for a in assinaturas)) or (ext == "webp" and dados[8:12] != b"WEBP"):
            raise HTTPException(400, f"O conteúdo não é de um arquivo .{ext} válido.")
        return mime
    tipos = MIDIA[categoria]
    if ext not in tipos:
        raise HTTPException(400, f"Formato não aceito. Aceitos: {', '.join(sorted(e.upper() for e in tipos))}.")
    mime, confere = tipos[ext]
    if not confere(dados):   # type: ignore[operator]
        raise HTTPException(400, f"O conteúdo não é de um arquivo .{ext} válido.")
    return mime


def _avisar(token: str, msg: dict, segundo_plano: BackgroundTasks):
    if conversas.chave_push():
        segundo_plano.add_task(conversas.avisar_celulares, token, msg["id"])


@rotas.post("/conversas/{ident}/arquivos")
async def arquivo_enviar(req: Request, segundo_plano: BackgroundTasks, ident: int = ID,
                         categoria: Categoria = Query(...), nome: str = Query(min_length=1, max_length=255),
                         legenda: str | None = Query(None, max_length=4000),
                         largura: int | None = Query(None, ge=1, le=20000), altura: int | None = Query(None, ge=1, le=20000),
                         duracao: int | None = Query(None, ge=0, le=36_000_000), u: dict = Depends(usuario_logado)):
    nome = _nome_limpo(nome) or "arquivo"
    limite = LIMITE[categoria]
    partes, total = [], 0
    async for pedaco in req.stream():   # conta os bytes (o tamanho declarado pode mentir ou faltar)
        total += len(pedaco)
        if total > limite:
            raise HTTPException(413, f"Arquivo grande demais (máximo {limite // MB} MB).")
        partes.append(pedaco)
    dados = b"".join(partes)
    if not dados:
        raise HTTPException(400, "Arquivo vazio.")
    mime = _tipo(categoria, nome, dados)
    token = req.state.token
    if not armazenamento.ativo():   # sem R2: o conteúdo fica no banco
        msg = await run_in_threadpool(
            chamar, "chat_arquivo_enviar", token, c=("BIGINT", ident), g=("TEXT", categoria), n=("TEXT", nome),
            t=("TEXT", mime), b=("BYTEA", dados), l=("TEXT", legenda), w=("INTEGER", largura), h=("INTEGER", altura),
            d=("INTEGER", duracao))
    else:   # R2: grava lá e registra no banco (que confere acesso e espaço); recusado, o arquivo sai do R2
        chave = armazenamento.nova_chave("conversas")
        await run_in_threadpool(armazenamento.gravar, chave, dados, mime)
        try:
            msg = await run_in_threadpool(
                chamar, "chat_arquivo_enviar_r2", token, c=("BIGINT", ident), g=("TEXT", categoria), n=("TEXT", nome),
                t=("TEXT", mime), s=("INTEGER", len(dados)), k=("TEXT", chave), l=("TEXT", legenda),
                w=("INTEGER", largura), h=("INTEGER", altura), d=("INTEGER", duracao))
        except BaseException:
            await run_in_threadpool(armazenamento.apagar, [chave])
            raise
    _avisar(token, msg, segundo_plano)
    return msg


_RANGE = re.compile(r"^bytes=(\d*)-(\d*)$")


@rotas.get("/arquivos/{ident}")
def arquivo_abrir(req: Request, ident: int = ID, baixar: bool = False, token: str = Depends(token_da_sessao)):
    try:
        meta = chamar("chat_arquivo", token, a=("BIGINT", ident))
    except SessaoExpirada:
        raise
    except ErroCRM as e:
        raise HTTPException(404, str(e)) from None
    total = int(meta["tamanho"])
    inicio, fim, status = 0, total - 1, 200
    pedido = _RANGE.match(req.headers.get("range", "").strip())
    if pedido and (pedido.group(1) or pedido.group(2)):
        if pedido.group(1):
            inicio = int(pedido.group(1))
            fim = min(int(pedido.group(2)) if pedido.group(2) else inicio + PEDACO - 1, total - 1, inicio + PEDACO - 1)
        else:   # "bytes=-500": os últimos 500 bytes
            inicio = max(0, total - int(pedido.group(2)))
        if inicio >= total or fim < inicio:
            return Response(status_code=416, headers={"Content-Range": f"bytes */{total}"})
        status = 206
    if meta.get("armazenamento") == "r2":
        dados = armazenamento.ler(meta["chave_r2"], inicio, fim)
    else:
        dados = chamar("chat_arquivo_pedaco", token, a=("BIGINT", ident), i=("INTEGER", inicio), t=("INTEGER", fim - inicio + 1))
    if dados is None:
        raise HTTPException(404, "Arquivo não encontrado.")
    nome = meta["nome"]
    abre = meta["categoria"] in ABRE_NO_NAVEGADOR or meta["tipo"] == "application/pdf"
    ascii_ = re.sub(r"[^A-Za-z0-9._ -]", "_", unicodedata.normalize("NFKD", nome).encode("ascii", "ignore").decode()) or "arquivo"
    cab = {
        "Content-Disposition": f"{'attachment' if baixar or not abre else 'inline'}; filename=\"{ascii_}\"; filename*=UTF-8''{quote(nome)}",
        "Accept-Ranges": "bytes",
        # o conteúdo de um arquivo nunca muda (o id é novo a cada envio): o navegador guarda por 1 dia
        "Cache-Control": "private, max-age=86400",
        # o arquivo não roda script nenhum (PDF, imagem e vídeo ainda abrem no visualizador do navegador)
        "Content-Security-Policy": "default-src 'none'; img-src 'self' data:; media-src 'self'; style-src 'unsafe-inline'; "
                                   "object-src 'self'; frame-ancestors 'self'",
    }
    if status == 206:
        cab["Content-Range"] = f"bytes {inicio}-{inicio + len(dados) - 1}/{total}"
    return Response(bytes(dados), status_code=status, media_type=meta["tipo"], headers=cab)


class Enquete(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    pergunta: str = Field(min_length=1, max_length=200)
    opcoes: list[str] = Field(min_length=2, max_length=12)
    multipla: bool = False


class Voto(BaseModel):
    model_config = ConfigDict(extra="forbid")
    opcoes: list[int] = Field(max_length=12)


@rotas.post("/conversas/{ident}/enquetes")
def enquete_criar(dados: Enquete, req: Request, segundo_plano: BackgroundTasks, ident: int = ID,
                  u: dict = Depends(usuario_logado)):
    if any(len(o) > 100 for o in dados.opcoes):
        raise HTTPException(400, "Cada opção pode ter até 100 caracteres.")
    msg = chamar("chat_enquete_criar", req.state.token, c=("BIGINT", ident), p=("TEXT", dados.pergunta),
                 o=("TEXT[]", dados.opcoes), m=("BOOLEAN", dados.multipla))
    _avisar(req.state.token, msg, segundo_plano)
    return msg


@rotas.post("/mensagens/{ident}/votar")
def votar(dados: Voto, req: Request, ident: int = ID, u: dict = Depends(usuario_logado)):
    if any(o < 0 or o > 11 for o in dados.opcoes):
        raise HTTPException(400, "Opção inválida.")
    return chamar("chat_votar", req.state.token, m=("BIGINT", ident), o=("INTEGER[]", dados.opcoes))
