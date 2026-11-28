/**
 * Conversas (chat interno): o que o site pergunta sozinho ao servidor.
 *
 * Uma pergunta só (/chat/novidades) serve o menu (quantas não lidas), o aviso de mensagem nova e, com uma
 * conversa aberta na tela, as mensagens novas dela. Ritmo: a cada 3 s na tela de Conversas, 15 s nas outras e
 * 30 s com a aba escondida (o navegador ainda segura mais). Essas perguntas NÃO contam como uso da sessão
 * (a regra de 1 hora parado continua valendo) — o servidor confere a sessão sem renovar.
 */
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { api, ErroApi } from './api'
import type { EstadoPresenca } from './componentes/Presenca'
import { sincronizarPush } from './push'

export interface PessoaChat {
  id: number
  nome: string          // na tela: o apelido que a pessoa deu (se deu); senão, o nome
  nome_real?: string    // o nome de verdade (cadastro)
  apelido?: string | null   // migração 044: só quem deu vê
  ativo: boolean
  eu: boolean
  nome_perfil: string | null
  cor_perfil: string | null
  foto: string | null
}

export type CategoriaArquivo = 'imagem' | 'video' | 'audio' | 'voz' | 'documento'

export interface ArquivoMsg {
  id: number
  categoria: CategoriaArquivo
  nome: string
  tipo: string
  tamanho: number
  largura: number | null
  altura: number | null
  duracao_ms: number | null
}

export interface EnqueteMsg {
  pergunta: string
  opcoes: string[]
  multipla: boolean
  votos: { usuario_id: number; opcao: number }[]
}

export interface Mensagem {
  id: number
  conversa_id: number
  autor_id: number
  texto: string | null
  em: string
  editada: boolean
  apagada: boolean
  sistema: boolean
  tipo?: 'texto' | 'arquivo' | 'enquete'   // sem tipo = texto (servidor antes da migração 041)
  arquivo?: ArquivoMsg
  enquete?: EnqueteMsg
  enviando?: boolean   // só na tela: ainda indo para o servidor
}

export interface Conversa {
  id: number
  tipo: 'equipe' | 'direta' | 'grupo'
  nome: string | null
  criada_por: number | null
  ultima_em: string
  membros: number[]
  pode_editar: boolean
  foto_em?: string | null   // migração 044: versão da foto do grupo (null = sem foto)
  silenciada: boolean
  lida_ate: number
  nao_lidas: number
  ultima: Mensagem | null
}

export interface Lida { usuario_id: number; lida_ate: number }

export interface AvisoMensagem {
  id: number
  conversa_id: number
  autor: string
  texto: string
  sistema: boolean
  grupo: string | null
}

export interface Aberta {
  saiu?: boolean
  conversa_id?: number
  mensagens?: Mensagem[]
  alteradas?: Mensagem[]
  lidas?: Lida[]
}

interface Novidades {
  disponivel?: boolean
  nao_lidas: number
  conversas: number
  ultima: number
  agora?: string
  aviso?: AvisoMensagem | null
  aberta?: Aberta
  presenca?: { estados: Record<string, EstadoPresenca>; vistos: Record<string, string> }   // migração 043
}

export interface Presenca { estado: EstadoPresenca; visto: string | null }

/** A conversa que está na tela: o que perguntar e para quem entregar a resposta. */
export interface Ouvinte {
  conversa: number
  depois: () => number
  desde: () => string | null
  receber: (a: Aberta, agora: string | null) => void
}

interface Ctx {
  disponivel: boolean
  naoLidas: number
  ultima: number
  aviso: AvisoMensagem | null
  fecharAviso: () => void
  ouvir: (o: Ouvinte | null) => void
  perguntarJa: () => void
  presenca: (usuario: number) => Presenca | null
}

const Contexto = createContext<Ctx | null>(null)
const NA_TELA_MS = 3000
const FORA_MS = 15000
const ESCONDIDA_MS = 30000

