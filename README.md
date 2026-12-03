<p align="center"><img src="marca/letreiro-tinta.png" alt="Kairos" width="260"></p>

# Kairos CRM

CRM web para equipes de vendas B2B, com carteiras de clientes, oportunidades, funil de vendas, campanhas, metas,
conversas da equipe e integração com qualquer ERP. Tecnologias: **React + TypeScript** no navegador,
**Python (FastAPI)** na API e **PostgreSQL** no banco. Também é um app instalável (PWA) e um conector MCP para
assistentes de IA.

> **Demonstração.** Os dados que acompanham o projeto são de uma empresa **fictícia**, a *Aurora Térmica
> Indústria de Resistências*. Nomes, CNPJs, telefones, e-mails e vendas são todos inventados (gerados por
> `api/herdado/erp/simulado.py` e `banco/popular_demo.py`).

```
navegador ──https──► API (FastAPI) ──TLS──► PostgreSQL (funções crm.*)
 (site React)         só ela fala com o banco      regras, perfis, telas e auditoria
                      │
                      └──S3──► Cloudflare R2 (anexos e arquivos das conversas)
```

Toda regra de negócio fica no banco, em funções `crm.*` (`SECURITY DEFINER`). A API não lê tabelas: ela chama
funções com a sessão da pessoa, e cada função confere de novo quem é e o que pode.

## Pastas
| Pasta | O que é |
|---|---|
| `web/` | o site (React + TypeScript + Vite). Claro/escuro, funciona no celular. Visual em `web/src/estilos/` (ver "Visual" abaixo) |
| `api/kairos/` | a API: sessão, verificação em 2 etapas, proteções e as rotas das telas |
| `api/herdado/` | Receita, SPC, ERP, regras e prioridade, mais a sincronização com o ERP (`sincronizador.py`) |
| `api/testes/` | testes da API com banco simulado e o servidor de demonstração |
| `banco/migracoes/` | estrutura do banco, aplicada pelo `configurar_banco.bat` (ver "Banco" abaixo) |
| `banco/popular_demo.py` | enche o banco com a empresa fictícia da demonstração |
| `marca/` | logotipo e ícones do Kairos (SVG e PNG) |
| `docs/SEGURANCA.md` | o que protege o sistema e o que falta para a produção |

## Hospedagem (Render + Aiven + Cloudflare R2)
Tudo cabe nos planos gratuitos:

