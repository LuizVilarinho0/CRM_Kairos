"""Caminhos usados pela sincronização com o ERP e pelo serviço (rodam fora da API do site)."""
from pathlib import Path

PASTA = Path(__file__).resolve().parent
ARQ_SERVICO_ENV = PASTA / "servico.env"                         # DATABASE_URL (papel crm_servico), ERP_*, SPC_*
ARQ_CA = PASTA.parent / "certificado" / "ca.pem"                # certificado do Aiven (o mesmo da API)
