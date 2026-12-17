import { ChevronLeft, ChevronRight } from 'lucide-react'
import { useMemo, useState } from 'react'

export const OPCOES_POR_PAGINA = [20, 30, 50, 100, 150, 200] as const

function lerPorPagina(): number {
  try {
    const n = Number(localStorage.getItem('por_pagina'))
    return (OPCOES_POR_PAGINA as readonly number[]).includes(n) ? n : 20
  } catch {
    return 20
  }
}

/**
 * Página atual e quantos por página (lembrado no aparelho). `zerarCom`: quando muda (filtro, busca...), volta
 * para a página 1. Ao trocar de página, a tela sobe até o começo da lista (`ancora`: ref de callback, vai no `ref=`
 * do elemento do topo da lista).
 */
export function usePagina(zerarCom: unknown[] = []) {
  const [pagina, setPagina] = useState(1)
  const [porPagina, setPorPagina] = useState(lerPorPagina)
  const [topoLista, ancora] = useState<HTMLElement | null>(null)
  const chave = JSON.stringify(zerarCom)
  const [vista, setVista] = useState(chave)
  if (vista !== chave) { setVista(chave); setPagina(1) }   // filtro ou busca mudou: volta à página 1
  const irPara = (p: number) => {
    setPagina(p)
    if (topoLista && topoLista.getBoundingClientRect().top < 0) topoLista.scrollIntoView({ block: 'start' })
  }
  const mudarPorPagina = (n: number) => {
    setPorPagina(n)
    setPagina(1)
    try { localStorage.setItem('por_pagina', String(n)) } catch { /* navegação privada: só não lembra */ }
  }
  return { pagina, porPagina, irPara, mudarPorPagina, ancora }
}

/** Mesma coisa para uma lista que já veio inteira: devolve só os itens da página. */
export function usePaginaLocal<T>(lista: T[], zerarCom: unknown[] = []) {
  const p = usePagina(zerarCom)
  const paginas = Math.max(1, Math.ceil(lista.length / p.porPagina))
  const pagina = Math.min(p.pagina, paginas)
  const itens = useMemo(() => lista.slice((pagina - 1) * p.porPagina, pagina * p.porPagina), [lista, pagina, p.porPagina])
  return { ...p, pagina, itens, total: lista.length }
}

/** Rodapé da lista: "1–20 de 76.097", Por página, Anterior, "1 de 3805", Próxima. */
export function Paginacao({ total, pagina, porPagina, irPara, mudarPorPagina, carregando = false }: {
  total: number; pagina: number; porPagina: number; irPara: (p: number) => void; mudarPorPagina: (n: number) => void
  carregando?: boolean
}) {
  if (total <= 0) return null
  const paginas = Math.max(1, Math.ceil(total / porPagina))
  const de = (pagina - 1) * porPagina + 1
  const ate = Math.min(pagina * porPagina, total)
  const n = (x: number) => x.toLocaleString('pt-BR')
  return (
    <nav className="paginacao" aria-label="Páginas">
      <span className="paginacao-resumo num">{n(de)}–{n(ate)} de {n(total)}</span>
      <div className="paginacao-controles">
        <label className="paginacao-por">
          <span>Por página</span>
          <select className="entrada" value={porPagina} onChange={(e) => mudarPorPagina(Number(e.target.value))} aria-label="Itens por página">
            {OPCOES_POR_PAGINA.map((o) => <option key={o} value={o}>{o}</option>)}
          </select>
        </label>
        <button type="button" className="botao botao-vidro" onClick={() => irPara(pagina - 1)} disabled={pagina <= 1 || carregando}
          aria-label="Página anterior">
          <ChevronLeft size={16} aria-hidden="true" /> <span className="paginacao-rotulo">Anterior</span>
        </button>
        <span className="paginacao-pagina num" aria-live="polite">{n(pagina)} de {n(paginas)}</span>
        <button type="button" className="botao botao-vidro" onClick={() => irPara(pagina + 1)} disabled={pagina >= paginas || carregando}
          aria-label="Próxima página">
          <span className="paginacao-rotulo">Próxima</span> <ChevronRight size={16} aria-hidden="true" />
        </button>
      </div>
    </nav>
  )
}
