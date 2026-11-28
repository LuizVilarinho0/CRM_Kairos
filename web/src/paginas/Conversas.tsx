import {
  ArrowDown, ArrowLeft, Bell, BellOff, Camera, Check, ChevronUp, Loader2, LogOut, Mic, MessagesSquare, MoreHorizontal, Pencil,
  Search, SendHorizontal, SquarePen, Tag, Trash2, Users, X,
} from 'lucide-react'
import {
  Fragment, useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, type KeyboardEvent, type ReactNode,
} from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { api, ErroApi } from '../api'
import { Avatar } from '../componentes/Avatar'
import {
  ACEITA_DOCUMENTO, CameraComputador, ConteudoArquivo, ConteudoEnquete, JanelaEnquete, JanelaEnviar, MenuAnexar,
  duracaoLegivel, preparar, resumoMensagem, useGravador, Visualizador, type ModoAnexo, type Preparado,
} from '../componentes/ChatAnexos'
import { ConviteAvisos } from '../componentes/AvisosCelular'
import { avisar } from '../componentes/Aviso'
import { EditorFoto } from '../componentes/EditorFoto'
import { Confirmar } from '../componentes/FormularioModal'
import { Simbolo } from '../componentes/Marca'
import {
  useConversas, type Aberta, type ArquivoMsg, type Conversa, type Lida, type Mensagem,
  type PessoaChat,
} from '../conversas'
import { dataIso } from '../formato'
import { useFecharComEsc } from '../ganchos'
import { FotoPresenca, textoPresenca } from '../componentes/Presenca'
import { fecharAvisosDaConversa } from '../push'
import { useSessao } from '../sessao'

type Pessoas = Map<number, PessoaChat>
const ALGUEM: PessoaChat = { id: 0, nome: 'Alguém', ativo: false, eu: false, nome_perfil: null, cor_perfil: null, foto: null }
const MAX_TEXTO = 4000
const DIAS_SEMANA = ['dom', 'seg', 'ter', 'qua', 'qui', 'sex', 'sáb']
const toqueNaTela = () => window.matchMedia('(pointer: coarse)').matches

/**
 * Conversas: chat interno da equipe. "Toda a equipe" (todo mundo), conversas diretas e grupos.
 * Só quem participa lê a conversa (nem gestor nem admin leem as dos outros). Visual em estilos/conversas.css.
 */
export function Conversas() {
  const { id } = useParams()
  const aberta = id ? Number(id) : null
  const { usuario } = useSessao()
  const { ultima, perguntarJa } = useConversas()
  const [lista, setLista] = useState<Conversa[] | null>(null)
  const [pessoas, setPessoas] = useState<Pessoas>(new Map())
  const [erro, setErro] = useState('')
  const [filtro, setFiltro] = useState('')
  const [nova, setNova] = useState(false)
  const euId = usuario?.id ?? 0

  const carregarLista = useCallback(() => {
    api.get<Conversa[]>('/chat/conversas').then((l) => { setLista(l); setErro('') })
      .catch((e) => setErro(e instanceof ErroApi ? e.message : 'Não foi possível carregar as conversas.'))
  }, [])
  const carregarPessoas = useCallback(() => {
    api.get<PessoaChat[]>('/chat/pessoas')
      .then((l) => setPessoas(new Map(l.map((p) => [p.id, { ...p, nome_real: p.nome, nome: p.apelido || p.nome }]))))
      .catch(() => undefined)
  }, [])
  useEffect(() => { carregarPessoas() }, [carregarPessoas])
  useEffect(() => { carregarLista() }, [carregarLista, ultima])   // chegou mensagem em alguma conversa: refaz a lista

  // conversa nova de alguém que ainda não está na lista de pessoas (cadastrada agora): busca as pessoas de novo
  useEffect(() => {
    if (lista && pessoas.size && lista.some((c) => c.membros.some((m) => !pessoas.has(m)))) carregarPessoas()
  }, [lista, pessoas, carregarPessoas])

  const marcarLida = useCallback((cid: number) => {
    setLista((l) => l?.map((c) => (c.id === cid ? { ...c, nao_lidas: 0 } : c)) ?? l)
    perguntarJa()
  }, [perguntarJa])

  const visiveis = useMemo(() => {
    const q = normalizar(filtro.trim())
    if (!lista || !q) return lista
    return lista.filter((c) => normalizar(nomeConversa(c, pessoas, euId)).includes(q))
  }, [lista, filtro, pessoas, euId])

  const conversaAberta = lista?.find((c) => c.id === aberta) ?? null

  return (
    <section className={`chat-pagina ${aberta ? 'chat-com-aberta' : ''}`} aria-label="Conversas">
      <aside className="chat-lista">
        <div className="chat-lista-topo">
          <h1>Conversas</h1>
          <button type="button" className="botao botao-vidro botao-mini chat-nova" onClick={() => setNova(true)}>
            <SquarePen size={15} aria-hidden="true" /> Nova
          </button>
        </div>
        <label className="chat-busca">
          <Search size={15} aria-hidden="true" />
          <input type="search" placeholder="Procurar conversa" value={filtro} onChange={(e) => setFiltro(e.target.value)}
            aria-label="Procurar conversa pelo nome" />
        </label>
        <ConviteAvisos />
        {erro && <p className="chat-erro" role="alert">{erro}</p>}
        {!lista && !erro && <div className="chat-carregando"><Loader2 className="girando" size={20} aria-label="Carregando" /></div>}
        {visiveis && (
          <ul className="chat-itens">
            {visiveis.map((c) => (
              <ItemConversa key={c.id} c={c} pessoas={pessoas} euId={euId} ativa={c.id === aberta} />
            ))}
            {visiveis.length === 0 && <li className="chat-vazio-lista">Nenhuma conversa com esse nome.</li>}
          </ul>
        )}
      </aside>

      <div className="chat-lado">
        {aberta ? (
          <Fio key={aberta} id={aberta} resumo={conversaAberta} pessoas={pessoas} euId={euId} aoMudarPessoas={carregarPessoas}
            aoLer={marcarLida} aoMudar={carregarLista} />
        ) : (
          <div className="chat-nada">
            <MessagesSquare size={28} strokeWidth={1.5} aria-hidden="true" />
            <b>Escolha uma conversa</b>
            <span>Ou comece uma nova com alguém da equipe.</span>
            <span className="mini">As conversas são vistas só por quem participa delas.</span>
          </div>
        )}
      </div>

      {nova && <JanelaConversa pessoas={pessoas} euId={euId} onFechar={() => setNova(false)} aoCriar={carregarLista} />}
    </section>
  )
}

// ---------------------------------------------------------------- lista
function ItemConversa({ c, pessoas, euId, ativa }: { c: Conversa; pessoas: Pessoas; euId: number; ativa: boolean }) {
  const nome = nomeConversa(c, pessoas, euId)
  const u = c.ultima
  let previa = 'Sem mensagens ainda'
  if (u) {
    const autor = u.autor_id === euId ? 'Você' : primeiroNome((pessoas.get(u.autor_id) ?? ALGUEM).nome)
    previa = u.sistema ? `${autor} ${u.texto ?? ''}` : u.apagada ? `${autor}: mensagem apagada`
      : c.tipo === 'direta' && u.autor_id !== euId ? resumoMensagem(u) : `${autor}: ${resumoMensagem(u)}`
  }
  const novas = c.nao_lidas > 0
  return (
    <li>
      <Link to={`/conversas/${c.id}`} className={`chat-item ${ativa ? 'ativo' : ''} ${novas ? 'com-novas' : ''}`}
        aria-current={ativa ? 'page' : undefined}
        aria-label={`${nome}${novas ? `, ${c.nao_lidas} ${c.nao_lidas === 1 ? 'mensagem nova' : 'mensagens novas'}` : ''}`}>
        <FotoConversa c={c} pessoas={pessoas} euId={euId} tamanho={40} />
        <span className="chat-item-texto">
          <span className="chat-item-linha">
            <b>{nome}</b>
            {u && <time dateTime={u.em}>{horaCurta(u.em)}</time>}
          </span>
          <span className="chat-item-linha">
            <span className="chat-item-previa">{previa}</span>
            {c.silenciada && <BellOff size={13} className="chat-item-mudo" aria-label="silenciada" />}
            {novas && <span className={`chat-contador ${c.silenciada ? 'mudo' : ''}`} aria-hidden="true">{c.nao_lidas > 99 ? '99+' : c.nao_lidas}</span>}
          </span>
        </span>
      </Link>
    </li>
  )
}

