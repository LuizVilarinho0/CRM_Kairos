"""Configurador do banco (banco/configurar.py) com uma conexão simulada.  Rodar: testar.bat

Não conecta em banco nenhum e não mexe no api/.env de verdade (usa um arquivo temporário).
"""
import sys
import tempfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(RAIZ / "banco"))
import configurar as cf  # noqa: E402

falhas = 0


def ok(cond, msg):
    global falhas
    print(("OK    " if cond else "FALHA ") + msg)
    falhas += 0 if cond else 1


class ConexaoFalsa:
    def __init__(self, papeis: dict, feitas: set, admin=True, falhar_em=None):
        self.papeis = dict(papeis)   # nome -> pode entrar (LOGIN)
        self.feitas = set(feitas)
        self.admin = admin
        self.falhar_em = falhar_em
        self.sql: list[str] = []
        self.scripts: list[str] = []

    def run(self, sql, **p):
        self.sql.append(sql)
        if "FROM pg_roles" in sql:
            return [[self.papeis[p["r"]]]] if p["r"] in self.papeis else []
        if sql.startswith("SELECT versao FROM crm.migracoes"):
            return [[v] for v in self.feitas]
        if sql.startswith("INSERT INTO crm.migracoes"):
            self.feitas.add(p["v"])
        if "FROM crm.usuarios WHERE login = 'admin'" in sql:
            return [[1]] if self.admin else []
        if sql.startswith("CREATE ROLE"):
            nome = sql.split()[2]
            self.papeis[nome] = " NOLOGIN " not in sql
        return []

    def execute_simple(self, texto):
        self.scripts.append(texto)
        if self.falhar_em and self.falhar_em in texto:
            raise cf.pg.DatabaseError({"M": "erro de teste"})

    def close(self):
        pass


URL = "postgres://avnadmin:segredo@banco.exemplo:12345/defaultdb?sslmode=require"
TODAS = sorted(a.stem for a in cf.PASTA_MIGRACOES.glob("*.sql"))
ATE_035 = {v for v in TODAS if v < "036"}
tmp = Path(tempfile.mkdtemp())
cf.ARQ_WEB_ENV = tmp / ".env"
ENV_ORIGINAL = "AMBIENTE=dev\nDATABASE_URL=postgres://crm_web:antiga@banco.exemplo:12345/defaultdb\nMFA_CHAVE=xyz\n"

# ------------------------------------------------------------- 036
sql036 = (cf.PASTA_MIGRACOES / "036_desligar_desktop.sql").read_text(encoding="utf-8")
ok("036_desligar_desktop" in TODAS, "migração 036 está na pasta")
ok("ALTER ROLE crm_app NOLOGIN" in sql036, "036 tira o login do crm_app")
ok("crm_web" not in sql036.split("=====")[-1] and "crm_servico" not in sql036.split("=====")[-1],
   "036 não mexe no crm_web nem no crm_servico")
ok("canal = 'app'" in sql036, "036 encerra só as sessões do programa (canal app)")

# ------------------------------------------------------------- banco de hoje: faltam as novas (036 em diante)
cf.ARQ_WEB_ENV.write_text(ENV_ORIGINAL, encoding="utf-8")
c = ConexaoFalsa({"crm_app": True, "crm_web": True, "crm_servico": True}, ATE_035)
cf.garantir_papeis(c, URL, False, False)
aplicadas = cf.aplicar_migracoes(c)
cf.garantir_admin(c, False)
ok(aplicadas == [v for v in TODAS if v not in ATE_035], f"aplica só as que faltam, em ordem (aplicou {aplicadas})")
ok(not any(s.startswith(("ALTER ROLE", "CREATE ROLE")) for s in c.sql), "não troca senha nem cria papel")
ok(cf.ARQ_WEB_ENV.read_text(encoding="utf-8") == ENV_ORIGINAL, "api/.env intacto")
ok("COMMIT" in c.sql and "ROLLBACK" not in c.sql, "migração numa transação, confirmada")
ok("036_desligar_desktop" in c.feitas, "036 registrada em crm.migracoes")

