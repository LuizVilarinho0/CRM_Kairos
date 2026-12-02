"""Configurador do banco do Kairos — rodar só no computador do gestor/TI.

    configurar_banco.bat                         aplica as migrações que faltam (banco/migracoes)
    configurar_banco.bat --redefinir-admin       esqueceu a senha do admin
    configurar_banco.bat --nova-senha-site       troca a senha do papel crm_web (a API do site)
    configurar_banco.bat --nova-senha-servico    troca a senha do papel crm_servico (sincronização com o ERP)
    configurar_banco.bat --demonstracao sim|nao  liga/desliga a demonstração para visitantes (migração 048)
    configurar_banco.bat --salvar-demo           guarda os dados atuais como a foto da demonstração (047)

O que faz:
  1. Pede a Service URI do Aiven (usuário avnadmin). Ela é usada só nesta execução e não fica gravada.
  2. Confere os papéis do banco:
       crm_app      sem login: só guarda a permissão de executar as funções crm.* (o programa desktop não é
                    mais usado; migração 036)
       crm_web      a API do site: herda o crm_app; o acesso vai para api/.env (no Render: Environment)
       crm_servico  sincronização com o ERP; o acesso aparece na tela para colar no servico.env
  3. Aplica as migrações pendentes de banco/migracoes (em ordem, cada uma numa transação, registradas em
     crm.migracoes).
  4. Cria (ou redefine) o usuário "admin".
  5. Avisos no celular das Conversas: se o api/.env ainda não tem a PUSH_CHAVE_PRIVADA, cria uma e mostra o que
     fazer no Render. Uma chave que já existe NUNCA é trocada (os celulares teriam de autorizar de novo).

Antes ficava em admin_banco.py, no projeto do programa desktop. As migrações já aplicadas continuam valendo
(mesmos nomes em crm.migracoes).
"""
import argparse
import getpass
import os
import secrets
import ssl
import string
import sys
from pathlib import Path
from urllib.parse import quote, unquote, urlparse

import pg8000.native as pg

RAIZ = Path(__file__).resolve().parent.parent          # Kairos_web/
PASTA_MIGRACOES = RAIZ / "banco" / "migracoes"
ARQ_CA = RAIZ / "api" / "certificado" / "ca.pem"       # certificado do Aiven (verificação TLS)
ARQ_WEB_ENV = RAIZ / "api" / ".env"                    # configuração local da API (fora do Git)
PAPEL_APP, PAPEL_WEB, PAPEL_SERVICO = "crm_app", "crm_web", "crm_servico"
ALFABETO = string.ascii_letters + string.digits         # só letras/números: seguro dentro do SQL


class Erro(Exception):
    pass


def mensagem(e: Exception) -> str:
    """Texto do erro do PostgreSQL (o banco manda as regras prontas para a pessoa, ex.: senha fraca)."""
    return e.args[0].get("M", str(e)) if e.args and isinstance(e.args[0], dict) else str(e)


def pedir_url_admin() -> str:
    url = os.getenv("CRM_ADMIN_URL")
    if url:
        return url
    print("Cole a Service URI do Aiven (botão de copiar ao lado de 'Service URI', com a senha).")
    print("O texto não aparece enquanto você cola — é normal. Depois tecle Enter.")
    url = getpass.getpass("Service URI: ").strip()
    if not url.startswith(("postgres://", "postgresql://")):
        raise Erro("Isso não parece uma Service URI (deve começar com postgres://).")
    return url


def contexto_tls(url: str, ca: Path | None = None):
    """TLS verificado (cadeia + nome do host) com o certificado do Aiven: api/certificado/ca.pem ou a variável
    CA_CERT_PEM. Sem TLS só para um banco local de desenvolvimento (localhost com sslmode=disable)."""
    u = urlparse(url)
    if "sslmode=disable" in (u.query or ""):
        if u.hostname not in ("localhost", "127.0.0.1", "::1"):
            raise Erro("sslmode=disable só é aceito para um banco local (localhost).")
        return None
    if ca is not None:   # atualizar_todos.py: certificado do Aiven de cada cliente
        if not ca.exists():
            raise Erro(f"Certificado não encontrado em {ca}.")
        return ssl.create_default_context(cafile=str(ca))
    pem = os.getenv("CA_CERT_PEM", "").strip()
    if pem:
        return ssl.create_default_context(cadata=pem.replace("\\n", "\n"))
    if not ARQ_CA.exists():
        raise Erro(f"Certificado do servidor não encontrado em {ARQ_CA}. No console do Aiven, abra o serviço e "
                   "baixe o 'CA certificate' (Overview > Connection information) para esse caminho.")
    return ssl.create_default_context(cafile=str(ARQ_CA))


