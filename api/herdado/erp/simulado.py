"""ERP SIMULADO: empresa fictícia (Aurora Térmica), com clientes, vendedores, produtos e 2 anos de vendas.

Serve para a demonstração e para testar as telas sem um ERP de verdade. Nada aqui existe: nomes, CNPJs,
telefones e e-mails são inventados (os CNPJs têm dígitos verificadores válidos, mas foram sorteados, e os
e-mails usam o domínio .exemplo, que não existe).

Tudo é determinístico: rodar de novo gera os mesmos clientes e documentos (com os mesmos números), e cada dia
novo só acrescenta o que "aconteceu" naquele dia. As vendas simuladas ficam marcadas (origem='simulado') e são
apagadas com `--limpar-simulado` quando um ERP de verdade for ligado.
"""
import random
from datetime import date, timedelta

import regras

ANCORA = date.today().replace(day=1) - timedelta(days=730)   # início do histórico simulado (~2 anos)
SAIDA_INATIVOS = date.today() - timedelta(days=200)        # vendedor inativo "saiu" nesta data
QTD_CLIENTES = 320

VENDEDORES = [   # código, nome (como vem do ERP), ativo
    ("V01", "BEATRIZ MOURA", True), ("V02", "DIEGO PRADO", True), ("V03", "LIVIA TORRES", True),
    ("V04", "CAMILA ROCHA", True), ("V91", "ROGERIO SALDANHA", False),
]

#  código, descrição, grupo, unidade, preço base
CATALOGO = [
    ("RC-1225", "Resistência cartucho 1/2\" x 25 mm 200 W 220 V", "Resistências cartucho", "PC", 95),
    ("RC-1260", "Resistência cartucho 1/2\" x 60 mm 400 W 220 V", "Resistências cartucho", "PC", 120),
    ("RC-58100", "Resistência cartucho 5/8\" x 100 mm 800 W 220 V", "Resistências cartucho", "PC", 165),
    ("RC-34150", "Resistência cartucho alta carga 3/4\" x 150 mm 1500 W", "Resistências cartucho", "PC", 240),
    ("RCO-5040M", "Resistência coleira mica Ø50 x 40 mm 250 W", "Resistências coleira", "PC", 180),
    ("RCO-8060M", "Resistência coleira mica Ø80 x 60 mm 450 W", "Resistências coleira", "PC", 260),
    ("RCO-12060C", "Resistência coleira cerâmica Ø120 x 60 mm 1500 W", "Resistências coleira", "PC", 620),
    ("RCO-20080C", "Resistência coleira cerâmica Ø200 x 80 mm 3000 W", "Resistências coleira", "PC", 890),
    ("RT-U2000", "Resistência tubular em U 380 V 2000 W", "Resistências tubulares", "PC", 310),
    ("RT-R1000", "Resistência tubular reta 220 V 1000 W", "Resistências tubulares", "PC", 160),
    ("RT-AL1500", "Resistência tubular aletada 1500 W (estufa)", "Resistências tubulares", "PC", 420),
    ("RT-INOX3000", "Resistência tubular inox 316 3000 W", "Resistências tubulares", "PC", 780),
    ("RI-FL6000", "Resistência de imersão com flange 6000 W", "Resistências de imersão", "PC", 1450),
    ("RI-RS3000", "Resistência de imersão rosca 1.1/4\" 3000 W", "Resistências de imersão", "PC", 520),
    ("RP-CER300", "Resistência infravermelho cerâmica 300 W", "Resistências especiais", "PC", 210),
    ("RP-FUN2500", "Placa fundida em alumínio 2500 W", "Resistências especiais", "PC", 1180),
    ("TP-J300", "Termopar tipo J com cabo 3 m", "Sensores", "PC", 75),
    ("TP-K500", "Termopar tipo K baioneta 5 m", "Sensores", "PC", 98),
    ("PT100-3F", "Sensor PT100 3 fios haste 150 mm", "Sensores", "PC", 145),
    ("CT-N1040", "Controlador de temperatura digital 48x48", "Controladores", "PC", 420),
    ("CT-N1200", "Controlador de temperatura PID 96x96", "Controladores", "PC", 890),
    ("SSR-40A", "Relé de estado sólido 40 A", "Controladores", "PC", 160),
    ("SV-REF", "Reforma de resistência (serviço)", "Serviços", "SV", 650),
    ("SV-PROJ", "Projeto de aquecimento sob medida (serviço)", "Serviços", "SV", 2400),
]