| Peça | Onde | Plano |
|---|---|---|
| Site + API (um contêiner, `Dockerfile`) | [Render](https://render.com) | Free (dorme após 15 min sem uso; a 1ª visita leva ~1 min) |
| Banco PostgreSQL | [Aiven](https://aiven.io) | Free |
| Anexos e arquivos das conversas | [Cloudflare R2](https://developers.cloudflare.com/r2/) | Free (10 GB) |

**1. Banco (Aiven)**
1. Crie um serviço **PostgreSQL** no plano Free.
2. Em *Overview > Connection information*, copie a **Service URI** (usuário `avnadmin`) e baixe o **CA certificate**
   para `api/certificado/ca.pem` (a pasta fica fora do Git).
3. No computador, rode `configurar_banco.bat` e cole a Service URI. Ele cria os papéis (`crm_app`, `crm_web`,
   `crm_servico`), aplica as migrações, cria o usuário `admin` e grava o `DATABASE_URL` do site em `api/.env`.
4. (Demonstração) Rode `popular_demo.bat` e cole a mesma Service URI (ver "Demonstração" abaixo).

**2. Arquivos (Cloudflare R2)**
1. No painel da Cloudflare: *R2 > Create bucket* (ex.: `kairos-arquivos`). O bucket fica **privado**: os arquivos
   passam sempre pela API, que confere quem pode ver.
2. *R2 > Manage API tokens > Create API token*, com permissão **Object Read & Write** só nesse bucket.
3. Guarde o **Account ID**, o **Access Key ID** e o **Secret Access Key**. Eles vão para `R2_CONTA`, `R2_CHAVE_ID`
   e `R2_CHAVE_SEGREDO` (ver "Configuração").

Sem R2 configurado, os arquivos ficam no próprio banco (limite de 800 MB, `anexos_total_mb`), o que serve para
testar, mas enche o plano gratuito do Aiven.

**3. Site (Render)**
1. Suba este repositório no GitHub.
2. No Render: *New > Blueprint* e escolha o repositório. O `render.yaml` cria o serviço `kairos`.
3. Preencha as variáveis pedidas (tabela abaixo). `CA_CERT_PEM` é o conteúdo do `ca.pem` do Aiven, colado inteiro.
4. Depois do primeiro deploy, ponha o endereço do Render em `ORIGENS` e `HOSTS`
   (ex.: `https://kairos-xxxx.onrender.com` e `kairos-xxxx.onrender.com`).

## Configuração (`api/.env` no computador, *Environment* no Render; nunca no Git)
| Chave | O que é |
|---|---|
| `DATABASE_URL` | acesso do papel `crm_web` (gerado pelo `configurar_banco`; herda o `crm_app` e libera o "Esqueceu a senha?") |
| `CA_CERT_PEM` / `CA_CERT` | certificado do Aiven: o conteúdo (Render) ou o caminho do arquivo (padrão `api/certificado/ca.pem`) |
| `MFA_CHAVE` | cifra os segredos da verificação em 2 etapas (`gerar_chave.bat`). **Guarde uma cópia em lugar seguro**: se ela for perdida, todos cadastram o app autenticador de novo |
| `AMBIENTE` | `dev` aqui; `producao` no Render (exige `ORIGENS` e `HOSTS` com https) |
| `ORIGENS`, `HOSTS` | endereço público do site (só produção) |
| `R2_CONTA`, `R2_CHAVE_ID`, `R2_CHAVE_SEGREDO`, `R2_BALDE` | Cloudflare R2. Vazios = arquivos no banco |
| `PUSH_CHAVE_PRIVADA` | avisos de mensagem no celular (gerada pelo `configurar_banco.bat`) |
| `EMPRESA_NOME`, `EMPRESA_CURTO`, `EMPRESA_DESCRICAO` | nome da empresa na tela de entrada e nos textos do assistente de IA e do WhatsApp (padrão: a empresa fictícia). **Obrigatório no CRM de cliente** |
| `POOL` | conexões abertas com o banco ao mesmo tempo (padrão 8; dá para ~10-20 pessoas) |

Na tela de entrada aparece `EMPRESA_NOME`. Sem ele, aparece o nome da demonstração (se ela estiver ligada) ou nada.

## Demonstração (`popular_demo.bat`)
Depois do `configurar_banco.bat`, o `popular_demo.bat` enche o banco com a Aurora Térmica (roda uma vez; num banco
que já tem a demonstração, ele para sem mexer em nada):
- **ERP simulado:** 5 vendedores, catálogo de resistências, ~320 clientes e 2 anos de orçamentos, pedidos e notas.
  É o mesmo caminho de um ERP de verdade (funções `crm.sync_*`).
- **Receita fictícia** (ramo, cidade, sócios), **equipe** (gestora + 4 vendedores), **metas** de 12 meses,
  **campanhas**, **contatos** com clientes, **tarefas e notas**, **pessoas de contato**, **leads**,
  **negócios** em todas as etapas do funil e **conversas** da equipe, tudo pelas mesmas funções que o site usa.

| Usuário | Perfil |
|---|---|
| `helena` | gestora (vê toda a equipe) |
| `beatriz`, `diego`, `livia`, `camila` | vendedores |

Senha de todos: **`Instante-Dourado-26`** (troque depois de apresentar, se o site for público). No primeiro acesso,
cada um cadastra o app autenticador (verificação em 2 etapas, obrigatória). Os usuários da demonstração estão
liberados para entrar a qualquer hora; o horário de expediente (seg–sex, 8h–18h) vale para quem for criado depois.

**Site aberto para visitantes (migrações 046 e 047):** na tela de entrada, **Experimentar a demonstração** cria um
visitante descartável e entra direto, sem senha nem verificação em 2 etapas:
- **10 minutos** por visita, com um cronômetro no canto da tela. Quem encerra é o banco: passou do horário, nenhuma
  função aceita mais a sessão, mesmo que alguém mexa no relógio ou no site.
- **Uma pessoa por vez.** Quem chega com a vaga ocupada vê em quanto tempo ela libera. Sair libera na hora.
- **1 visita por hora por IP**, e no máximo 30 visitas por hora no total (`demo_visitas_hora`).
- **CRM zerado para cada visitante.** Antes de cada visita, os dados de negócio voltam à "foto" da demonstração
  (schema `crm_foto`), e os visitantes anteriores são apagados. Acesso, auditoria, vendas do ERP e configurações
  não entram na foto.
- **Portas fechadas** (travas no banco, valem por qualquer caminho): o visitante não envia nem apaga arquivos, não
  troca foto nem senha, não conecta integrações nem o Claude, não consulta o SPC, não sincroniza o ERP, não mexe em
  acessos, perfis ou configurações e não abre a tela de Usuários. As gravações têm teto de 40 por minuto.

Mudou os dados da demonstração e quer que os visitantes vejam assim? `configurar_banco.bat --salvar-demo`.
Senão, o próximo visitante desfaz a mudança. O perfil **Demonstração** também serve para usuários criados à mão
(sem 2 etapas e sem horário, mas sem o limite de 10 minutos).

## Homologação e clientes
Este repositório é um produto só, publicado em vários lugares. Cada cliente tem o **seu** CRM: banco no Aiven, Web
Service no Render e bucket no R2 próprios. Nenhum cliente enxerga os dados de outro, e um problema num não derruba os
outros. Todos rodam o mesmo código; o que muda são as variáveis de ambiente.

| Onde | Branch | Banco | Demonstração |
|---|---|---|---|
| Homologação (o site de demonstração, `render.yaml`) | `homologacao` | dados fictícios (`popular_demo.bat`) | ligada |
| CRM de cada cliente | `main` | dados do cliente (ERP) | desligada |

**Como uma mudança chega aos clientes**
1. Trabalhe e faça o push na branch `homologacao`. O Render publica a homologação sozinho.
2. Migração nova? Aplique só na homologação: `configurar_banco.bat` com a Service URI dela.
3. Teste na homologação.
4. Aplique as migrações nos bancos de todos os clientes: `atualizar_todos.bat` (antes, `--conferir` mostra o que
   falta em cada um).
5. Junte na `main` (`git checkout main`, `git merge homologacao`, `git push`). O Render publica cada cliente.
   As migrações vão antes do código: o código novo conta com elas, e as migrações não quebram o código antigo.

**`atualizar_todos.bat`**: lê `banco/clientes/clientes.txt` (fora do Git; modelo em `banco/clientes.exemplo.txt`),
uma linha `nome = Service URI` por banco, com o certificado em `banco/clientes/<nome>.pem`. Aplica o que falta em
cada um e mostra um resumo; se um falhar, os outros seguem. Esse arquivo tem a senha mestra de cada banco: guarde o
computador com disco criptografado (BitLocker).

**Demonstração ligada ou desligada** (migração 048): quem decide é o banco (parâmetro `demonstracao`). O
`popular_demo.bat` liga; todo banco novo nasce desligado. Desligada, o botão de visitante some, a entrada de
visitante é recusada e o perfil Demonstração vira um perfil comum (com 2 etapas e horário). À mão:
`configurar_banco.bat --demonstracao sim|nao`.

**Novo cliente (≈ 20 min)**
1. **Aiven:** crie um PostgreSQL (plano pago) com o nome do cliente. Baixe o CA certificate para
   `api/certificado/ca.pem` e copie para `banco/clientes/<cliente>.pem`.
2. **Banco:** tire o `api/.env` da pasta (ele é de outro ambiente; o `configurar_banco` recusa misturar dois
   bancos) e rode `configurar_banco.bat` com a Service URI do cliente. Cria papéis, estrutura e o `admin`, e grava o acesso do
   site no `api/.env`. **Não** rode o `popular_demo.bat`. Acrescente a linha do cliente no `clientes.txt`.
3. **Chave:** `gerar_chave.bat` (uma `MFA_CHAVE` por cliente; guarde a cópia).
4. **R2:** um bucket para o cliente (ex.: `kairos-<cliente>`) e um token Object Read & Write só nele.
5. **Render:** *New > Web Service* > este repositório, branch **`main`**, runtime Docker, health check `/api/saude`,
   plano pago. Em *Environment*, as mesmas chaves da tabela "Configuração", com os valores **deste** cliente:
   `AMBIENTE=producao`, `DATABASE_URL` (do `api/.env`), `CA_CERT_PEM`, `MFA_CHAVE`, `PUSH_CHAVE_PRIVADA`, `R2_*`,
   `EMPRESA_NOME`, `EMPRESA_CURTO`, `EMPRESA_DESCRICAO`. Depois do primeiro deploy, `ORIGENS` e `HOSTS` com o
   endereço dele (ou um domínio próprio, ex.: `crm.cliente.com.br`).
6. **ERP:** `ERP_MODO=api`, `ERP_URL`, `ERP_TOKEN` no `servico.env` do cliente (ver "ERP").
7. **Entrega:** entre como `admin`, crie os usuários e perfis do cliente e confira que a tela de entrada mostra o
   nome dele, **sem** o botão "Experimentar a demonstração".
8. Terminado o cliente, tire o `api/.env` e o `api/certificado/ca.pem` dele da pasta (os valores ficam no Render e
   o certificado em `banco/clientes/`). Para voltar a mexer na homologação, devolva os arquivos dela.

## Banco (`configurar_banco.bat`)
Rodar só no computador do gestor/TI, **sempre que chegar uma migração nova** em `banco/migracoes/`. Ele pede a
Service URI do Aiven (usuário `avnadmin`; não fica gravada) e aplica só as migrações que faltam, cada uma numa
transação (registradas em `crm.migracoes`). Código: `banco/configurar.py`; testes: `api/testes/teste_configurar.py`.
- `--redefinir-admin`: esqueceu a senha do `admin`.
- `--nova-senha-site`: troca a senha do papel `crm_web` e grava em `api/.env`. **O site fica fora do banco até o
  novo `DATABASE_URL` ser colado no Render** (Environment).
- `--salvar-demo`: guarda os dados atuais como a foto que cada visitante da demonstração encontra.
- `--demonstracao sim|nao`: liga (homologação) ou desliga (cliente) a demonstração para visitantes.
- `--nova-senha-servico`: troca a senha do `crm_servico` (sincronização com o ERP) e mostra o acesso na tela.
- Papéis: `crm_web` = a API do site; `crm_app` = só guarda as permissões das funções (o `crm_web` herda dele) e
  não entra no banco; `crm_servico` = sincronização com o ERP.
- Para testar no computador com um PostgreSQL local, use `sslmode=disable` na URL (só é aceito para `localhost`).

## Desempenho (banco na nuvem: cada ida e volta leva ~0,2 s)
- Cada chamada ao banco é **um** comando preparado: 1 ida (antes eram 7, ~1,3 s por chamada).
- O "quem sou eu" de cada sessão fica 15 s guardado na API (cada função do banco confere a sessão de novo).
- Telas que precisam de várias consultas (Oportunidades, ficha, Usuários) fazem todas ao mesmo tempo.
- Conexões reaproveitadas, com "sinal de vida" a cada 60 s (não caem paradas atrás de NAT/roteador) e testadas
  antes de usar se ficaram paradas; abrir uma nova leva ~1,5 s.
- Respostas comprimidas (gzip). No navegador, nada fica animando sem parar (só os indicadores de carregamento).
- Em produção, rode a API com **um** processo (`uvicorn` sem `--workers`): os desafios do login e os limites de
  tentativas ficam na memória dela.

## Telas
Cada perfil vê as telas liberadas para ele:
Dashboard, Relatório de vendas, Últimas vendas, Carteira/Carteiras, Oportunidades, Contatos, Ficha do cliente,
Campanhas, Metas, **Usuários e acessos** e **Consultas SPC**.

**Home** (`/`, tela de entrada; o logo do menu volta para ela): um atalho (ícone + nome) para cada tela liberada,
por grupo, e uma busca quando há mais de 6 telas. A estrela fixa o atalho em **Favoritos**, no topo; os favoritos
ficam no banco, por pessoa (`027_home_favoritos.sql`). Sem a migração 027 a Home funciona, só sem a estrela.
Tela nova: basta uma linha em `web/src/telas.ts` (aparece no menu e na Home).

**App instalável (PWA):** o site pode ser instalado no celular e no computador (ícone na tela inicial, tela cheia).
Botão **Instalar app** no menu: no Android/Chrome/Edge abre o convite do navegador; no iPhone mostra o passo a passo
do Safari (Compartilhar > Adicionar à Tela de Início); some quando já está aberto como app. Arquivos em `web/public`:
`manifest.webmanifest`, `icones/`, `sw.js` (nunca guarda nada de `/api`; guarda só os arquivos do site) e
`offline.html` (sem internet). Mudou o `sw.js`? Troque a `VERSAO` dele.

**Celular (tela de toque, `web/src/toque.ts`):** arrastar o dedo para rolar fecha o teclado (menos quando o arrasto
começa dentro do próprio campo); com uma janela ou o menu aberto, a página de trás fica presa e volta para o mesmo
ponto ao fechar. Vale para todas as janelas, sem código em cada uma.

**O admin faz tudo pela web:** cria e edita usuários (perfil, carteira, telas só daquele
usuário, autorização do SPC, foto), redefine senha, desativa/reativa, **zera a verificação em 2 etapas** de quem
trocou de celular, e cria/edita/exclui perfis (nome, cor e telas). O gestor também vê o painel de Carteiras,
passa clientes de um vendedor para outro e muda o ramo do cliente na ficha. Qualquer pessoa troca a própria foto
no menu da conta ("Minha foto").

- **Leads do OpenBot (integração):** `banco/migracoes/021_leads_openbot.sql` (rode `configurar_banco.bat`). O admin gera uma chave (`POST /api/admin/integracoes`, a chave aparece uma
  vez só) e o outro sistema envia os leads com ela, sem login:

  ```
  POST https://<endereço do CRM>/api/integracao/leads
  Authorization: Bearer kai_...
  Content-Type: application/json

  {"rodada": "Rodada 01", "leads": [{"nome": "Extrusora Ribeira", "cnpj": "00.000.000/0001-00", "cidade": "Ribeirão Preto",
    "uf": "SP", "nota": 5, "oferta": "Resistências de cartucho", "telefones": ["(16) 4000-1006"]}]}
  ```

  Até 100 leads por envio; só `nome` é obrigatório. O banco cruza cada um com os clientes do ERP (CNPJ; senão
  telefone; senão nome + cidade) e responde a situação: `novo`, `cliente_ativo`, `cliente_inativo` (mais de 180 dias
  sem comprar, parâmetro `lead_inativo_dias`) ou `provavel_cliente` (achado sem CNPJ: alguém confere). O mesmo lead
  enviado de novo é atualizado, não duplicado. `GET /api/integracao/ping` testa a chave.
- **Leads nas Oportunidades:** `022_leads_tela.sql` e `023_leads_ficha.sql`. Os leads entram na mesma lista da aba
  **Geral** (filtro **Última compra**, da `026_oportunidades_periodo.sql`: 1 ano = comprou nos últimos 12 meses,
  2 anos = entre 1 e 2 anos, 3 anos = entre 2 e 3 anos, Mais de 3 anos = ou nunca comprou, **Sem registro** = os
  leads do OpenBot), na ordem da prioridade (nota 5 = 85). Lead com o
  mesmo CNPJ de um cliente sem vendedor não duplica: vira a etiqueta "Indicado pelo OpenBot" na linha e o bloco na
  ficha (+10 na prioridade); com o CNPJ de um cliente que já tem vendedor, aparece só na ficha desse cliente. Mesma
  regra de marcação: quem registra o primeiro contato num lead livre fica com ele. O gestor libera, passa, descarta
  (com motivo; filtro "Descartados") e **importa** colando a tabela do Qualificador (Markdown) ou linhas de planilha.
  A chave do OpenBot é gerada em **Usuários e acessos → Integrações**.
- **Ficha do lead e Receita:** `024_leads_receita.sql`. Clicar num lead abre a ficha dele (`/leads/:id`), no mesmo
  formato da ficha do cliente. Lead com CNPJ é consultado na Receita (OpenCNPJ, gratuita) logo depois de chegar, em
  segundo plano, e pelo `sincronizar.bat` (os pendentes e os vencidos, como os clientes); o gestor tem "Consultar de
  novo". Com o CNAE vem o ramo: o lead entra na aba Indústrias (o gestor corrige o ramo na ficha).
- **Consulta dos leads pela chave:** `025_integracao_consulta.sql` (rode `configurar_banco.bat`).
  Cada chave tem permissões, marcadas ao gerar e mudadas depois em **Permissões** (a chave continua a mesma):
  **Enviar leads** (`POST` acima) e **Consultar leads** (só leitura):

  ```
  GET https://<endereço do CRM>/api/integracao/leads?situacao=todas&desde=2026-11-13T08:00&limite=100&pagina=1
  Authorization: Bearer kai_...
  ```

  Devolve os leads da aba Oportunidades com o andamento de cada um: `status`, `situacao`, `vendedor`, quem fez
  o primeiro contato, o histórico de `contatos` (canal, resultado, observação), o descarte (com o motivo) e a Receita.
  Filtros opcionais: `situacao` (`todas` = sem os descartados; `novo`, `cliente_ativo`, `cliente_inativo`,
  `provavel_cliente`, `descartados`, `tudo`), `status`, `origem`, `rodada`, `cnpj`, `busca`, `desde` (só o que mudou
  depois; sem fuso = horário de Brasília), `limite` (até 500) e `pagina`. O que mudou por último vem primeiro;
  `tem_mais` diz se há outra página. Do cliente do ERP vão só a situação e o vendedor (nada de vendas). Chave
  certa sem a permissão: 403 com o motivo (não conta como tentativa errada).
- **WhatsApp pelo kairos AWH:** `050_integracao_whatsapp.sql` (rode `configurar_banco.bat`). A chave precisa da
  permissão **WhatsApp (kairos AWH)**; no AWH, em **Contatos › Kairos CRM**, cola-se o endereço do CRM e a chave.

  ```
  GET  https://<endereço do CRM>/api/integracao/whatsapp/contatos?origem=todos&situacao=todas&limite=2000&pagina=1
  POST https://<endereço do CRM>/api/integracao/whatsapp/eventos
       {"eventos": [{"id": "awh-1-h42", "ref": "pessoa:6", "tipo": "enviado", "em": "2026-12-02T10:00", "campanha": "..."}]}
  ```

  O primeiro devolve as pessoas de contato marcadas com WhatsApp (clientes e leads não descartados, telefone com
  DDD, sem quem pediu para sair), com `ref`, empresa, cargo, cidade, vendedor e situação. Filtros: `origem`
  (`todos`, `clientes`, `leads`), `situacao` (`todas`, `ativos`, `inativos`), `vendedor`, `status`, `busca`,
  `limite` (até 5000) e `pagina`. O segundo grava cada envio (`enviado`) e cada pedido de SAIR (`descadastro`) como
  contato "WhatsApp" na ficha do cliente ou do lead, com o nome da chave como autor; o SAIR também tira a pessoa do
  público (`whatsapp_sair_em`). Até 500 eventos por pedido; o mesmo `id` mandado de novo não duplica.
  Testes: `api/testes/teste_whatsapp.py`.
- **Envios Full retirado:** `banco/migracoes/020_remover_envios_full.sql` (rode `configurar_banco.bat`) apaga a tela, as funções e as tabelas que a 019 tinha criado.
- **"Esqueceu a senha?":** `banco/migracoes/018_esqueci_senha.sql`. O `configurar_banco.bat` cria o papel
  `crm_web` e grava o `DATABASE_URL` dele em `api/.env` (no Render, copie esse valor para Environment).
- **Horário de acesso e dispositivos confiáveis:** `banco/migracoes/017_horario_dispositivos.sql` (rode `configurar_banco.bat`). Seg–sex, 8h–18h para todos menos o admin; aba
  **Horário de acesso** em Usuários e acessos para liberar alguém fora do horário; "Confiar neste dispositivo"
  (30 dias) na tela do código.
- **Banco:** `banco/migracoes/016_admin_web.sql` (situação da verificação em 2 etapas na lista). Rode `configurar_banco.bat`.
- **Opcional (segurança):** `ADMIN_IPS=` no `api/.env` limita a administração aos IPs da empresa
  (ex.: `ADMIN_IPS=200.100.50.10`). Vazio = qualquer lugar, sempre com senha + 2 etapas.

Ainda fica para depois: consultar a Receita de dentro da ficha e o assistente IA da ficha.

## Conectar uma IA (conector MCP)
Quem usa um assistente de IA pode conversar com ele sobre o Kairos: "quais minhas tarefas de hoje?", "resuma a ficha
do cliente X", "crie uma tarefa para ligar amanhã". O Kairos é um **servidor MCP** (padrão aberto de conectores) com
login OAuth, então funciona com **qualquer assistente que aceite conectores MCP remotos com OAuth**: Claude, ChatGPT,
Copilot (VS Code), Gemini, Cursor e outros.
- **Endereço do conector:** `<site>/mcp` (em produção, `https://<seu-site>.onrender.com/mcp`). Aparece na tela
  **Configurações → Conectar uma IA** (aba própria; a Configurações se chega pela foto, no pé do menu), com o passo a passo de cada assistente:
  - Claude: Configurações → Conectores → *Adicionar conector personalizado*; Claude Code: `claude mcp add --transport http kairos <endereço>`.
  - ChatGPT (planos pagos): Configurações → Apps e conectores → Avançado → *Modo de desenvolvedor*; depois *Criar*, com OAuth.
  - VS Code (Copilot): *MCP: Add Server* → HTTP; Copilot CLI: `copilot mcp add --transport http kairos <endereço>`.
  - Outros: "conector", "app" ou "servidor MCP" remoto (HTTP) com OAuth. Os que só aceitam chave fixa não conectam.
- **Como entra:** OAuth 2.1 com PKCE e registro automático do programa. O assistente abre a página `/conectar-ia` do
  Kairos (`/conectar-claude` continua valendo); a pessoa entra (com o código do autenticador, como sempre) e clica em
  **Permitir**. O token vale 1 hora (renovado por até 30 dias); no banco ficam só os hashes. O nome do assistente vem do
  registro; se ele não informar, sai pelo site de retorno (chatgpt.com = ChatGPT...).
- **O que ele faz:** usa uma sessão normal da pessoa (canal `claude` no banco), então vê **só o que ela vê** e respeita
  horário de acesso e bloqueio. Leitura: buscar, ficha do cliente/lead, minhas tarefas, carteira, negócios, painel de
  vendas. Escrita (o assistente pede confirmação antes): criar tarefa, registrar nota, criar e mover negócio. **Não apaga nada.**
- **Como desliga:** botão **Desligar** na tela (o gestor desliga a de qualquer pessoa). Cai sozinha se a senha
  mudar ou o usuário for desativado.
- **Plano gratuito do Render:** se o site estiver "dormindo", a primeira chamada pode demorar ~1 minuto.
- **Banco:** `banco/migracoes/035_claude_mcp.sql` (rode `configurar_banco.bat`). Os nomes internos (tabelas, funções e a
  API `/api/claude`) ficaram com "claude", do primeiro assistente.
- **Código:** `api/kairos/claude/` (`provedor.py` = OAuth, `ferramentas.py` = o que o assistente pode fazer,
  `montagem.py` = liga no site), `api/kairos/rotas/claude.py`, `web/src/paginas/AssistentesIA.tsx`.
  Testes: `api/testes/teste_claude.py` (inclui uma conexão do ChatGPT).

## Pessoas de contato e anexos na ficha
- **Pessoas de contato** (ficha do cliente e do lead): várias por empresa (nome, cargo, telefone, se é WhatsApp,
  e-mail, observação) e uma **principal**. Botões de ligar, WhatsApp e e-mail em cada uma. Telefone ou e-mail
  repetido na mesma empresa é recusado. O telefone/e-mail do ERP continua no cadastro, como sempre.
- **Anexos** (ficha do cliente e do lead): propostas, desenhos, fotos, contratos, **até 10 MB** cada (PDF, imagens,
  Office, ODT/ODS, ZIP, TXT/CSV, DWG/DXF, STEP). Clicar em Anexar ou **arrastar o arquivo** para o cartão. O tipo é
  conferido pelo conteúdo (um "PDF" que não é PDF é recusado). PDF e imagens abrem no navegador; o resto baixa.
  Guardados no **Cloudflare R2** quando ele está configurado (`R2_*`; bucket privado, o arquivo sempre passa pela
  API, limite `anexos_r2_total_mb`, padrão 4500) ou, sem R2, no próprio banco (`anexos_total_mb`, padrão 800).
  Os arquivos das Conversas seguem a mesma regra (`045_arquivos_r2.sql`). Ao excluir, o arquivo vai para a fila
  `crm.r2_lixo` e a API apaga do R2 logo em seguida.
- **Quem vê e cadastra**: quem pode abrir o cliente/lead. **Exclui**: quem cadastrou/enviou ou o gestor (fica na
  auditoria).
- **Banco:** `banco/migracoes/034_contatos_anexos.sql` (rode `configurar_banco.bat`).
- **Código:** `api/kairos/rotas/pessoas_anexos.py`, `web/src/componentes/PessoasAnexos.tsx`.
  Testes: `api/testes/teste_pessoas_anexos.py`.

## Funil de vendas
Tela **Funil de vendas** (grupo Vendas): negócios em **quadro** (kanban) ou **lista**.
- **Negócio** nasce no Kairos, sempre ligado a um **cliente** ou a um **lead** (escolhido pela mesma busca global).
  Só cliente e título são obrigatórios; valor, previsão de fechamento, etapa, origem e responsável são opcionais.
- **Etapas** (as do documento, editáveis pelo gestor em "Etapas": nome, ordem e probabilidade): Prospecção →
  Contato feito → Especificação técnica → Orçamento → Negociação, e no fim **Ganho** / **Perdido**.
- **Arrastar** o cartão muda a etapa (no celular: abrir o negócio e escolher a etapa). Total de cada etapa, previsão
  ponderada (valor × probabilidade), **dias parado** na etapa (amarelo a partir de 7, vermelho a partir de 15) e
  previsão vencida em vermelho.
- **Perdido** exige o motivo (Preço, Prazo de entrega, Especificação técnica não atende, Comprou do concorrente, Sem
  retorno do cliente, Projeto adiado ou cancelado, Outro com explicação); a aba Perdidos mostra **por que perdemos**.
  Pode reabrir. Excluir: quem criou ou o gestor.
- **Quem vê**: gestor vê todos (e filtra por responsável, e passa negócios); vendedor vê os dele. Cada negócio tem
  histórico (criou, mudou de etapa, ganhou/perdeu, reabriu).
- **Fichas**: cartão **Negócios** na ficha do cliente e na do lead, com "Novo negócio" já preenchido.
- **Banco:** `banco/migracoes/033_funil.sql` (rode `configurar_banco.bat`). Os perfis que têm Carteira ou Oportunidades ganham a tela automaticamente.
- **ERP:** a coluna `orcamento_numero` já está reservada para ligar o negócio ao orçamento quando a API chegar.
- **Código:** `api/kairos/rotas/funil.py`, `web/src/paginas/Funil.tsx`, `web/src/componentes/Negocio.tsx`.
  Testes: `api/testes/teste_funil.py`.

## Home "Para fazer" e busca global
- **Para fazer** (no topo da Home): as tarefas em que a pessoa é a responsável (abertas, atrasadas, de hoje e dos
  próximos 7 dias, e as sem prazo) e os **retornos que ela agendou** (próximo contato de clientes e leads cujo último
  contato foi dela). Concluir a tarefa direto na Home; os retornos levam à ficha. Quem não tem telas de cliente vê só
  os atalhos.
- **Busca global**: campo "Buscar…" no menu (lupa na barra do celular) ou **Ctrl+K** de qualquer tela. Acha telas,
  clientes e leads por nome, código, CPF/CNPJ, telefone, e-mail, cidade ou responsável, sem diferença de acento e
  maiúsculas. ↑ ↓ e Enter para abrir. O vendedor só acha o que pode abrir (mesma regra das fichas).
- **Banco:** `banco/migracoes/032_hoje_e_busca.sql` (só acrescenta duas funções; rode `configurar_banco.bat`). Sem ela a Home mostra só os atalhos e a busca avisa.
- **Código:** `api/kairos/rotas/hoje.py`, `web/src/componentes/MinhasTarefas.tsx` e `BuscaGlobal.tsx`.
  Testes: `api/testes/teste_hoje.py`.

## Consulta SPC na ficha (só consulta)
Cartão **Análise de crédito (SPC)** na ficha do cliente (CPF e CNPJ): quem tem autorização escolhe o **motivo** e
consulta. Mostra restrições (quantidade, valor, última ocorrência), score, situação do documento e o contato que o
SPC tem. Inclusão e exclusão de restrições (negativar) **não** fazem parte.

- **Regras (no banco):** só quem tem "Pode consultar o SPC"; o documento vem do **cadastro** (não dá para digitar
  outro CPF) e o cliente precisa estar na carteira de quem consulta; limite de consultas reais por mês
  (`spc_limite_mensal`); o mesmo documento consultado nos últimos 30 dias é **reaproveitado sem custo**; tudo fica
  registrado (quem, quando, motivo, custo) na tela **Consultas SPC**.
- **Também na ficha do lead** (OpenBot), quando o lead tem CNPJ. O reaproveitamento é pelo CNPJ (cliente ou lead).
- **Senha de novo:** ao clicar em Consultar, a pessoa confirma a própria senha. Errada conta nas tentativas do login:
  na 5ª o acesso fica bloqueado por 15 min e a sessão termina.
- **Banco:** `banco/migracoes/028_spc_web.sql`, `029_spc_leads.sql` e `030_confirmar_senha.sql` (rode `configurar_banco.bat`).
- **Código:** `api/kairos/spc.py` (conversa com o SPC, REST/JSON do manual), `api/kairos/rotas/spc.py`,
  `web/src/componentes/CartaoSpc.tsx`. Testes: `api/testes/teste_spc.py`.
- **Configuração (Render > Environment):**

  | Variável | O que é |
  |---|---|
  | `SPC_MODO` | `desligado` (padrão), `simulado` (resultado fictício, para conhecer a tela), `teste` (homologação do SPC) ou `producao` |
  | `SPC_OPERADOR` | código do operador (o de testes na homologação; o de produção depois) |
  | `SPC_SENHA` | **senha de WebService** do operador (não é a senha do portal do SPC) |
  | `SPC_PRODUTO_PF` / `SPC_PRODUTO_PJ` | códigos dos produtos contratados para CPF e para CNPJ |
  | `SPC_CUSTO` | valor de cada consulta real (ex.: `4,90`), para o relatório de custo |

- **Produtos no teste:** o operador de treinamento enxerga todos os produtos; `633` (SPC + Score) para CPF e
  `337` (SPC Relatório PJ) para CNPJ funcionam. Em produção, use os códigos que a CDL contratou.
- **Passo a passo:** 1) `simulado` para ver a tela; 2) com o operador de testes da CDL, `teste`: a ficha mostra
  também a **resposta completa** do SPC (só neste modo), para conferirmos o formato; 3) com o operador de produção,
  `producao`.
