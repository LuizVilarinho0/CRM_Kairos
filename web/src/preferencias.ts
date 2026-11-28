/**
 * Preferências de aparência e acessibilidade (tela Configurações). Ficam neste navegador (localStorage) e viram
 * atributos no <html>, que o CSS lê:
 *   data-tema       claro | escuro           (sem o atributo = segue o sistema)
 *   data-letra      grande | maior           (sem = normal)
 *   data-densidade  compacta                 (sem = confortável)
 *   data-movimento  reduzido                 (sem = segue o sistema)
 *   data-contraste  alto                     (sem = normal)
 * Navegação privada ou armazenamento bloqueado: tudo funciona, só não lembra.
 */
import { useSyncExternalStore } from 'react'

export type Tema = 'sistema' | 'claro' | 'escuro'
export type Letra = 'normal' | 'grande' | 'maior'
export type Densidade = 'confortavel' | 'compacta'
export type Movimento = 'sistema' | 'reduzido'

export interface Preferencias {
  tema: Tema
  letra: Letra
  densidade: Densidade
  movimento: Movimento
  contraste: boolean
}

const PADRAO: Preferencias = { tema: 'sistema', letra: 'normal', densidade: 'confortavel', movimento: 'sistema', contraste: false }
const CHAVES: Record<keyof Preferencias, string> = {
  tema: 'tema', letra: 'pref-letra', densidade: 'pref-densidade', movimento: 'pref-movimento', contraste: 'pref-contraste',
}
const VALIDOS: { [K in keyof Preferencias]: readonly Preferencias[K][] } = {
  tema: ['sistema', 'claro', 'escuro'],
  letra: ['normal', 'grande', 'maior'],
  densidade: ['confortavel', 'compacta'],
  movimento: ['sistema', 'reduzido'],
  contraste: [false, true],
}

function ler(): Preferencias {
  const p = { ...PADRAO }
  try {
    for (const k of Object.keys(CHAVES) as (keyof Preferencias)[]) {
      const v = localStorage.getItem(CHAVES[k])
      if (v == null) continue
      const valor = k === 'contraste' ? v === '1' : v
      if ((VALIDOS[k] as readonly unknown[]).includes(valor)) (p as Record<string, unknown>)[k] = valor
    }
  } catch {
    /* sem armazenamento: fica o padrão */
  }
  return p
}

let atual = ler()
const ouvintes = new Set<() => void>()

/** Cor da barra do celular / do app instalado (= --fundo do tema). */
const COR_BARRA = { claro: '#f4efe6', escuro: '#0f1013' }

function aplicar(p: Preferencias) {
  const h = document.documentElement
  const marcar = (nome: string, valor: string | null) => (valor ? h.setAttribute(nome, valor) : h.removeAttribute(nome))
  marcar('data-tema', p.tema === 'sistema' ? null : p.tema)
  marcar('data-letra', p.letra === 'normal' ? null : p.letra)
  marcar('data-densidade', p.densidade === 'compacta' ? 'compacta' : null)
  marcar('data-movimento', p.movimento === 'reduzido' ? 'reduzido' : null)
  marcar('data-contraste', p.contraste ? 'alto' : null)
  // index.html tem uma cor de barra para o claro e outra para o escuro do sistema; com o tema escolhido,
  // as duas passam a ser a do tema escolhido
  document.querySelectorAll<HTMLMetaElement>('meta[name="theme-color"]').forEach((m) => {
    const escuroDoSistema = (m.media || '').includes('dark')
    m.content = p.tema === 'sistema' ? COR_BARRA[escuroDoSistema ? 'escuro' : 'claro'] : COR_BARRA[p.tema]
  })
}

/** Chamar uma vez, antes de desenhar a página (main.tsx). */
export function iniciarPreferencias() {
  aplicar(atual)
}

export function mudarPreferencia<K extends keyof Preferencias>(chave: K, valor: Preferencias[K]) {
  atual = { ...atual, [chave]: valor }
  try {
    if (valor === PADRAO[chave]) localStorage.removeItem(CHAVES[chave])
    else localStorage.setItem(CHAVES[chave], chave === 'contraste' ? (valor ? '1' : '0') : String(valor))
  } catch {
    /* só não lembra */
  }
  aplicar(atual)
  ouvintes.forEach((f) => f())
}

export function restaurarPreferencias() {
  for (const k of Object.keys(PADRAO) as (keyof Preferencias)[]) mudarPreferencia(k, PADRAO[k] as never)
}

export function usePreferencias(): Preferencias {
  return useSyncExternalStore(
    (f) => { ouvintes.add(f); return () => { ouvintes.delete(f) } },
    () => atual,
  )
}

/** Tema que está valendo agora (o "sistema" resolvido). */
export function useEscuro(): boolean {
  const { tema } = usePreferencias()
  const sistema = useSyncExternalStore(
    (f) => {
      const mq = window.matchMedia?.('(prefers-color-scheme: dark)')
      mq?.addEventListener('change', f)
      return () => mq?.removeEventListener('change', f)
    },
    () => window.matchMedia?.('(prefers-color-scheme: dark)').matches ?? false,
  )
  return tema === 'escuro' || (tema === 'sistema' && sistema)
}
