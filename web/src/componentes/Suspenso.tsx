import { Check } from 'lucide-react'
import { useCallback, useEffect, useLayoutEffect, useRef, useState, type CSSProperties, type ReactNode } from 'react'
import { createPortal } from 'react-dom'

/**
 * Menu suspenso (status, colunas, ordenar, menu do usuário...).
 * Fica "solto" na tela (position: fixed) e é desenhado direto no <body> (portal): assim nunca é cortado pelo menu
 * lateral, por áreas com rolagem ou por elementos com desfoque/animação (que prendem o position: fixed dentro deles).
 * Fecha com Esc ou clique fora; se a página rolar ou mudar de tamanho, o menu acompanha o botão.
 */
export function Suspenso({ gatilho, children, alinhar = 'inicio', largura }: {
  gatilho: (p: { aberto: boolean; alternar: () => void }) => ReactNode
  children: (fechar: () => void) => ReactNode
  alinhar?: 'inicio' | 'fim'
  largura?: number
}) {
  const [aberto, setAberto] = useState(false)
  const [estilo, setEstilo] = useState<CSSProperties>({ visibility: 'hidden' })
  const ancora = useRef<HTMLSpanElement>(null)
  const painel = useRef<HTMLDivElement>(null)
  const fechar = useCallback(() => setAberto(false), [])

  const posicionar = useCallback(() => {
    if (!ancora.current || !painel.current) return
    const a = ancora.current.getBoundingClientRect()
    const p = painel.current.getBoundingClientRect()
    const margem = 8
    let esquerda = alinhar === 'fim' ? a.right - p.width : a.left
    esquerda = Math.max(margem, Math.min(esquerda, window.innerWidth - p.width - margem))
    const cabeEmbaixo = a.bottom + 4 + p.height <= window.innerHeight - margem
    const topo = cabeEmbaixo ? a.bottom + 4 : Math.max(margem, a.top - 4 - p.height)
    setEstilo({ left: esquerda, top: topo, visibility: 'visible' })
  }, [alinhar])
  useLayoutEffect(() => { if (aberto) posicionar() }, [aberto, posicionar])

  useEffect(() => {
    if (!aberto) return
    const fora = (e: MouseEvent) => {
      const alvo = e.target as Node
      if (!painel.current?.contains(alvo) && !ancora.current?.contains(alvo)) fechar()
    }
    const tecla = (e: KeyboardEvent) => { if (e.key === 'Escape') { e.stopPropagation(); fechar() } }
    const rolou = (e: Event) => { if (!painel.current?.contains(e.target as Node)) posicionar() }
    document.addEventListener('mousedown', fora)
    document.addEventListener('keydown', tecla, true)
    window.addEventListener('scroll', rolou, true)
    window.addEventListener('resize', posicionar)
    return () => {
      document.removeEventListener('mousedown', fora)
      document.removeEventListener('keydown', tecla, true)
      window.removeEventListener('scroll', rolou, true)
      window.removeEventListener('resize', posicionar)
    }
  }, [aberto, fechar, posicionar])

  return (
    <>
      <span ref={ancora} className="suspenso-ancora">
        {gatilho({ aberto, alternar: () => { setEstilo({ visibility: 'hidden' }); setAberto((v) => !v) } })}
      </span>
      {aberto && createPortal(
        <div ref={painel} className="suspenso" role="menu" style={{ ...estilo, width: largura }}>
          {children(fechar)}
        </div>,
        document.body,
      )}
    </>
  )
}

export function ItemMenu({ children, onClick, marcado, perigo, icone, desativado }: {
  children: ReactNode
  onClick: () => void
  marcado?: boolean
  perigo?: boolean
  icone?: ReactNode
  desativado?: boolean
}) {
  return (
    <button type="button" role="menuitem" className={`item-menu ${perigo ? 'perigo' : ''}`} onClick={onClick}
      disabled={desativado}>
      {icone}
      <span className="item-menu-texto">{children}</span>
      {marcado && <Check size={15} className="item-menu-marca" />}
    </button>
  )
}