# ramos dos clientes: (nome do ramo nos nomes das empresas, CNAE, descrição do CNAE, peso)
RAMOS = [
    ("PLASTICOS", "22.29-3-99", "Fabricação de artefatos de material plástico para outros usos", 22),
    ("EMBALAGENS", "22.22-6-00", "Fabricação de embalagens de material plástico", 12),
    ("BORRACHAS", "22.19-6-00", "Fabricação de artefatos de borracha", 9),
    ("ALIMENTOS", "10.99-6-99", "Fabricação de outros produtos alimentícios", 10),
    ("LATICINIOS", "10.52-0-00", "Fabricação de laticínios", 5),
    ("METALURGICA", "25.39-0-01", "Serviços de usinagem, tornearia e solda", 12),
    ("MAQUINAS", "28.69-1-00", "Fabricação de máquinas e equipamentos para uso industrial específico", 14),
    ("EQUIPAMENTOS", "28.25-9-00", "Fabricação de máquinas e equipamentos para saneamento básico e ambiental", 6),
    ("FUNDICAO", "24.51-2-00", "Fundição de ferro e aço", 4),
    ("MANUTENCAO", "33.14-7-99", "Manutenção e reparação de outras máquinas e equipamentos industriais", 6),
]
NOMES = ["ALVORADA", "TRIUNFO", "BANDEIRANTE", "PIONEIRA", "ESTRELA", "HORIZONTE", "IPE", "JATOBA", "CEDRO",
         "ARAUCARIA", "MIRANTE", "PLANALTO", "SERRANA", "VALE VERDE", "RIO BONITO", "CAMPO BELO", "MONTE ALEGRE",
         "BOA ESPERANCA", "SANTA CLARA", "SAO BENTO", "NOVA ERA", "PRIMAVERA", "CONTINENTAL", "MERIDIONAL",
         "ATLANTICA", "PAULISTA", "MINEIRA", "GAUCHA", "CAPIXABA", "LITORAL", "TROPICAL", "IMPERIAL", "REAL",
         "UNIAO", "ALIANCA", "PROGRESSO", "FUTURA", "VANGUARDA", "ORION", "VEGA", "ALTAIR", "POLARIS", "ANDROMEDA",
         "TITA", "NETUNO", "MERCURIO", "VULCANO", "HELIOS", "ZENITE", "AQUARIUS", "DELTA", "OMEGA", "SIGMA",
         "KAPPA", "BETA", "GAMA", "TECNO", "MAXI", "MULTI", "POLI", "UNI", "INTER", "MEGA", "PRIME", "TOP",
         "FORTE", "FIRME", "SOLIDA", "LEAL", "BRAVA", "NOVO VALE", "PEDRA AZUL", "AGUA CLARA", "MATA VERDE",
         "SOL NASCENTE", "LUA NOVA", "TERRA FIRME", "PORTO SEGURO", "BELA VISTA", "BOM JARDIM", "CRUZEIRO"]
SUFIXOS = ["LTDA", "LTDA", "LTDA", "LTDA", "S.A.", "EIRELI", "LTDA - EPP", "IND E COM LTDA"]
# cidade, UF, DDD
CIDADES = [("SAO PAULO", "SP", "11"), ("GUARULHOS", "SP", "11"), ("OSASCO", "SP", "11"), ("JUNDIAI", "SP", "11"),
           ("CAMPINAS", "SP", "19"), ("PIRACICABA", "SP", "19"), ("LIMEIRA", "SP", "19"), ("AMERICANA", "SP", "19"),
           ("SOROCABA", "SP", "15"), ("RIBEIRAO PRETO", "SP", "16"), ("SAO CARLOS", "SP", "16"), ("BAURU", "SP", "14"),
           ("SAO JOSE DOS CAMPOS", "SP", "12"), ("SANTOS", "SP", "13"), ("BELO HORIZONTE", "MG", "31"),
           ("CONTAGEM", "MG", "31"), ("UBERLANDIA", "MG", "34"), ("CURITIBA", "PR", "41"), ("LONDRINA", "PR", "43"),
           ("JOINVILLE", "SC", "47"), ("BLUMENAU", "SC", "47"), ("CAXIAS DO SUL", "RS", "54"),
           ("PORTO ALEGRE", "RS", "51"), ("RIO DE JANEIRO", "RJ", "21"), ("GOIANIA", "GO", "62")]
PRIMEIROS = ["Ana", "Bruno", "Carlos", "Daniela", "Eduardo", "Fernanda", "Gustavo", "Isabela", "João", "Juliana",
             "Leonardo", "Marina", "Paulo", "Renata", "Rodrigo", "Simone", "Thiago", "Vanessa", "André", "Patrícia"]
SOBRENOMES = ["Almeida", "Barros", "Cardoso", "Dias", "Esteves", "Freitas", "Garcia", "Henriques", "Lacerda",
              "Macedo", "Nogueira", "Pacheco", "Queiroz", "Ramos", "Siqueira", "Teixeira", "Vasconcelos", "Zanetti"]


