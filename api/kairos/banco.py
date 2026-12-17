"""Acesso ao PostgreSQL: só daqui (o navegador nunca fala com o banco).

- TLS verificando o certificado do servidor.
- Papel limitado crm_web: não lê tabelas, só executa as funções do schema crm (as regras e a
  segurança — perfis, telas, bloqueio, auditoria — estão nessas funções).
- Pool de conexões reaproveitadas: abrir uma conexão com o banco na nuvem leva ~1,5 s; cada ida e volta, ~0,2 s.
- Cada chamada é UM comando preparado (uma ida ao banco): põe a sessão da pessoa (crm.token) e chama a função
  juntos. Um comando com parâmetros não preparado custa 3 idas (preparar, descrever, executar); preparado uma
  vez por conexão, as próximas custam 1. Nunca herda a sessão de outro pedido: toda chamada põe a sua (ou vazia).
- Só funções da lista abaixo podem ser chamadas pela web (as de administração ficam de fora).
"""
import logging
import queue
import re
import socket
import ssl
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from urllib.parse import unquote, urlparse

import pg8000.native as pg

from .config import CFG, contexto_tls

log = logging.getLogger("kairos.banco")


class ErroCRM(Exception):
    """Erro com mensagem pronta para o usuário."""


class SessaoExpirada(ErroCRM):
    pass


class SemConexao(ErroCRM):
    pass


class SemPermissao(ErroCRM):
    """Quem pediu é conhecido, mas não pode fazer isso (403)."""


class FaltaMigracao(ErroCRM):
    """A função ainda não existe no banco (falta aplicar a migração desta versão)."""


def erro_http(e: ErroCRM, status: int = 400):
    """HTTPException certa para um erro do banco: sessão expirada vira 401 (a tela volta para o login)."""
    from fastapi import HTTPException
    return HTTPException(401 if isinstance(e, SessaoExpirada) else status, str(e))


