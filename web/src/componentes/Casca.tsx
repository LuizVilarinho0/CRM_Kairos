import {
  Activity, Camera, Download, ExternalLink, LogOut, Menu, MessagesSquare, PanelLeftClose, PanelLeftOpen, Settings, Share,
  SquarePlus, X,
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
import { GRUPOS, telasDo } from '../telas'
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

/**
 * Casca do sistema: menu lateral fixo (marca, busca, telas por grupo e, no pé, a foto da pessoa com
 * Recolher e Sair) e o conteúdo ao lado. A foto abre o menu da conta (trocar foto, Configurações, instalar o app,
 * status do sistema). No celular o menu vira uma gaveta. Visual em estilos/casca.css.
 */
export function Casca({ children }: { children: ReactNode }) {
  const { usuario, sair, atualizar } = useSessao()
  const [minhaFoto, setMinhaFoto] = useState(false)
  const [recolhido, setRecolhido] = useState(lerMenu)
  const [gaveta, setGaveta] = useState(false)
  const [confirmarSaida, setConfirmarSaida] = useState(false)
  const [ajudaIos, setAjudaIos] = useState(false)
  const [buscando, setBuscando] = useState(false)
  const [menuPessoa, setMenuPessoa] = useState<DOMRect | null>(null)
  const abrirBusca = useCallback(() => setBuscando(true), [])
  useAtalhoBusca(abrirBusca)
  const instalar = useInstalar()
  const { naoLidas, disponivel: chatNoAr, presenca } = useConversas()
  const local = useLocation()

  useEffect(() => { setGaveta(false); setMenuPessoa(null) }, [local.pathname])

  if (!usuario) return null
  const telas = telasDo(usuario.telas)
  const telaDaConta = local.pathname === '/configuracoes'
  const grupos = GRUPOS.map((g) => ({ g, itens: telas.filter((t) => t.grupo === g) })).filter((x) => x.itens.length)

  const alternar = () => {
    setRecolhido((r) => { gravarMenu(!r); return !r })
    setMenuPessoa(null)
  }

  const lateral = (estreito: boolean, naGaveta: boolean) => (
    <>
      <Link to="/" className="lateral-marca" title={estreito ? 'Início' : undefined} aria-label="Kairos: ir para o início">
        {/* aberto: o letreiro (já tem a gota); recolhido: só o símbolo */}
        {estreito ? <Simbolo tamanho={28} /> : <NomeMarca altura={21} />}
      </Link>

      <BotaoBusca aoAbrir={() => { setGaveta(false); abrirBusca() }} estreito={estreito} />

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
              {naoLidas > 0 && <span className="menu-contador" aria-hidden="true">{naoLidas > 99 ? '99+' : naoLidas}</span>}
            </NavLink>
          </div>
        )}
        {grupos.map(({ g, itens }) => (
          <div key={g} className="menu-grupo" role="group" aria-label={NOMES_GRUPO[g]}>
            <span className="menu-grupo-nome" aria-hidden="true">{NOMES_GRUPO[g]}</span>
            {itens.map((t) => (
              <NavLink key={t.chave} to={t.rota} className="menu-item" title={estreito ? t.nome : undefined}>
                <t.icone size={18} strokeWidth={1.8} aria-hidden="true" />
                <span className="menu-texto">
                  {t.chave === 'carteira' && usuario.perfil === 'gestor' ? 'Carteiras' : t.nome}
                </span>
              </NavLink>
            ))}
          </div>
        ))}
      </nav>

      <div className="menu-rodape">
        {/* a foto abre o menu da conta (Configurações, instalar o app...); pulsa em Configurações */}
        <button type="button" className={`botao-pessoa ${telaDaConta ? 'ativo' : ''}`} aria-haspopup="menu" aria-expanded={!!menuPessoa}
          aria-label={`${usuario.nome} · ${usuario.nome_perfil}: abrir menu da conta (Configurações)`} title={`${usuario.nome} · Configurações`}
          onClick={(e) => setMenuPessoa(menuPessoa ? null : e.currentTarget.getBoundingClientRect())}>
          <FotoPresenca estado={presenca(usuario.id)?.estado} tamanho={12}>
            <Avatar nome={usuario.nome} foto={usuario.foto} cor={usuario.cor_perfil} tamanho={32} />
          </FotoPresenca>
        </button>
        <div className="menu-rodape-acoes">
          {!naGaveta && (
            <button type="button" className="botao-rodape" onClick={alternar}
              title={recolhido ? 'Abrir menu' : 'Recolher menu'} aria-label={recolhido ? 'Abrir menu' : 'Recolher menu'} aria-expanded={!recolhido}>
              {recolhido ? <PanelLeftOpen size={18} strokeWidth={1.8} /> : <PanelLeftClose size={18} strokeWidth={1.8} />}
            </button>
          )}
          <button type="button" className="botao-rodape" onClick={() => setConfirmarSaida(true)} title="Sair" aria-label="Sair">
            <LogOut size={18} strokeWidth={1.8} />
          </button>
        </div>
      </div>
    </>
  )

  return (
    <div className={`casca ${recolhido ? 'recolhido' : ''}`}>
      <a className="pular" href="#conteudo">Pular para o conteúdo</a>

      <aside className="lateral" aria-label="Menu">{lateral(recolhido, false)}</aside>

      <header className="topo-celular">
        <button className="botao botao-fantasma botao-icone" onClick={() => setGaveta(true)} aria-label="Abrir menu">
          <Menu size={20} />
        </button>
        <Link to="/" className="linha marca-inicio" aria-label="Kairos: ir para o início"><NomeMarca altura={19} /></Link>
        <div className="topo-celular-acoes">
          {chatNoAr && (
            <Link to="/conversas" className="botao botao-fantasma botao-icone topo-conversas"
              aria-label={naoLidas ? `Conversas, ${naoLidas} não lidas` : 'Conversas'}>
              <MessagesSquare size={20} />
              {naoLidas > 0 && <span className="topo-contador" aria-hidden="true">{naoLidas > 99 ? '99+' : naoLidas}</span>}
            </Link>
          )}
          <BotaoBusca aoAbrir={abrirBusca} compacto />
        </div>
      </header>

      {gaveta && (
        <div className="gaveta-fundo" onClick={() => setGaveta(false)}>
          <aside className="gaveta" onClick={(e) => e.stopPropagation()} aria-label="Menu">
            <button className="botao botao-fantasma botao-icone gaveta-fechar" onClick={() => setGaveta(false)} aria-label="Fechar menu">
              <X size={18} />
            </button>
            {lateral(false, true)}
          </aside>
        </div>
      )}

      <main id="conteudo" className="conteudo">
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

/** Menu que abre para cima a partir da foto. Fica no <body>: a lateral corta o que passa da borda dela. */
function MenuPessoa({ ancora, onFechar, children }: { ancora: DOMRect; onFechar: () => void; children: ReactNode }) {
  const caixa = useRef<HTMLDivElement>(null)
  useFecharComEsc(onFechar)
  useLayoutEffect(() => { caixa.current?.querySelector<HTMLElement>('[role="menuitem"]')?.focus() }, [])
  const estilo = {
    left: Math.max(8, Math.min(ancora.left - 4, window.innerWidth - 256)),
    bottom: window.innerHeight - ancora.top + 8,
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
      <div ref={caixa} className="menu-pessoa" role="menu" aria-label="Conta" style={estilo} onKeyDown={mover}>
        {children}
      </div>
    </>,
    document.body,
  )
}
