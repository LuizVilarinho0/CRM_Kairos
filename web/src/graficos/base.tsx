import { useEffect, useState, type ReactNode } from 'react'

/**
 * Largura do contêiner (os gráficos redesenham ao mudar o tamanho da tela). O ref é uma função: quando o contêiner
 * é recriado (ex.: "Ver tabela" e voltar), passa a medir o novo. Com um ref comum, ficava medindo o antigo (largura 0)
 * e o gráfico sumia até recarregar a página.
 */
export function useLargura<T extends HTMLElement>() {
  const [el, setEl] = useState<T | null>(null)
  const [largura, setLargura] = useState(0)
  useEffect(() => {
    if (!el) return
    const obs = new ResizeObserver(([e]) => setLargura(Math.floor(e.contentRect.width)))
    obs.observe(el)
    return () => obs.disconnect()
  }, [el])
  return [setEl, largura] as const
}

/** Marcas "redondas" para o eixo: 0, 50 mil, 100 mil... */
export function escalaY(max: number, passos = 4) {
  if (max <= 0) return { topo: 1, marcas: [0] }
  const bruto = max / passos
  const potencia = 10 ** Math.floor(Math.log10(bruto))
  const passo = [1, 2, 2.5, 5, 10].map((m) => m * potencia).find((p) => p >= bruto) ?? bruto
  const topo = Math.ceil(max / passo) * passo
  return { topo, marcas: Array.from({ length: Math.round(topo / passo) + 1 }, (_, i) => i * passo) }
}

export function Legenda({ itens }: { itens: { nome: string; cor: string; tracejado?: boolean }[] }) {
  return (
    <ul className="legenda">
      {itens.map((i) => (
        <li key={i.nome}>
          <svg width="18" height="8" aria-hidden="true">
            <line x1="1" y1="4" x2="17" y2="4" stroke={i.cor} strokeWidth="2.5" strokeLinecap="round"
              strokeDasharray={i.tracejado ? '4 4' : undefined} />
          </svg>
          {i.nome}
        </li>
      ))}
    </ul>
  )
}

export function Dica({ x, y, largura, children }: { x: number; y: number; largura: number; children: ReactNode }) {
  const aDireita = x < largura - 200
  return (
    <div className="dica vidro vidro-forte" style={{ left: aDireita ? x + 14 : undefined, right: aDireita ? undefined : largura - x + 14, top: y }}>
      {children}
    </div>
  )
}

/** Alterna gráfico ↔ tabela (a tabela é a versão acessível e exata dos números). */
export function TrocaTabela({ tabela, onTrocar }: { tabela: boolean; onTrocar: () => void }) {
  return (
    <button className="botao botao-texto troca-tabela" onClick={onTrocar} aria-pressed={tabela}>
      {tabela ? 'Ver gráfico' : 'Ver tabela'}
    </button>
  )
}