function FotoConversa({ c, pessoas, euId, tamanho }: { c: Conversa; pessoas: Pessoas; euId: number; tamanho: number }) {
  const { presenca } = useConversas()
  if (c.tipo === 'equipe') {
    return <span className="chat-foto-grupo equipe" style={{ width: tamanho, height: tamanho }} aria-hidden="true"><Simbolo tamanho={tamanho * 0.56} /></span>
  }
  if (c.tipo === 'grupo') {
    return (
      <span className="chat-foto-grupo" style={{ width: tamanho, height: tamanho }} aria-hidden="true">
        {c.foto_em ? <img src={urlFotoGrupo(c.id, c.foto_em)} alt="" /> : <Users size={tamanho * 0.45} strokeWidth={1.8} />}
      </span>
    )
  }
  const p = outraPessoa(c, pessoas, euId)
  return (
    <FotoPresenca estado={p.ativo ? presenca(p.id)?.estado : null} tamanho={tamanho >= 40 ? 13 : 12}>
      <Avatar nome={p.nome} foto={p.foto} cor={p.cor_perfil} tamanho={tamanho} />
    </FotoPresenca>
  )
}

// ---------------------------------------------------------------- conversa aberta
function Fio({ id, resumo, pessoas, euId, aoLer, aoMudar, aoMudarPessoas }: {
  id: number; resumo: Conversa | null; pessoas: Pessoas; euId: number; aoLer: (id: number) => void; aoMudar: () => void
  aoMudarPessoas: () => void
}) {
  const navegar = useNavigate()
  const { ouvir, presenca } = useConversas()
  const [conversaAberta, setConversa] = useState<Conversa | null>(null)
  const [msgs, setMsgs] = useState<Mensagem[] | null>(null)
  const [lidas, setLidas] = useState<Lida[]>([])
  const [temMais, setTemMais] = useState(false)
  const [carregandoAntigas, setCarregandoAntigas] = useState(false)
  const [erro, setErro] = useState('')
  const [novasAbaixo, setNovasAbaixo] = useState(0)
  const [janela, setJanela] = useState<'grupo' | 'sair' | null>(null)
  const [apagar, setApagar] = useState<Mensagem | null>(null)
  const [editando, setEditando] = useState<number | null>(null)
  const [primeiraNova, setPrimeiraNova] = useState<number | null>(null)
  const rolagem = useRef<HTMLDivElement>(null)
  const desde = useRef<string | null>(null)
  const lidaAte = useRef(0)
  const msgsRef = useRef<Mensagem[]>([])
  const manterPosicao = useRef<number | null>(null)
  const irParaBaixo = useRef<'sempre' | 'se-perto' | null>('sempre')
  useLayoutEffect(() => { msgsRef.current = msgs ?? [] }, [msgs])

  // abrir: as 50 mais recentes
  useEffect(() => {
    let vivo = true
    api.get<{ conversa: Conversa; mensagens: Mensagem[]; tem_mais: boolean; lidas: Lida[]; agora: string }>(`/chat/conversas/${id}/mensagens`)
      .then((r) => {
        if (!vivo) return
        setConversa(r.conversa)
        setMsgs(r.mensagens)
        setTemMais(r.tem_mais)
        setLidas(r.lidas)
        desde.current = r.agora
        lidaAte.current = r.conversa.lida_ate
        setPrimeiraNova(r.mensagens.find((m) => m.id > r.conversa.lida_ate && m.autor_id !== euId)?.id ?? null)
        irParaBaixo.current = 'sempre'
      })
      .catch((e) => {
        if (!vivo) return
        if (e instanceof ErroApi && e.status === 404) { avisar('Conversa não encontrada', true); navegar('/conversas', { replace: true }); return }
        setErro(e instanceof ErroApi ? e.message : 'Não foi possível abrir a conversa.')
      })
    return () => { vivo = false }
  }, [id, euId, navegar])

  // o que chega pela pergunta automática (mensagens novas, editadas/apagadas, até onde os outros leram)
  const receber = useCallback((a: Aberta, agora: string | null) => {
    if (a.saiu) { avisar('Você não participa mais deste grupo', true); navegar('/conversas', { replace: true }); return }
    if (agora) desde.current = agora
    if (a.lidas) setLidas(a.lidas)
    const novas = a.mensagens ?? []
    const mudaram = a.alteradas ?? []
    if (!novas.length && !mudaram.length) return
    const el = rolagem.current
    const perto = !el || el.scrollHeight - el.scrollTop - el.clientHeight < 140
    if (novas.some((m) => m.autor_id !== euId) && !perto) setNovasAbaixo((n) => n + novas.filter((m) => m.autor_id !== euId).length)
    irParaBaixo.current = 'se-perto'
    setMsgs((l) => mesclar(l ?? [], [...mudaram, ...novas], euId))
  }, [euId, navegar])

  useEffect(() => {
    if (!msgs) return
    ouvir({
      conversa: id,
      depois: () => msgsRef.current.reduce((mx, m) => (m.enviando ? mx : Math.max(mx, m.id)), 0),
      desde: () => desde.current,
      receber,
    })
    return () => ouvir(null)
  }, [id, msgs === null, ouvir, receber]) // eslint-disable-line react-hooks/exhaustive-deps

  // rolagem: abrir no fim; mensagem nova desce se a pessoa já estava lá embaixo; carregar antigas mantém o lugar
  useLayoutEffect(() => {
    const el = rolagem.current
    if (!el || !msgs) return
    if (manterPosicao.current !== null) {
      el.scrollTop = el.scrollHeight - manterPosicao.current
      manterPosicao.current = null
      return
    }
    const modo = irParaBaixo.current
    irParaBaixo.current = null
    if (modo === 'sempre' || (modo === 'se-perto' && el.scrollHeight - el.scrollTop - el.clientHeight < 240)) {
      el.scrollTop = el.scrollHeight
      setNovasAbaixo(0)
    }
  }, [msgs])

  // marcar como lida: só com a conversa na tela (aba visível e janela em foco)
  const marcar = useCallback(() => {
    const ult = msgsRef.current.reduce((mx, m) => (m.enviando ? mx : Math.max(mx, m.id)), 0)
    if (!ult || ult <= lidaAte.current || document.hidden || !document.hasFocus()) return
    lidaAte.current = ult
    api.post(`/chat/conversas/${id}/lida`, { ate: ult }).then(() => aoLer(id)).catch(() => undefined)
    fecharAvisosDaConversa(id)   // leu aqui: some com os avisos dela no celular
  }, [id, aoLer])
  useEffect(() => { marcar() }, [msgs, marcar])
  useEffect(() => {
    window.addEventListener('focus', marcar)
    document.addEventListener('visibilitychange', marcar)
    return () => { window.removeEventListener('focus', marcar); document.removeEventListener('visibilitychange', marcar) }
  }, [marcar])

  const carregarAntigas = async () => {
    const primeira = msgs?.find((m) => !m.enviando)
    if (!primeira || carregandoAntigas) return
    setCarregandoAntigas(true)
    try {
      const r = await api.get<{ mensagens: Mensagem[]; tem_mais: boolean }>(`/chat/conversas/${id}/mensagens?antes=${primeira.id}`)
      const el = rolagem.current
      manterPosicao.current = el ? el.scrollHeight - el.scrollTop : null
      setTemMais(r.tem_mais)
      setMsgs((l) => mesclar(l ?? [], r.mensagens, euId))
    } catch (e) {
      avisar(e instanceof ErroApi ? e.message : 'Não foi possível carregar.', true)
    } finally {
      setCarregandoAntigas(false)
    }
  }

  const enviar = async (texto: string) => {
    const temp: Mensagem = { id: -Date.now(), conversa_id: id, autor_id: euId, texto, em: new Date().toISOString(),
      editada: false, apagada: false, sistema: false, enviando: true }
    irParaBaixo.current = 'sempre'
    setMsgs((l) => [...(l ?? []), temp])
    try {
      const m = await api.post<Mensagem>(`/chat/conversas/${id}/mensagens`, { texto })
      setMsgs((l) => mesclar((l ?? []).filter((x) => x.id !== temp.id), [m], euId))
      lidaAte.current = Math.max(lidaAte.current, m.id)
      setPrimeiraNova(null)
      aoMudar()
      return true
    } catch (e) {
      setMsgs((l) => (l ?? []).filter((x) => x.id !== temp.id))
      avisar(e instanceof ErroApi ? e.message : 'A mensagem não foi enviada. Tente de novo.', true)
      return false
    }
  }

  const salvarEdicao = async (m: Mensagem, texto: string) => {
    try {
      const r = await api.post<Mensagem>(`/chat/mensagens/${m.id}`, { texto })
      setMsgs((l) => mesclar(l ?? [], [r], euId))
      setEditando(null)
    } catch (e) {
      avisar(e instanceof ErroApi ? e.message : 'Não foi possível salvar.', true)
    }
  }

  // ---- arquivos (foto, vídeo, áudio, documento), voz e enquete
  const [preparados, setPreparados] = useState<Preparado[] | null>(null)
  const [pendentes, setPendentes] = useState<{ chave: string; rotulo: string; progresso: number }[]>([])
  const [criandoEnquete, setCriandoEnquete] = useState(false)
  const [foto, setFoto] = useState<ArquivoMsg | null>(null)
  const [apelidando, setApelidando] = useState<PessoaChat | null>(null)

  const escolherArquivos = async (arquivos: File[], modo: 'documento' | 'midia' | 'audio') => {
    const prontos: Preparado[] = []
    for (const f of arquivos.slice(0, 10)) {
      try { prontos.push(await preparar(f, modo)) } catch (e) { avisar(e instanceof Error ? e.message : 'Arquivo não aceito.', true) }
    }
    if (arquivos.length > 10) avisar('No máximo 10 arquivos por vez.', true)
    if (prontos.length) setPreparados(prontos)
  }

  const subir = async (p: Preparado, legenda: string) => {
    const rotulo = { imagem: 'Enviando foto', video: 'Enviando vídeo', voz: 'Enviando mensagem de voz', audio: 'Enviando áudio',
      documento: `Enviando ${p.nome}` }[p.categoria]
    irParaBaixo.current = 'sempre'
    setPendentes((l) => [...l, { chave: p.chave, rotulo, progresso: 0 }])
    const q = new URLSearchParams({ categoria: p.categoria, nome: p.nome })
    if (legenda) q.set('legenda', legenda)
    if (p.largura) q.set('largura', String(p.largura))
    if (p.altura) q.set('altura', String(p.altura))
    if (p.duracao !== undefined) q.set('duracao', String(Math.round(p.duracao)))
    try {
      const m = await api.enviarComProgresso<Mensagem>(`/chat/conversas/${id}/arquivos?${q}`, p.blob,
        (x) => setPendentes((l) => l.map((i) => (i.chave === p.chave ? { ...i, progresso: x } : i))))
      irParaBaixo.current = 'sempre'
      setMsgs((l) => mesclar(l ?? [], [m], euId))
      lidaAte.current = Math.max(lidaAte.current, m.id)
      setPrimeiraNova(null)
      aoMudar()
    } catch (e) {
      avisar(e instanceof ErroApi ? e.message : 'O arquivo não foi enviado. Tente de novo.', true)
    } finally {
      setPendentes((l) => l.filter((i) => i.chave !== p.chave))
    }
  }

  const enviarPreparados = async (legenda: string) => {
    const itens = preparados ?? []
    setPreparados(null)
    for (const [i, p] of itens.entries()) await subir(p, i === 0 ? legenda : '')
    itens.forEach((p) => { if (p.previa) URL.revokeObjectURL(p.previa) })
  }
  const cancelarPreparados = () => {
    preparados?.forEach((p) => { if (p.previa) URL.revokeObjectURL(p.previa) })
    setPreparados(null)
  }

  const enviarVoz = (blob: Blob, ext: string, duracao: number) =>
    subir({ chave: `voz-${Date.now()}`, blob, nome: `mensagem-de-voz.${ext}`, categoria: 'voz', duracao }, '')

  const criarEnquete = async (pergunta: string, opcoes: string[], multipla: boolean) => {
    try {
      const m = await api.post<Mensagem>(`/chat/conversas/${id}/enquetes`, { pergunta, opcoes, multipla })
      irParaBaixo.current = 'sempre'
      setMsgs((l) => mesclar(l ?? [], [m], euId))
      lidaAte.current = Math.max(lidaAte.current, m.id)
      setCriandoEnquete(false)
      aoMudar()
    } catch (e) {
      throw new Error(e instanceof ErroApi ? e.message : 'Não foi possível criar a enquete.')
    }
  }

  const votar = async (m: Mensagem, opcoes: number[]) => {
    if (!m.enquete) return
    const antes = m
    // o voto aparece na hora; o servidor confirma em seguida
    setMsgs((l) => (l ?? []).map((x) => (x.id === m.id && x.enquete ? { ...x, enquete: { ...x.enquete,
      votos: [...x.enquete.votos.filter((v) => v.usuario_id !== euId), ...opcoes.map((o) => ({ usuario_id: euId, opcao: o }))] } } : x)))
    try {
      const r = await api.post<Mensagem>(`/chat/mensagens/${m.id}/votar`, { opcoes })
      setMsgs((l) => mesclar(l ?? [], [r], euId))
    } catch (e) {
      setMsgs((l) => mesclar(l ?? [], [antes], euId))
      avisar(e instanceof ErroApi ? e.message : 'O voto não foi registrado. Tente de novo.', true)
    }
  }

  const silenciar = async () => {
    const atual = resumo ?? conversaAberta
    if (!atual) return
    const s = !atual.silenciada
    try {
      await api.post(`/chat/conversas/${id}/silenciar`, { silenciar: s })
      setConversa((c) => (c ? { ...c, silenciada: s } : c))
      avisar(s ? 'Conversa silenciada: não conta no aviso do menu' : 'Avisos desta conversa ligados')
      aoMudar()
    } catch (e) {
      avisar(e instanceof ErroApi ? e.message : 'Não foi possível concluir.', true)
    }
  }

  if (erro) return <div className="chat-nada"><b>{erro}</b><Link to="/conversas" className="botao botao-vidro">Voltar</Link></div>
  // o resumo da lista é o mais novo (nome, pessoas, silenciada); a conversa aberta completa o resto
  const conversa = resumo && conversaAberta ? { ...conversaAberta, ...resumo } : conversaAberta
  if (!conversa || !msgs) return <div className="chat-carregando"><Loader2 className="girando" size={22} aria-label="Carregando" /></div>

  const nome = nomeConversa(conversa, pessoas, euId)
  const outra = conversa.tipo === 'direta' ? outraPessoa(conversa, pessoas, euId) : null
  const pres = outra?.ativo ? presenca(outra.id) : null
  const sub = outra ? (!outra.ativo ? 'Não usa mais o Kairos' : pres ? textoPresenca(pres.estado, pres.visto) : outra.nome_perfil ?? '')
    : conversa.tipo === 'equipe' ? `Todas as ${conversa.membros.length} pessoas da equipe`
      : `${conversa.membros.length} ${conversa.membros.length === 1 ? 'pessoa' : 'pessoas'}`
  const ultimaMsg = msgs.at(-1)
  const vistoPor = ultimaMsg && ultimaMsg.autor_id === euId && !ultimaMsg.sistema && !ultimaMsg.enviando
    ? lidas.filter((l) => l.lida_ate >= ultimaMsg.id).length : 0
  const podeEscrever = !outra || outra.ativo

  return (
    <div className="chat-fio">
      <header className="chat-fio-topo">
        <Link to="/conversas" className="botao botao-fantasma botao-icone chat-voltar" aria-label="Voltar para as conversas"><ArrowLeft size={18} /></Link>
        <FotoConversa c={conversa} pessoas={pessoas} euId={euId} tamanho={36} />
        <div className="chat-fio-nome">
          <h2 title={outra && outra.nome_real !== outra.nome ? outra.nome_real : undefined}>{nome}</h2>
          {conversa.tipo === 'grupo'
            ? <button type="button" className="chat-fio-sub chat-fio-sub-botao" onClick={() => setJanela('grupo')}>{sub}</button>
            : <span className={`chat-fio-sub ${pres ? `presenca-texto ${pres.estado}` : ''}`}>{sub}</span>}
        </div>
        <div className="chat-fio-acoes">
          <button type="button" className={`botao botao-fantasma botao-icone ${conversa.silenciada ? 'chat-mudo-ligado' : ''}`}
            onClick={silenciar} aria-pressed={conversa.silenciada}
            title={conversa.silenciada ? 'Silenciada: clique para voltar a avisar' : 'Silenciar (não conta no aviso do menu)'}
            aria-label={conversa.silenciada ? 'Conversa silenciada. Voltar a avisar' : 'Silenciar conversa'}>
            {conversa.silenciada ? <BellOff size={18} /> : <Bell size={18} />}
          </button>
          {outra && (
            <button type="button" className="botao botao-fantasma botao-icone" onClick={() => setApelidando(outra)}
              title={outra.apelido ? 'Trocar o apelido' : 'Dar um apelido'} aria-label={outra.apelido ? 'Trocar o apelido' : 'Dar um apelido'}>
              <Tag size={18} />
            </button>
          )}
          {conversa.tipo === 'grupo' && (
            <>
              <button type="button" className="botao botao-fantasma botao-icone" onClick={() => setJanela('grupo')}
                title={conversa.pode_editar ? 'Pessoas e nome do grupo' : 'Pessoas do grupo'} aria-label="Pessoas do grupo">
                <Users size={18} />
              </button>
              <button type="button" className="botao botao-fantasma botao-icone" onClick={() => setJanela('sair')} title="Sair do grupo" aria-label="Sair do grupo">
                <LogOut size={18} />
              </button>
            </>
          )}
        </div>
      </header>

      <div ref={rolagem} className="chat-rolagem" role="log" aria-label={`Mensagens com ${nome}`} aria-live="polite" tabIndex={0}>
        {temMais && (
          <button type="button" className="botao botao-vidro botao-mini chat-antigas" onClick={carregarAntigas} disabled={carregandoAntigas}>
            {carregandoAntigas ? <Loader2 size={14} className="girando" /> : <ChevronUp size={14} />} Mensagens anteriores
          </button>
        )}
        {msgs.length === 0 && (
          <div className="chat-comeco">
            <FotoConversa c={conversa} pessoas={pessoas} euId={euId} tamanho={52} />
            <b>{nome}</b>
            <span>{outra ? `Comece a conversa com ${primeiroNome(outra.nome)}.` : 'Ninguém escreveu aqui ainda.'}</span>
          </div>
        )}
        <ListaMensagens msgs={msgs} conversa={conversa} pessoas={pessoas} euId={euId} primeiraNova={primeiraNova}
          editando={editando} aoEditar={setEditando} aoSalvar={salvarEdicao} aoApagar={setApagar}
          aoAbrirFoto={setFoto} aoVotar={votar} />
        {pendentes.map((p) => (
          <div key={p.chave} className="chat-msg minha">
            <div className="chat-msg-corpo">
              <div className="chat-bolha enviando chat-pendente" role="status">
                <Loader2 size={14} className="girando" aria-hidden="true" /> {p.rotulo}… {Math.round(p.progresso * 100)}%
                <span className="chat-pendente-barra" aria-hidden="true"><span style={{ width: `${p.progresso * 100}%` }} /></span>
              </div>
            </div>
          </div>
        ))}
        {vistoPor > 0 && (
          <p className="chat-visto"><Check size={13} aria-hidden="true" />{conversa.tipo === 'direta' ? 'Visto' : `Visto por ${vistoPor}`}</p>
        )}
      </div>

      {novasAbaixo > 0 && (
        <button type="button" className="chat-novas-abaixo" onClick={() => {
          const el = rolagem.current
          if (el) el.scrollTo({ top: el.scrollHeight, behavior: 'smooth' })
          setNovasAbaixo(0)
        }}>
          <ArrowDown size={14} aria-hidden="true" /> {novasAbaixo === 1 ? '1 mensagem nova' : `${novasAbaixo} mensagens novas`}
        </button>
      )}

      {podeEscrever
        ? <Escrever key={id} aoEnviar={enviar} nome={nome} aoArquivos={escolherArquivos} aoEnquete={() => setCriandoEnquete(true)}
            aoVoz={enviarVoz} />
        : <p className="chat-sem-escrever">{outra?.nome} não usa mais o Kairos. A conversa fica guardada para consulta.</p>}

      {janela === 'grupo' && (
        conversa.pode_editar
          ? <JanelaConversa pessoas={pessoas} euId={euId} grupo={conversa} onFechar={() => setJanela(null)}
              aoCriar={aoMudar} />
          : <JanelaMembros conversa={conversa} pessoas={pessoas} euId={euId} onFechar={() => setJanela(null)}
              aoApelidar={(p) => { setJanela(null); setApelidando(p) }} />
      )}
      {apelidando && <JanelaApelido pessoa={apelidando} aoFechar={() => setApelidando(null)} aoSalvar={aoMudarPessoas} />}
      {janela === 'sair' && (
        <Confirmar titulo="Sair do grupo?" rotulo="Sair do grupo" onFechar={() => setJanela(null)}
          texto={<>Você deixa de receber as mensagens de <b>{nome}</b>. Para voltar, alguém do grupo precisa adicionar você.</>}
          onConfirmar={async () => {
            await api.post(`/chat/conversas/${id}/sair`)
            avisar('Você saiu do grupo')
            aoMudar()
            navegar('/conversas', { replace: true })
          }} />
      )}
      {preparados && <JanelaEnviar itens={preparados} nome={nome} aoCancelar={cancelarPreparados} aoEnviar={enviarPreparados} />}
      {criandoEnquete && <JanelaEnquete aoCriar={criarEnquete} aoFechar={() => setCriandoEnquete(false)} />}
      {foto && <Visualizador a={foto} aoFechar={() => setFoto(null)} />}
      {apagar && (
        <Confirmar titulo="Apagar a mensagem?" rotulo="Apagar" onFechar={() => setApagar(null)}
          texto="Ela some para todos da conversa (fica só o aviso de mensagem apagada)."
          onConfirmar={async () => {
            const r = await api.post<Mensagem>(`/chat/mensagens/${apagar.id}/apagar`)
            setMsgs((l) => mesclar(l ?? [], [r], euId))
            setApagar(null)
            aoMudar()
          }} />
      )}
    </div>
  )
}

