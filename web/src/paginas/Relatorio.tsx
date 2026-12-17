import { AlertCircle, CalendarRange, Download, FileText, Loader2, Receipt, RefreshCw, Search, Users, Wallet } from 'lucide-react'
import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { api, ErroApi } from '../api'
import { dataCurta, mesCurto, moeda, dataIso } from '../formato'
import { useSessao } from '../sessao'
import { BotaoFiltros, GrupoFiltro } from '../componentes/Filtros'
import { Paginacao, usePaginaLocal } from '../componentes/Paginacao'

const AGRUPAR = [
  { chave: 'cliente', nome: 'Por cliente' }, { chave: 'produto', nome: 'Por produto' },
  { chave: 'grupo', nome: 'Por linha de produto' }, { chave: 'vendedor', nome: 'Por vendedor', gestor: true },
  { chave: 'mes', nome: 'Por mês' }, { chave: 'notas', nome: 'Notas fiscais' },
]
interface Linha {
  chave: string | number; nome: string; cliente_codigo?: number; docs: number; clientes?: number
  quantidade?: number; ultima?: string; valor: number; numero?: string; emitido_em?: string; vendedor?: string
}
interface Resultado { linhas: Linha[]; total_valor: number; total_docs: number; total_clientes: number; agrupar: string }

function periodos() {
  const h = new Date()
  const a = h.getFullYear(), m = h.getMonth()
  return [
    { nome: 'Este mês', de: dataIso(new Date(a, m, 1)), ate: dataIso(h) },
    { nome: 'Mês passado', de: dataIso(new Date(a, m - 1, 1)), ate: dataIso(new Date(a, m, 0)) },
    { nome: 'Últimos 3 meses', de: dataIso(new Date(a, m - 2, 1)), ate: dataIso(h) },
    { nome: 'Este ano', de: dataIso(new Date(a, 0, 1)), ate: dataIso(h) },
    { nome: 'Últimos 12 meses', de: dataIso(new Date(a, m - 11, 1)), ate: dataIso(h) },
  ]
}
const dataLonga = (d?: string) => (d ? `${dataCurta(d)}/${d.slice(0, 4)}` : '—')

