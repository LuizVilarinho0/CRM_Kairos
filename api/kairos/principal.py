"""API do Kairos web.

Rodar (desenvolvimento):  iniciar_web.bat   (ou: .venv\\Scripts\\python.exe -m uvicorn kairos.principal:app)
Em produção (Render, com o Cloudflare na frente) ela serve também o site (web/dist), num contêiner só (Dockerfile).
"""
import logging
import mimetypes
import time

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from starlette.middleware.gzip import DEFAULT_EXCLUDED_CONTENT_TYPES, GZipMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import empresa
from .banco import ErroCRM, SemConexao, SemPermissao, SessaoExpirada, chamar
from .config import CFG, PASTA_SITE
from .fiscal import rotas as fiscal
from .claude import montagem as claude_mcp
from .rotas import admin, atividades, campanhas, claude, clientes, conversas, conversas_arquivos, funil, hoje, integracao, oportunidades, painel, pessoas_anexos, sessao, spc, vendas
from .seguranca import Protecao

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("kairos")


class HostsAceitos(TrustedHostMiddleware):
    """Recusa hosts fora de HOSTS, menos em /api/saude: a checagem de saúde do Render chama pelo IP interno."""

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and scope.get("path") == "/api/saude" and scope.get("method") in ("GET", "HEAD"):
            await self.app(scope, receive, send)
            return
        await super().__call__(scope, receive, send)


app = FastAPI(title="Kairos", docs_url=None, redoc_url=None, openapi_url=None)   # sem documentação pública
app.add_middleware(Protecao)
app.add_middleware(HostsAceitos, allowed_hosts=list(CFG.hosts))
# respostas comprimidas: as listas (JSON) caem para ~1/6 do tamanho e o site (JavaScript) de 495 KB para 140 KB
app.add_middleware(GZipMiddleware, minimum_size=1024, exclude_content_types=DEFAULT_EXCLUDED_CONTENT_TYPES + (
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",))   # o Excel já é um zip
app.include_router(sessao.rotas)
app.include_router(painel.rotas)
app.include_router(clientes.rotas)
app.include_router(funil.rotas)   # funil de vendas (negócios)
app.include_router(hoje.rotas)   # Home: minhas tarefas; busca global
app.include_router(pessoas_anexos.rotas)   # contatos (pessoas) e anexos das fichas
app.include_router(claude.rotas)   # tela "Conectar o Claude"
app.include_router(conversas.rotas)   # conversas: chat interno da equipe
app.include_router(conversas_arquivos.rotas)   # fotos, vídeos, voz, documentos e enquetes
app.include_router(conversas.rotas_sessao)   # avisos no celular (no caminho do cookie do dispositivo confiável)
claude_mcp.montar(app)   # conector do Claude (MCP + OAuth): /mcp, /authorize, /token, /register, /revoke, .well-known
app.include_router(spc.rotas)
app.include_router(fiscal.rotas)   # módulo fiscal (calculadora da Reforma Tributária)
app.include_router(oportunidades.rotas)
app.include_router(vendas.rotas)
app.include_router(campanhas.rotas)
app.include_router(atividades.rotas)
app.include_router(admin.rotas)
app.include_router(admin.gestao)
app.include_router(integracao.rotas)


@app.exception_handler(RequestValidationError)
async def _dados_invalidos(req: Request, e: RequestValidationError):
    corpo: dict = {"detail": "Dados inválidos."}
    if req.url.path.startswith("/api/integracao/"):   # outro sistema: diz qual campo (nunca repete o valor enviado)
        corpo["erros"] = [{"campo": ".".join(str(x) for x in err.get("loc", ())[1:]), "problema": err.get("msg", "")}
                          for err in e.errors()[:20]]
    return JSONResponse(corpo, status_code=422)


@app.exception_handler(SemConexao)
async def _sem_conexao(_req: Request, e: SemConexao):
    return JSONResponse({"detail": str(e)}, status_code=503)


@app.exception_handler(ErroCRM)
async def _erro_do_banco(req: Request, e: ErroCRM):
    """Erro de regra do banco (mensagem pronta para a pessoa): 400; sessão expirada: 401 (a tela volta para o
    login); sem permissão: 403. As rotas só tratam o erro quando precisam de outra coisa (404, seguir sem o dado...)."""
    if isinstance(e, SessaoExpirada):
        sessao.esquecer(req.cookies.get(CFG.cookie_sessao))
        return JSONResponse({"detail": str(e)}, status_code=401)
    return JSONResponse({"detail": str(e)}, status_code=403 if isinstance(e, SemPermissao) else 400)


@app.exception_handler(Exception)
async def _inesperado(req: Request, e: Exception):
    log.exception("erro inesperado em %s %s", req.method, req.url.path)   # detalhe só no log, nunca na resposta
    return JSONResponse({"detail": "Erro inesperado. Tente de novo."}, status_code=500)


@app.get("/api/saude")
def saude():
    return {"ok": True}


_publico: dict = {"em": 0.0, "dados": None}


@app.get("/api/publico")
def publico():
    """Tela de entrada (antes do login): nome da empresa e se a demonstração para visitantes está ligada (banco,
    migração 048). Guardado por 60 s."""
    if _publico["dados"] is None or time.monotonic() - _publico["em"] > 60:
        try:
            demo = bool((chamar("publico", None) or {}).get("demonstracao"))
        except Exception:  # noqa: BLE001
            demo = False   # banco sem a 048 ou fora do ar: sem o botão
        nome = empresa.NOME_TELA or ("Aurora Térmica · demonstração" if demo else "")
        _publico.update(em=time.monotonic(), dados={"empresa": nome, "demonstracao": demo})
    return _publico["dados"]


# ---------------------------------------------------------------- site (React compilado)
# app instalável (PWA): o Python nem sempre conhece estes tipos (no Windows, .js pode sair como text/plain,
# e aí o navegador recusa o service worker)
mimetypes.add_type("application/manifest+json", ".webmanifest")
mimetypes.add_type("text/javascript", ".js")


@app.get("/{caminho:path}", include_in_schema=False)
def site(caminho: str):
    if caminho.startswith(("api/", ".well-known/")):   # descoberta do OAuth/MCP: nunca devolve a página do site
        raise HTTPException(404, "Não encontrado.")
    base = PASTA_SITE.resolve()
    if not base.exists():
        return JSONResponse({"detail": "Site ainda não compilado (rode iniciar_web.bat)."}, status_code=503)
    arq = (base / caminho).resolve()
    if caminho and arq.is_file() and base in arq.parents:   # nunca sai da pasta do site
        cache = "public, max-age=31536000, immutable" if "/assets/" in f"/{caminho}" else "no-cache"
        return FileResponse(arq, headers={"Cache-Control": cache})
    return FileResponse(base / "index.html", headers={"Cache-Control": "no-cache"})   # rotas do React
