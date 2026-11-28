/**
 * Conversas: anexar (documento, fotos e vídeos, câmera, áudio, enquete), gravar mensagem de voz e mostrar
 * cada tipo de mensagem (foto, vídeo, voz, áudio, documento, enquete). Visual em estilos/conversas.css (chat-).
 *
 * - Fotos são reduzidas NO APARELHO antes de enviar (até 1600 px, JPEG): ~300 KB em vez de 4 MB.
 * - Limites (o servidor confere de novo): foto 5 MB, vídeo 16 MB, áudio/voz/documento 10 MB.
 * - Voz: gravada com o microfone (MP4/AAC no iPhone e onde der; WEBM/Opus no resto).
 */
import {
  BarChart3, Camera, Check, Download, FileText, Headphones, Image as IconeImagem, Loader2, Paperclip, Pause, Play,
  Plus, Trash2, X,
} from 'lucide-react'
import { useCallback, useEffect, useRef, useState, type CSSProperties } from 'react'
import type { ArquivoMsg, CategoriaArquivo, EnqueteMsg, Mensagem, PessoaChat } from '../conversas'
import { useFecharComEsc } from '../ganchos'
import { Avatar } from './Avatar'

export type ModoAnexo = 'documento' | 'midia' | 'camera' | 'audio' | 'enquete'
export const LIMITE_MB: Record<CategoriaArquivo, number> = { imagem: 5, video: 16, audio: 10, voz: 10, documento: 10 }
export const ACEITA_DOCUMENTO = '.pdf,.doc,.docx,.xls,.xlsx,.ppt,.pptx,.odt,.ods,.zip,.txt,.csv,.dwg,.dxf,.step,.stp,.png,.jpg,.jpeg,.gif,.webp,.heic'
export const urlArquivo = (id: number, baixar = false) => `/api/chat/arquivos/${id}${baixar ? '?baixar=true' : ''}`
export const toqueNaTela = () => window.matchMedia('(pointer: coarse)').matches