def conectar(url: str, ca: Path | None = None) -> pg.Connection:
    u = urlparse(url)
    ctx = contexto_tls(url, ca)
    try:
        return pg.Connection(user=unquote(u.username or ""), password=unquote(u.password or ""),
                             host=u.hostname, port=u.port or 5432,
                             database=(u.path or "/").lstrip("/") or "defaultdb",
                             ssl_context=ctx, timeout=20, application_name="kairos_configurador")
    except pg.DatabaseError as e:
        raise Erro(f"O servidor recusou a conexão: {mensagem(e)}") from e
    except (pg.InterfaceError, OSError, ssl.SSLError) as e:
        raise Erro(f"Sem conexão com o servidor: {e}") from e


def gravar_env(arquivo: Path, chave: str, valor: str, cabecalho: list[str]):
    """Grava/atualiza CHAVE=valor preservando as outras linhas do arquivo."""
    linhas = arquivo.read_text(encoding="utf-8").splitlines() if arquivo.exists() else list(cabecalho)
    nova = f"{chave}={valor}"
    for i, linha in enumerate(linhas):
        if linha.strip().startswith(chave + "="):
            linhas[i] = nova
            break
    else:
        linhas.append(nova)
    arquivo.write_text("\n".join(linhas) + "\n", encoding="utf-8")


def garantir_chave_push(arquivo: Path = ARQ_WEB_ENV) -> bool:
    """Cria a PUSH_CHAVE_PRIVADA (P-256, 32 bytes em base64url) no api/.env se ainda não houver. True = criou."""
    if arquivo.exists() and any(linha.strip().startswith("PUSH_CHAVE_PRIVADA=") and linha.split("=", 1)[1].strip()
                                for linha in arquivo.read_text(encoding="utf-8").splitlines()):
        print("• Chave dos avisos no celular já existe no api/.env.")
        return False
    import base64

    from cryptography.hazmat.primitives.asymmetric import ec
    n = ec.generate_private_key(ec.SECP256R1()).private_numbers().private_value
    chave = base64.urlsafe_b64encode(n.to_bytes(32, "big")).rstrip(b"=").decode()
    gravar_env(arquivo, "PUSH_CHAVE_PRIVADA", chave, ["# Configuração LOCAL da API — NÃO vai para o Git. Não compartilhe."])
    print("• Chave dos avisos no celular criada no api/.env (PUSH_CHAVE_PRIVADA).")
    print("  Para os avisos funcionarem no site publicado: no Render, abra o serviço > Environment >")
    print("  Add Environment Variable, Key PUSH_CHAVE_PRIVADA e, em Value, o texto depois do = no api/.env.")
    print("  Depois: Save, rebuild, and deploy. A chave é secreta: não mande por e-mail ou mensagem.")
    return True


def _existe(conn, papel: str):
    """None = papel não existe; senão, se ele pode entrar (LOGIN)."""
    r = conn.run("SELECT rolcanlogin FROM pg_roles WHERE rolname = :r", r=papel)
    return r[0][0] if r else None


def _url(papel: str, senha: str, u) -> str:
    return (f"postgres://{papel}:{quote(senha, safe='')}@{u.hostname}:{u.port or 5432}"
            f"{u.path or '/defaultdb'}?sslmode={'disable' if 'sslmode=disable' in (u.query or '') else 'verify-full'}")


def _senha() -> str:
    return "".join(secrets.choice(ALFABETO) for _ in range(40))