function ListaMensagens({ msgs, conversa, pessoas, euId, primeiraNova, editando, aoEditar, aoSalvar, aoApagar, aoAbrirFoto, aoVotar }: {
  msgs: Mensagem[]; conversa: Conversa; pessoas: Pessoas; euId: number; primeiraNova: number | null
  editando: number | null; aoEditar: (id: number | null) => void; aoSalvar: (m: Mensagem, t: string) => Promise<void>
  aoApagar: (m: Mensagem) => void; aoAbrirFoto: (a: ArquivoMsg) => void; aoVotar: (m: Mensagem, opcoes: number[]) => void
}) {
  const nomes = conversa.tipo !== 'direta'
  return (
    <>
      {msgs.map((m, i) => {
        const ant = msgs[i - 1]
        const dia = dataIso(new Date(m.em))
        const novoDia = !ant || dataIso(new Date(ant.em)) !== dia
        const autor = pessoas.get(m.autor_id) ?? ALGUEM
        const minha = m.autor_id === euId
        const emendada = !novoDia && ant && !ant.sistema && !m.sistema && ant.autor_id === m.autor_id
          && Date.parse(m.em) - Date.parse(ant.em) < 5 * 60_000 && m.id !== primeiraNova
        return (
          <Fragment key={m.id}>
            {novoDia && <div className="chat-dia" role="separator"><span>{nomeDia(m.em)}</span></div>}
            {m.id === primeiraNova && <div className="chat-dia chat-dia-novas" role="separator"><span>Não lidas</span></div>}
            {m.sistema ? (
              <p className="chat-sistema">
                <b>{minha ? 'Você' : autor.nome}</b> {m.texto} · <time dateTime={m.em}>{hora(m.em)}</time>
              </p>
            ) : (
              <Bolha m={m} autor={autor} minha={minha} mostrarNome={nomes && !minha && !emendada} emendada={!!emendada}
                editando={editando === m.id} aoEditar={aoEditar} aoSalvar={aoSalvar} aoApagar={aoApagar}
                pessoas={pessoas} euId={euId} aoAbrirFoto={aoAbrirFoto} aoVotar={aoVotar} />
            )}
          </Fragment>
        )
      })}
    </>
  )
}

