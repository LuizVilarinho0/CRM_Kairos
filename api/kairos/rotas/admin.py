"""Administração pela web: usuários, perfis, senhas, fotos, SPC, verificação em 2 etapas (e dispositivos
confiáveis) e horário de acesso (liberações fora do expediente).

Tudo exige a tela "usuarios" (só a conta admin a tem). O banco confere de novo em cada função
(crm._exigir_tela('usuarios')): mesmo que alguém pule a API, não passa.
Opcional: ADMIN_IPS no api/.env limita estas rotas a endereços de rede da empresa.
Erros do banco viram resposta em principal.py (400; sessão expirada, 401).
"""
import base64
import ipaddress
from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Request
from pydantic import BaseModel, Field, field_validator

from ..banco import ErroCRM, chamar, juntos
from ..config import CFG
from ..seguranca import ip_cliente
from .clientes import Ramo
from .sessao import exigir_tela, usuario_logado

rotas = APIRouter(prefix="/api/admin", tags=["administração"])
TELAS_VALIDAS = ("dashboard", "relatorio", "ultimas", "funil", "carteira", "oportunidades", "contatos", "campanhas",
                 "metas", "usuarios", "spc", "fiscal_simulador", "fiscal_classificacao")


def _ip_permitido(req: Request) -> bool:
    if not CFG.admin_ips:
        return True
    try:
        ip = ipaddress.ip_address(ip_cliente(req))
    except ValueError:
        return False
    return any(ip in rede for rede in CFG.admin_ips)


def _admin(req: Request, u: dict = Depends(exigir_tela("usuarios"))) -> dict:
    if not _ip_permitido(req):
        raise HTTPException(403, "A administração só pode ser usada da rede da empresa.")
    return u


def _foto_valida(b64: str | None) -> str | None:
    """Foto em JPEG/PNG (base64), até 300 KB. O site já manda recortada e pequena (256 px)."""
    if not b64:
        return None
    try:
        bruto = base64.b64decode(b64, validate=True)
    except ValueError:
        raise HTTPException(400, "Imagem inválida.") from None
    if len(bruto) > 300_000:
        raise HTTPException(400, "A foto é grande demais (máximo 300 KB).")
    if not (bruto[:3] == b"\xff\xd8\xff" or bruto[:4] == b"\x89PNG"):
        raise HTTPException(400, "A foto precisa ser JPEG ou PNG.")
    return b64


# ---------------------------------------------------------------- leitura
def _opcional(funcao: str, token: str, vazio, sem_migracao):
    """Parte da tela que depende de uma migração mais nova: sem ela, a tela abre sem essa parte."""
    try:
        return chamar(funcao, token) or vazio
    except ErroCRM:
        return sem_migracao


@rotas.get("/usuarios")
def usuarios(req: Request, u: dict = Depends(_admin)):
    t = req.state.token
    # as 6 consultas ao mesmo tempo (cada uma na sua conexão): a tela espera a mais demorada, não a soma
    usuarios_, perfis, vendedores, mfa, dispositivos, recuperacoes = juntos(
        lambda: chamar("usuarios_listar", t),
        lambda: chamar("perfis_listar", t),
        lambda: chamar("vendedores_listar", t),
        lambda: _opcional("mfa_situacao", t, {}, None),           # migração 016
        lambda: _opcional("dispositivos_situacao", t, {}, None),  # migração 017
        lambda: _opcional("recuperacoes_avisos", t, [], []),      # migração 018
    )
    return {"usuarios": usuarios_, "perfis": perfis, "vendedores": vendedores, "mfa": mfa,
            "dispositivos": dispositivos, "recuperacoes": recuperacoes, "eu": u["id"]}


@rotas.post("/recuperacoes/vistas")
def recuperacoes_vistas(req: Request, u: dict = Depends(_admin)):
    """O admin viu o aviso de quem redefiniu a própria senha ("Esqueceu a senha?")."""
    chamar("recuperacoes_avisos_vistos", req.state.token)
    return {"ok": True}


# ---------------------------------------------------------------- usuários
class Usuario(BaseModel):
    nome: str = Field(min_length=1, max_length=100)
    login: str = Field(min_length=3, max_length=50, pattern=r"^[a-z0-9._-]+$")
    perfil_id: int = Field(ge=1)
    vendedor_id: int | None = Field(None, ge=1)
    telas: list[str] | None = None
    pode_consultar_spc: bool = False
    senha: str | None = Field(None, max_length=200)

    @field_validator("telas")
    @classmethod
    def _telas(cls, v):
        if v is not None and any(t not in TELAS_VALIDAS for t in v):
            raise ValueError("tela inválida")
        return v