# ------------------------------------------------------------- rodar de novo: nada a fazer
c2 = ConexaoFalsa(c.papeis, c.feitas)
ok(cf.aplicar_migracoes(c2) == [] and not c2.scripts, "segunda vez: nada pendente")

# ------------------------------------------------------------- crm_web existe mas api/.env não é dele: não derruba o site
cf.ARQ_WEB_ENV.write_text("DATABASE_URL=postgres://crm_app:x@h:1/db\n", encoding="utf-8")
c3 = ConexaoFalsa({"crm_app": False, "crm_web": True, "crm_servico": True}, set(TODAS))
cf.garantir_papeis(c3, URL, False, False)
ok(not any(s.startswith("ALTER ROLE crm_web") for s in c3.sql), "crm_web com login: só troca com --nova-senha-site")

# ------------------------------------------------------------- --nova-senha-site
cf.ARQ_WEB_ENV.write_text(ENV_ORIGINAL, encoding="utf-8")
c4 = ConexaoFalsa({"crm_app": False, "crm_web": True, "crm_servico": True}, set(TODAS))
cf.garantir_papeis(c4, URL, True, False)
env = cf.ARQ_WEB_ENV.read_text(encoding="utf-8")
ok(any(s.startswith("ALTER ROLE crm_web WITH LOGIN INHERIT PASSWORD") for s in c4.sql), "--nova-senha-site troca a senha")
ok("crm_web:antiga" not in env and "DATABASE_URL=postgres://crm_web:" in env, "api/.env com o acesso novo")
ok("AMBIENTE=dev" in env and "MFA_CHAVE=xyz" in env, "as outras linhas do api/.env ficam")
ok("@banco.exemplo:12345/defaultdb?sslmode=verify-full" in env, "mesmo servidor da Service URI")
ok("segredo" not in env, "a senha do avnadmin não vai para o arquivo")

# ------------------------------------------------------------- --nova-senha-servico
c5 = ConexaoFalsa({"crm_app": False, "crm_web": True, "crm_servico": True}, set(TODAS))
cf.ARQ_WEB_ENV.write_text(ENV_ORIGINAL, encoding="utf-8")
cf.garantir_papeis(c5, URL, False, True)
ok(any(s.startswith("ALTER ROLE crm_servico WITH LOGIN PASSWORD") for s in c5.sql), "--nova-senha-servico troca a senha")
ok(not any(s.startswith("ALTER ROLE crm_web") for s in c5.sql), "e não mexe no site")

# ------------------------------------------------------------- banco novo: papéis sem login antes das migrações
cf.ARQ_WEB_ENV.unlink()
c6 = ConexaoFalsa({}, set())
cf.garantir_papeis(c6, URL, False, False)
ok(c6.papeis.get("crm_app") is False and c6.papeis.get("crm_servico") is False, "banco novo: crm_app e crm_servico sem login")
ok(c6.papeis.get("crm_web") is True and "GRANT crm_app TO crm_web" in c6.sql, "banco novo: crm_web entra e herda o crm_app")
ok(cf.ARQ_WEB_ENV.exists(), "banco novo: api/.env criado")

# ------------------------------------------------------------- migração com erro
c7 = ConexaoFalsa({"crm_app": False, "crm_web": True, "crm_servico": True}, ATE_035, falhar_em="NOLOGIN")
try:
    cf.aplicar_migracoes(c7)
    ok(False, "erro na migração sobe")
except cf.pg.DatabaseError:
    ok("ROLLBACK" in c7.sql and "036_desligar_desktop" not in c7.feitas, "erro: desfaz e não registra a migração")

# ------------------------------------------------------------- mensagens do banco
ok(cf.mensagem(cf.pg.DatabaseError({"M": "Senha fraca."})) == "Senha fraca.", "mensagem do banco aparece pronta")

print("\nTUDO CERTO" if not falhas else f"\n{falhas} FALHA(S)")
sys.exit(1 if falhas else 0)