- **Atenção ao IP:** se a conta do SPC exigir lista de IPs liberados (erro "IP não autorizado"), o Render gratuito
  não tem IP fixo; será preciso um servidor com IP fixo ou um plano que tenha.

## Módulo fiscal: Calculadora da Reforma Tributária
Grupo **FISCAL** no menu, com duas telas dadas por perfil em Usuários e acessos:
- **Simulador fiscal** (`fiscal_simulador`, para o financeiro e o fiscal): monta uma operação (produtos cadastrados ou
  itens avulsos, data, UF/município de destino, cliente PJ/PF), por **preço de venda** ou por **custo + margem**, e
  mostra CBS, IBS e Imposto Seletivo por item e no total, com a **memória de cálculo e a base legal**. Cada cálculo
  fica guardado (não pode ser alterado), com a versão da calculadora; exporta CSV e imprime/PDF.
- **Classificação fiscal** (`fiscal_classificacao`, só o fiscal edita e valida): NCM/NBS, CST, cClassTrib e regime de
  cada produto. Confere o NCM na tabela oficial e avisa se ele não combina com a classificação. Mudou a
  classificação: volta a pendente. Produtos não validados aparecem com alerta no simulador.

Regras: **nenhum tributo é calculado pelo Kairos**. Tudo vem da calculadora oficial da Receita
([calculadora-rtc-regime-regular](https://github.com/ReceitaFederal/calculadora-rtc-regime-regular), licença MIT,
versão fixada **1.6.1**). Em 2026 ela usa as alíquotas do ano de teste (CBS 0,9% e IBS 0,1%). A partir de 2027
ainda não tem as alíquotas oficiais: o simulador pede as alíquotas e o resultado sai marcado como **SIMULADO**.
Se a calculadora estiver fora do ar, aparece o erro e nenhum valor é mostrado.

- **Banco:** `banco/migracoes/031_fiscal.sql` (rode `configurar_banco.bat`).
- **Código:** `api/kairos/fiscal/` (cliente da calculadora e rotas `/api/fiscal`), `web/src/paginas/Fiscal*.tsx`,
  `web/src/fiscal.ts`. Testes: `api/testes/teste_fiscal.py` (com a calculadora rodando:
  `set CALCULADORA_REAL=http://127.0.0.1:8080/api` confere também contra ela).
- **Calculadora:** `calculadora/Dockerfile` (Java 21, versão fixada). Roda como **serviço privado**: ela não tem
  login, então nunca pode ficar aberta na internet. Precisa de ~420 MB de memória. No Kairos, configure
  `CALCULADORA_URL` (ex.: `http://calculadora:8080/api`); vazio = a aba avisa "Calculadora não ligada".
- **Fica para depois (dependem da API do ERP):** NCM vindo do ERP, conferência de notas, painel de créditos e
  projeção 2026–2033, tributos nos orçamentos.

## Linha do tempo do cliente
Na ficha do cliente, o antigo "Histórico" virou uma linha do tempo em abas: **Tudo, Contatos, Comentários, Tarefas e
Notas**. Os contatos são os mesmos de sempre (os registrados pelo "Registrar contato"); comentários, notas e tarefas
são novos.

- **Quem vê:** quem pode abrir o cliente (mesma regra da ficha). Altera quem escreveu, o responsável pela tarefa ou o
  gestor; exclui quem escreveu ou o gestor. Só o gestor dá tarefa para outra pessoa.
- **Banco:** `banco/migracoes/015_linha_do_tempo.sql` (só acrescenta uma tabela e funções). Rode `configurar_banco.bat`. Antes disso a ficha mostra os contatos normalmente e avisa que comentários,
  notas e tarefas dependem da atualização do servidor.
- Se a versão anterior desta migração (`015_funil.sql`, com leads, negócios, organizações e pessoas) chegou a ser
  aplicada em algum banco, a `015_linha_do_tempo.sql` remove o que ela criou.

## Visual
Marca **Kairos**: o letreiro "kairos" com uma gota dourada no pingo do "i" (o instante certo). Arquivos em `marca/`
e, no site, em `web/src/componentes/Marca.tsx` (letreiro, símbolo e ícone do app) e `web/public/` (favicon e ícones
do PWA).

| Cor | Nome | Uso |
|---|---|---|
| `#16171B` | Tinta | texto, fundo do símbolo, tema escuro |
| `#D9A23F` | Instante | destaque: botões principais, foco, a gota |
| `#F4EFE6` | Papel | fundo do tema claro |

- `estilos/global.css`: TODAS as cores (claro, escuro e alto contraste), botões e campos. `--acento` / `--primario`
  é a cor da interface: botões, filtros e abas escolhidos, foco e links. `--azul` e `--g-*` são só para dados
  (gráficos, barras, números). Mude no claro e nos dois blocos do escuro.
- `estilos/tema.css`: acabamento dos componentes (menu lateral, título das telas, cartões, filtros, janelas, Dashboard)
  e as animações de entrada. Os outros arquivos são de cada tela.
- Etiquetas são cinza (um ponto colorido no máximo); fundo colorido só no que pede atenção (laranja, amarelo,
  vermelho) e nas variações (verde sobe, vermelho cai). Sem degradê, brilho, vidro ou sombra colorida.
- Dashboard: faixa com os 5 números do mês; gráfico do mês com o ranking (em tabela) ao lado; embaixo funil,
  12 meses e comparativos. Os números contam, as barras enchem e a linha se desenha, uma vez ao abrir.
- Movimento: transições de 140 a 260 ms (aparecer, deslizar da aba, abrir janela, gráficos que se desenham uma vez).
  Nada se mexe sozinho além do "carregando". Quem liga "reduzir movimento" no sistema vê tudo parado.
- O tema segue o do sistema da pessoa (claro/escuro) até ela clicar no botão de tema.

## ERP (qualquer sistema)
O Kairos não depende de um ERP específico. A sincronização (`api/herdado/sincronizador.py`) lê de uma **fonte** e
grava pelas funções `crm.sync_*`; toda fonte entrega o mesmo formato (`api/herdado/erp/__init__.py`):
vendedores, produtos, clientes e documentos (orçamentos, pedidos e notas, com os itens).

| `ERP_MODO` | Fonte |
|---|---|
| `simulado` (padrão) | ERP de demonstração com dados fictícios (`erp/simulado.py`) |
| `api` | qualquer ERP com API HTTP/JSON: o Kairos pede `GET {ERP_URL}/vendedores`, `/produtos`, `/clientes` e `/documentos?desde=AAAA-MM-DD`, com `Authorization: Bearer {ERP_TOKEN}` (`erp/api.py`, com exemplo) |

- **O ERP não fala esse formato?** Escreva um conector pequeno no meio (uma função na nuvem, um script no servidor
  da empresa) que lê a API do ERP (Bling, Omie, Tiny, Sankhya, TOTVS, SAP...) e responde no formato do Kairos, ou crie
  outra fonte em `erp/<nome>.py` (4 métodos) e acrescente o modo em `criar_fonte()`.
- **Rodar:** `sincronizar.bat` (`--sem-receita`, `--loop 30`), com `DATABASE_URL` do papel `crm_servico` e as
  chaves `ERP_*` em `api/herdado/servico.env`. O gestor também tem "Sincronizar agora".
- **Trocar a demonstração pelo ERP de verdade:** na primeira sincronização real, use `--limpar-simulado` (apaga as
  vendas de exemplo).
- **Receita:** a cada sincronização os CNPJs novos ou vencidos são consultados na OpenCNPJ (gratuita); o ramo do
  cliente vem do CNAE.