function Bolha({ m, autor, minha, mostrarNome, emendada, editando, aoEditar, aoSalvar, aoApagar, pessoas, euId, aoAbrirFoto, aoVotar }: {
  m: Mensagem; autor: PessoaChat; minha: boolean; mostrarNome: boolean; emendada: boolean; editando: boolean
  aoEditar: (id: number | null) => void; aoSalvar: (m: Mensagem, t: string) => Promise<void>; aoApagar: (m: Mensagem) => void
  pessoas: Pessoas; euId: number; aoAbrirFoto: (a: ArquivoMsg) => void; aoVotar: (m: Mensagem, opcoes: number[]) => void
}) {
  const [menu, setMenu] = useState(false)
  const podeMexer = minha && !m.apagada && !m.enviando
  const arquivo = !m.apagada && m.tipo === 'arquivo' ? m.arquivo : undefined
  const enquete = !m.apagada && m.tipo === 'enquete' ? m.enquete : undefined
  const midia = arquivo && (arquivo.categoria === 'imagem' || arquivo.categoria === 'video')
  return (
    <div className={`chat-msg ${minha ? 'minha' : ''} ${emendada ? 'emendada' : ''}`}>
      {!minha && (
        <span className="chat-msg-foto" aria-hidden="true">
          {!emendada && <Avatar nome={autor.nome} foto={autor.foto} cor={autor.cor_perfil} tamanho={30} />}
        </span>
      )}
      <div className="chat-msg-corpo">
        {mostrarNome && <span className="chat-msg-autor">{autor.nome}</span>}
        {editando ? (
          <EditarMensagem m={m} onCancelar={() => aoEditar(null)} onSalvar={(t) => aoSalvar(m, t)} />
        ) : (
          <div className={`chat-bolha ${m.apagada ? 'apagada' : ''} ${m.enviando ? 'enviando' : ''} ${midia ? 'chat-bolha-midia' : ''} ${enquete ? 'chat-bolha-enquete' : ''}`}>
            {m.apagada ? <span className="chat-apagada">Mensagem apagada</span>
              : enquete ? <ConteudoEnquete e={enquete} euId={euId} pessoas={pessoas} aoVotar={(o) => aoVotar(m, o)} />
                : arquivo ? (
                  <>
                    <ConteudoArquivo a={arquivo} aoAbrirFoto={aoAbrirFoto} />
                    {m.texto && <span className="chat-texto chat-legenda">{comLinks(m.texto)}</span>}
                  </>
                ) : <span className="chat-texto">{comLinks(m.texto ?? '')}</span>}
            <span className="chat-hora">
              {m.editada && !m.apagada && <span>editada · </span>}
              {m.enviando ? 'enviando…' : <time dateTime={m.em} title={dataHoraCompleta(m.em)}>{hora(m.em)}</time>}
            </span>
          </div>
        )}
      </div>
      {podeMexer && !editando && (
        <div className="chat-msg-acoes">
          <button type="button" className="chat-msg-mais" aria-label="Opções da mensagem" aria-haspopup="menu" aria-expanded={menu}
            onClick={() => setMenu(!menu)}>
            <MoreHorizontal size={16} />
          </button>
          {menu && (
            <>
              <div className="chat-msg-menu-fundo" onClick={() => setMenu(false)} />
              <div className="chat-msg-menu" role="menu">
                {!enquete && (
                  <button type="button" role="menuitem" onClick={() => { setMenu(false); aoEditar(m.id) }} autoFocus>
                    <Pencil size={14} /> {arquivo ? 'Editar legenda' : 'Editar'}
                  </button>
                )}
                <button type="button" role="menuitem" className="perigo" onClick={() => { setMenu(false); aoApagar(m) }}><Trash2 size={14} /> Apagar</button>
              </div>
            </>
          )}
        </div>
      )}
    </div>
  )
}