export function tamanhoLegivel(b: number) {
  return b < 1048576 ? `${Math.max(1, Math.round(b / 1024))} KB` : `${(b / 1048576).toLocaleString('pt-BR', { maximumFractionDigits: 1 })} MB`
}
export function duracaoLegivel(ms: number | null | undefined) {
  const s = Math.max(0, Math.round((ms ?? 0) / 1000))
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`
}

/** Uma linha que descreve a mensagem (lista de conversas): "Foto", "Mensagem de voz (0:12)", "Enquete: ..." */
export function resumoMensagem(m: Mensagem): string {
  if (m.tipo === 'enquete') return `Enquete: ${m.enquete?.pergunta ?? ''}`
  if (m.tipo === 'arquivo' && m.arquivo) {
    const a = m.arquivo
    const base = a.categoria === 'imagem' ? 'Foto' : a.categoria === 'video' ? 'Vídeo'
      : a.categoria === 'voz' ? `Mensagem de voz (${duracaoLegivel(a.duracao_ms)})` : a.nome
    return m.texto ? `${base}: ${m.texto}` : base
  }
  return m.texto ?? ''
}

// ---------------------------------------------------------------- menu de anexar
const ITENS: { modo: ModoAnexo; nome: string; icone: typeof FileText; cor: string }[] = [
  { modo: 'documento', nome: 'Documento', icone: FileText, cor: 'roxo' },
  { modo: 'midia', nome: 'Fotos e vídeos', icone: IconeImagem, cor: 'azul' },
  { modo: 'camera', nome: 'Câmera', icone: Camera, cor: 'rosa' },
  { modo: 'audio', nome: 'Áudio', icone: Headphones, cor: 'laranja' },
  { modo: 'enquete', nome: 'Enquete', icone: BarChart3, cor: 'amarelo' },
]

export function MenuAnexar({ aoEscolher }: { aoEscolher: (m: ModoAnexo) => void }) {
  const [aberto, setAberto] = useState(false)
  const caixa = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (!aberto) return
    caixa.current?.querySelector<HTMLElement>('[role="menuitem"]')?.focus()
    const esc = (e: KeyboardEvent) => { if (e.key === 'Escape') setAberto(false) }
    window.addEventListener('keydown', esc)
    return () => window.removeEventListener('keydown', esc)
  }, [aberto])
  const mover = (e: React.KeyboardEvent) => {
    if (e.key !== 'ArrowDown' && e.key !== 'ArrowUp') return
    e.preventDefault()
    const itens = [...(caixa.current?.querySelectorAll<HTMLElement>('[role="menuitem"]') ?? [])]
    const i = itens.indexOf(document.activeElement as HTMLElement)
    itens[(i + (e.key === 'ArrowDown' ? 1 : -1) + itens.length) % itens.length]?.focus()
  }
  return (
    <div className="chat-anexar">
      <button type="button" className={`botao botao-fantasma botao-icone chat-anexar-botao ${aberto ? 'aberto' : ''}`}
        aria-label="Anexar" title="Anexar" aria-haspopup="menu" aria-expanded={aberto} onClick={() => setAberto(!aberto)}>
        <Paperclip size={19} />
      </button>
      {aberto && (
        <>
          <div className="chat-anexar-fundo" onClick={() => setAberto(false)} />
          <div ref={caixa} className="chat-anexar-menu" role="menu" aria-label="Anexar" onKeyDown={mover}>
            {ITENS.map((i) => (
              <button key={i.modo} type="button" role="menuitem" onClick={() => { setAberto(false); aoEscolher(i.modo) }}>
                <span className={`chat-anexar-icone ${i.cor}`} aria-hidden="true"><i.icone size={17} /></span>
                {i.nome}
              </button>
            ))}
          </div>
        </>
      )}
    </div>
  )
}

// ---------------------------------------------------------------- preparar o arquivo escolhido
export interface Preparado {
  chave: string
  blob: Blob
  nome: string
  categoria: CategoriaArquivo
  largura?: number
  altura?: number
  duracao?: number
  previa?: string   // endereço temporário (blob:) para mostrar antes de enviar
}

let seq = 0
const novaChave = () => `${Date.now()}-${++seq}`

function conferir(p: Preparado): Preparado {
  const max = LIMITE_MB[p.categoria]
  if (p.blob.size > max * 1048576) {
    throw new Error(`"${p.nome}" é grande demais (máximo ${max} MB${p.categoria === 'video' ? '; grave um vídeo mais curto' : ''}).`)
  }
  return p
}

async function reduzirFoto(f: Blob) {
  const bmp = await createImageBitmap(f, { imageOrientation: 'from-image' })
  const escala = Math.min(1, 1600 / Math.max(bmp.width, bmp.height))
  const w = Math.max(1, Math.round(bmp.width * escala))
  const h = Math.max(1, Math.round(bmp.height * escala))
  const c = document.createElement('canvas')
  c.width = w
  c.height = h
  const ctx = c.getContext('2d')
  if (!ctx) throw new Error('canvas')
  ctx.fillStyle = '#fff'   // PNG transparente vira fundo branco (JPEG não tem transparência)
  ctx.fillRect(0, 0, w, h)
  ctx.drawImage(bmp, 0, 0, w, h)
  bmp.close()
  const blob = await new Promise<Blob>((ok, falha) => c.toBlob((b) => (b ? ok(b) : falha(new Error('foto'))), 'image/jpeg', 0.82))
  return { blob, largura: w, altura: h }
}

function metadados(f: Blob, tipo: 'audio' | 'video'): Promise<{ largura?: number; altura?: number; duracao?: number }> {
  return new Promise((ok) => {
    const el = document.createElement(tipo)
    const url = URL.createObjectURL(f)
    const fim = (r: { largura?: number; altura?: number; duracao?: number }) => { clearTimeout(t); URL.revokeObjectURL(url); ok(r) }
    const t = window.setTimeout(() => fim({}), 4000)
    el.preload = 'metadata'
    el.onloadedmetadata = () => {
      const v = el as HTMLVideoElement
      fim({
        duracao: Number.isFinite(el.duration) ? Math.round(el.duration * 1000) : undefined,
        largura: tipo === 'video' ? v.videoWidth || undefined : undefined,
        altura: tipo === 'video' ? v.videoHeight || undefined : undefined,
      })
    }
    el.onerror = () => fim({})
    el.src = url
  })
}

const semExtensao = (n: string) => n.replace(/\.[^.]+$/, '') || 'foto'

/** Prepara o arquivo para enviar: foto reduzida, medidas e duração. Erro = mensagem pronta para mostrar. */
export async function preparar(f: File, modo: 'documento' | 'midia' | 'audio'): Promise<Preparado> {
  const chave = novaChave()
  if (modo === 'documento') return conferir({ chave, blob: f, nome: f.name, categoria: 'documento' })
  if (modo === 'audio' || f.type.startsWith('audio/')) {
    const m = await metadados(f, 'audio')
    return conferir({ chave, blob: f, nome: f.name, categoria: 'audio', duracao: m.duracao })
  }
  if (f.type.startsWith('video/')) {
    const m = await metadados(f, 'video')
    return conferir({ chave, blob: f, nome: f.name, categoria: 'video', ...m, previa: URL.createObjectURL(f) })
  }
  if (f.type === 'image/gif') {
    const b = await createImageBitmap(f).catch(() => null)
    const p = { chave, blob: f, nome: f.name, categoria: 'imagem' as const, largura: b?.width, altura: b?.height, previa: URL.createObjectURL(f) }
    b?.close()
    return conferir(p)
  }
  try {
    const r = await reduzirFoto(f)
    return conferir({ chave, blob: r.blob, nome: `${semExtensao(f.name)}.jpg`, categoria: 'imagem', largura: r.largura,
      altura: r.altura, previa: URL.createObjectURL(r.blob) })
  } catch (e) {
    if (e instanceof Error && e.message.includes('grande demais')) throw e
    // o navegador não abre esta imagem (ex.: HEIC no Chrome): vai como documento, do jeito que está
    return conferir({ chave, blob: f, nome: f.name, categoria: 'documento' })
  }
}

// ---------------------------------------------------------------- janela: prévia antes de enviar
export function JanelaEnviar({ itens, nome, aoCancelar, aoEnviar }: {
  itens: Preparado[]; nome: string; aoCancelar: () => void; aoEnviar: (legenda: string) => void
}) {
  const [legenda, setLegenda] = useState('')
  useFecharComEsc(aoCancelar)
  const enviar = () => aoEnviar(legenda.trim())
  return (
    <div className="modal-fundo" role="dialog" aria-modal="true" aria-labelledby="chat-enviar-titulo"
      onMouseDown={(e) => { if (e.target === e.currentTarget) aoCancelar() }}>
      <div className="modal modal-largo vidro vidro-forte aparecer chat-janela">
        <div className="modal-cabecalho">
          <div>
            <h2 id="chat-enviar-titulo">Enviar para {nome}</h2>
            <p className="sub">{itens.length === 1 ? '1 arquivo' : `${itens.length} arquivos`}</p>
          </div>
          <button type="button" className="botao botao-texto botao-icone" onClick={aoCancelar} aria-label="Cancelar"><X size={18} /></button>
        </div>
        <ul className={`chat-previas ${itens.length === 1 ? 'uma' : ''}`}>
          {itens.map((p) => (
            <li key={p.chave}>
              {p.categoria === 'imagem' && p.previa ? <img src={p.previa} alt={p.nome} />
                : p.categoria === 'video' && p.previa ? <video src={p.previa} controls playsInline muted />
                  : (
                    <span className="chat-previa-arquivo">
                      {p.categoria === 'audio' ? <Headphones size={22} aria-hidden="true" /> : <FileText size={22} aria-hidden="true" />}
                      <span><b>{p.nome}</b><span className="mini">{tamanhoLegivel(p.blob.size)}{p.duracao ? ` · ${duracaoLegivel(p.duracao)}` : ''}</span></span>
                    </span>
                  )}
            </li>
          ))}
        </ul>
        <div className="campo">
          <label htmlFor="chat-legenda">Legenda <span className="mini">(opcional{itens.length > 1 ? ', vai no primeiro' : ''})</span></label>
          <textarea id="chat-legenda" className="entrada area" rows={2} maxLength={4000} value={legenda} autoFocus={!toqueNaTela()}
            onChange={(e) => setLegenda(e.target.value)}
            onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing && !toqueNaTela()) { e.preventDefault(); enviar() } }} />
        </div>
        <div className="modal-botoes">
          <button type="button" className="botao botao-vidro" onClick={aoCancelar}>Cancelar</button>
          <button type="button" className="botao botao-primario" onClick={enviar}>Enviar</button>
        </div>
      </div>
    </div>
  )
}

// ---------------------------------------------------------------- câmera do computador
/** No celular, "Câmera" abre a câmera do próprio aparelho; no computador, a webcam aqui. */
export function CameraComputador({ aoFoto, aoFechar }: { aoFoto: (f: File) => void; aoFechar: () => void }) {
  const video = useRef<HTMLVideoElement>(null)
  const [erro, setErro] = useState('')
  const [pronta, setPronta] = useState(false)
  useFecharComEsc(aoFechar)
  useEffect(() => {
    let fluxo: MediaStream | null = null
    let vivo = true
    navigator.mediaDevices?.getUserMedia({ video: { facingMode: 'user' }, audio: false })
      .then((s) => {
        if (!vivo) { s.getTracks().forEach((t) => t.stop()); return }
        fluxo = s
        if (video.current) { video.current.srcObject = s; void video.current.play().then(() => setPronta(true)) }
      })
      .catch(() => setErro('Não foi possível usar a câmera. Confira se o navegador tem permissão para a câmera.'))
    return () => { vivo = false; fluxo?.getTracks().forEach((t) => t.stop()) }
  }, [])
  const tirar = () => {
    const v = video.current
    if (!v || !v.videoWidth) return
    const c = document.createElement('canvas')
    c.width = v.videoWidth
    c.height = v.videoHeight
    c.getContext('2d')?.drawImage(v, 0, 0)
    c.toBlob((b) => { if (b) aoFoto(new File([b], 'foto.jpg', { type: 'image/jpeg' })) }, 'image/jpeg', 0.9)
  }
  return (
    <div className="modal-fundo" role="dialog" aria-modal="true" aria-label="Câmera"
      onMouseDown={(e) => { if (e.target === e.currentTarget) aoFechar() }}>
      <div className="modal modal-largo vidro vidro-forte aparecer chat-janela">
        <div className="modal-cabecalho">
          <h2>Câmera</h2>
          <button type="button" className="botao botao-texto botao-icone" onClick={aoFechar} aria-label="Fechar"><X size={18} /></button>
        </div>
        {erro ? <div className="erro-caixa" role="alert">{erro}</div> : <video ref={video} className="chat-camera" playsInline muted />}
        <div className="modal-botoes">
          <button type="button" className="botao botao-vidro" onClick={aoFechar}>Cancelar</button>
          <button type="button" className="botao botao-primario" onClick={tirar} disabled={!pronta}><Camera size={16} /> Tirar foto</button>
        </div>
      </div>
    </div>
  )
}

// ---------------------------------------------------------------- gravar mensagem de voz
const FORMATOS_VOZ = ['audio/mp4;codecs=mp4a.40.2', 'audio/mp4', 'audio/webm;codecs=opus', 'audio/webm', 'audio/ogg;codecs=opus']
const MAX_VOZ_MS = 15 * 60_000

export interface Gravacao { blob: Blob; ext: string; duracao: number }

export function useGravador() {
  const [gravando, setGravando] = useState(false)
  const [ms, setMs] = useState(0)
  const rec = useRef<MediaRecorder | null>(null)
  const partes = useRef<Blob[]>([])
  const inicio = useRef(0)
  const relogio = useRef<number | undefined>(undefined)

  const limpar = useCallback(() => {
    window.clearInterval(relogio.current)
    rec.current?.stream.getTracks().forEach((t) => t.stop())
    rec.current = null
    setGravando(false)
    setMs(0)
  }, [])

  const terminar = useCallback((): Promise<Gravacao | null> => new Promise((ok) => {
    const r = rec.current
    if (!r) { ok(null); return }
    const duracao = Date.now() - inicio.current
    r.onstop = () => {
      const tipo = r.mimeType || partes.current[0]?.type || 'audio/webm'
      const blob = new Blob(partes.current, { type: tipo })
      limpar()
      ok(blob.size ? { blob, duracao, ext: tipo.includes('mp4') ? 'm4a' : tipo.includes('ogg') ? 'ogg' : 'webm' } : null)
    }
    r.stop()
  }), [limpar])

  const cancelar = useCallback(() => {
    const r = rec.current
    if (r) { r.onstop = null; if (r.state !== 'inactive') r.stop() }
    limpar()
  }, [limpar])

  const iniciar = useCallback(async () => {
    if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === 'undefined') {
      throw new Error('Este navegador não grava áudio. Atualize o navegador ou use o celular.')
    }
    let fluxo: MediaStream
    try {
      fluxo = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } })
    } catch {
      throw new Error('Sem acesso ao microfone. Permita o microfone para o Kairos nas configurações do navegador.')
    }
    const tipo = FORMATOS_VOZ.find((t) => MediaRecorder.isTypeSupported(t))
    const r = new MediaRecorder(fluxo, { ...(tipo ? { mimeType: tipo } : {}), audioBitsPerSecond: 32000 })
    partes.current = []
    r.ondataavailable = (e) => { if (e.data.size) partes.current.push(e.data) }
    r.start(250)
    rec.current = r
    inicio.current = Date.now()
    setGravando(true)
    setMs(0)
    relogio.current = window.setInterval(() => setMs(Date.now() - inicio.current), 200)
  }, [])

  useEffect(() => () => cancelar(), [cancelar])
  return { gravando, ms, iniciar, terminar, cancelar, max: MAX_VOZ_MS }
}

// ---------------------------------------------------------------- conteúdo das mensagens
function caber(w: number | null, h: number | null, maxW: number, maxH: number) {
  if (!w || !h) return { w: maxW, h: Math.round(maxW * 0.75) }
  const s = Math.min(maxW / w, maxH / h, 1)
  return { w: Math.max(80, Math.round(w * s)), h: Math.max(60, Math.round(h * s)) }
}

export function ConteudoArquivo({ a, aoAbrirFoto }: { a: ArquivoMsg; aoAbrirFoto: (a: ArquivoMsg) => void }) {
  if (a.categoria === 'imagem') {
    const t = caber(a.largura, a.altura, 300, 340)
    return (
      <button type="button" className="chat-midia" onClick={() => aoAbrirFoto(a)} aria-label="Abrir a foto" style={{ aspectRatio: `${t.w} / ${t.h}`, width: t.w }}>
        <img src={urlArquivo(a.id)} width={t.w} height={t.h} loading="lazy" alt="Foto" />
      </button>
    )
  }
  if (a.categoria === 'video') {
    const t = caber(a.largura, a.altura, 300, 340)
    return <video className="chat-midia-video" src={urlArquivo(a.id)} controls playsInline preload="metadata" width={t.w} height={t.h}
      style={{ aspectRatio: `${t.w} / ${t.h}` }} />
  }
  if (a.categoria === 'voz' || a.categoria === 'audio') {
    return (
      <div className="chat-audio-caixa">
        {a.categoria === 'audio' && <span className="chat-audio-nome"><Headphones size={14} aria-hidden="true" /> {a.nome}</span>}
        <PlayerAudio src={urlArquivo(a.id)} duracao={a.duracao_ms} rotulo={a.categoria === 'voz' ? 'Mensagem de voz' : a.nome} />
      </div>
    )
  }
  const ext = (a.nome.split('.').pop() ?? '').toUpperCase()
  const pdf = a.tipo === 'application/pdf'
  return (
    <a className="chat-doc" href={urlArquivo(a.id, !pdf)} target={pdf ? '_blank' : undefined} rel="noopener noreferrer"
      title={pdf ? 'Abrir' : 'Baixar'}>
      <span className="chat-doc-icone" aria-hidden="true"><FileText size={20} /></span>
      <span className="chat-doc-texto"><b>{a.nome}</b><span className="mini">{ext} · {tamanhoLegivel(a.tamanho)}</span></span>
      <Download size={16} aria-hidden="true" className="chat-doc-baixar" />
    </a>
  )
}

export function PlayerAudio({ src, duracao, rotulo }: { src: string; duracao: number | null; rotulo: string }) {
  const audio = useRef<HTMLAudioElement>(null)
  const [tocando, setTocando] = useState(false)
  const [pos, setPos] = useState(0)
  const [total, setTotal] = useState((duracao ?? 0) / 1000)
  const [carregando, setCarregando] = useState(false)
  const alternar = () => {
    const a = audio.current
    if (!a) return
    if (a.paused) {
      document.querySelectorAll<HTMLAudioElement>('audio.chat-audio-elemento').forEach((o) => { if (o !== a) o.pause() })   // um de cada vez
      setCarregando(true)
      void a.play().catch(() => setCarregando(false))
    } else a.pause()
  }
  const p = total > 0 ? Math.min(1, pos / total) : 0
  return (
    <div className="chat-audio">
      <button type="button" className="chat-audio-tocar" onClick={alternar} aria-label={tocando ? `Pausar ${rotulo}` : `Ouvir ${rotulo}`}>
        {carregando && !tocando ? <Loader2 size={16} className="girando" /> : tocando ? <Pause size={16} /> : <Play size={16} />}
      </button>
      <input type="range" className="chat-audio-barra" min={0} max={total || 1} step={0.1} value={pos} aria-label="Posição do áudio"
        style={{ '--p': `${p * 100}%` } as CSSProperties}
        onChange={(e) => { const v = Number(e.target.value); setPos(v); if (audio.current) audio.current.currentTime = v }} />
      <span className="chat-audio-tempo">{duracaoLegivel((tocando || pos > 0 ? pos : total) * 1000)}</span>
      <audio ref={audio} className="chat-audio-elemento" src={src} preload="none"
        onPlaying={() => { setTocando(true); setCarregando(false) }} onPause={() => setTocando(false)}
        onEnded={() => { setTocando(false); setPos(0) }} onTimeUpdate={(e) => setPos(e.currentTarget.currentTime)}
        onLoadedMetadata={(e) => { if (Number.isFinite(e.currentTarget.duration)) setTotal(e.currentTarget.duration) }} />
    </div>
  )
}

/** Foto em tela cheia, com Baixar. */
export function Visualizador({ a, aoFechar }: { a: ArquivoMsg; aoFechar: () => void }) {
  useFecharComEsc(aoFechar)
  return (
    <div className="chat-visualizador" role="dialog" aria-modal="true" aria-label="Foto" onClick={aoFechar}>
      <div className="chat-visualizador-topo" onClick={(e) => e.stopPropagation()}>
        <a className="botao botao-fantasma" href={urlArquivo(a.id, true)}><Download size={16} /> Baixar</a>
        <button type="button" className="botao botao-fantasma botao-icone" onClick={aoFechar} aria-label="Fechar" autoFocus><X size={20} /></button>
      </div>
      <img src={urlArquivo(a.id)} alt="Foto" onClick={(e) => e.stopPropagation()} />
    </div>
  )
}

// ---------------------------------------------------------------- enquete
type Pessoas = Map<number, PessoaChat>

export function ConteudoEnquete({ e, euId, pessoas, aoVotar }: {
  e: EnqueteMsg; euId: number; pessoas: Pessoas; aoVotar: (opcoes: number[]) => void
}) {
  const [verVotos, setVerVotos] = useState(false)
  const meus = e.votos.filter((v) => v.usuario_id === euId).map((v) => v.opcao)
  const porOpcao = e.opcoes.map((_, i) => e.votos.filter((v) => v.opcao === i))
  const maior = Math.max(1, ...porOpcao.map((l) => l.length))
  const votantes = new Set(e.votos.map((v) => v.usuario_id)).size
  const clicar = (i: number) => {
    const marcada = meus.includes(i)
    aoVotar(e.multipla ? (marcada ? meus.filter((x) => x !== i) : [...meus, i]) : (marcada ? [] : [i]))
  }
  return (
    <div className="chat-enquete">
      <b className="chat-enquete-pergunta">{e.pergunta}</b>
      <span className="chat-enquete-dica">{e.multipla ? 'Selecione uma ou mais opções' : 'Selecione uma opção'}</span>
      <ul role="group" aria-label={e.pergunta}>
        {e.opcoes.map((o, i) => {
          const marcada = meus.includes(i)
          return (
            <li key={i}>
              <button type="button" role={e.multipla ? 'checkbox' : 'radio'} aria-checked={marcada}
                className={`chat-enquete-opcao ${marcada ? 'marcada' : ''} ${e.multipla ? 'quadrada' : ''}`} onClick={() => clicar(i)}>
                <span className="chat-enquete-linha">
                  <span className="chat-enquete-marca" aria-hidden="true">{marcada && <Check size={12} strokeWidth={3} />}</span>
                  <span className="chat-enquete-texto">{o}</span>
                  <span className="chat-enquete-quem" aria-hidden="true">
                    {porOpcao[i]!.slice(0, 3).map((v) => {
                      const p = pessoas.get(v.usuario_id)
                      return <Avatar key={v.usuario_id} nome={p?.nome ?? '?'} foto={p?.foto} cor={p?.cor_perfil} tamanho={18} />
                    })}
                  </span>
                  <span className="chat-enquete-n">{porOpcao[i]!.length}</span>
                </span>
                <span className="chat-enquete-barra" aria-hidden="true"><span style={{ width: `${(porOpcao[i]!.length / maior) * 100}%` }} /></span>
              </button>
            </li>
          )
        })}
      </ul>
      <button type="button" className="chat-enquete-ver" onClick={() => setVerVotos(true)} disabled={!votantes}>
        {votantes ? `Ver votos (${votantes} ${votantes === 1 ? 'pessoa' : 'pessoas'})` : 'Ninguém votou ainda'}
      </button>
      {verVotos && <JanelaVotos e={e} pessoas={pessoas} euId={euId} aoFechar={() => setVerVotos(false)} />}
    </div>
  )
}

function JanelaVotos({ e, pessoas, euId, aoFechar }: { e: EnqueteMsg; pessoas: Pessoas; euId: number; aoFechar: () => void }) {
  useFecharComEsc(aoFechar)
  return (
    <div className="modal-fundo" role="dialog" aria-modal="true" aria-labelledby="chat-votos-titulo"
      onMouseDown={(ev) => { if (ev.target === ev.currentTarget) aoFechar() }}>
      <div className="modal modal-largo vidro vidro-forte aparecer chat-janela">
        <div className="modal-cabecalho">
          <div><h2 id="chat-votos-titulo">Votos</h2><p className="sub">{e.pergunta}</p></div>
          <button type="button" className="botao botao-texto botao-icone" onClick={aoFechar} aria-label="Fechar" autoFocus><X size={18} /></button>
        </div>
        <div className="chat-votos">
          {e.opcoes.map((o, i) => {
            const quem = e.votos.filter((v) => v.opcao === i)
            return (
              <section key={i}>
                <h3><span>{o}</span><span className="mini">{quem.length} {quem.length === 1 ? 'voto' : 'votos'}</span></h3>
                {quem.length ? (
                  <ul className="chat-pessoas">
                    {quem.map((v) => {
                      const p = pessoas.get(v.usuario_id)
                      return (
                        <li key={v.usuario_id}><span className="chat-pessoa">
                          <Avatar nome={p?.nome ?? '?'} foto={p?.foto} cor={p?.cor_perfil} tamanho={28} />
                          <span><b>{v.usuario_id === euId ? 'Você' : p?.nome ?? 'Alguém'}</b></span>
                        </span></li>
                      )
                    })}
                  </ul>
                ) : <p className="mini">Ninguém</p>}
              </section>
            )
          })}
        </div>
      </div>
    </div>
  )
}

export function JanelaEnquete({ aoCriar, aoFechar }: {
  aoCriar: (pergunta: string, opcoes: string[], multipla: boolean) => Promise<void>; aoFechar: () => void
}) {
  const [pergunta, setPergunta] = useState('')
  const [opcoes, setOpcoes] = useState(['', ''])
  const [multipla, setMultipla] = useState(false)
  const [erro, setErro] = useState('')
  const [ocupado, setOcupado] = useState(false)
  useFecharComEsc(aoFechar, ocupado)
  const validas = opcoes.map((o) => o.trim()).filter(Boolean)
  const mudar = (i: number, v: string) => setOpcoes((l) => {
    const n = l.map((x, k) => (k === i ? v : x))
    if (i === n.length - 1 && v.trim() && n.length < 12) n.push('')   // escreveu na última: aparece mais uma
    return n
  })
  const criar = async () => {
    if (!pergunta.trim()) { setErro('Escreva a pergunta.'); return }
    if (new Set(validas).size < 2) { setErro('Escreva pelo menos 2 opções diferentes.'); return }
    setOcupado(true)
    setErro('')
    try {
      await aoCriar(pergunta.trim(), validas, multipla)
    } catch (e) {
      setErro(e instanceof Error ? e.message : 'Não foi possível criar a enquete.')
      setOcupado(false)
    }
  }
  return (
    <div className="modal-fundo" role="dialog" aria-modal="true" aria-labelledby="chat-enquete-titulo"
      onMouseDown={(e) => { if (e.target === e.currentTarget && !ocupado) aoFechar() }}>
      <div className="modal modal-largo vidro vidro-forte aparecer chat-janela">
        <div className="modal-cabecalho">
          <h2 id="chat-enquete-titulo">Criar enquete</h2>
          <button type="button" className="botao botao-texto botao-icone" onClick={aoFechar} aria-label="Fechar"><X size={18} /></button>
        </div>
        <div className="campo">
          <label htmlFor="chat-enquete-pergunta">Pergunta</label>
          <input id="chat-enquete-pergunta" className="entrada" maxLength={200} value={pergunta} placeholder="Faça uma pergunta"
            onChange={(e) => setPergunta(e.target.value)} autoFocus />
        </div>
        <div className="campo">
          <span className="chat-enquete-rotulo">Opções</span>
          <ol className="chat-enquete-opcoes-editar">
            {opcoes.map((o, i) => (
              <li key={i}>
                <input className="entrada" maxLength={100} value={o} placeholder={i < 2 ? `Opção ${i + 1}` : '+ Adicionar opção'}
                  aria-label={`Opção ${i + 1}`} onChange={(e) => mudar(i, e.target.value)} />
                {opcoes.length > 2 && (
                  <button type="button" className="botao botao-fantasma botao-icone" aria-label={`Tirar a opção ${i + 1}`}
                    onClick={() => setOpcoes((l) => l.filter((_, k) => k !== i))}><Trash2 size={15} /></button>
                )}
              </li>
            ))}
          </ol>
          {opcoes.length < 12 && opcoes.at(-1)?.trim() !== '' && (
            <button type="button" className="botao botao-texto botao-mini chat-enquete-mais" onClick={() => setOpcoes((l) => [...l, ''])}>
              <Plus size={14} /> Adicionar opção
            </button>
          )}
        </div>
        <button type="button" role="switch" aria-checked={multipla} className="config-chave" onClick={() => setMultipla(!multipla)}>
          <span className="config-opcao-texto"><b>Permitir várias respostas</b><span className="mini">Cada pessoa pode marcar mais de uma opção.</span></span>
          <span className="config-interruptor" aria-hidden="true"><span /></span>
        </button>
        {erro && <div className="erro-caixa" role="alert">{erro}</div>}
        <div className="modal-botoes">
          <button type="button" className="botao botao-vidro" onClick={aoFechar} disabled={ocupado}>Cancelar</button>
          <button type="button" className="botao botao-primario" onClick={criar} disabled={ocupado}>
            {ocupado && <Loader2 size={16} className="girando" />} Enviar enquete
          </button>
        </div>
      </div>
    </div>
  )
}

