"""Clientes do SPC: simulado (para testar) e real (a completar com o manual da API).

Contrato de ambos:  consultar(cpf) -> {"score": int|None, "telefone": str|None, "email": str|None}
Falha da consulta (SPC fora, credencial errada, CPF sem cadastro...): levantar ErroSPC(mensagem).
"""
import hashlib


class ErroSPC(Exception):
    pass


class SimuladorSPC:
    """Respostas FICTÍCIAS e estáveis (o mesmo CPF dá sempre o mesmo resultado).
    O e-mail usa o domínio reservado .invalid e o app bloqueia o "Usar este contato"."""
    simulado = True
    custo = 0.0

    def consultar(self, cpf: str) -> dict:
        h = int(hashlib.sha256(cpf.encode()).hexdigest(), 16)
        if cpf.endswith("00"):
            raise ErroSPC("CPF não encontrado na base do SPC (simulação).")
        return {
            "score": 150 + h % 801,  # 150..950
            "telefone": None if h % 3 == 0 else f"(11) 9{h % 10000:04d}-{(h // 10000) % 10000:04d}",
            "email": None if h % 2 == 0 else f"cliente.{cpf[-4:]}@exemplo.invalid",
        }


class SPCReal:
    """Integração real. Preencher quando chegar o manual da API do SPC:
    endereço, autenticação, código do produto (score + localização) e formato da resposta."""
    simulado = False

    def __init__(self, url, usuario, senha, custo):
        if not (url and usuario and senha):
            raise RuntimeError("SPC_MODO=real exige SPC_URL, SPC_USUARIO e SPC_SENHA em servico.env")
        self.url, self.usuario, self.senha, self.custo = url.rstrip("/"), usuario, senha, float(custo or 0)

    def consultar(self, cpf: str) -> dict:
        # TODO (manual do SPC):
        #   r = requests.post(f"{self.url}/<endpoint>", auth=(self.usuario, self.senha),
        #                     json={"documento": cpf, "produto": "<codigo>"}, timeout=25)
        #   tratar r.status_code / mensagens de erro -> raise ErroSPC("...")
        #   return {"score": ..., "telefone": ..., "email": ...}
        raise ErroSPC("Integração real com o SPC ainda não configurada (aguardando o manual da API).")


def criar(cfg: dict):
    modo = (cfg.get("SPC_MODO") or "simulado").lower()
    if modo == "real":
        return SPCReal(cfg.get("SPC_URL"), cfg.get("SPC_USUARIO"), cfg.get("SPC_SENHA"),
                       cfg.get("SPC_CUSTO_CONSULTA"))
    if modo == "simulado":
        return SimuladorSPC()
    raise RuntimeError(f"SPC_MODO inválido: {modo} (use simulado ou real)")