function EditarMensagem({ m, onCancelar, onSalvar }: { m: Mensagem; onCancelar: () => void; onSalvar: (t: string) => Promise<void> }) {
  const [t, setT] = useState(m.texto ?? '')
  const [ocupado, setOcupado] = useState(false)
  const campo = useRef<HTMLTextAreaElement>(null)
  useLayoutEffect(() => { const el = campo.current; if (el) { el.focus(); el.setSelectionRange(el.value.length, el.value.length); crescer(el) } }, [])
  const podeVazio = m.tipo === 'arquivo'   // a legenda do arquivo pode ficar vazia
  const salvar = async () => {
    if ((!t.trim() && !podeVazio) || ocupado) return
    if (t.trim() === m.texto) { onCancelar(); return }
    setOcupado(true)
    await onSalvar(t.trim())
    setOcupado(false)
  }
  return (
    <div className="chat-editar">
      <textarea ref={campo} className="entrada" value={t} maxLength={MAX_TEXTO} rows={1} aria-label={podeVazio ? 'Editar legenda' : 'Editar mensagem'}
        onChange={(e) => { setT(e.target.value); crescer(e.target) }}
        onKeyDown={(e) => {
          if (e.key === 'Escape') { e.preventDefault(); onCancelar() }
          if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing && !toqueNaTela()) { e.preventDefault(); void salvar() }
        }} />
      <div className="chat-editar-botoes">
        <span className="mini">Esc cancela · Enter salva</span>
        <button type="button" className="botao botao-fantasma botao-mini" onClick={onCancelar} disabled={ocupado}>Cancelar</button>
        <button type="button" className="botao botao-primario botao-mini" onClick={salvar} disabled={ocupado || (!t.trim() && !podeVazio)}>Salvar</button>
      </div>
    </div>
  )
}

