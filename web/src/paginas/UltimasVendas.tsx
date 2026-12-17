import { AlertCircle, Download, Loader2, RefreshCw, Search } from 'lucide-react'
import { useCallback, useEffect, useRef, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { api, ErroApi } from '../api'
import { diasTexto } from '../componentes/Pecas'
import { dataCurta, moeda } from '../formato'
import { useSessao } from '../sessao'
import { BotaoFiltros, GrupoFiltro } from '../componentes/Filtros'
import { Paginacao, usePagina } from '../componentes/Paginacao'

const FILTROS = [
  { chave: 'todos', nome: 'Todos' }, { chave: '60', nome: 'Sem comprar 60+ dias' }, { chave: '90', nome: '90+ dias' },
  { chave: '180', nome: '180+ dias' }, { chave: '365', nome: '1 ano+' }, { chave: 'nunca', nome: 'Nunca compraram' },
  { chave: 'novos', nome: 'Novos cadastros' },
]
const ORDENS = [
  { chave: 'recentes', nome: 'Compra mais recente' }, { chave: 'parados', nome: 'Mais tempo sem comprar' },
  { chave: 'valor', nome: 'Quem mais comprou (24 meses)' }, { chave: 'cadastro', nome: 'Cadastro mais recente' },
]
interface Linha {
  codigo: number; nome: string; documento: string | null; vendedor: string | null; oportunidade: boolean
  cadastrado_em: string | null; ultima_compra: string | null; dias_sem_comprar: number | null
  valor_ultima_compra: number | null; valor_12m: number; compras_12m: number; valor_24m: number; status: string
}
const dataLonga = (iso: string | null) => (iso ? `${dataCurta(iso)}/${iso.slice(0, 4)}` : '—')
interface Dados { contagem: Record<string, number>; total?: number; itens: Linha[] }

export function UltimasVendas() {
  const { usuario } = useSessao()
  const gestor = usuario?.perfil === 'gestor'
  const [params, setParams] = useSearchParams()
  const filtro = params.get('filtro') || 'todos'
  const ordem = params.get('ordem') || 'recentes'
  const busca = params.get('busca') || ''
  const vendedor = params.get('vendedor') || ''
  const [texto, setTexto] = useState(busca)
  const [dados, setDados] = useState<Dados | null>(null)
  const [vendedores, setVendedores] = useState<{ id: number; nome: string; ativo: boolean }[]>([])
  const [erro, setErro] = useState('')
  const [carregando, setCarregando] = useState(true)

  const mudar = useCallback((k: string, v: string) => {
    const p = new URLSearchParams(params)
    if (v) p.set(k, v); else p.delete(k)
    setParams(p, { replace: true })
  }, [params, setParams])

  const consulta = () => {
    const q = new URLSearchParams({ filtro, ordem })
    if (busca.trim()) q.set('busca', busca.trim())
    if (vendedor) q.set('vendedor_id', vendedor)
    return q.toString()
  }
  const { ancora, ...pag } = usePagina([filtro, ordem, busca, vendedor])
  const carregar = useCallback(() => {
    setCarregando(true)
    setErro('')
    api.get<Dados>(`/ultimas?${consulta()}&por_pagina=${pag.porPagina}&pagina=${pag.pagina}`)
      .then(setDados)
      .catch((e) => setErro(e instanceof ErroApi ? e.message : 'Não foi possível carregar.'))
      .finally(() => setCarregando(false))
  }, [filtro, ordem, busca, vendedor, pag.pagina, pag.porPagina])  // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(carregar, [carregar])
  useEffect(() => {
    if (gestor) api.get<typeof vendedores>('/vendedores').then(setVendedores).catch(() => setVendedores([]))
  }, [gestor])

  const espera = useRef<number>(undefined)
  const digitar = (v: string) => {
    setTexto(v)
    window.clearTimeout(espera.current)
    espera.current = window.setTimeout(() => mudar('busca', v), 350)
  }

  return (
    <div className="aparecer">
      <div className="pagina-cabecalho">
        <div className="pagina-titulo">
          <h1>Últimas vendas</h1>
        </div>
        <div className="filtros">
          {gestor && (
            <select className="entrada vidro seletor-vendedor" value={vendedor} onChange={(e) => mudar('vendedor', e.target.value)} aria-label="Vendedor">
              <option value="">Toda a empresa</option>
              {vendedores.filter((v) => v.ativo).map((v) => <option key={v.id} value={v.id}>{v.nome}</option>)}
            </select>
          )}
          <a className="botao botao-vidro" href={`/api/ultimas/excel?${consulta()}`} download>
            <Download size={16} /> Exportar para Excel
          </a>
        </div>
      </div>

      <div className="barra-filtros" ref={ancora}>
        <label className="busca vidro">
          <Search size={17} />
          <input type="search" placeholder="Nome, código, CNPJ/CPF…" value={texto} maxLength={80}
            onChange={(e) => digitar(e.target.value)} aria-label="Buscar cliente" />
        </label>
        <BotaoFiltros ligados={(filtro !== 'todos' ? 1 : 0) + (ordem !== 'recentes' ? 1 : 0)}
          aoLimpar={() => { const p = new URLSearchParams(params); p.delete('filtro'); p.delete('ordem'); setParams(p, { replace: true }) }}>
          <GrupoFiltro titulo="Clientes" valor={filtro} aoMudar={(k) => mudar('filtro', k === 'todos' ? '' : k)}
            opcoes={FILTROS.map((f) => ({ ...f, n: dados?.contagem[f.chave] ?? '' }))} />
          <GrupoFiltro titulo="Ordenar por" valor={ordem} opcoes={ORDENS} aoMudar={(k) => mudar('ordem', k === 'recentes' ? '' : k)} />
        </BotaoFiltros>
      </div>

      {erro && (
        <div className="cartao vidro estado-erro">
          <AlertCircle size={22} /><div><b>Não foi possível carregar</b><p className="sub">{erro}</p></div>
          <button className="botao botao-vidro" onClick={carregar}><RefreshCw size={16} /> Tentar de novo</button>
        </div>
      )}
      {!dados && carregando && <div className="vazio"><Loader2 className="girando" /></div>}
      {dados && (
        <section className={`cartao vidro tabela-cartao ${carregando ? 'atualizando' : ''}`}>
          {dados.itens.length === 0 ? <p className="sub">Nenhum cliente neste filtro.</p> : (
            <table className="tabela tabela-dados">
              <thead>
                <tr>
                  <th>Cliente</th>
                  {gestor && <th>Vendedor</th>}
                  <th>Cadastro</th><th>Última compra</th><th className="dir">Valor da última</th>
                  <th className="dir">12 meses</th><th className="dir">24 meses</th>
                </tr>
              </thead>
              <tbody>
                {dados.itens.map((l) => (
                  <tr key={l.codigo}>
                    <td data-rotulo="Cliente">
                      <Link to={`/clientes/${l.codigo}`} className="celula-cliente">
                        <b>{l.nome}</b><span className="mini">Cód. {l.codigo}{l.documento ? ` · ${l.documento}` : ''}</span>
                      </Link>
                    </td>
                    {gestor && <td data-rotulo="Vendedor">{l.oportunidade ? <span className="tag tag-verde">Oportunidade</span> : l.vendedor}</td>}
                    <td data-rotulo="Cadastro" className="num">{dataLonga(l.cadastrado_em)}</td>
                    <td data-rotulo="Última compra">
                      {l.ultima_compra ? <span><span className="num">{dataLonga(l.ultima_compra)}</span>
                        <span className={`mini dias ${(l.dias_sem_comprar ?? 0) > 180 ? 'parado' : ''}`}> · {diasTexto(l.dias_sem_comprar)}</span></span>
                        : <span className="mini">nunca comprou</span>}
                    </td>
                    <td data-rotulo="Valor da última" className="dir num">{l.valor_ultima_compra != null ? moeda(l.valor_ultima_compra, true) : '—'}</td>
                    <td data-rotulo="12 meses" className="dir num">{moeda(l.valor_12m)}</td>
                    <td data-rotulo="24 meses" className="dir num">{moeda(l.valor_24m)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </section>
      )}
      {dados && <Paginacao {...pag} total={dados.total ?? dados.itens.length} carregando={carregando} />}
    </div>
  )
}