export function ProvedorConversas({ children }: { children: ReactNode }) {
  const local = useLocation()
  const navegar = useNavigate()
  const naTela = local.pathname.startsWith('/conversas')
  const [estado, setEstado] = useState({ disponivel: true, naoLidas: 0, ultima: 0 })
  const [aviso, setAviso] = useState<AvisoMensagem | null>(null)
  const [presencas, setPresencas] = useState<NonNullable<Novidades['presenca']> | null>(null)
  const ouvinte = useRef<Ouvinte | null>(null)
  const ultimoAviso = useRef<number | null>(null)   // null = primeira resposta (não avisa o que já estava lá)
  const timer = useRef<number | undefined>(undefined)
  const rodando = useRef(false)
  const naTelaRef = useRef(naTela)
  const caminho = useRef(local.pathname)
  const proxima = useRef<() => void>(() => undefined)   // a próxima pergunta (o timer chama por aqui)
  useEffect(() => { naTelaRef.current = naTela; caminho.current = local.pathname }, [naTela, local.pathname])

  const perguntar = useCallback(async () => {
    window.clearTimeout(timer.current)
    if (rodando.current) return
    rodando.current = true
    const o = ouvinte.current
    let parar = false
    try {
      const q = new URLSearchParams()
      if (o) {
        q.set('conversa', String(o.conversa))
        // conversa aberta E na tela: o servidor não manda aviso no celular para esta pessoa (migração 040)
        q.set('olhando', !document.hidden && document.hasFocus() ? '1' : '0')
        q.set('depois', String(o.depois()))
        const d = o.desde()
        if (d) q.set('desde', d)
      }
      const r = await api.get<Novidades>(`/chat/novidades${q.size ? `?${q}` : ''}`)
      if (r.disponivel === false) {
        setEstado({ disponivel: false, naoLidas: 0, ultima: 0 })
        parar = true   // servidor sem a migração 037: não fica perguntando
      } else {
        setEstado((e) => (e.naoLidas === r.nao_lidas && e.ultima === r.ultima && e.disponivel
          ? e : { disponivel: true, naoLidas: r.nao_lidas, ultima: r.ultima }))
        if (o && r.aberta && ouvinte.current === o) o.receber(r.aberta, r.agora ?? null)
        if (r.presenca) {
          const nova = r.presenca
          setPresencas((p) => (JSON.stringify(p) === JSON.stringify(nova) ? p : nova))
        }
        const a = r.aviso
        if (ultimoAviso.current === null) {
          ultimoAviso.current = a?.id ?? 0
        } else if (a && a.id > ultimoAviso.current) {
          ultimoAviso.current = a.id
          avisarMensagem(a, caminho.current, setAviso)
        }
      }
    } catch (e) {
      if (e instanceof ErroApi && e.status === 401) parar = true   // sessão acabou: o app volta para o login
    } finally {
      rodando.current = false
      if (!parar) {
        const ms = document.hidden ? ESCONDIDA_MS : naTelaRef.current ? NA_TELA_MS : FORA_MS
        timer.current = window.setTimeout(() => proxima.current(), ms)
      }
    }
  }, [])

  useEffect(() => {
    proxima.current = () => { void perguntar() }
    perguntar()
    // voltou para o app: pergunta já. Saiu (minimizou, bloqueou): avisa já que não está mais olhando
    const voltou = () => { perguntar() }
    document.addEventListener('visibilitychange', voltou)
    window.addEventListener('focus', voltou)   // computador: trocou de janela e voltou
    window.addEventListener('blur', voltou)
    return () => {
      window.clearTimeout(timer.current)
      document.removeEventListener('visibilitychange', voltou)
      window.removeEventListener('focus', voltou)
      window.removeEventListener('blur', voltou)
    }
  }, [perguntar])

  // avisos no celular: quem ligou continua recebendo; tocar no aviso abre a conversa nesta janela (sw.js)
  useEffect(() => {
    void sincronizarPush()
    if (!('serviceWorker' in navigator)) return
    const abrir = (e: MessageEvent) => {
      const d = e.data as { tipo?: string; caminho?: string } | null
      if (d?.tipo === 'abrir' && typeof d.caminho === 'string' && d.caminho.startsWith('/conversas')) navegar(d.caminho)
    }
    navigator.serviceWorker.addEventListener('message', abrir)
    return () => navigator.serviceWorker.removeEventListener('message', abrir)
  }, [navegar])

  // conta ao service worker qual tela está aberta (com a conversa na tela, o aviso do celular não repete)
  useEffect(() => {
    const contar = () => navigator.serviceWorker?.controller?.postMessage({ tipo: 'tela', caminho: local.pathname })
    contar()
    document.addEventListener('visibilitychange', contar)
    navigator.serviceWorker?.addEventListener('controllerchange', contar)
    return () => {
      document.removeEventListener('visibilitychange', contar)
      navigator.serviceWorker?.removeEventListener('controllerchange', contar)
    }
  }, [local.pathname])

  // entrar na tela de Conversas: pergunta já (e passa para o ritmo de 3 s)
  useEffect(() => { if (naTela) perguntar() }, [naTela, perguntar])

  // número de não lidas no título da aba: "(3) Kairos"
  useEffect(() => {
    document.title = estado.naoLidas > 0 ? `(${estado.naoLidas > 99 ? '99+' : estado.naoLidas}) Kairos` : 'Kairos'
  }, [estado.naoLidas])

  // abriu ou fechou uma conversa: pergunta já (o servidor fica sabendo na hora se a pessoa está olhando)
  const ouvir = useCallback((o: Ouvinte | null) => { ouvinte.current = o; void perguntar() }, [perguntar])
  const fecharAviso = useCallback(() => setAviso(null), [])

  const presenca = useCallback((usuario: number): Presenca | null => {
    const e = presencas?.estados[String(usuario)]
    return e ? { estado: e, visto: presencas?.vistos[String(usuario)] ?? null } : null
  }, [presencas])

  const valor = useMemo<Ctx>(() => ({
    ...estado, aviso, fecharAviso, ouvir, perguntarJa: () => { void perguntar() }, presenca,
  }), [estado, aviso, fecharAviso, ouvir, perguntar, presenca])
  return <Contexto.Provider value={valor}>{children}</Contexto.Provider>
}

/** Mensagem nova com o Kairos na tela: um aviso no canto (menos quando a pessoa já está olhando essa conversa).
 *  Com a tela escondida ou o app fechado, quem avisa é o celular (Web Push, push.ts e sw.js). */
function avisarMensagem(a: AvisoMensagem, caminho: string, setAviso: (a: AvisoMensagem | null) => void) {
  if (document.hidden) return
  if (caminho === `/conversas/${a.conversa_id}`) return
  setAviso(a)
}

export function useConversas() {
  const c = useContext(Contexto)
  if (!c) throw new Error('useConversas fora do ProvedorConversas')
  return c
}