function Escrever({ aoEnviar, nome, aoArquivos, aoEnquete, aoVoz }: {
  aoEnviar: (t: string) => Promise<boolean>; nome: string
  aoArquivos: (f: File[], modo: 'documento' | 'midia' | 'audio') => void
  aoEnquete: () => void
  aoVoz: (blob: Blob, ext: string, duracao: number) => void
}) {
  const [texto, setTexto] = useState('')
  const [camera, setCamera] = useState(false)
  const campo = useRef<HTMLTextAreaElement>(null)
  const entradaDoc = useRef<HTMLInputElement>(null)
  const entradaMidia = useRef<HTMLInputElement>(null)
  const entradaCamera = useRef<HTMLInputElement>(null)
  const entradaAudio = useRef<HTMLInputElement>(null)
  const voz = useGravador()
  useEffect(() => { if (!toqueNaTela()) campo.current?.focus() }, [])
  const enviar = () => {
    const t = texto.trim()
    if (!t) return
    setTexto('')
    if (campo.current) { campo.current.style.height = ''; campo.current.focus() }
    void aoEnviar(t).then((ok) => { if (!ok) setTexto((atual) => atual || t) })
  }
  const tecla = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    // no computador, Enter envia e Shift+Enter quebra a linha; no celular, Enter quebra a linha e o botão envia
    if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing && !toqueNaTela()) { e.preventDefault(); enviar() }
  }
  const anexar = (modo: ModoAnexo) => {
    if (modo === 'enquete') { aoEnquete(); return }
    // no computador, a câmera abre aqui (webcam); no celular, a câmera do próprio aparelho
    if (modo === 'camera' && !toqueNaTela() && 'mediaDevices' in navigator) { setCamera(true); return }
    ;({ documento: entradaDoc, midia: entradaMidia, camera: entradaCamera, audio: entradaAudio })[modo].current?.click()
  }
  const escolheu = (modo: 'documento' | 'midia' | 'audio') => (e: React.ChangeEvent<HTMLInputElement>) => {
    const lista = [...(e.target.files ?? [])]
    e.target.value = ''   // escolher o mesmo arquivo de novo funciona
    if (lista.length) aoArquivos(lista, modo)
  }
  const gravar = async () => {
    try { await voz.iniciar() } catch (e) { avisar(e instanceof Error ? e.message : 'Não foi possível gravar.', true) }
  }
  const terminarVoz = async () => {
    const g = await voz.terminar()
    if (!g) return
    if (g.duracao < 700) { avisar('Mensagem de voz curta demais. Segure um pouco mais.', true); return }
    aoVoz(g.blob, g.ext, g.duracao)
  }
  // passou do tempo máximo: envia o que gravou
  const limiteVoz = voz.gravando && voz.ms >= voz.max
  useEffect(() => { if (limiteVoz) void terminarVoz() }, [limiteVoz]) // eslint-disable-line react-hooks/exhaustive-deps
  const restante = MAX_TEXTO - texto.length

  if (voz.gravando) {
    return (
      <div className="chat-escrever chat-gravando" role="group" aria-label="Gravando mensagem de voz">
        <button type="button" className="botao botao-fantasma botao-icone" onClick={voz.cancelar} aria-label="Cancelar a gravação" title="Cancelar">
          <Trash2 size={18} />
        </button>
        <span className="chat-gravando-info" aria-live="polite">
          <span className="chat-gravando-ponto" aria-hidden="true" /> Gravando {duracaoLegivel(voz.ms)}
        </span>
        <button type="button" className="botao botao-primario botao-icone chat-enviar" onClick={terminarVoz} aria-label="Enviar mensagem de voz" title="Enviar">
          <SendHorizontal size={17} />
        </button>
      </div>
    )
  }
  return (
    <form className="chat-escrever" onSubmit={(e) => { e.preventDefault(); enviar() }}>
      <MenuAnexar aoEscolher={anexar} />
      <input ref={entradaDoc} type="file" hidden multiple accept={ACEITA_DOCUMENTO} onChange={escolheu('documento')} />
      <input ref={entradaMidia} type="file" hidden multiple accept="image/*,video/*" onChange={escolheu('midia')} />
      <input ref={entradaCamera} type="file" hidden accept="image/*,video/*" capture="environment" onChange={escolheu('midia')} />
      <input ref={entradaAudio} type="file" hidden multiple accept="audio/*" onChange={escolheu('audio')} />
      <textarea ref={campo} className="entrada" rows={1} value={texto} maxLength={MAX_TEXTO} placeholder="Envie uma mensagem"
        aria-label={`Escrever mensagem para ${nome}`} onKeyDown={tecla}
        onChange={(e) => { setTexto(e.target.value); crescer(e.target) }} />
      {restante < 300 && <span className="chat-restante mini" aria-live="polite">{restante}</span>}
      {texto.trim() ? (
        <button className="botao botao-primario botao-icone chat-enviar" aria-label="Enviar" title="Enviar (Enter)">
          <SendHorizontal size={17} />
        </button>
      ) : (
        <button type="button" className="botao botao-primario botao-icone chat-enviar" onClick={gravar}
          aria-label="Gravar mensagem de voz" title="Gravar mensagem de voz">
          <Mic size={18} />
        </button>
      )}
      {camera && (
        <CameraComputador aoFechar={() => setCamera(false)} aoFoto={(f) => { setCamera(false); aoArquivos([f], 'midia') }} />
      )}
    </form>
  )
}

