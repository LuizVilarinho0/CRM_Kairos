"""Configuração da API (arquivo api/.env, que NUNCA vai para o Git).

    AMBIENTE=dev | producao
    DATABASE_URL=postgres://crm_web:...@host:porta/banco?sslmode=require   (papel do site; gerado pelo configurar_banco)
    CA_CERT=certificado/ca.pem           certificado do Aiven (console > serviço > CA certificate)
    CA_CERT_PEM=-----BEGIN CERT...       ou o TEXTO do ca.pem (prático no Render; 
 vira quebra de linha)
    MFA_CHAVE=<32 bytes em base64>       cifra os segredos do app autenticador (gere com: gerar_chave.bat)
    ORIGENS=https://crm.suaempresa.com.br      origens aceitas em POST (vírgula)
    HOSTS=crm.suaempresa.com.br                nomes de host aceitos (vírgula)

    Consulta SPC (só no servidor; ver kairos/spc.py):
    SPC_MODO=desligado | simulado | teste | producao
    SPC_OPERADOR=<código do operador>    SPC_SENHA=<senha de WebService, não a do portal>
    SPC_PRODUTO_PF=<código>              SPC_PRODUTO_PJ=<código>        SPC_CUSTO=<R$ por consulta, ex. 4.90>

    Módulo fiscal (ver kairos/fiscal/):
    CALCULADORA_URL=http://calculadora:8080/api   calculadora da Receita, rede interna (vazio = não configurada)

    Avisos no celular (push) das Conversas (ver kairos/push.py):
    PUSH_CHAVE_PRIVADA=<chave VAPID>     gerada pelo configurar_banco.bat; a mesma no Render. Vazio = sem avisos.
                                         Não troque depois de em uso: os celulares teriam de autorizar de novo.

    Arquivos (anexos, fotos e arquivos das Conversas) no Cloudflare R2 (ver kairos/armazenamento.py):
    R2_CONTA=<Account ID>  R2_CHAVE_ID=<Access Key ID>  R2_CHAVE_SEGREDO=<Secret Access Key>  R2_BALDE=kairos-arquivos
    Sem R2_*: os arquivos ficam no próprio PostgreSQL (como antes).

    Empresa que usa o Kairos (ver kairos/empresa.py): EMPRESA_NOME, EMPRESA_CURTO, EMPRESA_DESCRICAO
"""
import base64
import os
from dataclasses import dataclass, field
from pathlib import Path

RAIZ_API = Path(__file__).resolve().parent.parent
RAIZ = RAIZ_API.parent
PASTA_SITE = RAIZ / "web" / "dist"


def _ler_env(arq: Path) -> dict:
    cfg = {}
    if arq.exists():
        for linha in arq.read_text(encoding="utf-8").splitlines():
            linha = linha.strip()
            if linha and not linha.startswith("#") and "=" in linha:
                k, v = linha.split("=", 1)
                cfg[k.strip()] = v.strip()
    # variáveis de ambiente do servidor têm prioridade (ex.: Docker/AWS)
    for k in ("AMBIENTE", "DATABASE_URL", "CA_CERT", "MFA_CHAVE", "ORIGENS", "HOSTS", "POOL", "ADMIN_IPS",
              "SPC_MODO", "SPC_OPERADOR", "SPC_SENHA", "SPC_PRODUTO_PF", "SPC_PRODUTO_PJ", "SPC_CUSTO",
              "CALCULADORA_URL", "PUSH_CHAVE_PRIVADA", "EMPRESA_NOME", "EMPRESA_CURTO", "EMPRESA_DESCRICAO",
              "R2_CONTA", "R2_CHAVE_ID", "R2_CHAVE_SEGREDO", "R2_BALDE", "CA_CERT_PEM"):
        if os.getenv(k):
            cfg[k] = os.environ[k]
    return cfg


@dataclass(frozen=True)
class Config:
    ambiente: str
    database_url: str
    ca_cert: Path
    mfa_chave: bytes
    origens: tuple[str, ...]
    hosts: tuple[str, ...]
    pool: int
    admin_ips: tuple = ()   # redes de onde a administração pode ser usada (vazio = qualquer lugar)
    spc: dict = field(default_factory=dict, hash=False, repr=False)   # SPC_* (lido por kairos/spc.py)
    calculadora_url: str = ""   # calculadora fiscal da Receita (rede interna); vazio = não configurada
    push_chave: str = field(default="", repr=False)   # chave VAPID dos avisos no celular; vazio = desligado
    ca_pem: str = field(default="", repr=False)       # CA_CERT_PEM: o texto do ca.pem (alternativa ao arquivo)
    r2: dict = field(default_factory=dict, hash=False, repr=False)   # R2_* (arquivos no Cloudflare R2; ver armazenamento.py)

    @property
    def producao(self) -> bool:
        return self.ambiente == "producao"

    @property
    def cookie_sessao(self) -> str:
        # __Host-: só https, sem Domain, Path=/ (o navegador recusa o cookie se não for assim)
        return "__Host-kairos" if self.producao else "kairos_sessao"

    # Os dois abaixo valem só em /api/sessao: o prefixo __Host- exige Path=/ (o navegador recusaria o
    # cookie); __Secure- garante o https e aceita o caminho restrito.
    @property
    def cookie_desafio(self) -> str:
        return "__Secure-kairos_2fa" if self.producao else "kairos_2fa"

    @property
    def cookie_dispositivo(self) -> str:
        """Dispositivo confiável: dispensa o código do celular por 30 dias neste navegador."""
        return "__Secure-kairos_disp" if self.producao else "kairos_disp"

    @property
    def cookie_recuperacao(self) -> str:
        """"Esqueceu a senha?": tíquete de 10 min depois do código certo."""
        return "__Secure-kairos_rec" if self.producao else "kairos_rec"


