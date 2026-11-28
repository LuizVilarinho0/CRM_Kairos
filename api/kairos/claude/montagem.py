"""Liga o servidor MCP (conector de IA: Claude, ChatGPT, Copilot...) na API do Kairos.

O SDK monta um app Starlette com as rotas do OAuth e do MCP na raiz do site. Cada uma dessas rotas é registrada
na API apontando para esse app (que roda com o próprio middleware de autenticação), antes da rota do site React.
Endereço que a pessoa cola no assistente: <site>/mcp
"""
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from starlette.routing import Route

from mcp.server.auth.settings import AuthSettings, ClientRegistrationOptions, RevocationOptions
from mcp.server.mcpserver import MCPServer

from ..config import CFG
from .ferramentas import INSTRUCOES, registrar
from .provedor import Provedor

log = logging.getLogger("kairos.claude")

# caminhos do OAuth e do MCP (iguais aos do SDK); o site React não usa nenhum deles
CAMINHOS = ("/mcp", "/authorize", "/token", "/register", "/revoke",
            "/.well-known/oauth-authorization-server", "/.well-known/oauth-protected-resource/mcp",
            "/.well-known/oauth-protected-resource")


def endereco_base() -> str:
    """Endereço público do site (o primeiro de ORIGENS): https://kairos.onrender.com"""
    return (CFG.origens[0] if CFG.origens else "http://localhost:8080").rstrip("/")


def montar(app: FastAPI) -> MCPServer:
    base = endereco_base()
    servidor = MCPServer(
        name="Kairos",
        title="Kairos CRM",
        instructions=INSTRUCOES,
        auth_server_provider=Provedor(base),
        auth=AuthSettings(
            issuer_url=base,
            resource_server_url=f"{base}/mcp",
            client_registration_options=ClientRegistrationOptions(enabled=True),
            revocation_options=RevocationOptions(enabled=True),
            validate_token_resource=False,   # o token é conferido no banco (claude_access_obter)
        ),
    )
    registrar(servidor)
    asgi = servidor.streamable_http_app(streamable_http_path="/mcp", stateless_http=True, json_response=True,
                                        host=base.split("://", 1)[-1])
    rotas_sdk = {getattr(r, "path", None) for r in asgi.routes}
    for caminho in CAMINHOS:
        if caminho in rotas_sdk:
            app.router.routes.insert(0, Route(caminho, endpoint=asgi))

    # o gerenciador de sessões do MCP precisa rodar junto com a API
    anterior = app.router.lifespan_context

    @asynccontextmanager
    async def ciclo(a):
        async with servidor.session_manager.run():
            async with anterior(a) as estado:
                yield estado

    app.router.lifespan_context = ciclo
    log.info("conector de IA (MCP) em %s/mcp", base)
    return servidor