def cnpj_com_dv(base12: str) -> str:
    """Completa 12 dígitos com os 2 dígitos verificadores do CNPJ."""
    d = [int(x) for x in base12]
    for pesos in ([5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2], [6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]):
        r = sum(a * b for a, b in zip(d, pesos)) % 11
        d.append(0 if r < 2 else 11 - r)
    s = "".join(map(str, d))
    return f"{s[:2]}.{s[2:5]}.{s[5:8]}/{s[8:12]}-{s[12:]}"


def _slug(t: str) -> str:
    return "".join(ch for ch in regras.sem_acento(t).lower() if ch.isalnum())[:18]


def _dias_uteis(de: date, ate: date):
    d = de
    while d <= ate:
        if d.weekday() < 5:
            yield d
        d += timedelta(days=1)


def gerar_clientes(hoje: date) -> list[dict]:
    """Os clientes fictícios, sempre os mesmos (sorteio com semente fixa)."""
    rnd = random.Random("kairos-demo-clientes")
    usados, out = set(), []
    pesos = [r[3] for r in RAMOS]
    codigo = 100100
    while len(out) < QTD_CLIENTES:
        ramo = rnd.choices(RAMOS, weights=pesos)[0]
        nome = f"{ramo[0]} {rnd.choice(NOMES)} {rnd.choice(SUFIXOS)}"
        if nome in usados:
            continue
        usados.add(nome)
        codigo += rnd.randint(3, 40)
        cidade, uf, ddd = rnd.choice(CIDADES)
        pessoa_fisica = rnd.random() < 0.04
        if pessoa_fisica:   # alguns poucos clientes pessoa física (manutenção autônoma)
            nome = f"{rnd.choice(PRIMEIROS)} {rnd.choice(SOBRENOMES)} {rnd.choice(SOBRENOMES)}".upper()
            base = f"{rnd.randint(100000000, 999999999)}"
            doc = f"{base[:3]}.{base[3:6]}.{base[6:9]}-{rnd.randint(0, 99):02d}"   # CPF fictício (pode ser inválido)
        else:
            doc = cnpj_com_dv(f"{rnd.randint(10, 99)}{rnd.randint(100000, 999999)}0001")
        if rnd.random() < 0.12:
            cad = hoje - timedelta(days=rnd.randint(5, 80))   # "novos cadastros"
        else:
            cad = date(2015, 1, 1) + timedelta(days=rnd.randint(0, (hoje - date(2015, 1, 1)).days - 120))
        sem_tel = rnd.random() < 0.06
        tel = None if sem_tel else (f"({ddd}) 4000-{rnd.randint(1000, 9999)}" if rnd.random() < 0.7
                                    else f"({ddd}) 99{rnd.randint(100, 999)}-{rnd.randint(1000, 9999)}")
        email = None if rnd.random() < 0.1 else f"{rnd.choice(['compras', 'suprimentos', 'manutencao', 'contato'])}@{_slug(nome)}.exemplo"
        r = rnd.random()
        vend = VENDEDORES[0 if r < 0.24 else 1 if r < 0.46 else 2 if r < 0.64 else 3 if r < 0.80 else 4 if r < 0.88 else -1]
        out.append({
            "codigo": codigo, "nome": nome, "documento": doc, "telefone": tel, "email": email,
            "cadastrado_em": cad.isoformat(), "cidade": cidade, "uf": uf, "ramo": ramo,
            "vendedor_codigo": vend[0] if r < 0.88 else None, "vendedor_nome": vend[1] if r < 0.88 else None,
        })
    return out


def receita_ficticia(c: dict) -> dict:
    """Dados "da Receita" para o cliente fictício (ramo, cidade, sócios), no formato de herdado/receita.py."""
    rnd = random.Random(f"receita:{c['codigo']}")
    socio = f"{rnd.choice(PRIMEIROS)} {rnd.choice(SOBRENOMES)}"
    socios = [{"nome": socio, "qualificacao": "Sócio-Administrador"}]
    if rnd.random() < 0.35:
        socios.append({"nome": f"{rnd.choice(PRIMEIROS)} {rnd.choice(SOBRENOMES)}", "qualificacao": "Sócio"})
    return {
        "situacao": "ATIVA" if rnd.random() > 0.03 else "INAPTA",
        "cnae": c["ramo"][2], "cnae_codigo": c["ramo"][1], "cidade_uf": f"{c['cidade']}/{c['uf']}",
        "responsavel": ", ".join(s["nome"] for s in socios), "socios": socios,
        "telefone": c["telefone"] if rnd.random() < 0.6 else None,
        "email": c["email"] if rnd.random() < 0.5 else None,
    }