export function Relatorio() {
  const { usuario } = useSessao()
  const gestor = usuario?.perfil === 'gestor'
  const [params, setParams] = useSearchParams()
  const padrao = periodos()[0]
  const de = params.get('de') || padrao.de
  const ate = params.get('ate') || padrao.ate
  const agrupar = params.get('agrupar') || 'cliente'
  const busca = params.get('busca') || ''
  const vendedor = params.get('vendedor') || ''
  const [texto, setTexto] = useState(busca)
  const [r, setR] = useState<Resultado | null>(null)
  const [vendedores, setVendedores] = useState<{ id: number; nome: string; ativo: boolean }[]>([])
  const [erro, setErro] = useState('')
  const [carregando, setCarregando] = useState(true)

  const mudar = useCallback((m: Record<string, string>) => {
    const p = new URLSearchParams(params)
    for (const [k, v] of Object.entries(m)) { if (v) p.set(k, v); else p.delete(k) }
    setParams(p, { replace: true })
  }, [params, setParams])

  const consulta = () => {
    const q = new URLSearchParams({ de, ate, agrupar })
    if (busca.trim()) q.set('busca', busca.trim())
    if (vendedor) q.set('vendedor_id', vendedor)
    return q.toString()
  }
  const carregar = useCallback(() => {
    if (!de || !ate) return
    setCarregando(true)
    setErro('')
    api.get<Resultado>(`/relatorio?${consulta()}`).then(setR)
      .catch((e) => setErro(e instanceof ErroApi ? e.message : 'Não foi possível carregar.'))
      .finally(() => setCarregando(false))
  }, [de, ate, agrupar, busca, vendedor])  // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(carregar, [carregar])
  useEffect(() => {
    if (gestor) api.get<typeof vendedores>('/vendedores').then(setVendedores).catch(() => setVendedores([]))
  }, [gestor])

  const espera = useRef<number>(undefined)
  const digitar = (v: string) => {
    setTexto(v)
    window.clearTimeout(espera.current)
    espera.current = window.setTimeout(() => mudar({ busca: v }), 350)
  }

  const g = r?.agrupar ?? agrupar
  const maior = Math.max(...(r?.linhas ?? []).map((l) => Number(l.valor)), 1)
  const total = Number(r?.total_valor ?? 0)
  const { ancora, ...pag } = usePaginaLocal(r?.linhas ?? [], [de, ate, agrupar, busca, vendedor])
  return (
    <div className="aparecer">
      <div className="pagina-cabecalho">
        <div className="pagina-titulo">
          <h1>Relatório de vendas</h1>
        </div>
        <div className="filtros">
          {gestor && (
            <select className="entrada vidro seletor-vendedor" value={vendedor} onChange={(e) => mudar({ vendedor: e.target.value })} aria-label="Vendedor">
              <option value="">Toda a empresa</option>
              {vendedores.filter((v) => v.ativo).map((v) => <option key={v.id} value={v.id}>{v.nome}</option>)}
            </select>
          )}
          <a className="botao botao-vidro" href={`/api/relatorio/excel?${consulta()}`} download><Download size={16} /> Exportar para Excel</a>
        </div>
      </div>

      <section className="cartao vidro periodo">
        <div className="periodo-datas">
          <CalendarRange size={18} />
          <label className="campo-data"><span className="mini">De</span>
            <input type="date" className="entrada" value={de} max={ate} onChange={(e) => e.target.value && mudar({ de: e.target.value })} /></label>
          <label className="campo-data"><span className="mini">Até</span>
            <input type="date" className="entrada" value={ate} min={de} onChange={(e) => e.target.value && mudar({ ate: e.target.value })} /></label>
        </div>
        <div className="pilulas">
          {periodos().map((p) => (
            <button key={p.nome} className={`pilula ${p.de === de && p.ate === ate ? 'ativa' : ''}`} onClick={() => mudar({ de: p.de, ate: p.ate })}>{p.nome}</button>
          ))}
        </div>
      </section>

      <div className="barra-filtros" ref={ancora}>
        <label className="busca vidro">
          <Search size={17} />
          <input type="search" value={texto} maxLength={80} onChange={(e) => digitar(e.target.value)} aria-label="Buscar"
            placeholder={g === 'produto' || g === 'grupo' ? 'Produto, código, linha…' : 'Cliente, código, nota…'} />
        </label>
        <BotaoFiltros ligados={agrupar !== 'cliente' ? 1 : 0} aoLimpar={() => mudar({ agrupar: '' })}>
          <GrupoFiltro titulo="Agrupar por" valor={agrupar} opcoes={AGRUPAR.filter((a) => !a.gestor || gestor)}
            aoMudar={(k) => mudar({ agrupar: k === 'cliente' ? '' : k })} />
        </BotaoFiltros>
      </div>

      {erro && (
        <div className="cartao vidro estado-erro">
          <AlertCircle size={22} /><div><b>Não foi possível carregar</b><p className="sub">{erro}</p></div>
          <button className="botao botao-vidro" onClick={carregar}><RefreshCw size={16} /> Tentar de novo</button>
        </div>
      )}
      {!r && carregando && <div className="vazio"><Loader2 className="girando" /></div>}
      {r && (
        <>
          <div className="totais">
            <Total icone={<Wallet size={18} />} nome="Vendido" valor={moeda(total)} />
            <Total icone={<Receipt size={18} />} nome="Notas" valor={r.total_docs.toLocaleString('pt-BR')} />
            <Total icone={<Users size={18} />} nome="Clientes" valor={r.total_clientes.toLocaleString('pt-BR')} />
            <Total icone={<FileText size={18} />} nome="Valor médio por nota" valor={r.total_docs ? moeda(total / r.total_docs) : '—'} />
          </div>
          <section className={`cartao vidro tabela-cartao ${carregando ? 'atualizando' : ''}`}>
            {r.linhas.length === 0 ? <p className="sub">Nenhuma venda neste período.</p> : (
              <table className="tabela tabela-dados">
                <thead><tr>{cabecalho(g)}</tr></thead>
                <tbody>
                  {pag.itens.map((l) => (
                    <tr key={String(l.chave)}>
                      {celulas(g, l)}
                      <td data-rotulo="Valor" className="dir num celula-valor">
                        <b>{moeda(Number(l.valor), true)}</b>
                        {g !== 'notas' && (
                          <span className="barra-parte" aria-hidden="true"><i style={{ width: `${(Number(l.valor) / maior) * 100}%` }} /></span>
                        )}
                        {g !== 'notas' && total > 0 && <span className="mini">{((Number(l.valor) / total) * 100).toLocaleString('pt-BR', { maximumFractionDigits: 1 })}% do total</span>}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
            {r.linhas.length >= 2000 && <p className="mini">A lista mostra as 2.000 maiores. Use a busca ou um período menor para ver o resto.</p>}
          </section>
          <Paginacao {...pag} />
        </>
      )}
    </div>
  )
}

function Total({ icone, nome, valor }: { icone: ReactNode; nome: string; valor: string }) {
  return (
    <div className="total vidro">
      <span className="indicador-icone">{icone}</span>
      <span className="resumo-texto"><b>{valor}</b><span className="mini">{nome}</span></span>
    </div>
  )
}

function cabecalho(g: string) {
  const v = <th className="dir">Valor</th>
  switch (g) {
    case 'produto': return <><th>Produto</th><th className="dir">Quantidade</th><th className="dir">Notas</th><th className="dir">Clientes</th>{v}</>
    case 'grupo': return <><th>Linha de produto</th><th className="dir">Quantidade</th><th className="dir">Notas</th><th className="dir">Clientes</th>{v}</>
    case 'vendedor': return <><th>Vendedor</th><th className="dir">Notas</th><th className="dir">Clientes</th>{v}</>
    case 'mes': return <><th>Mês</th><th className="dir">Notas</th><th className="dir">Clientes</th>{v}</>
    case 'notas': return <><th>Data</th><th>Nota</th><th>Cliente</th><th>Vendedor</th>{v}</>
    default: return <><th>Cliente</th><th className="dir">Notas</th><th>Última compra</th>{v}</>
  }
}

function celulas(g: string, l: Linha) {
  const n = (x?: number) => (x ?? 0).toLocaleString('pt-BR')
  const cliente = (cod?: number, nome?: string) => (cod
    ? <Link to={`/clientes/${cod}`} className="celula-cliente"><b>{nome}</b><span className="mini">Cód. {cod}</span></Link> : <b>{nome}</b>)
  switch (g) {
    case 'produto':
    case 'grupo':
      return <>
        <td data-rotulo={g === 'produto' ? 'Produto' : 'Linha'}><b>{l.nome}</b>{g === 'produto' && <span className="mini"> · {l.chave}</span>}</td>
        <td data-rotulo="Quantidade" className="dir num">{Number(l.quantidade ?? 0).toLocaleString('pt-BR')}</td>
        <td data-rotulo="Notas" className="dir num">{n(l.docs)}</td>
        <td data-rotulo="Clientes" className="dir num">{n(l.clientes)}</td>
      </>
    case 'vendedor':
    case 'mes':
      return <>
        <td data-rotulo={g === 'mes' ? 'Mês' : 'Vendedor'}><b>{g === 'mes' ? mesCurto(`${l.nome}-01`) : l.nome}</b></td>
        <td data-rotulo="Notas" className="dir num">{n(l.docs)}</td>
        <td data-rotulo="Clientes" className="dir num">{n(l.clientes)}</td>
      </>
    case 'notas':
      return <>
        <td data-rotulo="Data" className="num">{dataLonga(l.emitido_em)}</td>
        <td data-rotulo="Nota">{l.numero}</td>
        <td data-rotulo="Cliente">{cliente(l.cliente_codigo, l.nome)}</td>
        <td data-rotulo="Vendedor">{l.vendedor || '—'}</td>
      </>
    default:
      return <>
        <td data-rotulo="Cliente">{cliente(l.cliente_codigo, l.nome)}</td>
        <td data-rotulo="Notas" className="dir num">{n(l.docs)}</td>
        <td data-rotulo="Última compra" className="num">{dataLonga(l.ultima)}</td>
      </>
  }
}