// ---------------------------------------------------------------- nova conversa / grupo
function JanelaConversa({ pessoas, euId, grupo, onFechar, aoCriar }: {
  pessoas: Pessoas; euId: number; grupo?: Conversa; onFechar: () => void; aoCriar: () => void
}) {
  const navegar = useNavigate()
  const { presenca } = useConversas()
  const editar = !!grupo
  const [modo, setModo] = useState<'direta' | 'grupo'>(editar ? 'grupo' : 'direta')
  const [busca, setBusca] = useState('')
  const [nomeGrupo, setNomeGrupo] = useState(grupo?.nome ?? '')
  const [escolhidos, setEscolhidos] = useState<Set<number>>(() => new Set((grupo?.membros ?? []).filter((m) => m !== euId)))
  const [ocupado, setOcupado] = useState(false)
  const [erro, setErro] = useState('')
  const [editandoFoto, setEditandoFoto] = useState(false)
  const [fotoEm, setFotoEm] = useState(grupo?.foto_em ?? null)
  useFecharComEsc(onFechar, ocupado || editandoFoto)

  const salvarFoto = async (f: string | null) => {
    try {
      await api.post(`/chat/grupos/${grupo!.id}/foto`, { foto: f })
    } catch (e) {
      throw new Error(e instanceof ErroApi ? e.message : 'Não foi possível salvar a foto.')
    }
    setFotoEm(f ? new Date().toISOString() : null)
    setEditandoFoto(false)
    avisar(f ? 'Foto do grupo atualizada' : 'Foto do grupo removida')
    aoCriar()
  }

  const lista = useMemo(() => {
    const q = normalizar(busca.trim())
    return [...pessoas.values()].filter((p) => p.ativo && !p.eu && (!q || normalizar(`${p.nome} ${p.nome_real ?? ''} ${p.nome_perfil ?? ''}`).includes(q)))
  }, [pessoas, busca])

  const abrirDireta = async (p: PessoaChat) => {
    setOcupado(true)
    try {
      const r = await api.post<{ id: number }>('/chat/direta', { usuario_id: p.id })
      aoCriar()
      onFechar()
      navegar(`/conversas/${r.id}`)
    } catch (e) {
      setErro(e instanceof ErroApi ? e.message : 'Não foi possível abrir a conversa.')
      setOcupado(false)
    }
  }

  const salvarGrupo = async () => {
    if (!nomeGrupo.trim()) { setErro('Dê um nome ao grupo.'); return }
    if (!escolhidos.size) { setErro('Escolha pelo menos uma pessoa.'); return }
    setOcupado(true)
    try {
      const corpo = { nome: nomeGrupo.trim(), membros: [...escolhidos] }
      const r = await api.post<{ id: number }>(editar ? `/chat/grupos/${grupo!.id}` : '/chat/grupos', corpo)
      aoCriar()
      onFechar()
      if (editar) avisar('Grupo atualizado')
      else navegar(`/conversas/${r.id}`)
    } catch (e) {
      setErro(e instanceof ErroApi ? e.message : 'Não foi possível salvar o grupo.')
      setOcupado(false)
    }
  }

  const alternar = (id: number) => setEscolhidos((s) => { const n = new Set(s); if (n.has(id)) n.delete(id); else n.add(id); return n })

  return (
    <div className="modal-fundo" role="dialog" aria-modal="true" aria-labelledby="chat-janela-titulo"
      onMouseDown={(e) => { if (e.target === e.currentTarget && !ocupado) onFechar() }}>
      <div className="modal modal-largo vidro vidro-forte aparecer chat-janela">
        <div className="modal-cabecalho">
          <div>
            <h2 id="chat-janela-titulo">{editar ? 'Pessoas e nome do grupo' : 'Nova conversa'}</h2>
            <p className="sub">{editar ? 'Quem entra só vê as mensagens a partir de quando entrou.'
              : modo === 'direta' ? 'Escolha com quem conversar.' : 'Dê um nome e escolha quem participa.'}</p>
          </div>
          <button type="button" className="botao botao-texto botao-icone" onClick={onFechar} aria-label="Fechar"><X size={18} /></button>
        </div>
        {!editar && (
          <div className="segmentado chat-modo" role="tablist" aria-label="Tipo de conversa">
            <button type="button" role="tab" aria-selected={modo === 'direta'} className={modo === 'direta' ? 'ativo' : ''} onClick={() => setModo('direta')}>Com uma pessoa</button>
            <button type="button" role="tab" aria-selected={modo === 'grupo'} className={modo === 'grupo' ? 'ativo' : ''} onClick={() => setModo('grupo')}>Grupo</button>
          </div>
        )}
        {editar && (
          <div className="chat-grupo-foto">
            <span className="chat-foto-grupo" style={{ width: 56, height: 56 }} aria-hidden="true">
              {fotoEm ? <img src={urlFotoGrupo(grupo!.id, fotoEm)} alt="" /> : <Users size={24} strokeWidth={1.8} />}
            </span>
            <button type="button" className="botao botao-sutil botao-mini" onClick={() => setEditandoFoto(true)}>
              <Camera size={14} /> {fotoEm ? 'Trocar foto' : 'Colocar foto'}
            </button>
            {fotoEm && <button type="button" className="botao botao-fantasma botao-mini" onClick={() => void salvarFoto(null).catch((e) => avisar(e.message, true))}>Tirar foto</button>}
          </div>
        )}
        {editandoFoto && (
          <EditorFoto nome={nomeGrupo || 'Grupo'} titulo="Foto do grupo" onFechar={() => setEditandoFoto(false)} onSalvar={salvarFoto} />
        )}
        {modo === 'grupo' && (
          <div className="campo">
            <label htmlFor="chat-nome-grupo">Nome do grupo</label>
            <input id="chat-nome-grupo" className="entrada" value={nomeGrupo} maxLength={60} placeholder="Ex.: Orçamentos SP"
              onChange={(e) => setNomeGrupo(e.target.value)} autoFocus={!editar} />
          </div>
        )}
        <label className="chat-busca">
          <Search size={15} aria-hidden="true" />
          <input type="search" placeholder="Procurar pessoa" value={busca} onChange={(e) => setBusca(e.target.value)}
            aria-label="Procurar pessoa" autoFocus={modo === 'direta'} />
        </label>
        <ul className="chat-pessoas" aria-label="Pessoas">
          {lista.map((p) => (
            <li key={p.id}>
              {modo === 'direta' ? (
                <button type="button" className="chat-pessoa" onClick={() => abrirDireta(p)} disabled={ocupado}>
                  <FotoPresenca estado={p.ativo ? presenca(p.id)?.estado : null}><Avatar nome={p.nome} foto={p.foto} cor={p.cor_perfil} tamanho={34} /></FotoPresenca>
                  <span><b>{p.nome}</b><span className="mini">{p.nome_real && p.nome_real !== p.nome ? `${p.nome_real} · ` : ''}{p.nome_perfil}</span></span>
                </button>
              ) : (
                <label className={`chat-pessoa ${escolhidos.has(p.id) ? 'escolhida' : ''}`}>
                  <input type="checkbox" checked={escolhidos.has(p.id)} onChange={() => alternar(p.id)} />
                  <FotoPresenca estado={p.ativo ? presenca(p.id)?.estado : null}><Avatar nome={p.nome} foto={p.foto} cor={p.cor_perfil} tamanho={34} /></FotoPresenca>
                  <span><b>{p.nome}</b><span className="mini">{p.nome_real && p.nome_real !== p.nome ? `${p.nome_real} · ` : ''}{p.nome_perfil}</span></span>
                </label>
              )}
            </li>
          ))}
          {lista.length === 0 && <li className="chat-vazio-lista">{pessoas.size ? 'Ninguém com esse nome.' : 'Carregando…'}</li>}
        </ul>
        {erro && <div className="erro-caixa" role="alert">{erro}</div>}
        {modo === 'grupo' && (
          <div className="modal-botoes">
            <span className="mini chat-escolhidos">{escolhidos.size} {escolhidos.size === 1 ? 'pessoa escolhida' : 'pessoas escolhidas'} + você</span>
            <button type="button" className="botao botao-vidro" onClick={onFechar} disabled={ocupado}>Cancelar</button>
            <button type="button" className="botao botao-primario" onClick={salvarGrupo} disabled={ocupado}>
              {ocupado && <Loader2 size={16} className="girando" />} {editar ? 'Salvar' : 'Criar grupo'}
            </button>
          </div>
        )}
      </div>
    </div>
  )
}

function JanelaMembros({ conversa, pessoas, euId, onFechar, aoApelidar }: {
  conversa: Conversa; pessoas: Pessoas; euId: number; onFechar: () => void; aoApelidar: (p: PessoaChat) => void
}) {
  useFecharComEsc(onFechar)
  const { presenca } = useConversas()
  const criador = conversa.criada_por ? pessoas.get(conversa.criada_por) : null
  return (
    <div className="modal-fundo" role="dialog" aria-modal="true" aria-labelledby="chat-membros-titulo"
      onMouseDown={(e) => { if (e.target === e.currentTarget) onFechar() }}>
      <div className="modal modal-largo vidro vidro-forte aparecer chat-janela">
        <div className="modal-cabecalho">
          <div>
            <h2 id="chat-membros-titulo">{conversa.nome}</h2>
            <p className="sub">{criador ? `Criado por ${criador.id === euId ? 'você' : criador.nome}. Só quem criou (ou um gestor) muda o nome e as pessoas.` : ''}</p>
          </div>
          <button type="button" className="botao botao-texto botao-icone" onClick={onFechar} aria-label="Fechar" autoFocus><X size={18} /></button>
        </div>
        <ul className="chat-pessoas">
          {conversa.membros.map((id) => {
            const p = pessoas.get(id) ?? ALGUEM
            return (
              <li key={id}><span className="chat-pessoa">
                <FotoPresenca estado={p.ativo ? presenca(p.id)?.estado : null}><Avatar nome={p.nome} foto={p.foto} cor={p.cor_perfil} tamanho={34} /></FotoPresenca>
                <span><b>{p.nome}{id === euId ? ' (você)' : ''}</b>
                  <span className="mini">{p.nome_real && p.nome_real !== p.nome ? `${p.nome_real} · ` : ''}{p.nome_perfil}</span></span>
                {id !== euId && p.id !== 0 && (
                  <button type="button" className="botao botao-fantasma botao-icone botao-mini chat-apelidar" onClick={() => aoApelidar(p)}
                    title={p.apelido ? 'Trocar o apelido' : 'Dar um apelido'} aria-label={`${p.apelido ? 'Trocar o apelido de' : 'Dar um apelido a'} ${p.nome_real ?? p.nome}`}>
                    <Tag size={15} />
                  </button>
                )}
              </span></li>
            )
          })}
        </ul>
      </div>
    </div>
  )
}