def carregar() -> Config:
    c = _ler_env(RAIZ_API / ".env")
    faltando = [k for k in ("DATABASE_URL", "MFA_CHAVE") if not c.get(k)]
    if faltando:
        raise SystemExit(f"Configuração incompleta em api/.env: {', '.join(faltando)} (veja api/.env.exemplo).")
    chave = base64.b64decode(c["MFA_CHAVE"])
    if len(chave) != 32:
        raise SystemExit("MFA_CHAVE precisa ter 32 bytes em base64 (gere com gerar_chave.bat).")
    ambiente = c.get("AMBIENTE", "dev")
    if ambiente not in ("dev", "producao"):
        raise SystemExit("AMBIENTE precisa ser dev ou producao.")
    origens = tuple(o.strip().rstrip("/") for o in c.get("ORIGENS", "").split(",") if o.strip())
    hosts = tuple(h.strip() for h in c.get("HOSTS", "").split(",") if h.strip())
    if ambiente == "dev":
        origens = origens or ("http://localhost:8080", "http://127.0.0.1:8080", "http://localhost:5173")
        hosts = hosts or ("localhost", "127.0.0.1")
    elif not origens or not hosts:
        raise SystemExit("Em produção, ORIGENS e HOSTS são obrigatórios.")
    elif any(not o.startswith("https://") for o in origens):
        raise SystemExit("Em produção, todas as ORIGENS precisam ser https://")
    ca = Path(c.get("CA_CERT", "certificado/ca.pem"))
    return Config(ambiente=ambiente, database_url=c["DATABASE_URL"],
                  ca_cert=ca if ca.is_absolute() else RAIZ_API / ca, mfa_chave=chave,
                  origens=origens, hosts=hosts, pool=int(c.get("POOL", "8")),
                  admin_ips=_redes(c.get("ADMIN_IPS", "")),
                  spc={k: v for k, v in c.items() if k.startswith("SPC_")},
                  calculadora_url=c.get("CALCULADORA_URL", "").strip().rstrip("/"),
                  push_chave=c.get("PUSH_CHAVE_PRIVADA", "").strip(),
                  ca_pem=c.get("CA_CERT_PEM", ""),
                  r2={k: v.strip() for k, v in c.items() if k.startswith("R2_")})


LOCAIS = ("localhost", "127.0.0.1", "::1")


def contexto_tls(url: str, ca_cert: Path, ca_pem: str = ""):
    """Contexto TLS da conexão com o PostgreSQL (verifica a cadeia e o nome do host).

    O certificado do servidor (CA) vem, nesta ordem, de CA_CERT_PEM (o texto do ca.pem, prático no Render) ou do
    arquivo CA_CERT (padrão api/certificado/ca.pem, baixado no console do Aiven: serviço > Overview > CA certificate).
    Sem TLS só num banco local de desenvolvimento (localhost com sslmode=disable na URL).
    """
    import ssl
    from urllib.parse import parse_qs, urlparse
    u = urlparse(url)
    if parse_qs(u.query).get("sslmode", [""])[0] == "disable":
        if u.hostname not in LOCAIS:
            raise SystemExit("sslmode=disable só é aceito para um banco local (localhost).")
        return None
    if ca_pem.strip():
        # no Render o texto pode vir numa linha só, com "\n" escrito no lugar das quebras de linha
        return ssl.create_default_context(cadata=ca_pem.replace("\\n", "\n"))
    if not ca_cert.exists():
        raise SystemExit(f"Certificado do banco não encontrado em {ca_cert}. Baixe o 'CA certificate' no console do "
                         "Aiven e salve nesse caminho, ou cole o conteúdo dele na variável CA_CERT_PEM.")
    return ssl.create_default_context(cafile=str(ca_cert))


def _redes(texto: str) -> tuple:
    """ADMIN_IPS=200.100.50.10, 10.0.0.0/8 -> redes aceitas para a administração."""
    import ipaddress
    redes = []
    for parte in texto.split(","):
        if parte.strip():
            try:
                redes.append(ipaddress.ip_network(parte.strip(), strict=False))
            except ValueError:
                raise SystemExit(f"ADMIN_IPS inválido: {parte.strip()!r}") from None
    return tuple(redes)


CFG = carregar()
