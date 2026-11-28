import { useState } from 'react'
import { mesCurto, moeda, moedaCurta, pct } from '../formato'
import { Dica, escalaY, Legenda, TrocaTabela, useLargura } from './base'

/** Últimos 12 meses: colunas do vendido (cor de destaque) com a meta do mês como um traço âmbar. */
export function GraficoMeses({ meses }: { meses: { mes: string; valor: number; meta: number | null }[] }) {
  const [ref, largura] = useLargura<HTMLDivElement>()
  const [foco, setFoco] = useState<number | null>(null)
  const [tabela, setTabela] = useState(false)
  const temMeta = meses.some((x) => x.meta)

  const altura = 240
  const m = { e: 56, d: 8, t: 12, b: 26 }
  const w = Math.max(largura - m.e - m.d, 10)
  const h = altura - m.t - m.b
  const { topo, marcas } = escalaY(Math.max(...meses.map((x) => Math.max(Number(x.valor), Number(x.meta ?? 0))), 1))
  const faixa = w / Math.max(meses.length, 1)
  const larg = Math.min(24, faixa * 0.56)
  const y = (v: number) => m.t + h - (v / topo) * h
  const cx = (i: number) => m.e + faixa * i + faixa / 2
  const legenda = [{ nome: 'Vendido', cor: 'var(--g-serie-1)' }]
  if (temMeta) legenda.push({ nome: 'Meta', cor: 'var(--g-serie-2)' })

  const coluna = (x0: number, topoY: number, base: number) => {
    const r = Math.min(4, (base - topoY) / 2, larg / 2)
    if (base - topoY < 0.5) return ''
    return `M${x0},${base} L${x0},${topoY + r} Q${x0},${topoY} ${x0 + r},${topoY} L${x0 + larg - r},${topoY} ` +
      `Q${x0 + larg},${topoY} ${x0 + larg},${topoY + r} L${x0 + larg},${base} Z`
  }
  const f = foco != null ? meses[foco] : null

  return (
    <div className="grafico">
      <div className="grafico-topo">
        <Legenda itens={legenda} />
        <TrocaTabela tabela={tabela} onTrocar={() => setTabela(!tabela)} />
      </div>
      {tabela ? (
        <div className="tabela-rolagem">
          <table className="tabela">
            <thead><tr><th>Mês</th><th className="dir">Vendido</th>{temMeta && <><th className="dir">Meta</th><th className="dir">% da meta</th></>}</tr></thead>
            <tbody>
              {[...meses].reverse().map((x) => (
                <tr key={x.mes}><td>{mesCurto(x.mes)}</td><td className="dir num">{moeda(Number(x.valor))}</td>
                  {temMeta && <><td className="dir num">{moeda(x.meta)}</td>
                    <td className="dir num">{x.meta ? pct((Number(x.valor) / Number(x.meta)) * 100) : '—'}</td></>}</tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <div ref={ref} className="grafico-area" style={{ height: altura }}>
          {largura > 0 && (
            <svg width={largura} height={altura} role="img" aria-label="Vendas dos últimos 12 meses"
              onPointerLeave={() => setFoco(null)}>
              {marcas.map((v) => (
                <g key={v}>
                  <line x1={m.e} x2={m.e + w} y1={y(v)} y2={y(v)} stroke="var(--g-grade)" strokeWidth="1" />
                  <text x={m.e - 8} y={y(v)} dy="0.32em" textAnchor="end" className="eixo num">{moedaCurta(v)}</text>
                </g>
              ))}
              {meses.map((x, i) => {
                const atual = i === meses.length - 1
                return (
                  <g key={x.mes} onPointerEnter={() => setFoco(i)}>
                    <rect x={m.e + faixa * i} y={m.t} width={faixa} height={h} fill={foco === i ? 'var(--g-grade)' : 'transparent'} />
                    <path d={coluna(cx(i) - larg / 2, y(Number(x.valor)), y(0))} fill="var(--g-serie-1)"
                      opacity={atual || foco === i ? 1 : 0.5} className="grafico-cresce" style={{ animationDelay: `${i * 35}ms` }} />
                    {x.meta ? <line x1={cx(i) - larg / 2 - 4} x2={cx(i) + larg / 2 + 4} y1={y(Number(x.meta))}
                      y2={y(Number(x.meta))} stroke="var(--g-serie-2)" strokeWidth="2.5" strokeLinecap="round" /> : null}
                    {(meses.length - 1 - i) % (faixa >= 46 ? 1 : faixa >= 28 ? 2 : 3) === 0 && (
                      <text x={cx(i)} y={altura - 6} textAnchor="middle" className="eixo">{mesCurto(x.mes)}</text>
                    )}
                  </g>
                )
              })}
            </svg>
          )}
          {f && foco != null && (
            <Dica x={cx(foco)} y={m.t} largura={largura}>
              <b>{mesCurto(f.mes)}</b>
              <span><i style={{ background: 'var(--g-serie-1)' }} />Vendido {moeda(Number(f.valor))}</span>
              {f.meta ? <span><i style={{ background: 'var(--g-serie-2)' }} />Meta {moeda(Number(f.meta))} ·{' '}
                {pct((Number(f.valor) / Number(f.meta)) * 100)}</span> : null}
            </Dica>
          )}
        </div>
      )}
    </div>
  )
}
