"""Popula o banco com a DEMONSTRAÇÃO do Kairos: uma empresa fictícia (Aurora Térmica, fabricante de resistências
elétricas industriais) com equipe, clientes, 2 anos de vendas, metas, campanhas, contatos, tarefas, leads, funil de
vendas e conversas. Nada é real: nomes, CNPJs, telefones e e-mails são inventados.

    popular_demo.bat           (ou: api\\.venv\\Scripts\\python.exe banco\\popular_demo.py)

Antes: rode o configurar_banco.bat (cria os papéis, aplica as migrações e o usuário admin).
Pede a Service URI do Aiven (usuário avnadmin), como o configurar_banco. Roda uma vez só: num banco que já tem
a demonstração, ele para sem mexer em nada.

O que ele faz:
  1. Sincroniza o "ERP simulado" (herdado/erp/simulado.py): vendedores, produtos, ~320 clientes e as vendas.
     É o mesmo caminho de um ERP de verdade (funções crm.sync_*).
  2. Dados "da Receita" fictícios dos clientes (ramo, cidade, sócios).
  3. Equipe: a gestora e 4 vendedores, todos com a mesma senha (mostrada no fim) e liberados para entrar a
     qualquer hora (o horário de expediente continua valendo para quem for criado depois).
  4. O dia a dia da equipe, pelas MESMAS funções que o site usa: metas, campanhas, contatos com clientes,
     tarefas e notas, pessoas de contato, leads, negócios no funil e conversas. Depois as datas são espalhadas
     pelas últimas semanas, para parecer um CRM em uso.
"""
import argparse
import json
import random
import secrets
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "banco"))
sys.path.insert(0, str(RAIZ / "api" / "herdado"))

import pg8000.native as pg  # noqa: E402

import configurar  # noqa: E402
import sincronizador  # noqa: E402
from erp.simulado import FonteSimulada, receita_ficticia  # noqa: E402

SENHA = "Instante-Dourado-26"   # senha de todos da demonstração (troque depois de apresentar, se quiser)
EQUIPE = [   # login, nome, perfil, nome do vendedor no ERP
    ("helena", "Helena Duarte", "gestor", None),
    ("beatriz", "Beatriz Moura", "vendedor", "BEATRIZ MOURA"),
    ("diego", "Diego Prado", "vendedor", "DIEGO PRADO"),
    ("livia", "Lívia Torres", "vendedor", "LIVIA TORRES"),
    ("camila", "Camila Rocha", "vendedor", "CAMILA ROCHA"),
]
HOJE = date.today()
AGORA = datetime.now(timezone.utc)
rnd = random.Random("kairos-demo")


