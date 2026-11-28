"""ERP com API HTTP/JSON: funciona com qualquer sistema que entregue (ou tenha um conector que entregue) os dados
no formato de erp/__init__.py (Fonte).

Configuração (servico.env, ou variáveis de ambiente):
    ERP_MODO=api
    ERP_URL=https://erp.suaempresa.com.br/kairos     (sempre https)
    ERP_TOKEN=...                                    vai no cabeçalho Authorization: Bearer <token>

O que o Kairos pede (todas as respostas em JSON, listas no formato de Fonte):
    GET {ERP_URL}/vendedores
    GET {ERP_URL}/produtos
    GET {ERP_URL}/clientes
    GET {ERP_URL}/documentos?desde=2026-01-31        orçamentos, pedidos e notas emitidos/alterados desde a data

Exemplo de /clientes:
    [{"codigo": 1203, "nome": "PLASTICOS EXEMPLO LTDA", "documento": "12.345.678/0001-90",
      "telefone": "(11) 4000-1234", "email": "compras@exemplo.com", "cadastrado_em": "2024-05-10",
      "vendedor_codigo": "V01", "vendedor_nome": "ANA SOUZA"}]

O ERP não fala esse formato? Escreva um conector pequeno no meio (uma função na nuvem, um script no servidor
da empresa) que lê a API do ERP e responde assim, ou crie outra Fonte em erp/<nome>.py (ver erp/__init__.py).

Ao ligar o ERP de verdade pela primeira vez, rode a sincronização com --limpar-simulado para apagar as vendas
de exemplo. Contatos -> carteira: não precisa de código extra. Basta documentos() trazer os pedidos e notas com o
vendedor_codigo certo; o servidor move sozinho o cliente marcado em Oportunidades para a carteira do vendedor que
fez a venda (só documentos com origem 'erp').
"""
from datetime import date

import requests


class FonteAPI:
    nome = "ERP (API)"
    origem = "erp"

    def __init__(self, cfg: dict):
        self.url = (cfg.get("ERP_URL") or "").rstrip("/")
        if not self.url.startswith("https://"):
            raise ValueError("ERP_URL precisa começar com https://")
        self.http = requests.Session()
        self.http.headers.update({"Authorization": f"Bearer {cfg.get('ERP_TOKEN', '')}",
                                  "Accept": "application/json", "User-Agent": "Kairos-CRM/1.0"})

    def _get(self, caminho: str, **params) -> list[dict]:
        r = self.http.get(f"{self.url}/{caminho}", params=params, timeout=120)
        r.raise_for_status()
        dados = r.json()
        if not isinstance(dados, list):
            raise ValueError(f"{caminho}: o ERP devia responder uma lista JSON")
        return dados

    def vendedores(self) -> list[dict]:
        return self._get("vendedores")

    def produtos(self) -> list[dict]:
        return self._get("produtos")

    def clientes(self) -> list[dict]:
        return self._get("clientes")

    def documentos(self, desde: date):
        return self._get("documentos", desde=desde.isoformat())