# Funções do banco que a WEB pode chamar. Administração (usuários, perfis, senhas de outros,
# versões, SPC de outros) NÃO entra: fica só no programa do Admin.
PERMITIDAS = {
    "login_web", "logout", "eu", "trocar_senha",
    "demo_entrar", "demo_encerrar", "publico",   # visitantes da demonstração (migrações 047 e 048)
    "atalhos_favoritos", "atalhos_favoritos_definir",   # Home (migração 027)
    "minhas_tarefas", "busca_global",   # Home: minhas tarefas; busca global (migração 032)
    # funil de vendas (migração 033)
    "funil_opcoes", "negocios_listar", "negocio_abrir", "negocio_salvar", "negocio_mover", "negocio_fechar",
    "negocio_reabrir", "negocio_excluir", "funil_etapas_salvar",
    # contatos (pessoas) e anexos das fichas (migração 034)
    "contatos_pessoas_listar", "contato_pessoa_salvar", "contato_pessoa_excluir",
    "anexos_listar", "anexo_salvar", "anexo_abrir", "anexo_dados", "anexo_excluir", "anexos_espaco",
    # conector do Claude (MCP/OAuth, migração 035)
    "claude_cliente_salvar", "claude_cliente_obter", "claude_autorizar", "claude_codigo_obter", "claude_codigo_trocar",
    "claude_refresh_obter", "claude_refresh_trocar", "claude_access_obter", "claude_sessao", "claude_token_revogar",
    "claude_conexoes_listar", "claude_conexao_revogar",
    # conversas: chat interno da equipe (migração 037)
    "chat_novidades", "chat_conversas", "chat_pessoas", "chat_mensagens", "chat_lida", "chat_enviar",
    "chat_mensagem_editar", "chat_mensagem_apagar", "chat_direta", "chat_grupo_salvar", "chat_sair",
    "chat_silenciar",
    # avisos no celular das conversas (migração 038; as 2 últimas só com o papel crm_web)
    "push_inscrever", "push_remover", "chat_push_destinos", "push_recusado",
    # arquivos e enquetes nas conversas (migração 041; a 1ª só com o papel crm_web)
    "chat_arquivo_enviar", "chat_arquivo", "chat_arquivo_pedaco", "chat_enquete_criar", "chat_votar",
    "chat_grupo_foto", "chat_grupo_foto_dados", "chat_apelido_definir",   # foto do grupo e apelidos (migração 044)
    "spc_uso_mes", "spc_ultima", "spc_consultar_cliente", "spc_concluir",   # consulta SPC na ficha (migração 028)
    "spc_ultima_lead", "spc_consultar_lead",   # consulta SPC na ficha do lead (migração 029)
    "senha_conferir",   # confirmar a senha antes de consultar o SPC (migração 030)
    # módulo fiscal (migração 031)
    "fiscal_produtos_listar", "fiscal_produto_salvar", "fiscal_produto_validar",
    "fiscal_calculo_salvar", "fiscal_calculos_listar", "fiscal_calculo_abrir",
    "mfa_segredo", "mfa_definir", "mfa_concluir", "mfa_falhou",
    "dashboard", "vendedores_listar",
    "carteira", "cliente_abrir", "cliente_registrar_contato", "cliente_usar_receita",
    "oportunidades", "oportunidade_desmarcar", "cliente_atribuir", "contatos_listar",
    "ultimas_vendas", "relatorio_vendas",
    "campanhas_listar", "campanha_abrir", "campanha_salvar", "campanha_cancelar", "produtos_buscar", "produto_grupos",
    "metas_listar", "meta_definir",
    # linha do tempo do cliente (migração 015)
    "atividades_opcoes", "atividades_listar", "atividade_salvar", "atividade_excluir",
    # administração (o banco exige a tela "usuarios", só do admin) e gestão
    "usuarios_listar", "perfis_listar", "usuario_salvar", "usuario_foto_definir", "usuario_redefinir_senha",
    "usuario_definir_ativo", "usuario_definir_spc", "perfil_salvar", "perfil_excluir", "mfa_redefinir", "mfa_situacao",
    "spc_relatorio", "painel_gestor", "cliente_definir_categoria",
    # horário de acesso e dispositivos confiáveis (migração 017)
    "acesso_horario", "liberacoes_listar", "liberacao_criar", "liberacao_cancelar",
    "dispositivo_confiar", "dispositivo_usar", "dispositivos_situacao", "dispositivos_revogar",
    # "Esqueceu a senha?" (migração 018; as 4 primeiras só funcionam com o papel crm_web)
    "recuperacao_iniciar", "recuperacao_falhou", "recuperacao_autorizar", "recuperacao_concluir",
    "recuperacoes_avisos", "recuperacoes_avisos_vistos",
    # leads de outros sistemas (migração 021; as 2 primeiras só com o papel crm_web, a chave é a autenticação)
    "integracao_conferir", "leads_receber", "leads_listar",
    "lead_abrir", "leads_importar", "lead_registrar_contato", "lead_liberar", "lead_passar", "lead_descartar",
    "lead_restaurar", "cliente_indicacoes",
    # Receita dos leads (migração 024; as 2 primeiras sem sessão: a API em segundo plano)
    "leads_receita_pendentes", "lead_receita_salvar", "lead_receita_atualizar", "lead_definir_categoria",
    "integracao_chaves_listar", "integracao_chave_criar", "integracao_chave_revogar",
    # chave que consulta os leads da aba Oportunidades (migração 025; a 1ª só com o papel crm_web)
    "leads_consultar", "integracao_chave_escopos",
    # arquivos no Cloudflare R2 (migração 045; só com o papel crm_web)
    "anexo_salvar_r2", "chat_arquivo_enviar_r2", "r2_lixo_retirar", "r2_lixo_apagado",
    # kairos AWH: público das campanhas e envios/SAIR na ficha (migração 050; só com o papel crm_web)
    "whatsapp_contatos", "whatsapp_registrar",
}
_NOME = re.compile(r"^[a-z_][a-z0-9_]*$")
OCIOSA_SEG = 60   # conexão parada há mais que isso é testada (SELECT 1) antes de voltar a ser usada


def _codigo(e):
    return e.args[0].get("C") if e.args and isinstance(e.args[0], dict) else None


def _mensagem(e):
    return e.args[0].get("M", str(e)) if e.args and isinstance(e.args[0], dict) else str(e)


def _traduzir(e: pg.DatabaseError) -> ErroCRM:
    cod = _codigo(e)
    if cod == "CRM01":
        return ErroCRM(_mensagem(e))
    if cod == "CRM02":
        return SessaoExpirada(_mensagem(e))
    if cod == "CRM03":
        return SemPermissao(_mensagem(e))
    if cod == "42501":
        return ErroCRM("Permissão negada.")
    if cod == "42883":   # função não existe: falta aplicar migração
        return FaltaMigracao("O servidor ainda não foi atualizado para esta versão. Fale com o administrador.")
    log.warning("erro do banco (%s): %s", cod, _mensagem(e))   # detalhe técnico só no log
    return ErroCRM("Erro no servidor. Tente de novo.")


def _socket(host: str, porta: int) -> socket.socket:
    """Conexão TCP com "sinal de vida" a cada 60 s: mantém a conexão aberta em roteadores e NAT (na AWS,
    conexão parada há 350 s é cortada sem aviso) e descobre em ~2 min se o outro lado sumiu, em vez de
    deixar o próximo pedido travado esperando."""
    s = socket.create_connection((host, porta), timeout=20)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
    for nome, valor in (("TCP_KEEPIDLE", 60), ("TCP_KEEPINTVL", 15), ("TCP_KEEPCNT", 4)):
        if hasattr(socket, nome):
            try:
                s.setsockopt(socket.IPPROTO_TCP, getattr(socket, nome), valor)
            except OSError:
                pass   # sistema sem esse ajuste: fica o padrão
    return s


