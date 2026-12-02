import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { api, eventos, type Horario, type Usuario } from './api'

/**
 * Sessão no navegador.
 * - Quem está logado vem de /api/sessao/eu (a API confere no banco a cada pedido).
 * - 60 min sem mexer no site: sai sozinho (o banco também encerra a sessão parada).
 * - Mexendo no site, avisa a API no máximo a cada 4 min, para a sessão não vencer enquanto a pessoa lê.
 * - Horário de acesso: pergunta à API a cada minuto até quando a sessão vai (fim do expediente ou da
 *   liberação do admin). Na hora, sai sozinho; o aviso 20 min antes fica em componentes/AvisoHorario.
 */
const MAX_PARADO_MS = 60 * 60 * 1000
const AVISAR_ATIVIDADE_MS = 60 * 1000   // mexendo: avisa o servidor a cada minuto (presença: online / ausente)
const CONFERIR_HORARIO_MS = 60 * 1000
export const MSG_FIM_HORARIO =
  'Seu horário de acesso terminou e você saiu do Kairos. Se precisar ficar mais tempo, fale com o administrador.'

export const MSG_FIM_DEMO = 'Seu tempo na demonstração acabou. Obrigado pela visita!'

/** Fim da sessão no relógio DESTE computador (já corrigido se ele estiver adiantado/atrasado). */
export interface FimSessao { em: number; avisoMinutos: number }

interface Contexto {
  usuario: Usuario | null
  carregando: boolean
  aviso: string
  fimSessao: FimSessao | null
  entrou: (u: Usuario) => void
  sair: (aviso?: string) => Promise<void>
  atualizar: () => Promise<void>
}

const Ctx = createContext<Contexto | null>(null)

export function ProvedorSessao({ children }: { children: ReactNode }) {
  const [usuario, setUsuario] = useState<Usuario | null>(null)
  const [carregando, setCarregando] = useState(true)
  const [aviso, setAviso] = useState('')
  const ultimaAtividade = useRef(Date.now())
  const ultimoAviso = useRef(Date.now())
  const [fimSessao, setFimSessao] = useState<FimSessao | null>(null)

  const atualizar = useCallback(async () => {
    try {
      const r = await api.get<{ usuario: Usuario }>('/sessao/eu')
      setUsuario(r.usuario)
    } catch {
      setUsuario(null)
    }
  }, [])

  useEffect(() => {
    atualizar().finally(() => setCarregando(false))
  }, [atualizar])

  const sair = useCallback(async (msg = '') => {
    try {
      await api.post('/sessao/sair')
    } catch {
      /* mesmo sem resposta, a tela volta para o login */
    }
    setUsuario(null)
    setAviso(msg)
  }, [])

  const entrou = useCallback((u: Usuario) => {
    setAviso('')
    ultimaAtividade.current = Date.now()
    setUsuario(u)
  }, [])

  // sessão encerrada pelo servidor (só avisa quem estava dentro; na primeira visita não há o que avisar)
  const logado = useRef(false)
  useEffect(() => { logado.current = usuario !== null }, [usuario])
  useEffect(() => {
    const fim = (e: Event) => {
      if (!logado.current) return
      setUsuario(null)
      setAviso((e as CustomEvent<string>).detail || 'Sua sessão terminou. Entre novamente.')
    }
    eventos.addEventListener('sessao-expirada', fim)
    return () => eventos.removeEventListener('sessao-expirada', fim)
  }, [])

  // horário de acesso
  const uid = usuario?.id
  const visitante = !!usuario?.visitante
  useEffect(() => {
    if (uid === undefined) { setFimSessao(null); return }
    const conferir = () => api.get<Horario>('/sessao/horario').then((h) => {
      if (!h.encerra_em) { setFimSessao(null); return }
      const desvio = h.agora ? Date.now() - Date.parse(h.agora) : 0
      const em = Date.parse(h.encerra_em) + desvio
      const avisoMinutos = h.aviso_minutos ?? 20
      setFimSessao((antes) => (antes && Math.abs(antes.em - em) < 5000 && antes.avisoMinutos === avisoMinutos
        ? antes : { em, avisoMinutos }))
    }).catch(() => undefined)   // 401 (passou do horário) já volta para o login pelo evento
    conferir()
    const t = window.setInterval(conferir, visitante ? 20_000 : CONFERIR_HORARIO_MS)
    return () => window.clearInterval(t)
  }, [uid, visitante])
  useEffect(() => {
    if (!fimSessao || uid === undefined) return   // já saiu (o servidor encerrou): não sobrescreve o aviso
    const ms = fimSessao.em - Date.now()
    if (ms > 2 ** 31 - 1) return   // limite do setTimeout (~24 dias); a conferência de cada minuto agenda depois
    const t = window.setTimeout(() => sair(visitante ? MSG_FIM_DEMO : MSG_FIM_HORARIO), Math.max(0, ms))
    return () => window.clearTimeout(t)
  }, [fimSessao, sair, visitante, uid])

  // inatividade
  useEffect(() => {
    if (!usuario) return
    const mexeu = () => {
      ultimaAtividade.current = Date.now()
      if (Date.now() - ultimoAviso.current > AVISAR_ATIVIDADE_MS) {
        ultimoAviso.current = Date.now()
        api.get('/sessao/eu').catch(() => undefined)
      }
    }
    const tipos = ['pointerdown', 'keydown', 'wheel', 'touchstart', 'scroll'] as const
    tipos.forEach((t) => window.addEventListener(t, mexeu, { passive: true }))
    const relogio = window.setInterval(() => {
      if (Date.now() - ultimaAtividade.current > MAX_PARADO_MS) {
        sair('Você ficou 1 hora sem usar o Kairos e saiu por segurança. Entre novamente.')
      }
    }, 30_000)
    return () => {
      tipos.forEach((t) => window.removeEventListener(t, mexeu))
      window.clearInterval(relogio)
    }
  }, [usuario, sair])

  const valor = useMemo(() => ({ usuario, carregando, aviso, fimSessao, entrou, sair, atualizar }),
    [usuario, carregando, aviso, fimSessao, entrou, sair, atualizar])
  return <Ctx.Provider value={valor}>{children}</Ctx.Provider>
}

export function useSessao() {
  const c = useContext(Ctx)
  if (!c) throw new Error('useSessao fora do ProvedorSessao')
  return c
}