class Demo:
    def __init__(self, conn: pg.Connection):
        self.conn = conn
        self.ids: dict[str, int] = {}
        self.tokens: dict[str, str] = {}

    # ------------------------------------------------------------ chamadas
    def sql(self, texto: str, **p):
        return self.conn.run(texto, **p)

    def f(self, login: str, funcao: str, *args):
        """crm.<funcao>(args) com a sessão da pessoa, como o site faz. args: (tipo, valor)."""
        self.conn.run("SELECT set_config('crm.token', :t, false)", t=self.tokens[login])
        marcas = ", ".join(f"CAST(:p{i} AS {t})" for i, (t, _v) in enumerate(args))
        valores = {f"p{i}": (json.dumps(v, ensure_ascii=False) if t == "JSONB" and v is not None else v)
                   for i, (t, v) in enumerate(args)}
        try:
            r = self.conn.run(f"SELECT crm.{funcao}({marcas})", **valores)
        except pg.DatabaseError as e:
            raise SystemExit(f"\n[ERRO] crm.{funcao} ({login}): {configurar.mensagem(e)}") from e
        return r[0][0] if r else None

    @staticmethod
    def quando(dias_atras: float, hora: int | None = None) -> datetime:
        """Um momento no horário comercial, N dias atrás (fim de semana vai para a sexta)."""
        d = AGORA - timedelta(days=dias_atras)
        while d.weekday() >= 5:
            d -= timedelta(days=1)
        h = hora if hora is not None else rnd.randint(8, 17)
        return d.replace(hour=h + 3, minute=rnd.randint(0, 59), second=rnd.randint(0, 59), microsecond=0)  # 3 = UTC-3

    # ------------------------------------------------------------ 1-2. ERP e Receita
    def erp(self):
        print("• Sincronizando o ERP simulado (clientes e 2 anos de vendas)…", flush=True)
        fonte = FonteSimulada()
        r = sincronizador.sincronizar({}, com_receita=False, conn=self.conn, fonte=fonte)
        print(f"  {r['clientes']['total']} clientes, {r['documentos']['gravados']} documentos.")
        print("• Dados da Receita (fictícios)…", flush=True)
        for c in fonte.clientes_completos():
            if len(c["documento"]) == 18:   # só CNPJ
                self.sql("SELECT crm.sync_receita_salvar(:c, CAST(:d AS JSONB))", c=c["codigo"],
                         d=json.dumps(receita_ficticia(c), ensure_ascii=False))

    # ------------------------------------------------------------ 3. equipe
    def equipe(self):
        print("• Equipe da demonstração…", flush=True)
        self.sql("SELECT crm._validar_senha(:s)", s=SENHA)
        admin = self.sql("SELECT id FROM crm.usuarios WHERE login = 'admin'")
        if not admin:
            raise SystemExit("[ERRO] Usuário admin não existe. Rode o configurar_banco.bat antes.")
        self.ids["admin"] = admin[0][0]
        perfil_vend = self.sql("SELECT id FROM crm.perfis WHERE sistema = 'vendedor'")[0][0]
        perfil_gest = self.sql("SELECT id FROM crm.perfis WHERE tipo = 'gestor' AND sistema IS NULL ORDER BY id LIMIT 1")[0][0]
        for login, nome, perfil, vend in EQUIPE:
            vid = self.sql("SELECT id FROM crm.vendedores WHERE nome = :n", n=vend)[0][0] if vend else None
            uid = self.sql(
                "INSERT INTO crm.usuarios (login, nome, perfil, perfil_id, senha_hash, trocar_senha, vendedor_id, "
                " pode_consultar_spc, criado_por) VALUES (:l, :n, :p, :pi, crm._hash_senha(:s), FALSE, :v, :spc, :a) "
                "RETURNING id", l=login, n=nome, p=perfil, pi=perfil_gest if perfil == "gestor" else perfil_vend,
                s=SENHA, v=vid, spc=perfil == "gestor", a=self.ids["admin"])[0][0]
            self.ids[login] = uid
            # demonstração: entra a qualquer hora por 2 anos (o admin cancela em Usuários e acessos > Horário)
            self.sql("INSERT INTO crm.liberacoes_horario (usuario_id, inicio, fim, motivo, criada_por) "
                     "VALUES (:u, now() - interval '1 day', now() + interval '730 days', "
                     "'Demonstração: acesso a qualquer hora', :a)", u=uid, a=self.ids["admin"])
        self.sql("INSERT INTO crm.conversa_membros (conversa_id, usuario_id) "
                 "SELECT c.id, u.id FROM crm.conversas c CROSS JOIN crm.usuarios u WHERE c.tipo = 'equipe' AND u.ativo "
                 "ON CONFLICT DO NOTHING")
        for login in ["admin"] + [e[0] for e in EQUIPE]:
            t = secrets.token_hex(32)
            self.sql("INSERT INTO crm.sessoes (usuario_id, token_hash, maquina, expira_em, mfa_pendente, canal) "
                     "VALUES (:u, ext.digest(:t, 'sha256'), 'popular_demo', now() + interval '3 hours', FALSE, 'web')",
                     u=self.ids[login], t=t)
            self.tokens[login] = t

    def vendedor_id(self, login: str) -> int:
        return self.sql("SELECT vendedor_id FROM crm.usuarios WHERE id = :u", u=self.ids[login])[0][0]

    def carteira(self, login: str) -> list[int]:
        return [r[0] for r in self.sql("SELECT codigo FROM crm.clientes WHERE vendedor_id = :v ORDER BY codigo",
                                       v=self.vendedor_id(login))]

    # ------------------------------------------------------------ 4. dia a dia
    def metas(self):
        print("• Metas dos vendedores (12 meses)…", flush=True)
        for login, _n, perfil, _v in EQUIPE:
            if perfil != "vendedor":
                continue
            vid = self.vendedor_id(login)
            media = self.sql(
                "SELECT coalesce(avg(t), 0) FROM (SELECT date_trunc('month', emitido_em) m, sum(valor_total) t "
                "  FROM crm.documentos WHERE tipo = 'faturado' AND situacao <> 'cancelado' AND vendedor_id = :v "
                "   AND emitido_em >= :de GROUP BY 1) x", v=vid, de=HOJE - timedelta(days=365))[0][0]
            base = max(20000, round(float(media) * 1.08 / 1000) * 1000)
            for k in range(-11, 2):
                mes = (HOJE.replace(day=1) + timedelta(days=32 * k)).replace(day=1)
                valor = round(base * rnd.uniform(0.95, 1.08) / 1000) * 1000
                self.sql("INSERT INTO crm.metas (vendedor_id, mes, valor, definida_por) VALUES (:v, :m, :val, :g) "
                         "ON CONFLICT DO NOTHING", v=vid, m=mes, val=valor, g=self.ids["helena"])

    def campanhas(self) -> list[int]:
        print("• Campanhas…", flush=True)
        ids = [
            self.f("helena", "campanha_salvar", ("BIGINT", None), ("JSONB", {
                "nome": "Coleiras cerâmicas: reposição antes das férias coletivas",
                "descricao": "Oferecer reposição de coleiras cerâmicas e mica para clientes de plástico e borracha "
                             "que não compram há mais de 90 dias. Condição: frete grátis acima de R$ 3.000.",
                "inicio": (HOJE - timedelta(days=21)).isoformat(), "fim": (HOJE + timedelta(days=39)).isoformat(),
                "meta_valor": 120000, "grupos": ["Resistências coleira"], "produtos": [],
                "categorias": ["plastico", "borracha"], "sem_compra_dias": 90, "incluir_oportunidades": True})),
            self.f("helena", "campanha_salvar", ("BIGINT", None), ("JSONB", {
                "nome": "Sensores e controladores: kit de troca",
                "descricao": "Kit termopar + controlador PID com 8% de desconto para quem já compra resistências.",
                "inicio": (HOJE - timedelta(days=6)).isoformat(), "fim": (HOJE + timedelta(days=54)).isoformat(),
                "meta_valor": 60000, "grupos": ["Sensores", "Controladores"], "produtos": [],
                "categorias": [], "incluir_oportunidades": False})),
        ]
        self.sql("UPDATE crm.campanhas SET criada_em = :e WHERE id = :i", e=self.quando(22), i=ids[0])
        self.sql("UPDATE crm.campanhas SET criada_em = :e WHERE id = :i", e=self.quando(7), i=ids[1])
        return ids

    def contatos(self, campanhas: list[int]):
        print("• Contatos com clientes, tarefas e notas…", flush=True)
        obs_por_resultado = {
            "Interessado": ["Pediu orçamento de coleiras para 2 extrusoras; mandar até sexta.",
                            "Vai trocar as resistências da estufa no mês que vem. Quer prazo de 10 dias.",
                            "Gostou do kit termopar + controlador. Aguardando aprovação do gerente.",
                            "Quer visita técnica para medir os cilindros da injetora."],
            "Pedido fechado": ["Fechou 12 cartuchos 1/2\" x 60 mm. Pedido no ERP.",
                               "Aprovou a reforma das 4 resistências de imersão."],
            "Não atendeu": ["Caixa postal. Tentar de manhã.", "Ninguém atendeu no ramal de compras."],
            "Sem interesse agora": ["Estoque cheio até o fim do trimestre.", "Comprou de outro fornecedor desta vez."],
            "Contato errado": ["Número não é mais da empresa. Procurar o novo na Receita."],
        }
        pesos = {"Interessado": 30, "Pedido fechado": 10, "Não atendeu": 25, "Sem interesse agora": 20, "Contato errado": 5}
        canais = ["Telefone", "WhatsApp", "WhatsApp", "E-mail", "Visita"]
        tarefas = [("Enviar proposta revisada com prazo de 15 dias", "Alta"),
                   ("Ligar para confirmar a visita técnica", "Média"),
                   ("Conferir medidas da resistência tubular com a engenharia", "Média"),
                   ("Retomar orçamento de coleiras para extrusora", "Média"),
                   ("Mandar catálogo de cartuchos por e-mail", "Baixa"),
                   ("Cobrar retorno do orçamento enviado", "Alta"),
                   ("Agendar visita com o comprador novo", "Baixa")]
        notas = [("Perfil de compra", "Compra a cada 2 ou 3 meses, sempre com o mesmo comprador. Prefere WhatsApp."),
                 ("Concorrência", "Hoje compra coleiras de um concorrente de Joinville; preço 6% abaixo do nosso."),
                 ("Parque de máquinas", "6 injetoras e 2 extrusoras. As extrusoras usam coleiras cerâmicas Ø120.")]
        cargos = ["Comprador", "Compradora", "Gerente de manutenção", "Engenheiro de processos", "Supervisora de produção"]
        nomes = ["Ana Paula Ribeiro", "Marcos Vinícius Sales", "Cláudia Ferraz", "Roberto Akira", "Patrícia Lemos",
                 "Fábio Moreira", "Juliana Prates", "Sérgio Bastos", "Tatiane Gomes", "Renato Viana"]
        for login, _n, perfil, _v in EQUIPE:
            if perfil != "vendedor":
                continue
            cart = self.carteira(login)
            rnd.shuffle(cart)
            for i, cod in enumerate(cart[:18]):
                resultado = rnd.choices(list(pesos), weights=list(pesos.values()))[0]
                prox = HOJE + timedelta(days=rnd.randint(1, 20)) if resultado in ("Interessado", "Não atendeu") else None
                camp = campanhas[0] if i % 5 == 0 else None
                self.f(login, "cliente_registrar_contato", ("BIGINT", cod), ("TEXT", rnd.choice(canais)),
                       ("TEXT", resultado), ("TEXT", rnd.choice(obs_por_resultado[resultado])), ("TEXT", None),
                       ("TEXT", None), ("DATE", prox), ("BIGINT", camp))
                quando = self.quando(rnd.uniform(1, 45))
                self.sql("UPDATE crm.interacoes SET em = :e WHERE id = (SELECT max(id) FROM crm.interacoes WHERE cliente_codigo = :c)",
                         e=quando, c=cod)
                if prox and i % 4 == 0:   # alguns retornos atrasados e alguns para hoje
                    self.sql("UPDATE crm.clientes SET proximo_contato = :d WHERE codigo = :c",
                             c=cod, d=HOJE - timedelta(days=rnd.randint(1, 6)) if i % 8 == 0 else HOJE)
                if i < 6:   # tarefas
                    titulo, prio = tarefas[(i + len(login)) % len(tarefas)]
                    aid = self.f(login, "atividade_salvar", ("BIGINT", cod), ("BIGINT", None), ("JSONB", {
                        "tipo": "tarefa", "titulo": titulo, "prioridade": prio,
                        "prazo": (HOJE + timedelta(days=rnd.randint(0, 10))).isoformat()}))
                    if i == 0:   # uma atrasada por vendedor
                        self.sql("UPDATE crm.atividades SET prazo = :p WHERE id = :i", p=HOJE - timedelta(days=2), i=aid)
                    self.sql("UPDATE crm.atividades SET em = :e WHERE id = :i", e=self.quando(rnd.uniform(1, 10)), i=aid)
                if i in (6, 7, 8):   # notas e comentários
                    titulo, texto = notas[i - 6]
                    aid = self.f(login, "atividade_salvar", ("BIGINT", cod), ("BIGINT", None),
                                 ("JSONB", {"tipo": "nota", "titulo": titulo, "texto": texto}))
                    self.sql("UPDATE crm.atividades SET em = :e WHERE id = :i", e=self.quando(rnd.uniform(5, 60)), i=aid)
                if i < 10:   # pessoas de contato
                    nome = nomes[(i + len(login) * 3) % len(nomes)]
                    ddd = rnd.choice(["11", "19", "16", "41", "47"])
                    self.f(login, "contato_pessoa_salvar", ("TEXT", "cliente"), ("BIGINT", cod), ("BIGINT", None),
                           ("JSONB", {"nome": nome, "cargo": rnd.choice(cargos),
                                      "telefone": f"({ddd}) 99{rnd.randint(100, 999)}-{rnd.randint(1000, 9999)}",
                                      "whatsapp": True, "email": f"{nome.split()[0].lower()}@cliente.exemplo",
                                      "principal": True}))
            # oportunidades: clientes sem vendedor que este vendedor contatou (viram "Contatos" dele)
            livres = [r[0] for r in self.sql(
                "SELECT codigo FROM crm.clientes WHERE vendedor_id IS NULL AND contato_feito_por IS NULL "
                "ORDER BY valor_24m DESC NULLS LAST, codigo LIMIT 3 OFFSET :o", o=0)]
            for cod in livres[:2]:
                self.f(login, "cliente_registrar_contato", ("BIGINT", cod), ("TEXT", "Telefone"), ("TEXT", "Interessado"),
                       ("TEXT", "Cliente sem vendedor há meses; pediu orçamento de reposição."), ("TEXT", None),
                       ("TEXT", None), ("DATE", HOJE + timedelta(days=rnd.randint(2, 9))), ("BIGINT", None))
                self.sql("UPDATE crm.interacoes SET em = :e WHERE id = (SELECT max(id) FROM crm.interacoes WHERE cliente_codigo = :c)",
                         e=self.quando(rnd.uniform(1, 12)), c=cod)

    def leads(self) -> list[int]:
        print("• Leads de prospecção…", flush=True)
        base = [   # nome, cidade, UF, nota, oferta
            ("Polímeros Cordilheira", "Joinville", "SC", 5, "Coleiras cerâmicas para 4 extrusoras de tubos"),
            ("Injetados Rio Manso", "Caxias do Sul", "RS", 5, "Cartuchos alta carga para moldes quentes"),
            ("Sopradora Bem-te-vi", "Sorocaba", "SP", 4, "Coleiras mica e termopares tipo J"),
            ("Laticínios Serra do Mar", "Juiz de Fora", "MG", 4, "Resistências de imersão para tanques de pasteurização"),
            ("Panificadora Industrial Trigal", "Londrina", "PR", 3, "Resistências tubulares aletadas para fornos"),
            ("Borrachas Vale do Sinos", "Novo Hamburgo", "RS", 4, "Placas de aquecimento para prensas de vulcanização"),
            ("Termoformados Atalaia", "Guarulhos", "SP", 5, "Painéis infravermelho cerâmico para termoformadora"),
            ("Estufas Horizonte Agro", "Uberlândia", "MG", 3, "Resistências aletadas e controladores para estufas"),
            ("Metalúrgica Pedra Branca", "Contagem", "MG", 2, "Fornos de tratamento térmico (resistências de fio)"),
            ("Embalagens Ventura", "Campinas", "SP", 4, "Cartuchos para seladoras de embalagens flexíveis"),
            ("Química Fina Arapuá", "Paulínia", "SP", 3, "Resistências de imersão inox para reatores"),
            ("Cerâmica Vermelha Taquari", "Lajeado", "RS", 2, "Resistências para secadores"),
            ("Moinhos Ouro Fino", "Ponta Grossa", "PR", 3, "Sensores PT100 e controladores"),
            ("Recicla Plast Bauru", "Bauru", "SP", 5, "Coleiras para extrusoras de reciclagem"),
            ("Vidros Mirante", "São José dos Campos", "SP", 2, "Resistências especiais para têmpera"),
            ("Doces Fazenda Real", "Ribeirão Preto", "SP", 4, "Resistências de imersão para tachos"),
        ]
        leads = [{"nome": n, "cidade": c, "uf": uf, "nota": nota, "oferta": o,
                  "telefones": [f"({rnd.choice(['11', '19', '41', '47', '51'])}) 4000-{rnd.randint(1000, 9999)}"],
                  "cnpj": sincronizador_cnpj(i)} for i, (n, c, uf, nota, o) in enumerate(base)]
        rodada = "Rodada 03 - Sul e Sudeste"
        r = self.f("helena", "leads_importar", ("JSONB", {"rodada": rodada, "leads": leads}))
        if r.get("erros"):
            raise SystemExit(f"[ERRO] leads_importar: {r['erros']}")
        ids = [x[0] for x in self.sql("SELECT id FROM crm.leads WHERE rodada = :r ORDER BY id", r=rodada)]
        for lid in ids:
            dados = {"situacao": "ATIVA", "cnae": "Fabricação de artefatos de material plástico para outros usos",
                     "cnae_codigo": "22.29-3-99", "responsavel": "Sócio fictício", "socios": [], "telefone": None,
                     "email": None}
            self.sql("SELECT crm.lead_receita_salvar(:i, CAST(:d AS JSONB))", i=lid, d=json.dumps(dados))
        self.sql("UPDATE crm.leads SET recebido_em = :e, atualizado_em = :e", e=self.quando(9))
        vend = [e[0] for e in EQUIPE if e[2] == "vendedor"]
        for k, lid in enumerate(ids[:7]):
            login = vend[k % len(vend)]
            self.f(login, "lead_registrar_contato", ("BIGINT", lid), ("TEXT", rnd.choice(["Telefone", "WhatsApp"])),
                   ("TEXT", rnd.choice(["Interessado", "Interessado", "Não atendeu"])),
                   ("TEXT", "Primeiro contato: falei com compras, pediram catálogo e prazo."),
                   ("DATE", HOJE + timedelta(days=rnd.randint(1, 8))))
            self.sql("UPDATE crm.lead_contatos SET em = :e WHERE id = (SELECT max(id) FROM crm.lead_contatos WHERE lead_id = :l)",
                     e=self.quando(rnd.uniform(1, 8)), l=lid)
        return ids

    def funil(self, leads: list[int]):
        print("• Negócios no funil de vendas…", flush=True)
        etapas = {r[1]: r[0] for r in self.sql("SELECT id, nome FROM crm.funil_etapas WHERE ativa ORDER BY ordem")}
        abertas = [etapas[n] for n in ("Prospecção", "Contato feito", "Especificação técnica", "Orçamento", "Negociação")]
        titulos = ["Reposição de coleiras cerâmicas - linha 2", "Retrofit do forno de tratamento térmico",
                   "Cartuchos para moldes quentes (lote anual)", "Kit termopar + controlador para 8 zonas",
                   "Resistências de imersão para tanque de 3.000 L", "Projeto de aquecimento sob medida - estufa",
                   "Painel infravermelho para termoformadora", "Reforma de resistências da injetora 450 t"]
        vend = [e[0] for e in EQUIPE if e[2] == "vendedor"]
        n = 0
        for login in vend:
            cart = self.carteira(login)
            for j in range(5):
                n += 1
                alvo = {"lead_id": leads[n % len(leads)]} if j == 4 and leads else {"cliente_codigo": cart[(j * 7) % len(cart)]}
                if "lead_id" in alvo:   # lead em negócio precisa ser do vendedor: registra o contato antes
                    self.sql("SAVEPOINT lead")
                    try:
                        self.f(login, "lead_registrar_contato", ("BIGINT", alvo["lead_id"]), ("TEXT", "Telefone"),
                               ("TEXT", "Interessado"), ("TEXT", "Pediu proposta."), ("DATE", None))
                        self.sql("RELEASE SAVEPOINT lead")
                    except SystemExit:   # lead já é de outro vendedor: o negócio fica com um cliente da carteira
                        self.sql("ROLLBACK TO SAVEPOINT lead")
                        alvo = {"cliente_codigo": cart[(j * 7 + 3) % len(cart)]}
                valor = round(rnd.uniform(3500, 68000), -2)
                nid = self.f(login, "negocio_salvar", ("BIGINT", None), ("JSONB", alvo | {
                    "titulo": titulos[(n + j) % len(titulos)], "valor": valor, "etapa_id": abertas[0],
                    "previsao": (HOJE + timedelta(days=rnd.randint(7, 60))).isoformat(),
                    "origem": "OpenBot" if "lead_id" in alvo else rnd.choice(["Cliente da carteira", "Indicação", "Campanha", "Site"]),
                    "obs": "Cliente pediu proposta técnica com desenho da peça."}))
                destino = rnd.choice(abertas + ["ganho", "perdido"])
                for etapa in abertas[1:]:
                    if destino in ("ganho", "perdido") or abertas.index(etapa) <= abertas.index(destino):
                        self.f(login, "negocio_mover", ("BIGINT", nid), ("BIGINT", etapa))
                if destino == "ganho":
                    self.f(login, "negocio_fechar", ("BIGINT", nid), ("TEXT", "ganho"), ("TEXT", None), ("TEXT", None))
                elif destino == "perdido":
                    self.f(login, "negocio_fechar", ("BIGINT", nid), ("TEXT", "perdido"),
                           ("TEXT", rnd.choice(["Preço", "Prazo de entrega", "Comprou do concorrente"])),
                           ("TEXT", "Concorrente entregou em 5 dias com preço menor."))
                criado = self.quando(rnd.uniform(10, 50))
                self.sql("UPDATE crm.negocios SET criado_em = :c, etapa_desde = CAST(:d AS TIMESTAMPTZ), "
                         "fechado_em = CASE WHEN fechado_em IS NOT NULL THEN CAST(:d AS TIMESTAMPTZ) END WHERE id = :i",
                         c=criado, d=self.quando(rnd.uniform(1, 9)), i=nid)
                self.sql("UPDATE crm.negocio_historico h SET em = CAST(:c AS TIMESTAMPTZ) + (h.id - x.primeiro) * interval '2 days' "
                         "FROM (SELECT min(id) primeiro FROM crm.negocio_historico WHERE negocio_id = :i) x "
                         "WHERE h.negocio_id = :i", c=criado, i=nid)

    def conversas(self):
        print("• Conversas da equipe…", flush=True)
        equipe = self.sql("SELECT id FROM crm.conversas WHERE tipo = 'equipe'")[0][0]
        roteiro = [
            (equipe, "helena", "Bom dia, pessoal! A campanha das coleiras cerâmicas começou hoje. A meta é R$ 120 mil até o fim do mês que vem."),
            (equipe, "beatriz", "Bom dia! Já separei os clientes de plástico da minha carteira que estão há mais de 90 dias sem comprar."),
            (equipe, "diego", "Fechei hoje o retrofit do forno. Entra no ERP amanhã cedo."),
            (equipe, "helena", "Excelente, Diego! 👏"),
            (equipe, "livia", "Alguém tem o desenho da coleira Ø200 x 80 que fizemos para o cliente de Caxias?"),
            (equipe, "camila", "Tenho sim, te mando no privado."),
            (equipe, "helena", "Lembrete: reunião de pipeline na sexta às 9h. Atualizem o funil até quinta, por favor."),
        ]
        bea_helena = self.f("beatriz", "chat_direta", ("BIGINT", self.ids["helena"]))
        roteiro += [
            (bea_helena, "beatriz", "Helena, posso dar 5% de desconto no lote anual de cartuchos?"),
            (bea_helena, "helena", "Pode, se o pedido passar de R$ 25 mil e o pagamento for em 28 dias."),
            (bea_helena, "beatriz", "Perfeito, vou fechar assim. Obrigada!"),
        ]
        grupo = self.f("helena", "chat_grupo_salvar", ("BIGINT", None), ("TEXT", "Orçamentos Sul"),
                       ("BIGINT[]", [self.ids["livia"], self.ids["camila"], self.ids["diego"]]))
        roteiro += [
            (grupo, "helena", "Criei este grupo para acompanharmos os orçamentos de PR, SC e RS."),
            (grupo, "camila", "Ótimo. O lead de Joinville pediu visita técnica para a semana que vem."),
            (grupo, "livia", "Posso ir junto, tenho cliente em Blumenau no mesmo dia."),
        ]
        total = len(roteiro)
        for k, (conversa, login, texto) in enumerate(roteiro):
            m = self.f(login, "chat_enviar", ("BIGINT", conversa), ("TEXT", texto))
            em = AGORA - timedelta(hours=(total - k) * 5.5)
            self.sql("UPDATE crm.mensagens SET em = :e WHERE id = :i", e=em, i=m["id"])
        self.sql("UPDATE crm.conversas c SET ultima_em = (SELECT max(em) FROM crm.mensagens WHERE conversa_id = c.id)")
        # a gestora deixa as duas últimas da equipe sem ler (para o aviso de "não lidas" aparecer)
        self.sql("UPDATE crm.conversa_membros m SET lida_ate = (SELECT max(id) FROM crm.mensagens WHERE conversa_id = m.conversa_id)")
        self.sql("UPDATE crm.conversa_membros SET lida_ate = (SELECT id FROM crm.mensagens WHERE conversa_id = :c "
                 "ORDER BY id DESC OFFSET 2 LIMIT 1) WHERE conversa_id = :c AND usuario_id = :u",
                 c=equipe, u=self.ids["helena"])

    def encerrar(self):
        self.sql("UPDATE crm.sessoes SET encerrada_em = now() WHERE maquina = 'popular_demo' AND encerrada_em IS NULL")
        self.sql("INSERT INTO crm.parametros VALUES ('demo_populado', :d) ON CONFLICT (chave) DO UPDATE SET valor = :d",
                 d=HOJE.strftime("%Y%m%d"))
        # demonstração ligada (migração 048) e a foto para os visitantes (047): cada um começa com estes dados
        self.sql("INSERT INTO crm.parametros VALUES ('demonstracao', '1') ON CONFLICT (chave) DO UPDATE SET valor = '1'")
        if self.sql("SELECT to_regprocedure('crm._demo_foto_salvar()') IS NOT NULL")[0][0]:
            self.sql("SELECT crm._demo_foto_salvar()")