def garantir_papeis(conn, url_admin: str, nova_site: bool, nova_servico: bool):
    u = urlparse(url_admin)
    # crm_app e crm_servico precisam existir antes das migrações (elas dão permissões a eles)
    for papel, limite in ((PAPEL_APP, 15), (PAPEL_SERVICO, 3)):
        if _existe(conn, papel) is None:
            conn.run(f"CREATE ROLE {papel} WITH NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT "
                     f"CONNECTION LIMIT {limite}")
            print(f"• Papel {papel} criado (sem login).")

    if nova_servico:
        senha = _senha()
        conn.run(f"ALTER ROLE {PAPEL_SERVICO} WITH LOGIN PASSWORD '{senha}'")
        print(f"• Nova senha do papel {PAPEL_SERVICO}. Cole no servico.env do serviço de sincronização:")
        print(f"  DATABASE_URL={_url(PAPEL_SERVICO, senha, u)}")

    garantir_papel_web(conn, u, nova_site)


def garantir_papel_web(conn, u, rotacionar: bool):
    """Papel crm_web: a API do site. Herda tudo do crm_app e é o ÚNICO que chama as funções de "Esqueceu a
    senha?", das integrações e do conector do Claude."""
    pode_entrar = _existe(conn, PAPEL_WEB)
    atual = ""
    if ARQ_WEB_ENV.exists():
        atual = next((linha.split("=", 1)[1] for linha in ARQ_WEB_ENV.read_text(encoding="utf-8").splitlines()
                      if linha.strip().startswith("DATABASE_URL=")), "")
    if f"//{PAPEL_WEB}:" in atual and urlparse(atual).hostname not in (None, u.hostname):
        raise Erro(f"O api/.env é de outro banco ({urlparse(atual).hostname}). Para configurar um cliente novo, "
                   "tire o api/.env da pasta antes (guarde-o se ainda precisar dele) e rode de novo.")
    if pode_entrar and not rotacionar and f"//{PAPEL_WEB}:" in atual:
        print(f"• Papel {PAPEL_WEB} (site) já existe e o api/.env já usa ele.")
        return
    if pode_entrar and not rotacionar:
        # o site no Render já entra com ele: trocar a senha aqui derrubaria o site até alguém copiar a nova
        print(f"• Papel {PAPEL_WEB} (site) já existe. Para gerar um acesso novo: --nova-senha-site")
        return
    senha = _senha()
    if pode_entrar is None:
        conn.run(f"CREATE ROLE {PAPEL_WEB} WITH LOGIN PASSWORD '{senha}' "
                 "NOSUPERUSER NOCREATEDB NOCREATEROLE INHERIT CONNECTION LIMIT 12")
    else:
        conn.run(f"ALTER ROLE {PAPEL_WEB} WITH LOGIN INHERIT PASSWORD '{senha}' CONNECTION LIMIT 12")
    conn.run(f"GRANT {PAPEL_APP} TO {PAPEL_WEB}")
    url = _url(PAPEL_WEB, senha, u)
    gravar_env(ARQ_WEB_ENV, "DATABASE_URL", url,
               ["# Configuração LOCAL da API — NÃO vai para o Git. Não compartilhe."])
    print(f"• Nova senha do papel {PAPEL_WEB} gravada em api/.env.")
    print("  ATENÇÃO: o site publicado só volta a entrar no banco depois que este DATABASE_URL for colado")
    print("  no Render (Environment > DATABASE_URL). Ele está no api/.env; não mande por e-mail ou mensagem.")


def aplicar_migracoes(conn) -> list[str]:
    conn.run("CREATE SCHEMA IF NOT EXISTS crm")
    conn.run("CREATE TABLE IF NOT EXISTS crm.migracoes ("
             " versao TEXT PRIMARY KEY, aplicada_em TIMESTAMPTZ NOT NULL DEFAULT now())")
    feitas = {r[0] for r in conn.run("SELECT versao FROM crm.migracoes")}
    pendentes = [a for a in sorted(PASTA_MIGRACOES.glob("*.sql")) if a.stem not in feitas]
    if not pendentes:
        print("• Banco já está na versão mais recente.")
    for arq in pendentes:
        print(f"• Aplicando {arq.name} …", end=" ", flush=True)
        conn.run("BEGIN")
        try:
            conn.execute_simple(arq.read_text(encoding="utf-8"))
            conn.run("INSERT INTO crm.migracoes (versao) VALUES (:v)", v=arq.stem)
            conn.run("COMMIT")
            print("ok")
        except Exception:
            conn.run("ROLLBACK")
            print("FALHOU (nada desta migração ficou gravado)")
            raise
    return [a.stem for a in pendentes]


