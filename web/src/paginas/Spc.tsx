import { AlertCircle, Loader2, RefreshCw } from 'lucide-react'
import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api, ErroApi } from '../api'
import { dataCurta, moeda } from '../formato'
import { Paginacao, usePaginaLocal } from '../componentes/Paginacao'

interface Consulta {
  consulta_id: number; em: string; origem: 'spc' | 'simulado' | 'cache'; status: string; score: number | null; faixa: string | null
  erro: string | null; simulado: boolean; por: string | null; cliente_codigo: number | null; lead_id?: number | null; cliente_nome?: string | null
  motivo: string | null; custo: number; cpf: string; documento?: string; tipo?: 'CPF' | 'CNPJ'
  detalhes?: { total_restricoes: number; valor_total: number; nada_consta: boolean } | null
}
interface Relatorio { usadas_mes: number; limite: number; custo_mes: number; consultas: Consulta[] }

const ORIGEM: Record<string, { nome: string; tom: string }> = {
  spc: { nome: 'SPC', tom: 'azul' }, teste: { nome: 'Teste (homologação)', tom: 'laranja' },
  simulado: { nome: 'Simulado', tom: 'laranja' }, cache: { nome: 'Reaproveitada', tom: 'cinza' },
}
const TOM_FAIXA = (f: string | null) => (!f ? 'cinza' : /bom|ótimo|otimo|excelente/i.test(f) ? 'verde' : /regular|médio|medio/i.test(f) ? 'laranja' : 'vermelho')

/** Consultas SPC: uso do mês, custo e o histórico (CPF sempre mascarado). */
export function Spc() {
  const [r, setR] = useState<Relatorio | null>(null)
  const [erro, setErro] = useState('')
  const carregar = useCallback(() => {
    setErro('')
    api.get<Relatorio>('/spc/relatorio').then(setR).catch((e) => setErro(e instanceof ErroApi ? e.message : 'Não foi possível carregar.'))
  }, [])
  useEffect(carregar, [carregar])

  const uso = r && r.limite ? Math.min((r.usadas_mes / r.limite) * 100, 100) : 0
  const pag = usePaginaLocal(r?.consultas ?? [])
  return (
    <div className="aparecer">
      <div className="pagina-cabecalho">
        <div className="pagina-titulo">
          <h1>Consultas SPC</h1>
        </div>
      </div>
      {erro && (
        <div className="cartao vidro estado-erro"><AlertCircle size={22} /><div><b>Não foi possível carregar</b><p className="sub">{erro}</p></div>
          <button className="botao botao-vidro" onClick={carregar}><RefreshCw size={16} /> Tentar de novo</button></div>
      )}
      {!r && !erro && <div className="vazio"><Loader2 className="girando" /></div>}
      {r && (
        <>
          <div className="totais tres">
            <div className="total vidro"><span className="resumo-texto"><b className="num">{r.usadas_mes} de {r.limite}</b><span className="mini">consultas no mês</span>
              <span className="medidor fino"><span style={{ width: `${uso}%` }} /></span></span></div>
            <div className="total vidro"><span className="resumo-texto"><b className="num">{moeda(Number(r.custo_mes), true)}</b><span className="mini">custo no mês</span></span></div>
            <div className="total vidro"><span className="resumo-texto"><b className="num">{Math.max(r.limite - r.usadas_mes, 0)}</b><span className="mini">consultas restantes</span></span></div>
          </div>
          <section className="cartao vidro tabela-cartao">
            {r.consultas.length === 0 ? <p className="sub">Nenhuma consulta ainda.</p> : (
              <table className="tabela tabela-dados">
                <thead><tr><th>Data</th><th>Cliente</th><th>Documento</th><th>Resultado</th><th>Quem consultou</th><th>Origem</th><th className="dir">Custo</th></tr></thead>
                <tbody>
                  {pag.itens.map((c) => {
                    const o = ORIGEM[c.origem] ?? { nome: c.origem, tom: 'cinza' }
                    return (
                      <tr key={c.consulta_id}>
                        <td data-rotulo="Data" className="num">{dataCurta(c.em)}/{c.em.slice(2, 4)} {c.em.slice(11, 16)}</td>
                        <td data-rotulo="Cliente"><Link to={c.lead_id && !c.cliente_codigo ? `/leads/${c.lead_id}` : `/clientes/${c.cliente_codigo}`} className="celula-cliente"><b>{c.cliente_nome || (c.cliente_codigo ? `Cód. ${c.cliente_codigo}` : 'Lead')}</b>
                          {c.motivo && <span className="mini">{c.motivo}</span>}</Link></td>
                        <td data-rotulo="Documento" className="num">{c.documento ?? c.cpf}</td>
                        <td data-rotulo="Resultado">{c.status !== 'ok'
                          ? <span className="tag tag-vermelho" title={c.erro ?? ''}>Erro</span>
                          : c.detalhes
                            ? <span className={`tag tag-${c.detalhes.nada_consta ? 'verde' : 'vermelho'}`}>
                              {c.detalhes.nada_consta ? 'Nada consta' : `${c.detalhes.total_restricoes} restr. · ${moeda(c.detalhes.valor_total, true)}`}
                              {c.score != null ? ` · score ${c.score}` : ''}</span>
                            : <span className={`tag tag-${TOM_FAIXA(c.faixa)}`}>{c.score ?? '—'} · {c.faixa ?? 'sem faixa'}</span>}</td>
                        <td data-rotulo="Quem consultou">{c.por ?? '—'}</td>
                        <td data-rotulo="Origem"><span className={`tag tag-${o.tom}`}>{o.nome}</span></td>
                        <td data-rotulo="Custo" className="dir num">{moeda(Number(c.custo), true)}</td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            )}
            <Paginacao {...pag} />
            <p className="mini dica-tabela">O CPF aparece mascarado para proteger os dados pessoais (LGPD); o CNPJ aparece completo. A consulta em si é feita na ficha do cliente por quem está autorizado.</p>
          </section>
        </>
      )}
    </div>
  )
}
