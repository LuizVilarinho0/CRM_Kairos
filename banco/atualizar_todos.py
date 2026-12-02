"""Aplica as migrações novas no banco de TODOS os clientes (e da homologação) de uma vez.

    atualizar_todos.bat               aplica o que falta em cada banco
    atualizar_todos.bat --conferir    só mostra o que falta em cada um (não muda nada)

Lista dos bancos: banco/clientes/clientes.txt (fora do Git; modelo em banco/clientes.exemplo.txt), uma linha por
banco:
    nome = postgres://avnadmin:SENHA@host:porta/defaultdb?sslmode=require
O certificado do Aiven de cada um fica em banco/clientes/<nome>.pem (sem ele, vale api/certificado/ca.pem).

Cada migração roda numa transação: se falhar num cliente, nada dela fica gravado lá e o script segue para o
próximo. No fim, um resumo. Só migrações: papéis, admin e chaves de cada cliente ficam com o configurar_banco.bat.
ATENÇÃO: o clientes.txt tem a senha mestra de cada banco. Guarde o computador com disco criptografado (BitLocker).
"""
import argparse
import re
import sys
from pathlib import Path

import pg8000.native as pg

from configurar import PASTA_MIGRACOES, RAIZ, Erro, aplicar_migracoes, conectar, mensagem

PASTA_CLIENTES = RAIZ / "banco" / "clientes"
ARQ_LISTA = PASTA_CLIENTES / "clientes.txt"
NOME = re.compile(r"^[a-z0-9][a-z0-9_-]{0,40}$")


def ler_lista(arq: Path) -> list[tuple[str, str]]:
    if not arq.exists():
        raise Erro(f"Lista de clientes não encontrada: {arq}\n"
                   "Copie banco/clientes.exemplo.txt para esse caminho e preencha uma linha por banco.")
    bancos = []
    for n, linha in enumerate(arq.read_text(encoding="utf-8").splitlines(), 1):
        linha = linha.strip()
        if not linha or linha.startswith("#"):
            continue
        nome, _, url = (p.strip() for p in linha.partition("="))
        if not NOME.match(nome) or not url.startswith(("postgres://", "postgresql://")):
            raise Erro(f"{arq.name}, linha {n}: use  nome = postgres://...  (nome só com letras minúsculas, "
                       "números, - e _)")
        if any(nome == b[0] for b in bancos):
            raise Erro(f"{arq.name}, linha {n}: o nome '{nome}' aparece duas vezes.")
        bancos.append((nome, url))
    if not bancos:
        raise Erro(f"{arq.name} não tem nenhum banco.")
    return bancos


def pendentes(conn) -> list[str]:
    tem = conn.run("SELECT to_regclass('crm.migracoes') IS NOT NULL")[0][0]
    feitas = {r[0] for r in conn.run("SELECT versao FROM crm.migracoes")} if tem else set()
    return [a.stem for a in sorted(PASTA_MIGRACOES.glob("*.sql")) if a.stem not in feitas]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--conferir", action="store_true", help="só mostra as migrações que faltam em cada banco")
    ap.add_argument("--lista", default=str(ARQ_LISTA), help="arquivo com a lista de bancos")
    a = ap.parse_args(argv)
    try:
        bancos = ler_lista(Path(a.lista))
    except Erro as e:
        sys.exit(f"\n[ERRO] {e}")

    resumo = []
    for nome, url in bancos:
        print(f"\n== {nome}")
        ca = PASTA_CLIENTES / f"{nome}.pem"
        try:
            conn = conectar(url, ca if ca.exists() else None)
        except Erro as e:
            print(f"   [ERRO] {e}")
            resumo.append((nome, "SEM CONEXÃO"))
            continue
        try:
            falta = pendentes(conn)
            if a.conferir:
                print("   em dia" if not falta else "   faltam: " + ", ".join(falta))
                resumo.append((nome, "em dia" if not falta else f"{len(falta)} pendente(s)"))
            else:
                feitas = aplicar_migracoes(conn)
                resumo.append((nome, f"{len(feitas)} aplicada(s)" if feitas else "em dia"))
        except pg.DatabaseError as e:
            print(f"   [ERRO] {mensagem(e)}")
            resumo.append((nome, "FALHOU (veja acima)"))
        finally:
            conn.close()

    print("\nResumo")
    for nome, situacao in resumo:
        print(f"  {nome:<24} {situacao}")
    if any(s in ("SEM CONEXÃO", "FALHOU (veja acima)") for _, s in resumo):
        sys.exit(1)


if __name__ == "__main__":
    main()
