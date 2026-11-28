import { AlertCircle, Download, Loader2, RefreshCw, Search } from 'lucide-react'
import { useCallback, useEffect, useRef, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { api, ErroApi } from '../api'
import { diasTexto } from '../componentes/Pecas'
import { dataCurta, moeda } from '../formato'
import { useSessao } from '../sessao'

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

export function UltimasVendas() {
  const { usuario } = useSessao()
  const gestor = usuario?.perfil === 'gestor'
  const [params, setParams] = useSearchParams()
  const filtro = params.get('filtro') || 'todos'
  const ordem = params.get('ordem') || 'recentes'
  const busca = params.get('busca') || ''
  const vendedor = params.get('vendedor') || ''
  const [texto, setTexto] = useState(busca)
  const [dados, setDados] = useState<{ contagem: Record<string, number>; itens: Linha[] } | null>(null)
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
  const carregar = useCallback(() => {
    setCarregando(true)
    setErro('')
    api.get<{ contagem: Record<string, number>; itens: Linha[] }>(`/ultimas?${consulta()}`)
      .then(setDados)
      .catch((e) => setErro(e instanceof ErroApi ? e.message : 'Não foi possível carregar.'))
      .finally(() => setCarregando(false))
  }, [filtro, ordem, busca, vendedor])  // eslint-disable-line react-hooks/exhaustive-deps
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

      <div className="barra-filtros">
        <div className="pilulas">
          {FILTROS.map((f) => (
            <button key={f.chave} className={`pilula ${filtro === f.chave ? 'ativa' : ''}`} aria-pressed={filtro === f.chave}
              onClick={() => mudar('filtro', f.chave === 'todos' ? '' : f.chave)}>
              {f.nome} <span className="num">{dados?.contagem[f.chave] ?? ''}</span>
            </button>
          ))}
        </div>
      </div>
      <div className="barra-filtros">
        <label className="busca vidro">
          <Search size={17} />
          <input type="search" placeholder="Nome, código, CNPJ/CPF…" value={texto} maxLength={80}
            onChange={(e) => digitar(e.target.value)} aria-label="Buscar cliente" />
        </label>
        <label className="ordenar vidro">
          <span className="mini">Ordenar por</span>
          <select value={ordem} onChange={(e) => mudar('ordem', e.target.value === 'recentes' ? '' : e.target.value)}>
            {ORDENS.map((o) => <option key={o.chave} value={o.chave}>{o.nome}</option>)}
          </select>
        </label>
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
          {dados.itens.length >= 500 && <p className="mini">Mostrando os 500 primeiros. Use a busca ou exporte para o Excel (até 2.000).</p>}
        </section>
      )}
    </div>
  )
}
