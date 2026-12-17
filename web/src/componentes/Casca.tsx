import {
  Activity, Bell, Camera, ChevronDown, ChevronRight, Download, ExternalLink, House, LayoutGrid, LogOut, MessagesSquare, PanelLeftClose,
  PanelLeftOpen, Search, Settings, Share, SquarePlus, X,
} from 'lucide-react'
import { useCallback, useEffect, useLayoutEffect, useRef, useState, type CSSProperties, type KeyboardEvent, type ReactNode } from 'react'
import { createPortal } from 'react-dom'
import { Link, NavLink, useLocation } from 'react-router-dom'
import { api, ErroApi } from '../api'
import { useConversas } from '../conversas'
import { tirarAvisosAoSair } from '../push'
import { useAtalhoBusca, useFecharComEsc } from '../ganchos'
import { useInstalar } from '../instalar'
import { useSessao } from '../sessao'
import { GRUPOS, telasDo, type Tela } from '../telas'
import { Avatar } from './Avatar'
import { avisar } from './Aviso'
import { AvisoAtualizacao } from './AvisoAtualizacao'
import { AvisoConversa } from './AvisoConversa'
import { AvisoHorario } from './AvisoHorario'
import { FotoPresenca, textoPresenca } from './Presenca'
import { BotaoBusca, BuscaGlobal } from './BuscaGlobal'
import { EditorFoto } from './EditorFoto'
import { NomeMarca, Simbolo } from './Marca'

/** Página pública do UptimeRobot que mostra se o site está no ar (monitoramento). */
const PAGINA_STATUS = 'https://stats.uptimerobot.com/OY8TQeAUZt'

const NOMES_GRUPO: Record<(typeof GRUPOS)[number], string> = { VENDAS: 'Vendas', CLIENTES: 'Clientes', GESTÃO: 'Gestão', FISCAL: 'Fiscal' }

function lerMenu(): boolean {
  try {
    return localStorage.getItem('menu') === 'recolhido'
  } catch {
    return false
  }
}
function gravarMenu(recolhido: boolean) {
  try {
    localStorage.setItem('menu', recolhido ? 'recolhido' : 'aberto')
  } catch {
    /* navegação privada: só não lembra */
  }
}

/** Nome curto da pessoa para a barra do topo: o primeiro e o último nome ("Ana Paula de Souza" → "Ana Souza"). */
const nomeCurto = (nome: string) => {
  const partes = nome.trim().split(/\s+/).filter((p) => p.length > 2 || /^[A-ZÀ-Ý]/.test(p))
  return partes.length > 1 ? `${partes[0]} ${partes[partes.length - 1]}` : (partes[0] ?? nome)
}

/** Título que a barra do topo mostra (computador). Só nas telas do menu e em Configurações; o Início, as fichas e as
 *  Conversas têm o próprio cabeçalho, e a barra fica só com as ações. */
function tituloDaTela(caminho: string, telas: Tela[], gestor: boolean): string | null {
  if (caminho === '/configuracoes') return 'Configurações'
  const t = telas.find((x) => x.rota === caminho)
  if (!t) return null
  if (t.chave === 'carteira') return gestor ? 'Carteiras' : 'Minha carteira'
  return t.nome
}

/**
 * Casca do sistema.
 * Computador: menu lateral fino que flutua à esquerda (marca, telas por grupo, Recolher e Sair) e, em cima do conteúdo,
 * a barra do topo com o título da tela, a busca (Ctrl K), a pessoa (abre o menu da conta) e o sino das conversas.
 * Celular: a marca no topo e, embaixo, uma barra flutuante com Início, as telas principais, Conversas e "Mais"
 * (uma folha que sobe com as outras telas e a conta), mais a lupa da busca ao lado. Visual em estilos/casca.css.
 */
