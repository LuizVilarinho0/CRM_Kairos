import { useMemo, useState } from 'react'
import { dataCurta, moeda, moedaCurta } from '../formato'
import { Dica, escalaY, Legenda, TrocaTabela, useLargura } from './base'

interface Ponto { dia: string; acumulado: number | null; ritmo: number | null }

/** Dias úteis (seg–sex) do mês, como o banco conta (sem os feriados, que o banco também desconta). */
function diasDoMes(mes: string) {
  const [a, m] = mes.split('-').map(Number)
  const total = new Date(a, m, 0).getDate()
  return Array.from({ length: total }, (_, i) => {
    const d = new Date(a, m - 1, i + 1)
    return { iso: `${mes}-${String(i + 1).padStart(2, '0')}`, util: d.getDay() !== 0 && d.getDay() !== 6 }
  })
}

/**
 * Vendido acumulado no mês (linha azul) × ritmo para bater a meta (linha âmbar tracejada).
 * Uma só escala de valores; o ritmo vai de 0 até a meta ao longo dos dias úteis.
 */
export function GraficoMes({ mes, hoje, diario, meta }: {
  mes: string; hoje: string; diario: { dia: string; valor: number }[]; meta: number | null
}) {
  const [ref, largura] = useLargura<HTMLDivElement>()
  const [foco, setFoco] = useState<number | null>(null)
  const [tabela, setTabela] = useState(false)

  const pontos = useMemo<Ponto[]>(() => {
    const dias = diasDoMes(mes)
    const uteis = dias.filter((d) => d.util).length || 1
    const porDia = new Map(diario.map((d) => [d.dia.slice(0, 10), Number(d.valor)]))
    let soma = 0
    let uteisAte = 0
    return dias.map((d) => {
      soma += porDia.get(d.iso) ?? 0
      if (d.util) uteisAte += 1
      return { dia: d.iso, acumulado: d.iso <= hoje ? soma : null, ritmo: meta ? (meta * uteisAte) / uteis : null }
    })
  }, [mes, hoje, diario, meta])

  const altura = 240
  const m = { e: 56, d: 14, t: 12, b: 26 }
  const w = Math.max(largura - m.e - m.d, 10)
  const h = altura - m.t - m.b
  const maxValor = Math.max(...pontos.map((p) => Math.max(p.acumulado ?? 0, p.ritmo ?? 0)), 1)
  const { topo, marcas } = escalaY(maxValor)
  const x = (i: number) => m.e + (pontos.length > 1 ? (i / (pontos.length - 1)) * w : 0)
  const y = (v: number) => m.t + h - (v / topo) * h

  const caminho = (chave: 'acumulado' | 'ritmo') => pontos
    .map((p, i) => (p[chave] == null ? null : `${x(i).toFixed(1)},${y(p[chave]!).toFixed(1)}`))
    .filter(Boolean)
    .map((c, i) => `${i ? 'L' : 'M'}${c}`)
    .join(' ')
  const linhaReal = caminho('acumulado')
  const ultimoReal = pontos.reduce((u, p, i) => (p.acumulado != null ? i : u), -1)
  const area = ultimoReal >= 0 ? `${linhaReal} L${x(ultimoReal)},${y(0)} L${x(0)},${y(0)} Z` : ''

  const mover = (clientX: number, alvo: SVGSVGElement) => {
    const r = alvo.getBoundingClientRect()
    const i = Math.round(((clientX - r.left - m.e) / w) * (pontos.length - 1))
    setFoco(Math.min(Math.max(i, 0), pontos.length - 1))
  }
  const p = foco != null ? pontos[foco] : null
  const series: { nome: string; cor: string; tracejado?: boolean }[] = [
    { nome: 'Vendido (acumulado)', cor: 'var(--g-serie-1)' },
    ...(meta ? [{ nome: 'Ritmo da meta', cor: 'var(--g-serie-2)', tracejado: true }] : []),
  ]

  return (
    <div className="grafico">
      <div className="grafico-topo">
        <Legenda itens={series} />
        <TrocaTabela tabela={tabela} onTrocar={() => setTabela(!tabela)} />
      </div>
      {tabela ? (
        <div className="tabela-rolagem">
          <table className="tabela">
            <thead><tr><th>Dia</th><th className="dir">Vendido (acumulado)</th>{meta ? <th className="dir">Ritmo da meta</th> : null}</tr></thead>
            <tbody>
              {pontos.filter((q) => q.acumulado != null).map((q) => (
                <tr key={q.dia}><td>{dataCurta(q.dia)}</td><td className="dir num">{moeda(q.acumulado)}</td>
                  {meta ? <td className="dir num">{moeda(q.ritmo)}</td> : null}</tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <div ref={ref} className="grafico-area" style={{ height: altura }}>
          {largura > 0 && (
            <svg width={largura} height={altura} role="img"
              aria-label={`Vendas acumuladas do mês${meta ? ' comparadas ao ritmo necessário para a meta' : ''}`}
              onPointerMove={(e) => mover(e.clientX, e.currentTarget)} onPointerLeave={() => setFoco(null)}>
              {marcas.map((v) => (
                <g key={v}>
                  <line x1={m.e} x2={m.e + w} y1={y(v)} y2={y(v)} stroke="var(--g-grade)" strokeWidth="1" />
                  <text x={m.e - 8} y={y(v)} dy="0.32em" textAnchor="end" className="eixo num">{moedaCurta(v)}</text>
                </g>
              ))}
              {[0, Math.floor((pontos.length - 1) / 2), pontos.length - 1].map((i) => (
                <text key={i} x={x(i)} y={altura - 6} textAnchor={i === 0 ? 'start' : i === pontos.length - 1 ? 'end' : 'middle'}
                  className="eixo num">{dataCurta(pontos[i].dia)}</text>
              ))}
              {area && <path d={area} fill="var(--g-area)" className="grafico-preenche" />}
              {meta ? <path d={caminho('ritmo')} fill="none" stroke="var(--g-serie-2)" strokeWidth="2"
                strokeDasharray="5 5" strokeLinecap="round" /> : null}
              <path d={linhaReal} fill="none" stroke="var(--g-serie-1)" strokeWidth="2.5" strokeLinejoin="round"
                strokeLinecap="round" pathLength={1} className="grafico-desenha" />
              {ultimoReal >= 0 && (
                <g className="grafico-ponto">
                  <circle cx={x(ultimoReal)} cy={y(pontos[ultimoReal].acumulado!)} r="10" fill="var(--g-area-forte)" />
                  <circle cx={x(ultimoReal)} cy={y(pontos[ultimoReal].acumulado!)} r="5" fill="var(--g-serie-1)"
                    stroke="var(--g-superficie)" strokeWidth="2" />
                  {foco == null && (
                    <text x={x(ultimoReal) + (ultimoReal > pontos.length * 0.75 ? -14 : 14)} y={y(pontos[ultimoReal].acumulado!)}
                      dy="-0.7em" textAnchor={ultimoReal > pontos.length * 0.75 ? 'end' : 'start'} className="grafico-rotulo num">
                      {moedaCurta(pontos[ultimoReal].acumulado!)}
                    </text>
                  )}
                </g>
              )}
              {p && foco != null && (
                <g pointerEvents="none">
                  <line x1={x(foco)} x2={x(foco)} y1={m.t} y2={m.t + h} stroke="var(--linha-forte)" strokeWidth="1" />
                  {p.acumulado != null && <circle cx={x(foco)} cy={y(p.acumulado)} r="5" fill="var(--g-serie-1)"
                    stroke="var(--g-superficie)" strokeWidth="2" />}
                  {p.ritmo != null && <circle cx={x(foco)} cy={y(p.ritmo)} r="4.5" fill="var(--g-serie-2)"
                    stroke="var(--g-superficie)" strokeWidth="2" />}
                </g>
              )}
            </svg>
          )}
          {p && foco != null && (
            <Dica x={x(foco)} y={m.t} largura={largura}>
              <b>{dataCurta(p.dia)}</b>
              <span><i style={{ background: 'var(--g-serie-1)' }} />Vendido {p.acumulado != null ? moeda(p.acumulado) : '—'}</span>
              {p.ritmo != null && <span><i style={{ background: 'var(--g-serie-2)' }} />Ritmo da meta {moeda(p.ritmo)}</span>}
            </Dica>
          )}
        </div>
      )}
    </div>
  )
}