def _dados_usuario(d: Usuario) -> str:
    return d.model_dump_json(exclude_none=False, exclude={"senha"} if d.senha is None else set())


@rotas.post("/usuarios")
def criar_usuario(d: Usuario, req: Request, u: dict = Depends(_admin)):
    if not d.senha:
        raise HTTPException(400, "Informe a senha provisória.")
    return {"id": chamar("usuario_salvar", req.state.token, i=("BIGINT", None), d=("JSONB", _dados_usuario(d)))}


@rotas.post("/usuarios/{uid}")
def editar_usuario(d: Usuario, req: Request, uid: int = Path(ge=1), u: dict = Depends(_admin)):
    d.senha = None   # senha de quem já existe muda só por "Redefinir senha"
    return {"id": chamar("usuario_salvar", req.state.token, i=("BIGINT", uid), d=("JSONB", _dados_usuario(d)))}


class Foto(BaseModel):
    foto: str | None = Field(None, max_length=420_000)


@rotas.post("/usuarios/{uid}/foto")
def foto_usuario(d: Foto, req: Request, uid: int = Path(ge=1), u: dict = Depends(_admin)):
    chamar("usuario_foto_definir", req.state.token, i=("BIGINT", uid), f=("TEXT", _foto_valida(d.foto)))
    return {"ok": True}


class Senha(BaseModel):
    senha: str = Field(min_length=1, max_length=200)


@rotas.post("/usuarios/{uid}/senha")
def redefinir_senha(d: Senha, req: Request, uid: int = Path(ge=1), u: dict = Depends(_admin)):
    chamar("usuario_redefinir_senha", req.state.token, i=("BIGINT", uid), s=("TEXT", d.senha))
    return {"ok": True}


class Ativo(BaseModel):
    ativo: bool


@rotas.post("/usuarios/{uid}/ativo")
def definir_ativo(d: Ativo, req: Request, uid: int = Path(ge=1), u: dict = Depends(_admin)):
    chamar("usuario_definir_ativo", req.state.token, i=("BIGINT", uid), a=("BOOLEAN", d.ativo))
    return {"ok": True}


class Spc(BaseModel):
    pode: bool


@rotas.post("/usuarios/{uid}/spc")
def definir_spc(d: Spc, req: Request, uid: int = Path(ge=1), u: dict = Depends(_admin)):
    chamar("usuario_definir_spc", req.state.token, i=("BIGINT", uid), p=("BOOLEAN", d.pode))
    return {"ok": True}


@rotas.post("/usuarios/{uid}/zerar-2-etapas")
def zerar_mfa(req: Request, uid: int = Path(ge=1), u: dict = Depends(_admin)):
    if uid == u["id"]:
        raise HTTPException(400, "Você não pode zerar a sua própria verificação em duas etapas por aqui.")
    chamar("mfa_redefinir", req.state.token, i=("BIGINT", uid))
    return {"ok": True}


@rotas.post("/usuarios/{uid}/esquecer-dispositivos")
def esquecer_dispositivos(req: Request, uid: int = Path(ge=1), u: dict = Depends(_admin)):
    """No próximo login a pessoa digita o código do celular de novo, em qualquer navegador."""
    chamar("dispositivos_revogar", req.state.token, i=("BIGINT", uid))
    return {"ok": True}


# ---------------------------------------------------------------- horário de acesso
@rotas.get("/horario")
def horario(req: Request, u: dict = Depends(_admin)):
    return chamar("liberacoes_listar", req.state.token)


HORA = r"^([01]\d|2[0-3]):[0-5]\d$"


class Liberacao(BaseModel):
    usuario_id: int = Field(ge=1)
    data: date
    de: str = Field(pattern=HORA)
    ate: str = Field(pattern=HORA)
    motivo: str | None = Field(None, max_length=200)


@rotas.post("/horario")
def liberar_horario(d: Liberacao, req: Request, u: dict = Depends(_admin)):
    """Ex.: liberar João hoje das 18:00 às 20:00 (horário de Brasília)."""
    return {"id": chamar("liberacao_criar", req.state.token, u=("BIGINT", d.usuario_id), d=("DATE", d.data),
                          a=("TIME", d.de), b=("TIME", d.ate), m=("TEXT", (d.motivo or "").strip() or None))}


@rotas.post("/horario/{lid}/cancelar")
def cancelar_liberacao(req: Request, lid: int = Path(ge=1), u: dict = Depends(_admin)):
    chamar("liberacao_cancelar", req.state.token, i=("BIGINT", lid))
    return {"ok": True}


