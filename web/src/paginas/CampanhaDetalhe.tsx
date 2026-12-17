import { AlertCircle, ArrowLeft, Ban, CalendarDays, CheckCircle2, Loader2, NotebookPen, Pencil, RefreshCw, Trophy } from 'lucide-react'
import { useCallback, useEffect, useState, type ReactNode } from 'react'
import { Link, useParams } from 'react-router-dom'
import { api, ErroApi, type Ficha } from '../api'
import { avisar } from '../componentes/Aviso'
import { EditorCampanha } from '../componentes/EditorCampanha'
import { RegistrarContato } from '../componentes/RegistrarContato'
import { dataCurta, moeda, pct } from '../formato'
import { useSessao } from '../sessao'
import { BotaoFiltros, GrupoFiltro } from '../componentes/Filtros'
import { Paginacao, usePaginaLocal } from '../componentes/Paginacao'
import { periodoTexto, SITUACAO, type CampanhaResumo } from './Campanhas'

interface Detalhe extends CampanhaResumo {
  produtos_nomes: { codigo: string; descricao: string }[]
  por_vendedor: { id: number; nome: string; valor?: number; clientes?: number }[]
  por_produto: { produto: string; descricao: string; quantidade: number; valor: number }[]
  publico: { codigo: number; nome: string; categoria: string; ultima_compra: string | null; valor_24m: number
    vendedor: string | null; oportunidade: boolean; comprou: number | null; contatado_em: string | null }[]
}
const CATEG: Record<string, string> = { geral: 'Geral', plastico: 'Indústria plástica', borracha: 'Indústria da borracha', alimenticio: 'Indústria alimentícia' }

