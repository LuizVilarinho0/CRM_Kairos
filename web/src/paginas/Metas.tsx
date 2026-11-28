import { AlertCircle, CalendarDays, Check, ChevronLeft, ChevronRight, Copy, Loader2, RefreshCw } from 'lucide-react'
import { useCallback, useEffect, useState } from 'react'
import { api, ErroApi } from '../api'
import { avisar } from '../componentes/Aviso'
import { mesAtual, moeda, nomeMesTitulo, pct, somarMes } from '../formato'

interface LinhaMeta { vendedor_id: number; nome: string; meta: number | null; meta_mes_anterior: number | null; realizado_mes: number; media_3m: number }

const paraNumero = (t: string) => {
  const limpo = t.replace(/[R$\s]/g, '').replace(/\./g, '').replace(',', '.')
  if (limpo === '') return null
  const n = Number(limpo)
  return Number.isFinite(n) && n >= 0 ? n : NaN
}
const paraTexto = (v: number | null) => (v == null ? '' : v.toLocaleString('pt-BR', { maximumFractionDigits: 2 }))

/** Metas do mês por vendedor (só gestor). Cada meta é gravada ao sair do campo ou com Enter. */
export function Metas() {
  const [mes, setMes] = useState(mesAtual)
  const [linhas, setLinhas] = useState<LinhaMeta[] | null>(null)
  const [textos, setTextos] = useState<Record<number, string>>({})
  const [salvando, setSalvando] = useState<Record<number, 'salvando' | 'ok' | 'erro'>>({})
  const [erro, setErro] = useState('')

  const carregar = useCallback(() => {
    setErro('')
    setLinhas(null)
    api.get<LinhaMeta[]>(`/metas?mes=${mes}`).then((l) => {
      setLinhas(l)
      setTextos(Object.fromEntries(l.map((x) => [x.vendedor_id, paraTexto(x.meta != null ? Number(x.meta) : null)])))
      setSalvando({})
    }).catch((e) => setErro(e instanceof ErroApi ? e.message : 'Não foi possível carregar.'))
  }, [mes])
  useEffect(carregar, [carregar])

  const gravar = async (l: LinhaMeta, texto: string) => {
    const valor = paraNumero(texto)
    if (Number.isNaN(valor)) { avisar('Valor inválido. Use, por exemplo, 60.000', true); return }
    const atual = l.meta != null ? Number(l.meta) : null
    if (valor === atual) return
    setSalvando((s) => ({ ...s, [l.vendedor_id]: 'salvando' }))
    try {
      await api.post('/metas', { vendedor_id: l.vendedor_id, mes, valor })
      setLinhas((ls) => ls?.map((x) => (x.vendedor_id === l.vendedor_id ? { ...x, meta: valor } : x)) ?? null)
      setTextos((t) => ({ ...t, [l.vendedor_id]: paraTexto(valor) }))
      setSalvando((s) => ({ ...s, [l.vendedor_id]: 'ok' }))
    } catch (e) {
      setSalvando((s) => ({ ...s, [l.vendedor_id]: 'erro' }))
      avisar(e instanceof ErroApi ? e.message : 'Não foi possível salvar a meta.', true)
    }
  }

  const copiarAnterior = async () => {
    const vazias = (linhas ?? []).filter((l) => l.meta == null && l.meta_mes_anterior != null)
    for (const l of vazias) await gravar(l, paraTexto(Number(l.meta_mes_anterior)))
    if (vazias.length) avisar(`${vazias.length} meta(s) copiada(s) do mês anterior`)
  }

  const total = (linhas ?? []).reduce((s, l) => s + Number(l.meta ?? 0), 0)
  const realizado = (linhas ?? []).reduce((s, l) => s + Number(l.realizado_mes), 0)
  // % da meta: só de quem tem meta (senão a venda de quem está sem meta infla o número)
  const realizadoComMeta = (linhas ?? []).filter((l) => l.meta).reduce((s, l) => s + Number(l.realizado_mes), 0)
  const semMeta = (linhas ?? []).filter((l) => !l.meta).length
  const podeCopiar = (linhas ?? []).some((l) => l.meta == null && l.meta_mes_anterior != null)
  return (
    <div className="aparecer">
      <div className="pagina-cabecalho">
        <div className="pagina-titulo">
          <h1>Metas</h1>
        </div>
        <div className="filtros">
          <div className="seletor-mes vidro" role="group" aria-label="Mês">
            <button className="botao botao-texto botao-icone" onClick={() => setMes(somarMes(mes, -1))} aria-label="Mês anterior"><ChevronLeft size={18} /></button>
            <span className="seletor-mes-nome"><CalendarDays size={16} />{nomeMesTitulo(mes)}</span>
            <button className="botao botao-texto botao-icone" onClick={() => setMes(somarMes(mes, 1))} aria-label="Próximo mês"><ChevronRight size={18} /></button>
          </div>
          {podeCopiar && <button className="botao botao-vidro" onClick={copiarAnterior}><Copy size={16} /> Copiar do mês anterior</button>}
        </div>
      </div>
      {erro && (
        <div className="cartao vidro estado-erro"><AlertCircle size={22} /><div><b>Não foi possível carregar</b><p className="sub">{erro}</p></div>
          <button className="botao botao-vidro" onClick={carregar}><RefreshCw size={16} /> Tentar de novo</button></div>
      )}
      {!linhas && !erro && <div className="vazio"><Loader2 className="girando" /></div>}
      {linhas && (
        <>
          <div className="totais tres">
            <div className="total vidro"><span className="resumo-texto"><b className="num">{moeda(total)}</b><span className="mini">Meta da empresa{semMeta ? ` · ${semMeta} vendedor(es) sem meta` : ''}</span></span></div>
            <div className="total vidro"><span className="resumo-texto"><b className="num">{moeda(realizado)}</b><span className="mini">Vendido no mês</span></span></div>
            <div className="total vidro"><span className="resumo-texto"><b className="num">{total ? pct((realizadoComMeta / total) * 100) : '—'}</b><span className="mini">da meta ({moeda(realizadoComMeta)} de quem tem meta)</span></span></div>
          </div>
          <section className="cartao vidro tabela-cartao">
            <table className="tabela tabela-dados tabela-metas">
              <thead><tr><th>Vendedor</th><th className="dir">Meta do mês</th><th className="dir">Mês anterior</th>
                <th className="dir">Média de 3 meses</th><th className="dir">Vendido no mês</th><th className="dir">% da meta</th></tr></thead>
              <tbody>
                {linhas.map((l) => {
                  const st = salvando[l.vendedor_id]
                  const p = l.meta ? (Number(l.realizado_mes) / Number(l.meta)) * 100 : null
                  return (
                    <tr key={l.vendedor_id}>
                      <td data-rotulo="Vendedor"><b>{l.nome}</b></td>
                      <td data-rotulo="Meta do mês" className="dir">
                        <label className={`campo-meta ${st ?? ''}`}>
                          <span>R$</span>
                          <input inputMode="decimal" value={textos[l.vendedor_id] ?? ''} placeholder="sem meta"
                            aria-label={`Meta de ${l.nome}`}
                            onChange={(e) => setTextos((t) => ({ ...t, [l.vendedor_id]: e.target.value }))}
                            onBlur={(e) => gravar(l, e.target.value)}
                            onKeyDown={(e) => { if (e.key === 'Enter') (e.target as HTMLInputElement).blur() }} />
                          <i aria-hidden="true">{st === 'salvando' ? <Loader2 size={14} className="girando" /> : st === 'ok' ? <Check size={14} /> : null}</i>
                        </label>
                      </td>
                      <td data-rotulo="Mês anterior" className="dir num">{l.meta_mes_anterior != null ? moeda(Number(l.meta_mes_anterior)) : '—'}</td>
                      <td data-rotulo="Média de 3 meses" className="dir num">{moeda(Number(l.media_3m))}</td>
                      <td data-rotulo="Vendido no mês" className="dir num">{moeda(Number(l.realizado_mes))}</td>
                      <td data-rotulo="% da meta" className="dir num"><b>{p != null ? pct(p) : '—'}</b></td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
            <p className="mini dica-tabela">A meta é salva quando você sai do campo (ou aperta Enter). Apague o valor para tirar a meta do mês.</p>
          </section>
        </>
      )}
    </div>
  )
}
