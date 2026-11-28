# Segurança do Kairos web

Documento para o TI e o encarregado de dados (DPO). Atualizar a cada mudança relevante.

## Já implementado

### Acesso
- **Verificação em duas etapas obrigatória para todos** (código de 6 dígitos de app autenticador, padrão TOTP).
  - O segredo de cada pessoa fica **cifrado (AES-256-GCM)** no banco; a chave existe só no servidor da API.
  - O mesmo código não vale duas vezes; 5 códigos errados encerram a tentativa.
  - Depois da senha, a sessão fica **pendente** no banco e não abre nenhuma tela até o código ser conferido.
  - **Dispositivo confiável (opcional, 30 dias):** depois do código, a pessoa pode marcar "confiar neste
    dispositivo". O navegador recebe um token aleatório de 256 bits (cookie HttpOnly, só em `/api/sessao`); no
    banco fica só o SHA-256. Ele dispensa **apenas o código**: senha, bloqueio e horário continuam valendo, e só
    serve para a pessoa que o criou. Máximo de 5 por pessoa. Perde a validade quando o admin redefine a senha,
    zera as 2 etapas, desativa a pessoa ou usa "Esquecer dispositivos confiáveis".
- **"Esqueceu a senha?" (só no site):** usuário + código do app autenticador -> tíquete de 10 min (cookie
  HttpOnly) -> nova senha. Código errado conta como senha errada (5 = bloqueio de 15 min) e entra nos limites por
  IP/usuário; o mesmo código não vale duas vezes; vale o horário de expediente. Ao trocar, todas as sessões caem,
  os dispositivos confiáveis são esquecidos e o admin vê um aviso. Quem não tem a verificação em 2 etapas fala com
  o admin. As funções de recuperação só podem ser chamadas pelo papel **`crm_web`** (a API do site): o banco não
  consegue conferir o código sozinho.
- **Horário de acesso (todos, menos a conta admin):** segunda a sexta, das 8h às 18h (horário de Brasília).
  A regra fica no banco (`crm.login` e `crm._sessao_atual`), então vale para o site **e** para o conector de IA. Fora
  do horário o login é recusado (só depois de conferir a senha) e quem estava dentro sai no próximo pedido; o site
  avisa 20 minutos antes. O admin libera alguém por um período na aba **Horário de acesso**
  (ex.: hoje até as 20h). Tudo fica na auditoria (`login_fora_horario`, `horario_liberado`...).
- **Senhas:** mínimo de 12 caracteres, letras e números, recusa senhas óbvias (nome da empresa, "senha",
  sequências, repetições). Guardadas com **bcrypt** no banco. 5 erros bloqueiam o usuário por 15 minutos.
- **Limite de tentativas na API:** 10 senhas por IP e 8 por usuário a cada 15 min; 15 códigos por IP;
  600 pedidos por minuto por IP.
- **Sessão:** termina depois de **1 hora parada** (no navegador e no banco) e no máximo em 12 horas.
  Trocar a senha derruba as outras sessões.

### Navegador
- Sessão só em **cookie HttpOnly + Secure + SameSite=Strict** (o JavaScript não lê o cookie; em produção com o
  prefixo `__Host-`).
- **Anti-CSRF:** todo pedido que muda algo precisa vir do próprio site (`Origin`) e com o cabeçalho `X-Kairos`.
- **Cabeçalhos:** CSP rígida (só scripts do próprio site, nada de terceiros, sem `frame`), HSTS em produção,
  `X-Frame-Options: DENY`, `nosniff`, `Referrer-Policy: no-referrer`, `Permissions-Policy`, COOP/CORP.
- Nenhum recurso externo (fontes e ícones vêm do próprio site); QR code como imagem, nunca HTML injetado.
- Respostas da API com `Cache-Control: no-store`. Site marcado `noindex` (não aparece no Google).

### Servidor e banco
- **Só a API fala com o banco** (TLS com certificado verificado). O navegador nunca vê endereço nem senha do banco.
- A API usa o papel limitado `crm_web` (herda o `crm_app` e acrescenta só as funções do "Esqueceu a senha?" e das
  integrações), que **não lê nenhuma tabela**: só executa funções do schema `crm`, que conferem a sessão, o perfil e
  as telas de quem pede.
- A API só chama funções de uma **lista permitida**. A administração (usuários, perfis, senhas, 2 etapas) existe na
  web só para a conta **admin** (a API e o banco conferem a tela "usuarios" em cada pedido) e pode ser limitada
  aos IPs da empresa com `ADMIN_IPS`.
- Host aceito (TrustedHost), pedidos de no máximo 64 KB, documentação automática da API desligada,
  erros sem detalhes técnicos para o usuário (só no log).