def sincronizador_cnpj(i: int) -> str:
    from erp.simulado import cnpj_com_dv
    return cnpj_com_dv(f"{70 + i:02d}{(i * 7919) % 1000000:06d}0001").replace(".", "").replace("/", "").replace("-", "")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.parse_args(argv)
    try:
        url = configurar.pedir_url_admin()
        conn = configurar.conectar(url)
    except configurar.Erro as e:
        sys.exit(f"\n[ERRO] {e}")
    iniciou = False
    try:
        if not conn.run("SELECT 1 FROM crm.migracoes WHERE versao = '045_arquivos_r2'"):
            sys.exit("[ERRO] O banco não está na última versão. Rode o configurar_banco.bat antes.")
        if conn.run("SELECT 1 FROM crm.parametros WHERE chave = 'demo_populado'"):
            sys.exit("Este banco já tem a demonstração. Nada foi alterado.")
        if conn.run("SELECT 1 FROM crm.usuarios WHERE login IN ('helena', 'beatriz', 'diego', 'livia', 'camila')"):
            sys.exit("[ERRO] Já existem usuários com os logins da demonstração. Nada foi alterado.")
        conn.run("BEGIN")
        iniciou = True
        d = Demo(conn)
        d.erp()
        d.equipe()
        d.metas()
        camp = d.campanhas()
        d.contatos(camp)
        lids = d.leads()
        d.funil(lids)
        d.conversas()
        d.encerrar()
        conn.run("COMMIT")
    except BaseException:
        if not iniciou:
            raise
        try:
            conn.run("ROLLBACK")
            print("\nNada foi gravado (a demonstração é tudo ou nada).")
        except Exception:  # noqa: BLE001
            pass
        raise
    finally:
        conn.close()
    print("\nPronto! Demonstração criada. Entre no site com um destes usuários:")
    for login, nome, perfil, _v in EQUIPE:
        print(f"  {login:<8} {nome:<15} {perfil}")
    print(f"  Senha de todos: {SENHA}")
    print("  No primeiro acesso, cada um cadastra o app autenticador (verificação em 2 etapas).")


if __name__ == "__main__":
    main()