def _abrir() -> pg.Connection:
    u = urlparse(CFG.database_url)
    host, porta = u.hostname or "", u.port or 5432
    ctx = contexto_tls(CFG.database_url, CFG.ca_cert, CFG.ca_pem)   # verifica cadeia + nome do host (None = banco local)
    s = None
    try:
        s = _socket(host, porta)
        return pg.Connection(user=unquote(u.username or ""), password=unquote(u.password or ""),
                             host=host, port=porta, sock=s,
                             database=(u.path or "/").lstrip("/") or "defaultdb",
                             ssl_context=ctx, timeout=20, application_name="kairos_web")
    except (pg.InterfaceError, OSError, ssl.SSLError) as e:
        if s is not None:
            s.close()
        raise SemConexao("Sem conexão com o banco de dados.") from e


class Conexao:
    """Uma conexão do pool com os comandos já preparados nela (cada função chamada prepara o seu uma vez)."""

    def __init__(self, conn: pg.Connection):
        self.pg = conn
        self.preparados: dict[str, object] = {}
        self.descartar = False

    def executar(self, sql: str, **valores):
        ps = self.preparados.get(sql)
        if ps is None:
            ps = self.preparados[sql] = self.pg.prepare(sql)
        return ps.run(**valores)

    def fechar(self):
        try:
            self.pg.close()
        except Exception:  # noqa: BLE001
            pass


class Pool:
    def __init__(self, tamanho: int):
        self._livres: queue.LifoQueue = queue.LifoQueue()   # (Conexao, quando foi devolvida)
        self._sem = threading.BoundedSemaphore(tamanho)

    def _pegar(self) -> Conexao:
        """A conexão livre usada por último (a mais "quente"). Se estava parada, confere se ainda responde."""
        while True:
            try:
                c, devolvida = self._livres.get_nowait()
            except queue.Empty:
                return Conexao(_abrir())
            if time.monotonic() - devolvida < OCIOSA_SEG:
                return c
            try:
                c.pg.run("SELECT 1")
                return c
            except Exception:  # noqa: BLE001 - caiu enquanto estava parada: descarta e tenta a próxima
                c.fechar()

    @contextmanager
    def conexao(self):
        if not self._sem.acquire(timeout=15):
            raise SemConexao("Servidor ocupado. Tente de novo em instantes.")
        c = None
        try:
            c = self._pegar()
            yield c
        except (pg.InterfaceError, OSError):
            if c is not None:
                c.fechar()
            c = None
            raise SemConexao("A conexão com o banco caiu. Tente de novo.") from None
        finally:
            if c is not None:
                if c.descartar:
                    c.fechar()
                else:
                    self._livres.put((c, time.monotonic()))
            self._sem.release()


pool = Pool(CFG.pool)


def chamar(funcao: str, token: str | None = None, **params):
    """SELECT crm.<funcao>(params...) com a sessão da pessoa. Devolve o JSON/valor da função."""
    if funcao not in PERMITIDAS or not _NOME.match(funcao):
        raise ErroCRM("Operação não permitida.")
    args = ", ".join(f"CAST(:{k} AS {tipo})" for k, (tipo, _v) in params.items())
    valores = {k: v for k, (_t, v) in params.items()}
    # O CTE MATERIALIZED roda primeiro (põe a sessão na conexão) e só depois a função, que lê crm.token.
    sql = (f"WITH s AS MATERIALIZED (SELECT set_config('crm.token', :sessao_token, false)) "
           f"SELECT crm.{funcao}({args}) FROM s")
    for tentativa in (1, 2):
        with pool.conexao() as c:
            try:
                linhas = c.executar(sql, sessao_token=token or "", **valores)
                break
            except pg.DatabaseError as e:
                # Migração mudou o que a função devolve: o comando preparado antes não serve mais e o banco
                # recusa ANTES de executar. Esta conexão sai do pool e a chamada vai de novo numa nova.
                if _codigo(e) == "0A000" and tentativa == 1:
                    c.descartar = True
                    continue
                raise _traduzir(e) from e
    return linhas[0][0] if linhas else None


_paralelo = ThreadPoolExecutor(max_workers=max(2, CFG.pool), thread_name_prefix="banco")


def juntos(*tarefas: Callable):
    """Chamadas independentes ao mesmo tempo, cada uma na sua conexão: a tela espera a mais demorada, não a
    soma de todas. Devolve os resultados na mesma ordem; o erro de qualquer uma sobe como numa chamada direta."""
    futuros = [_paralelo.submit(t) for t in tarefas]
    return [f.result() for f in futuros]