/** Apelido de um colega: só quem dá vê, e aparece no lugar do nome nas Conversas dela (migração 044). */
function JanelaApelido({ pessoa, aoFechar, aoSalvar }: { pessoa: PessoaChat; aoFechar: () => void; aoSalvar: () => void }) {
  const [t, setT] = useState(pessoa.apelido ?? '')
  const [ocupado, setOcupado] = useState(false)
  const [erro, setErro] = useState('')
  useFecharComEsc(aoFechar, ocupado)
  const real = pessoa.nome_real ?? pessoa.nome
  const salvar = async (valor: string) => {
    setOcupado(true)
    try {
      await api.post('/chat/apelidos', { usuario_id: pessoa.id, apelido: valor.trim() || null })
      avisar(valor.trim() ? 'Apelido salvo' : 'Apelido removido')
      aoSalvar()
      aoFechar()
    } catch (e) {
      setErro(e instanceof ErroApi ? e.message : 'Não foi possível salvar.')
      setOcupado(false)
    }
  }
  return (
    <div className="modal-fundo" role="dialog" aria-modal="true" aria-labelledby="chat-apelido-titulo"
      onMouseDown={(e) => { if (e.target === e.currentTarget && !ocupado) aoFechar() }}>
      <form className="modal vidro vidro-forte aparecer chat-janela" onSubmit={(e) => { e.preventDefault(); void salvar(t) }}>
        <div className="modal-cabecalho">
          <div>
            <h2 id="chat-apelido-titulo">Apelido</h2>
            <p className="sub">Só você vê. Aparece no lugar de “{real}” nas suas conversas.</p>
          </div>
          <button type="button" className="botao botao-texto botao-icone" onClick={aoFechar} aria-label="Fechar"><X size={18} /></button>
        </div>
        <div className="campo">
          <label htmlFor="chat-apelido">Apelido de {real}</label>
          <input id="chat-apelido" className="entrada" maxLength={40} value={t} placeholder="Ex.: Rafa do Comercial" autoFocus
            onChange={(e) => setT(e.target.value)} />
        </div>
        {erro && <div className="erro-caixa" role="alert">{erro}</div>}
        <div className="modal-botoes">
          {pessoa.apelido && <button type="button" className="botao botao-fantasma chat-apelido-tirar" onClick={() => salvar('')} disabled={ocupado}>Tirar o apelido</button>}
          <button type="button" className="botao botao-vidro" onClick={aoFechar} disabled={ocupado}>Cancelar</button>
          <button className="botao botao-primario" disabled={ocupado || !t.trim()}>Salvar</button>
        </div>
      </form>
    </div>
  )
}

// ---------------------------------------------------------------- utilidades
const urlFotoGrupo = (id: number, versao: string) => `/api/chat/conversas/${id}/foto?v=${encodeURIComponent(versao)}`

function mesclar(lista: Mensagem[], novas: Mensagem[], euId: number): Mensagem[] {
  const porId = new Map(lista.map((m) => [m.id, m]))
  let temporarias = lista.filter((m) => m.enviando)
  for (const m of novas) {
    porId.set(m.id, m)
    // a pergunta automática trouxe a mensagem que ainda estava "enviando": tira a cópia provisória
    if (m.autor_id === euId) {
      const i = temporarias.findIndex((t) => t.texto === m.texto)
      if (i >= 0) { porId.delete(temporarias[i]!.id); temporarias = temporarias.filter((_, k) => k !== i) }
    }
  }
  return [...porId.values()].sort((a, b) => (a.enviando ? Infinity : a.id) - (b.enviando ? Infinity : b.id))
}

function crescer(el: HTMLTextAreaElement) {
  el.style.height = 'auto'
  el.style.height = `${Math.min(el.scrollHeight + 2, 168)}px`
}

function outraPessoa(c: Conversa, pessoas: Pessoas, euId: number): PessoaChat {
  const id = c.membros.find((m) => m !== euId)
  return (id && pessoas.get(id)) || ALGUEM
}

function nomeConversa(c: Conversa, pessoas: Pessoas, euId: number) {
  if (c.tipo === 'direta') return outraPessoa(c, pessoas, euId).nome
  return c.nome ?? 'Toda a equipe'
}

const primeiroNome = (n: string) => n.split(/\s+/)[0] ?? n
const normalizar = (t: string) => t.normalize('NFD').replace(/\p{Diacritic}/gu, '').toLowerCase()
const hora = (iso: string) => new Date(iso).toLocaleTimeString('pt-BR', { hour: '2-digit', minute: '2-digit' })
const dataHoraCompleta = (iso: string) => new Date(iso).toLocaleString('pt-BR', { dateStyle: 'long', timeStyle: 'short' })

function diasAtras(iso: string) {
  const d = new Date(iso)
  const hoje = new Date()
  const a = new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime()
  const b = new Date(hoje.getFullYear(), hoje.getMonth(), hoje.getDate()).getTime()
  return Math.round((b - a) / 86_400_000)
}

/** Na lista: 10:42 (hoje), Ontem, seg (nesta semana) ou 24/11. */
function horaCurta(iso: string) {
  const n = diasAtras(iso)
  if (n <= 0) return hora(iso)
  if (n === 1) return 'Ontem'
  if (n < 7) return DIAS_SEMANA[new Date(iso).getDay()]!
  return new Date(iso).toLocaleDateString('pt-BR', { day: '2-digit', month: '2-digit' })
}

/** Separador na conversa: Hoje, Ontem, segunda-feira, 24 de novembro. */
function nomeDia(iso: string) {
  const n = diasAtras(iso)
  if (n <= 0) return 'Hoje'
  if (n === 1) return 'Ontem'
  const d = new Date(iso)
  return d.toLocaleDateString('pt-BR', { weekday: 'long', day: 'numeric', month: 'long', ...(d.getFullYear() !== new Date().getFullYear() ? { year: 'numeric' } : {}) })
}

const URL_RE = /(https?:\/\/[^\s<]+[^\s<.,;:!?)\]'"])/g

/** Endereços viram links. Link do próprio Kairos (ex.: ficha de um cliente) abre aqui mesmo, sem nova aba. */
function comLinks(texto: string): ReactNode {
  const partes = texto.split(URL_RE)
  if (partes.length === 1) return texto
  return partes.map((p, i) => {
    if (i % 2 === 0) return p
    let u: URL | null = null
    try { u = new URL(p) } catch { return p }
    if (u.origin === window.location.origin) return <Link key={i} to={`${u.pathname}${u.search}${u.hash}`}>{p}</Link>
    return <a key={i} href={u.href} target="_blank" rel="noopener noreferrer">{p}</a>
  })
}