def pedir_senha_nova(titulo: str) -> str:
    print(titulo)
    while True:
        s1 = getpass.getpass("  Senha (não aparece ao digitar): ")
        s2 = getpass.getpass("  Repita a senha: ")
        if s1 == s2:
            return s1
        print("  As senhas não conferem. Tente de novo.")


def garantir_admin(conn, redefinir: bool):
    existe = conn.run("SELECT id FROM crm.usuarios WHERE login = 'admin'")
    if existe and not redefinir:
        print("• Usuário admin já existe.")
        return
    while True:
        senha = pedir_senha_nova("\nDefina a senha do admin (usuário: admin). "
                                 "Mínimo de 12 caracteres, com letras e números.")
        try:
            conn.run("SELECT crm._validar_senha(:s)", s=senha)
            break
        except pg.DatabaseError as e:
            print("  " + mensagem(e))
    if existe:
        conn.run("UPDATE crm.usuarios SET senha_hash = crm._hash_senha(:s), trocar_senha = FALSE, "
                 "ativo = TRUE, tentativas_falhas = 0, bloqueado_ate = NULL, senha_alterada_em = now() "
                 "WHERE login = 'admin'", s=senha)
        conn.run("SELECT crm._encerrar_sessoes(:i)", i=existe[0][0])
        conn.run("SELECT crm._auditar(:i, 'admin', 'senha_admin_redefinida_configurador')", i=existe[0][0])
        print("• Senha do admin redefinida.")
    else:
        conn.run("INSERT INTO crm.usuarios (login, nome, perfil, senha_hash, trocar_senha) "
                 "VALUES ('admin', 'Gestor', 'gestor', crm._hash_senha(:s), FALSE)", s=senha)
        conn.run("SELECT crm._auditar(NULL, 'admin', 'admin_criado_configurador')")
        print("• Usuário admin criado.")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--redefinir-admin", action="store_true", help="define uma senha nova para o admin")
    ap.add_argument("--nova-senha-site", action="store_true", help="troca a senha do crm_web (api/.env e Render)")
    ap.add_argument("--nova-senha-servico", action="store_true", help="troca a senha do crm_servico (ERP)")
    ap.add_argument("--demonstracao", choices=("sim", "nao"),
                    help="liga (homologação) ou desliga (CRM de cliente) a demonstração para visitantes")
    ap.add_argument("--salvar-demo", action="store_true",
                    help="guarda os dados atuais como a foto da demonstração (o que cada visitante encontra)")
    a = ap.parse_args(argv)
    try:
        url = pedir_url_admin()
        conn = conectar(url)
    except Erro as e:
        sys.exit(f"\n[ERRO] {e}")
    try:
        print("\nConectado ao servidor (TLS verificado).")
        garantir_papeis(conn, url, a.nova_senha_site, a.nova_senha_servico)
        aplicar_migracoes(conn)
        garantir_admin(conn, a.redefinir_admin)
        if a.demonstracao:
            conn.run("INSERT INTO crm.parametros VALUES ('demonstracao', :v) "
                     "ON CONFLICT (chave) DO UPDATE SET valor = :v", v="1" if a.demonstracao == "sim" else "0")
            print("• Demonstração para visitantes " + ("LIGADA (só na homologação!)." if a.demonstracao == "sim"
                                                       else "desligada."))
        if a.salvar_demo:
            n = conn.run("SELECT crm.demo_salvar_foto()")[0][0]
            print(f"• Foto da demonstração salva ({n} tabelas): os próximos visitantes começam com os dados de agora.")
    except pg.DatabaseError as e:
        sys.exit(f"\n[ERRO] {mensagem(e)}")
    except Erro as e:
        sys.exit(f"\n[ERRO] {e}")
    finally:
        conn.close()
    garantir_chave_push()
    print("\nPronto.")


if __name__ == "__main__":
    main()
