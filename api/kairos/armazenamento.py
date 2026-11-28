"""Arquivos no Cloudflare R2 (anexos das fichas e arquivos das Conversas; migração 045).

O R2 fala o mesmo "idioma" do Amazon S3. Configuração (api/.env ou Environment do Render):

    R2_CONTA=<Account ID>               painel da Cloudflare > R2 > (lado direito) Account ID
    R2_CHAVE_ID=<Access Key ID>         R2 > Manage API tokens > Create API token (permissão Object Read & Write,
    R2_CHAVE_SEGREDO=<Secret Access Key>  só neste balde)
    R2_BALDE=kairos-arquivos            o nome do balde (bucket) criado no R2

Sem essas variáveis, o Kairos guarda os arquivos dentro do PostgreSQL, como antes. Arquivos já gravados no banco
continuam abrindo normalmente depois de ligar o R2 (cada arquivo sabe onde está).

O balde é PRIVADO: ninguém abre um arquivo pelo endereço do R2. Quem entrega é a API, depois que o banco conferiu
que a pessoa pode ver aquele anexo/conversa.
"""
import logging
import secrets
import threading

from .config import CFG

log = logging.getLogger("kairos.armazenamento")
_cliente = None
_trava = threading.Lock()


def ativo() -> bool:
    r = CFG.r2
    return all(r.get(k) for k in ("R2_CONTA", "R2_CHAVE_ID", "R2_CHAVE_SEGREDO", "R2_BALDE"))


def _s3():
    global _cliente
    with _trava:
        if _cliente is None:
            import boto3
            from botocore.config import Config
            r = CFG.r2
            _cliente = boto3.client(
                "s3", endpoint_url=f"https://{r['R2_CONTA']}.r2.cloudflarestorage.com", region_name="auto",
                aws_access_key_id=r["R2_CHAVE_ID"], aws_secret_access_key=r["R2_CHAVE_SEGREDO"],
                config=Config(signature_version="s3v4", retries={"max_attempts": 3, "mode": "standard"},
                              connect_timeout=10, read_timeout=60))
        return _cliente


def nova_chave(pasta: str) -> str:
    """Chave aleatória (não dá para adivinhar nem diz de quem é o arquivo): 'anexos/3f2a...'."""
    return f"{pasta}/{secrets.token_hex(16)}"


def gravar(chave: str, dados: bytes, tipo: str) -> None:
    _s3().put_object(Bucket=CFG.r2["R2_BALDE"], Key=chave, Body=dados, ContentType=tipo)


def ler(chave: str, inicio: int | None = None, fim: int | None = None) -> bytes:
    """O arquivo inteiro, ou só os bytes de inicio a fim (inclusive), para o vídeo tocar aos pedaços."""
    extra = {"Range": f"bytes={inicio}-{fim}"} if inicio is not None and fim is not None else {}
    r = _s3().get_object(Bucket=CFG.r2["R2_BALDE"], Key=chave, **extra)
    return r["Body"].read()


def apagar(chaves: list[str]) -> None:
    if chaves:
        _s3().delete_objects(Bucket=CFG.r2["R2_BALDE"], Delete={"Objects": [{"Key": c} for c in chaves], "Quiet": True})


def limpar_lixo() -> None:
    """Apaga do R2 os arquivos que o banco já excluiu (lista crm.r2_lixo). Roda em segundo plano depois de
    cada exclusão; o que falhar fica na lista para a próxima vez."""
    if not ativo():
        return
    from .banco import ErroCRM, chamar
    try:
        for _ in range(20):
            chaves = chamar("r2_lixo_retirar", None, n=("INTEGER", 200)) or []
            if not chaves:
                return
            apagar(chaves)
            chamar("r2_lixo_apagado", None, c=("TEXT[]", chaves))
    except (ErroCRM, Exception) as e:   # noqa: BLE001  (sem R2 ou sem banco agora: tenta na próxima exclusão)
        log.warning("limpeza do R2 adiada: %s", e)