- **Auditoria** no banco: logins, falhas, bloqueios, cadastro e uso da verificação em 2 etapas.
- **Conversas (chat interno, migração 037):** só quem participa lê a conversa. Gestor e admin não leem conversas
  de que não participam (não existe função para isso). Mensagem apagada perde o texto no banco. A pergunta
  automática por mensagens novas (a cada 3 a 30 s) confere a sessão **sem renovar o "último uso"**: a regra de
  1 hora parado continua valendo. Escrever conta como uso. No máximo 30 mensagens por minuto por pessoa.
- **Avisos no celular (Web Push, migração 038):** o conteúdo vai cifrado (RFC 8291) e só o aparelho lê; o servidor
  se identifica com a chave `PUSH_CHAVE_PRIVADA` (VAPID, só no `api/.env` e no Render). Só envia para os serviços
  de push conhecidos (Google, Apple, Mozilla, Microsoft), sem seguir redirecionamento: um endereço cadastrado pelo
  navegador nunca faz o servidor chamar um endereço interno. As chaves dos aparelhos só saem do banco pela API
  (`crm_web`) e só logo depois de a própria pessoa mandar a mensagem.
- **Arquivos nas Conversas (migração 041):** a API confere o tipo **pelo conteúdo** (os primeiros bytes), não só
  pela extensão; foto até 5 MB, vídeo 16 MB, áudio/voz/documento 10 MB; espaço total `chat_arquivos_mb` (500 MB).
  Só quem participa da conversa abre o arquivo, que é entregue com CSP fechada (não roda script) e `nosniff`.
  Câmera e microfone ficam liberados **só para o próprio site** (`Permissions-Policy: camera=(self), microphone=(self)`),
  para tirar foto e gravar mensagem de voz; o navegador ainda pede a permissão da pessoa.
- **Arquivos no Cloudflare R2 (migração 045):** o bucket é **privado** e o token da API só tem Object Read & Write
  nele. Nenhum arquivo tem endereço público: a API confere no banco quem pode abrir e só então lê do R2 e entrega
  (com as mesmas proteções acima). Os nomes dos objetos são aleatórios (`anexos/<32 hex>`, sem nome de cliente),
  conferidos por uma regra do banco. Arquivo excluído entra na fila `crm.r2_lixo` (gatilho no banco) e a API apaga
  do R2; o que sobrar é apagado na próxima exclusão. As chaves `R2_*` ficam só no `api/.env` e no Render.
- **Dependências:** `testar.bat` procura falhas conhecidas (`npm audit` e `pip-audit`). Hoje: nenhuma.

## Produção (Render)
O site e a API rodam num contêiner só no **Render** (`render.yaml`); o banco é o PostgreSQL do **Aiven** (TLS com o
certificado verificado, `CA_CERT_PEM`) e os arquivos ficam no **Cloudflare R2**.
- [x] **Cloudflare** na frente: o Render já passa todo o tráfego por ele (resposta com `Server: cloudflare` e
  `CF-RAY`). O Cloudflare grava o IP real em `CF-Connecting-IP` e **substitui** o que o navegador mandar nesse
  cabeçalho; é dele que saem os limites de tentativas, o `ADMIN_IPS` e os logs (`seguranca.ip_cliente`).
- [x] `AMBIENTE=producao`, `ORIGENS` e `HOSTS` com https; `DATABASE_URL` e `MFA_CHAVE` só no **Environment do
  Render** (nunca no Git), com cópia da `MFA_CHAVE` guardada em cofre.
- [ ] Backups do Aiven conferidos (frequência e um teste de restauração).
- [ ] Banco aceitando só os IPs da API: o Render gratuito **não tem IP fixo**, então hoje o Aiven aceita conexão de
  qualquer lugar (sempre com TLS e senha). Exige um plano com IP de saída fixo.
- [ ] Limites de tentativa **por IP** ficam na memória da API e zeram quando ela reinicia (no plano gratuito, depois
  de ~15 min parada). O bloqueio **por usuário** (5 senhas erradas = 15 min) fica no banco e não zera.
- [ ] Alertas por e-mail: muitas falhas de login, login do admin, bloqueios (precisa de um e-mail de envio).
- [ ] Teste de invasão (pentest).

## LGPD (próximas entregas)
- [ ] CPF e score do SPC **cifrados no banco**; CPF mascarado (`***.456.789-**`) para quem não precisa ver inteiro.
- [ ] Revisar com o DPO: finalidade de cada dado, prazo de guarda, registro de quem consultou CPF/SPC.

## Pontos de atenção
- O papel `crm_app` não entra no banco (`NOLOGIN`, migração `036`): existe só como "dono" das permissões, que o
  `crm_web` herda.
- **Demonstração:** os usuários do `popular_demo` têm a mesma senha (no README) e entram a qualquer hora. Num site
  público, troque as senhas ou desative esses usuários depois de apresentar.
- Perdeu/trocou o celular: o admin zera a verificação da pessoa em **Usuários e acessos → ⋯ → Zerar verificação
  em 2 etapas**. A pessoa sai e cadastra o app de novo no próximo login.