class FonteSimulada:
    nome = "ERP SIMULADO (Aurora Térmica, dados fictícios)"
    origem = "simulado"

    def __init__(self, cfg: dict | None = None):
        self.hoje = date.today()
        self._clientes = gerar_clientes(self.hoje)
        self._vend = [{"codigo": c, "nome": n, "ativo": a} for c, n, a in VENDEDORES]

    def vendedores(self):
        return self._vend

    def produtos(self):
        return [{"codigo": c, "descricao": d, "grupo": g, "unidade": u} for c, d, g, u, _p in CATALOGO]

    def clientes(self):
        campos = ("codigo", "nome", "documento", "telefone", "email", "cadastrado_em", "vendedor_codigo", "vendedor_nome")
        return [{k: c[k] for k in campos} for c in self._clientes]

    def clientes_completos(self):
        """Com cidade e ramo (usado para a "Receita" fictícia do script de demonstração)."""
        return [dict(c) for c in self._clientes]

    # ------------------------------------------------------------ vendas
    def documentos(self, desde: date):
        ativos = [v["codigo"] for v in self._vend if v["ativo"]]
        inativos = {v["codigo"] for v in self._vend if not v["ativo"]}
        for c in self._clientes:
            for doc in self._historico(c, ativos, inativos):
                if doc["emitido_em"] >= desde.isoformat() or doc["situacao"] in ("aberto",):
                    yield doc

    def _historico(self, c, ativos, inativos):
        cod = c["codigo"]
        perfil = random.Random(f"perfil:{cod}")
        prob = perfil.choices([0, 0.02, 0.05, 0.1], weights=[15, 30, 35, 20])[0]
        if not prob:
            return
        inicio = max(ANCORA, date.fromisoformat(c["cadastrado_em"]))
        fim = self.hoje
        if perfil.random() < 0.3:  # cliente que parou de comprar
            parou = ANCORA + timedelta(days=perfil.randint(150, 660))
            fim = min(fim, parou)
        favoritos = perfil.sample(CATALOGO, perfil.randint(3, 6))
        seq = 0
        for dia in _dias_uteis(inicio, fim):
            r = random.Random(f"{cod}:{dia.isoformat()}")
            if r.random() >= prob:
                continue
            seq += 1
            vend = c["vendedor_codigo"]
            if vend in inativos and dia >= SAIDA_INATIVOS:
                vend = None
            if vend is None:
                vend = r.choice(ativos) if r.random() < 0.5 else None
            itens = []
            for _n in range(r.randint(1, 3)):
                cod_p, desc, _g, un, preco = r.choice(favoritos) if r.random() < 0.75 else r.choice(CATALOGO)
                qtd = 1 if un == "SV" else r.choice([1, 2, 2, 4, 5, 6, 10, 12, 20])
                unit = round(preco * r.uniform(0.95, 1.12), 2)
                itens.append({"produto_codigo": cod_p, "descricao": desc, "quantidade": qtd,
                              "valor_unitario": unit, "valor_total": round(qtd * unit, 2)})
            total = round(sum(i["valor_total"] for i in itens), 2)
            num = f"{cod}{seq:04d}"
            destino = r.random()
            decide = dia + timedelta(days=r.randint(1, 12))
            base = {"cliente_codigo": cod, "vendedor_codigo": vend, "valor_total": total, "itens": itens}
            if decide > self.hoje:
                yield base | {"tipo": "orcamento", "numero": f"ORC-{num}", "emitido_em": dia.isoformat(),
                              "situacao": "aberto", "documento_origem": None}
                continue
            sit = "aprovado" if destino < 0.6 else "perdido" if destino < 0.94 else "cancelado"
            yield base | {"tipo": "orcamento", "numero": f"ORC-{num}", "emitido_em": dia.isoformat(),
                          "situacao": sit, "documento_origem": None}
            if sit != "aprovado":
                continue
            fatura = decide + timedelta(days=r.randint(1, 8))
            if fatura > self.hoje:
                yield base | {"tipo": "pedido", "numero": f"PED-{num}", "emitido_em": decide.isoformat(),
                              "situacao": "aberto", "documento_origem": f"ORC-{num}"}
                continue
            yield base | {"tipo": "pedido", "numero": f"PED-{num}", "emitido_em": decide.isoformat(),
                          "situacao": "faturado", "documento_origem": f"ORC-{num}"}
            yield base | {"tipo": "faturado", "numero": f"NF-{num}", "emitido_em": fatura.isoformat(),
                          "situacao": "cancelado" if r.random() < 0.02 else "emitido",
                          "documento_origem": f"PED-{num}"}