export function Casca({ children }: { children: ReactNode }) {
  const { usuario, sair, atualizar } = useSessao()
  const [minhaFoto, setMinhaFoto] = useState(false)
  const [recolhido, setRecolhido] = useState(lerMenu)
  const [mais, setMais] = useState(false)
  const [confirmarSaida, setConfirmarSaida] = useState(false)
  const [ajudaIos, setAjudaIos] = useState(false)
  const [buscando, setBuscando] = useState(false)
  const [menuPessoa, setMenuPessoa] = useState<DOMRect | null>(null)
  const abrirBusca = useCallback(() => setBuscando(true), [])
  useAtalhoBusca(abrirBusca)
  const instalar = useInstalar()
  const { naoLidas, disponivel: chatNoAr, presenca } = useConversas()
  const local = useLocation()

  useEffect(() => { setMais(false); setMenuPessoa(null) }, [local.pathname])

  // barra do celular: a pílula clara desliza até a tela aberta (medida depois de desenhar; muda com a largura)
  const abas = useRef<HTMLElement>(null)
  const indicador = useRef<HTMLSpanElement>(null)
  useLayoutEffect(() => {
    const nav = abas.current, pilula = indicador.current
    if (!nav || !pilula) return
    const medir = () => {
      const ativo = nav.querySelector<HTMLElement>('.barra-item.active')
      if (!ativo) { delete pilula.dataset.visivel; return }
      pilula.style.width = `${ativo.offsetWidth}px`
      pilula.style.transform = `translateX(${ativo.offsetLeft}px)`
      pilula.dataset.visivel = ''
      if (!('pronto' in pilula.dataset)) { void pilula.offsetWidth; pilula.dataset.pronto = '' }   // 1ª vez sem deslizar
    }
    medir()
    const obs = new ResizeObserver(medir)
    obs.observe(nav)
    return () => obs.disconnect()
  })

  if (!usuario) return null
  const telas = telasDo(usuario.telas)
  const gestor = usuario.perfil === 'gestor'
  const telaDaConta = local.pathname === '/configuracoes'
  const titulo = tituloDaTela(local.pathname, telas, gestor)
  const grupos = GRUPOS.map((g) => ({ g, itens: telas.filter((t) => t.grupo === g) })).filter((x) => x.itens.length)
  const nomeTela = (t: Tela) => (t.chave === 'carteira' && gestor ? 'Carteiras' : t.nome)

  // celular: na barra, a carteira e a tela mais usada pelo perfil (Dashboard para o gestor); o resto vai para "Mais"
  const naBarra: Tela[] = []
  for (const chave of ['carteira', gestor ? 'dashboard' : 'oportunidades']) {
    const t = telas.find((x) => x.chave === chave)
    if (t) naBarra.push(t)
  }
  for (const t of telas) if (naBarra.length < (chatNoAr ? 2 : 3) && !naBarra.includes(t)) naBarra.push(t)
  const gruposMais = grupos.map(({ g, itens }) => ({ g, itens: itens.filter((t) => !naBarra.includes(t)) })).filter((x) => x.itens.length)
  const dentro = (rota: string) => local.pathname === rota || local.pathname.startsWith(`${rota}/`)
  const maisAtivo = telaDaConta || gruposMais.some(({ itens }) => itens.some((t) => dentro(t.rota)))
  const contagem = naoLidas > 99 ? '99+' : naoLidas
  const textoNaoLidas = `${naoLidas} ${naoLidas === 1 ? 'mensagem não lida' : 'mensagens não lidas'}`

  const alternar = () => {
    setRecolhido((r) => { gravarMenu(!r); return !r })
    setMenuPessoa(null)
  }

  const lateral = (estreito: boolean) => (
    <>
      <Link to="/" className="lateral-marca" title={estreito ? 'Início' : undefined} aria-label="Kairos: ir para o início">
        {/* aberto: o letreiro (já tem a gota); recolhido: só o símbolo */}
        {estreito ? <Simbolo tamanho={30} /> : <NomeMarca altura={21} />}
      </Link>

      <nav className="menu" aria-label="Telas">
        {/* Conversas (chat interno): para todo mundo, fora dos grupos de telas, com o número de não lidas */}
        {chatNoAr && (
          <div className="menu-grupo menu-grupo-solto">
            <NavLink to="/conversas" className="menu-item"
              title={estreito ? `Conversas${naoLidas ? ` (${naoLidas} não lidas)` : ''}` : undefined}
              aria-label={naoLidas ? `Conversas, ${naoLidas} ${naoLidas === 1 ? 'mensagem não lida' : 'mensagens não lidas'}` : undefined}>
              <span className="menu-icone">
                <MessagesSquare size={18} strokeWidth={1.8} aria-hidden="true" />
                {naoLidas > 0 && <span className="menu-ponto" aria-hidden="true" />}
              </span>
              <span className="menu-texto">Conversas</span>
              {naoLidas > 0 && <span className="menu-contador" aria-hidden="true">{contagem}</span>}
            </NavLink>
          </div>
        )}
        {grupos.map(({ g, itens }) => (
          <div key={g} className="menu-grupo" role="group" aria-label={NOMES_GRUPO[g]}>
            <span className="menu-grupo-nome" aria-hidden="true">{NOMES_GRUPO[g]}</span>
            {itens.map((t) => (
              <NavLink key={t.chave} to={t.rota} className="menu-item" title={estreito ? t.nome : undefined}>
                <t.icone size={18} strokeWidth={1.8} aria-hidden="true" />
                <span className="menu-texto">{nomeTela(t)}</span>
              </NavLink>
            ))}
          </div>
        ))}
      </nav>

      <div className="menu-rodape">
        <div className="menu-rodape-acoes">
          <button type="button" className="botao-rodape" onClick={alternar}
            title={recolhido ? 'Abrir menu' : 'Recolher menu'} aria-label={recolhido ? 'Abrir menu' : 'Recolher menu'} aria-expanded={!recolhido}>
            {recolhido ? <PanelLeftOpen size={18} strokeWidth={1.8} /> : <PanelLeftClose size={18} strokeWidth={1.8} />}
          </button>
          <button type="button" className="botao-rodape" onClick={() => setConfirmarSaida(true)} title="Sair" aria-label="Sair">
            <LogOut size={18} strokeWidth={1.8} />
          </button>
        </div>
      </div>
    </>
  )

  return (
    <div className={`casca ${recolhido ? 'recolhido' : ''} ${titulo ? 'com-titulo' : ''}`}>
      <a className="pular" href="#conteudo">Pular para o conteúdo</a>

      <aside className="lateral" aria-label="Menu">{lateral(recolhido)}</aside>

      {/* celular: só a marca no topo; as telas ficam na barra de baixo */}
      <header className="topo-celular">
        <Link to="/" className="linha marca-inicio" aria-label="Kairos: ir para o início"><NomeMarca altura={19} /></Link>
      </header>

      <div className="barra-celular">
        <nav ref={abas} className="barra-abas" aria-label="Telas">
          <span ref={indicador} className="barra-indicador" aria-hidden="true" />
          <NavLink to="/" end className="barra-item" aria-label="Início"><House size={23} strokeWidth={1.9} aria-hidden="true" /></NavLink>
          {naBarra.map((t) => (
            <NavLink key={t.chave} to={t.rota} className="barra-item" aria-label={nomeTela(t)}>
              <t.icone size={23} strokeWidth={1.9} aria-hidden="true" />
            </NavLink>
          ))}
          {chatNoAr && (
            <NavLink to="/conversas" className="barra-item" aria-label={naoLidas ? `Conversas, ${textoNaoLidas}` : 'Conversas'}>
              <MessagesSquare size={23} strokeWidth={1.9} aria-hidden="true" />
              {naoLidas > 0 && <span className="barra-contador" aria-hidden="true">{contagem}</span>}
            </NavLink>
          )}
          <button type="button" className={`barra-item ${maisAtivo || mais ? 'active' : ''}`} onClick={() => setMais(true)}
            aria-label="Mais telas e a conta" aria-haspopup="dialog" aria-expanded={mais}>
            <LayoutGrid size={23} strokeWidth={1.9} aria-hidden="true" />
          </button>
        </nav>
        <button type="button" className="barra-busca" onClick={abrirBusca} aria-label="Buscar">
          <Search size={22} strokeWidth={2} aria-hidden="true" />
        </button>
      </div>

      {mais && (
        <FolhaMais onFechar={() => setMais(false)}>
          <button type="button" className="mais-pessoa" onClick={() => { setMais(false); setMinhaFoto(true) }}
            aria-label={`${usuario.nome} · ${usuario.nome_perfil}: trocar minha foto`}>
            <FotoPresenca estado={presenca(usuario.id)?.estado} tamanho={12}>
              <Avatar nome={usuario.nome} foto={usuario.foto} cor={usuario.cor_perfil} tamanho={44} />
            </FotoPresenca>
            <span className="mais-pessoa-texto"><b>{nomeCurto(usuario.nome)}</b><span className="mini">{usuario.nome_perfil} · Trocar foto</span></span>
            <ChevronRight size={18} aria-hidden="true" />
          </button>
          {gruposMais.map(({ g, itens }) => (
            <section key={g} className="mais-grupo" aria-label={NOMES_GRUPO[g]}>
              <h3>{NOMES_GRUPO[g]}</h3>
              <div className="mais-grade">
                {itens.map((t) => (
                  <NavLink key={t.chave} to={t.rota} className="mais-item">
                    <span className="mais-icone"><t.icone size={22} strokeWidth={1.8} aria-hidden="true" /></span>
                    <span>{nomeTela(t)}</span>
                  </NavLink>
                ))}
              </div>
            </section>
          ))}
          <div className="mais-conta">
            <NavLink to="/configuracoes" className="mais-linha"><Settings size={18} aria-hidden="true" /> Configurações</NavLink>
            {instalar.modo && (
              <button type="button" className="mais-linha"
                onClick={() => { setMais(false); if (instalar.modo === 'convite') instalar.abrirConvite(); else setAjudaIos(true) }}>
                <Download size={18} aria-hidden="true" /> Instalar o app
              </button>
            )}
            <a className="mais-linha" href={PAGINA_STATUS} target="_blank" rel="noopener noreferrer">
              <Activity size={18} aria-hidden="true" /> Status do sistema <ExternalLink className="externo" aria-hidden="true" />
            </a>
            <button type="button" className="mais-linha perigo" onClick={() => { setMais(false); setConfirmarSaida(true) }}>
              <LogOut size={18} aria-hidden="true" /> Sair
            </button>
          </div>
        </FolhaMais>
      )}

      <main id="conteudo" className="conteudo">
        {/* computador: título da tela à esquerda; busca, pessoa e sino à direita */}
        <header className="topo">
          {titulo ? <h1 className="topo-titulo">{titulo}</h1> : <span />}
          <div className="topo-acoes">
            <BotaoBusca aoAbrir={abrirBusca} />
            <button type="button" className={`topo-pessoa ${telaDaConta ? 'ativo' : ''}`} aria-haspopup="menu" aria-expanded={!!menuPessoa}
              aria-label={`${usuario.nome} · ${usuario.nome_perfil}: abrir menu da conta (Configurações)`}
              onClick={(e) => setMenuPessoa(menuPessoa ? null : e.currentTarget.getBoundingClientRect())}>
              <FotoPresenca estado={presenca(usuario.id)?.estado} tamanho={11}>
                <Avatar nome={usuario.nome} foto={usuario.foto} cor={usuario.cor_perfil} tamanho={34} />
              </FotoPresenca>
              <span className="topo-pessoa-nome"><b>{nomeCurto(usuario.nome)}</b><span>{usuario.nome_perfil}</span></span>
              <ChevronDown size={16} aria-hidden="true" />
            </button>
            {chatNoAr && (
              <Link to="/conversas" className="topo-sino"
                aria-label={naoLidas ? `Conversas: ${textoNaoLidas}` : 'Conversas: nenhuma mensagem nova'}
                title={naoLidas ? textoNaoLidas : 'Nenhuma mensagem nova'}>
                <Bell size={18} strokeWidth={1.8} aria-hidden="true" />
                {naoLidas > 0 && <span className="topo-sino-ponto" aria-hidden="true" />}
              </Link>
            )}
          </div>
        </header>
        <AvisoHorario />
        {children}
      </main>

      {menuPessoa && (
        <MenuPessoa ancora={menuPessoa} onFechar={() => setMenuPessoa(null)}>
          <div className="menu-pessoa-quem">
            <Avatar nome={usuario.nome} foto={usuario.foto} cor={usuario.cor_perfil} tamanho={36} />
            <span><b>{usuario.nome}</b><span className="mini">{usuario.nome_perfil} · {usuario.login}</span>
              {presenca(usuario.id) && <span className="mini">{textoPresenca(presenca(usuario.id)!.estado)}</span>}</span>
          </div>
          <button type="button" role="menuitem" className="menu-item" onClick={() => { setMenuPessoa(null); setMinhaFoto(true) }}>
            <Camera size={16} /> Trocar minha foto
          </button>
          <NavLink to="/configuracoes" role="menuitem" className="menu-item"><Settings size={16} /> Configurações</NavLink>
          {instalar.modo && (
            <button type="button" role="menuitem" className="menu-item"
              onClick={() => { setMenuPessoa(null); if (instalar.modo === 'convite') instalar.abrirConvite(); else setAjudaIos(true) }}>
              <Download size={16} /> Instalar o app
            </button>
          )}
          <a role="menuitem" className="menu-item" href={PAGINA_STATUS} target="_blank" rel="noopener noreferrer"
            onClick={() => setMenuPessoa(null)} title="O site está no ar? (abre em outra aba)">
            <Activity size={16} /> Status do sistema <ExternalLink className="externo" aria-hidden="true" />
          </a>
        </MenuPessoa>
      )}

      {buscando && <BuscaGlobal onFechar={() => setBuscando(false)} />}
      <AvisoConversa />
      <AvisoAtualizacao />

      {minhaFoto && (
        <EditorFoto nome={usuario.nome} cor={usuario.cor_perfil} fotoAtual={usuario.foto} titulo="Minha foto" onFechar={() => setMinhaFoto(false)}
          onSalvar={async (f) => {
            try { await api.post('/sessao/foto', { foto: f }) } catch (e) { throw new Error(e instanceof ErroApi ? e.message : 'Não foi possível salvar.') }
            setMinhaFoto(false)
            avisar(f ? 'Foto atualizada' : 'Foto removida')
            atualizar()
          }} />
      )}

      {ajudaIos && (
        <div className="modal-fundo" role="dialog" aria-modal="true" aria-labelledby="ios-titulo" onClick={() => setAjudaIos(false)}>
          <div className="modal vidro vidro-forte aparecer ajuda-instalar" onClick={(e) => e.stopPropagation()}>
            <h2 id="ios-titulo">Instalar o Kairos no iPhone</h2>
            <p className="sub">O Kairos fica na tela inicial, com o ícone, e abre em tela cheia, como um app.</p>
            <ol>
              <li>Abra este site no <b>Safari</b>.</li>
              <li>Toque em <b>Compartilhar</b> <Share size={15} aria-label="(ícone de quadrado com seta)" /> na barra do Safari.</li>
              <li>Toque em <b>Adicionar à Tela de Início</b> <SquarePlus size={15} aria-hidden="true" /> (role a lista se não aparecer).</li>
              <li>Toque em <b>Adicionar</b>.</li>
            </ol>
            <div className="modal-botoes">
              <button className="botao botao-primario" onClick={() => setAjudaIos(false)} autoFocus>Entendi</button>
            </div>
          </div>
        </div>
      )}

      {confirmarSaida && (
        <div className="modal-fundo" role="dialog" aria-modal="true" aria-labelledby="sair-titulo"
          onClick={() => setConfirmarSaida(false)}>
          <div className="modal vidro vidro-forte aparecer" onClick={(e) => e.stopPropagation()}>
            <h2 id="sair-titulo">Sair do Kairos?</h2>
            <p className="sub">Para entrar de novo, use seu usuário, senha e o código do celular.</p>
            <div className="modal-botoes">
              <button className="botao botao-vidro" onClick={() => setConfirmarSaida(false)} autoFocus>Cancelar</button>
              <button className="botao botao-primario" onClick={async () => { await tirarAvisosAoSair(); sair() }}>Sair</button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}

/** Menu da conta. Abre embaixo da pessoa, na barra do topo, alinhado pela direita; se a âncora estiver na metade de
 *  baixo da tela, abre para cima. Fica no <body>, por cima de tudo. */
function MenuPessoa({ ancora, onFechar, children }: { ancora: DOMRect; onFechar: () => void; children: ReactNode }) {
  const caixa = useRef<HTMLDivElement>(null)
  useFecharComEsc(onFechar)
  useLayoutEffect(() => { caixa.current?.querySelector<HTMLElement>('[role="menuitem"]')?.focus() }, [])
  const emCima = ancora.top < window.innerHeight / 2
  const estilo = {
    left: Math.max(8, Math.min(ancora.right - 248, window.innerWidth - 256)),
    ...(emCima ? { top: ancora.bottom + 8 } : { bottom: window.innerHeight - ancora.top + 8 }),
  } as CSSProperties
  const mover = (e: KeyboardEvent) => {
    if (e.key !== 'ArrowDown' && e.key !== 'ArrowUp') return
    e.preventDefault()
    const itens = [...(caixa.current?.querySelectorAll<HTMLElement>('[role="menuitem"]') ?? [])]
    const i = itens.indexOf(document.activeElement as HTMLElement)
    itens[(i + (e.key === 'ArrowDown' ? 1 : -1) + itens.length) % itens.length]?.focus()
  }
  return createPortal(
    <>
      <div className="menu-pessoa-fundo" onClick={onFechar} />
      <div ref={caixa} className={`menu-pessoa ${emCima ? 'para-baixo' : ''}`} role="menu" aria-label="Conta" style={estilo} onKeyDown={mover}>
        {children}
      </div>
    </>,
    document.body,
  )
}

/** Folha "Mais" do celular: sobe de baixo com as outras telas e a conta. Fecha no fundo, no X, com Esc ou ao trocar de
 *  tela (Casca). Ao fechar, desce antes de sumir. */
function FolhaMais({ onFechar, children }: { onFechar: () => void; children: ReactNode }) {
  const painel = useRef<HTMLDivElement>(null)
  const [saindo, setSaindo] = useState(false)
  const fechar = useCallback(() => {
    if (saindo) return
    const reduzido = matchMedia('(prefers-reduced-motion: reduce)').matches || document.documentElement.dataset.movimento === 'reduzido'
    if (reduzido) { onFechar(); return }
    setSaindo(true)
    setTimeout(onFechar, 230)
  }, [onFechar, saindo])
  useFecharComEsc(fechar)
  useLayoutEffect(() => { painel.current?.focus() }, [])
  return createPortal(
    <div className={`mais-fundo ${saindo ? 'saindo' : ''}`} onClick={fechar}>
      <div ref={painel} className="mais-painel" role="dialog" aria-modal="true" aria-labelledby="mais-titulo" tabIndex={-1}
        onClick={(e) => e.stopPropagation()}>
        <div className="mais-cabeca">
          <span className="mais-pegador" aria-hidden="true" />
          <h2 id="mais-titulo">Mais</h2>
          <button type="button" className="botao botao-fantasma botao-icone" onClick={fechar} aria-label="Fechar"><X size={18} /></button>
        </div>
        {children}
      </div>
    </div>,
    document.body,
  )
}