export function CampanhaDetalhe() {
  const { id } = useParams()
  const { usuario } = useSessao()
  const gestor = usuario?.perfil === 'gestor'
  const [c, setC] = useState<Detalhe | null>(null)
  const [erro, setErro] = useState('')
  const [editar, setEditar] = useState(false)
  const [cancelar, setCancelar] = useState(false)
  const [contato, setContato] = useState<{ codigo: number; nome: string; f: Ficha } | null>(null)
  const [filtro, setFiltro] = useState<'todos' | 'faltam' | 'compraram'>('todos')

  const carregar = useCallback(() => {
    setErro('')
    api.get<Detalhe>(`/campanhas/${Number(id)}`).then(setC)
      .catch((e) => setErro(e instanceof ErroApi ? e.message : 'Não foi possível abrir a campanha.'))
  }, [id])
  useEffect(carregar, [carregar])

  const abrirContato = async (codigo: number, nome: string) => {
    try {
      setContato({ codigo, nome, f: await api.get<Ficha>(`/clientes/${codigo}`) })
    } catch (e) {
      avisar(e instanceof ErroApi ? e.message : 'Não foi possível abrir o cliente.', true)
    }
  }
  const confirmarCancelar = async () => {
    try {
      await api.post(`/campanhas/${Number(id)}/cancelar`)
      avisar('Campanha cancelada')
      setCancelar(false)
      carregar()
    } catch (e) {
      avisar(e instanceof ErroApi ? e.message : 'Não foi possível cancelar.', true)
    }
  }

  if (erro) return (
    <div className="aparecer">
      <Link to="/campanhas" className="botao botao-texto voltar"><ArrowLeft size={16} /> Campanhas</Link>
      <div className="cartao vidro estado-erro"><AlertCircle size={22} /><div><b>Não foi possível abrir</b><p className="sub">{erro}</p></div>
        <button className="botao botao-vidro" onClick={carregar}><RefreshCw size={16} /> Tentar de novo</button></div>
    </div>
  )
  if (!c) return <div className="vazio"><Loader2 className="girando" /></div>

  const s = SITUACAO[c.situacao]
  const meta = c.meta_valor ? Number(c.meta_valor) : null
  const p = meta ? (Number(c.realizado) / meta) * 100 : null
  const publico = c.publico.filter((x) => filtro === 'todos' || (filtro === 'compraram' ? x.comprou : !x.comprou))
  const comprou = c.publico.filter((x) => x.comprou).length
  return (
    <div className="aparecer">
      <Link to="/campanhas" className="botao botao-texto voltar"><ArrowLeft size={16} /> Campanhas</Link>
      <section className="cartao vidro ficha-topo">
        <div className="ficha-titulo">
          <div className="linha-tags"><span className={`tag tag-${s.tom}`}>{s.nome}</span>
            {c.situacao === 'vigente' && <span className="tag tag-cinza">{c.dias_restantes} dia(s) restantes</span>}</div>
          <h1>{c.nome}</h1>
          {c.descricao && <p className="sub">{c.descricao}</p>}
          <span className="mini linha"><CalendarDays size={14} /> {periodoTexto(c)}</span>
          <div className="linha-tags">
            {c.grupos.map((g) => <span key={g} className="tag tag-azul">{g}</span>)}
            {c.produtos_nomes.map((x) => <span key={x.codigo} className="tag tag-azul" title={x.codigo}>{x.descricao}</span>)}
            {c.categorias.map((x) => <span key={x} className="tag tag-cinza">{CATEG[x] ?? x}</span>)}
            {c.sem_compra_dias && <span className="tag tag-cinza">Sem comprar há {c.sem_compra_dias}+ dias</span>}
            {c.incluir_oportunidades && <span className="tag tag-verde">Inclui oportunidades</span>}
          </div>
          {gestor && c.ativa && (
            <div className="acoes-rapidas">
              <button className="botao botao-vidro" onClick={() => setEditar(true)}><Pencil size={16} /> Editar</button>
              <button className="botao botao-vidro perigo" onClick={() => setCancelar(true)}><Ban size={16} /> Cancelar campanha</button>
            </div>
          )}
        </div>
        <div className="campanha-placar">
          <span className="rotulo">Vendido</span>
          <b className="num">{moeda(Number(c.realizado))}</b>
          {meta && <span className="mini">de {moeda(meta)} · {pct(p)}</span>}
          {p != null && <div className="medidor"><span style={{ width: `${Math.min(p, 100)}%` }} data-batida={p >= 100} /></div>}
          {c.meu_realizado != null && <span className="mini">Você: <b>{moeda(Number(c.meu_realizado))}</b></span>}
        </div>
      </section>

      <div className="ficha-grade">
        <section className="cartao vidro">
          <h2>Público da campanha</h2>
          <p className="mini">{c.publico.length} cliente(s) se encaixam · {comprou} já compraram no período</p>
          <div className="publico-filtros">
            <BotaoFiltros ligados={filtro !== 'todos' ? 1 : 0} aoLimpar={() => setFiltro('todos')}>
              <GrupoFiltro titulo="Público" valor={filtro} aoMudar={(k) => setFiltro(k as typeof filtro)}
                opcoes={[{ chave: 'todos', nome: 'Todos', n: c.publico.length }, { chave: 'faltam', nome: 'Ainda não compraram', n: c.publico.length - comprou },
                  { chave: 'compraram', nome: 'Já compraram', n: comprou }]} />
            </BotaoFiltros>
          </div>
          <PublicoPaginado itens={publico} zerarCom={[filtro]} render={(x) => (
              <li key={x.codigo} className="vidro-sutil">
                <Link to={`/clientes/${x.codigo}`} className="celula-cliente">
                  <b>{x.nome}</b>
                  <span className="mini">
                    {x.oportunidade ? 'Oportunidade' : x.vendedor} · {x.ultima_compra ? `última compra ${dataCurta(x.ultima_compra)}/${x.ultima_compra.slice(2, 4)}` : 'nunca comprou'}
                    {x.contatado_em ? ` · contatado em ${dataCurta(x.contatado_em)}` : ''}
                  </span>
                </Link>
                {x.comprou ? <span className="tag tag-verde"><CheckCircle2 size={13} /> {moeda(Number(x.comprou))}</span>
                  : c.situacao === 'vigente' && (
                    <button className="botao botao-vidro" onClick={() => abrirContato(x.codigo, x.nome)}><NotebookPen size={15} /> Contato</button>
                  )}
              </li>
            )} />
        </section>

        <div className="coluna-ficha">
          <section className="cartao vidro">
            <h2><Trophy size={18} /> Por vendedor</h2>
            <ol className="ranking">
              {c.por_vendedor.map((v, i) => (
                <li key={v.id}><span className="ranking-pos num">{i + 1}</span>
                  <div className="ranking-info"><div className="linha ranking-nome"><b>{v.nome}</b>
                    {v.valor != null && <span className="num">{moeda(Number(v.valor))}</span>}</div>
                    {v.clientes != null && <span className="mini">{v.clientes} cliente(s)</span>}</div></li>
              ))}
            </ol>
            {!gestor && <p className="mini">Dos colegas, só a posição.</p>}
          </section>
          <section className="cartao vidro">
            <h2>Por produto</h2>
            {c.por_produto.length === 0 ? <p className="sub">Nenhuma venda ainda.</p> : (
              <table className="tabela">
                <thead><tr><th>Produto</th><th className="dir">Qtd.</th><th className="dir">Valor</th></tr></thead>
                <tbody>{c.por_produto.map((x) => (
                  <tr key={x.produto}><td>{x.descricao}<span className="mini"> · {x.produto}</span></td>
                    <td className="dir num">{Number(x.quantidade).toLocaleString('pt-BR')}</td><td className="dir num">{moeda(Number(x.valor))}</td></tr>
                ))}</tbody>
              </table>
            )}
          </section>
        </div>
      </div>

      {editar && (
        <EditorCampanha id={c.id} nomesProdutos={c.produtos_nomes}
          inicial={{ nome: c.nome, descricao: c.descricao, inicio: c.inicio.slice(0, 10), fim: c.fim.slice(0, 10), meta_valor: c.meta_valor,
            produtos: c.produtos, grupos: c.grupos, categorias: c.categorias, sem_compra_dias: c.sem_compra_dias,
            incluir_oportunidades: c.incluir_oportunidades }}
          onFechar={() => setEditar(false)} onSalva={() => { setEditar(false); avisar('Campanha salva'); carregar() }} />
      )}
      {cancelar && (
        <div className="modal-fundo" role="dialog" aria-modal="true" onClick={() => setCancelar(false)}>
          <div className="modal vidro vidro-forte aparecer" onClick={(e) => e.stopPropagation()}>
            <h2>Cancelar a campanha?</h2>
            <p className="sub">"{c.nome}" deixa de aparecer para os vendedores. O histórico de contatos continua guardado.</p>
            <div className="modal-botoes">
              <button className="botao botao-vidro" onClick={() => setCancelar(false)} autoFocus>Voltar</button>
              <button className="botao botao-primario perigo-cheio" onClick={confirmarCancelar}>Cancelar campanha</button>
            </div>
          </div>
        </div>
      )}
      {contato && (
        <RegistrarContato cliente={{ codigo: contato.codigo, nome: contato.nome, telefone: contato.f.cliente.telefone, email: contato.f.cliente.email }}
          marca={contato.f.acesso.marca} campanhas={contato.f.campanhas} campanhaInicial={c.id}
          onFechar={() => setContato(null)} onSalvo={(m) => { setContato(null); avisar(m); carregar() }} />
      )}
    </div>
  )
}

/** Lista do público da campanha em páginas (componente à parte: a tela tem retornos antes da lista). */
function PublicoPaginado<T extends { codigo: number }>({ itens, zerarCom, render }: { itens: T[]; zerarCom: unknown[]; render: (x: T) => ReactNode }) {
  const { ancora, ...pag } = usePaginaLocal(itens, zerarCom)
  return (
    <>
      <div ref={ancora}><ul className="publico">{pag.itens.map(render)}</ul></div>
      <Paginacao {...pag} />
    </>
  )
}