# ---------------------------------------------------------------- perfis
class Perfil(BaseModel):
    nome: str = Field("", max_length=40)
    cor: str = Field(pattern=r"^#[0-9A-Fa-f]{6}$")
    telas: list[str] = Field(default_factory=list)

    @field_validator("telas")
    @classmethod
    def _telas(cls, v):
        if any(t not in TELAS_VALIDAS for t in v):
            raise ValueError("tela inválida")
        return v


@rotas.post("/perfis")
def criar_perfil(d: Perfil, req: Request, u: dict = Depends(_admin)):
    return {"id": chamar("perfil_salvar", req.state.token, i=("BIGINT", None), d=("JSONB", d.model_dump_json()))}


@rotas.post("/perfis/{pid}")
def editar_perfil(d: Perfil, req: Request, pid: int = Path(ge=1), u: dict = Depends(_admin)):
    return {"id": chamar("perfil_salvar", req.state.token, i=("BIGINT", pid), d=("JSONB", d.model_dump_json()))}


@rotas.post("/perfis/{pid}/excluir")
def excluir_perfil(req: Request, pid: int = Path(ge=1), u: dict = Depends(_admin)):
    chamar("perfil_excluir", req.state.token, i=("BIGINT", pid))
    return {"ok": True}


# ---------------------------------------------------------------- outras telas de gestão
# ---------------------------------------------------------------- chaves de integração (OpenBot e outros sistemas)
@rotas.get("/integracoes")
def chaves_listar(req: Request, u: dict = Depends(_admin)):
    return chamar("integracao_chaves_listar", req.state.token)


Escopo = Literal["leads", "consulta", "whatsapp"]   # enviar leads / consultar leads / kairos AWH (WhatsApp)


class Permissoes(BaseModel):
    escopos: list[Escopo] = Field(default=["leads"], min_length=1, max_length=3)


class NovaChave(Permissoes):
    nome: str = Field(min_length=2, max_length=60)


@rotas.post("/integracoes")
def chave_criar(d: NovaChave, req: Request, u: dict = Depends(_admin)):
    """A chave completa volta só nesta resposta: o banco guarda apenas o hash."""
    return chamar("integracao_chave_criar", req.state.token, n=("TEXT", d.nome.strip()), e=("TEXT[]", d.escopos))


@rotas.post("/integracoes/{kid}/permissoes")
def chave_permissoes(d: Permissoes, req: Request, kid: int = Path(ge=1), u: dict = Depends(_admin)):
    """Muda o que a chave pode fazer sem trocar a chave (o outro sistema não precisa de nada novo)."""
    chamar("integracao_chave_escopos", req.state.token, i=("BIGINT", kid), e=("TEXT[]", d.escopos))
    return {"ok": True}


@rotas.post("/integracoes/{kid}/cancelar")
def chave_cancelar(req: Request, kid: int = Path(ge=1), u: dict = Depends(_admin)):
    chamar("integracao_chave_revogar", req.state.token, i=("BIGINT", kid))
    return {"ok": True}


gestao = APIRouter(prefix="/api", tags=["gestão"])


@gestao.get("/spc/relatorio")
def spc_relatorio(req: Request, u: dict = Depends(exigir_tela("spc"))):
    return chamar("spc_relatorio", req.state.token, l=("INTEGER", 300))


@gestao.get("/gestor/painel")
def painel_gestor(req: Request, u: dict = Depends(exigir_tela("carteira"))):
    if u.get("perfil") != "gestor":
        raise HTTPException(403, "Só para gestores.")
    return chamar("painel_gestor", req.state.token)


class Categoria(BaseModel):
    categoria: Ramo | None = None


@gestao.post("/clientes/{codigo}/categoria")
def definir_categoria(d: Categoria, req: Request, codigo: int = Path(ge=1, le=10**12),
                      u: dict = Depends(exigir_tela("carteira"))):
    if u.get("perfil") != "gestor":
        raise HTTPException(403, "Só o gestor muda a categoria.")
    chamar("cliente_definir_categoria", req.state.token, c=("BIGINT", codigo), k=("TEXT", d.categoria))
    return {"ok": True}


@gestao.post("/sessao/foto")
def minha_foto(d: Foto, req: Request, u: dict = Depends(usuario_logado)):
    """Qualquer pessoa troca (ou tira) a PRÓPRIA foto; o resto do cadastro é só com o admin."""
    chamar("usuario_foto_definir", req.state.token, i=("BIGINT", u["id"]), f=("TEXT", _foto_valida(d.foto)))
    return {"ok": True}
