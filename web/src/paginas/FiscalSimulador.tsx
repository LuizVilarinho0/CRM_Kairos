import {
  AlertCircle, Calculator, ChevronDown, Download, History, Loader2, Plus, Printer, Search, Trash2, TriangleAlert, X,
} from 'lucide-react'
import { useEffect, useMemo, useState, type FormEvent } from 'react'
import { api, ErroApi } from '../api'
import { StatusCalculadora } from '../componentes/StatusCalculadora'
import { moeda } from '../formato'
import { ncmFormatado, soDigitos, STATUS_PRODUTO, useStatusCalculadora, useTabelaCst, type ProdutoFiscal } from '../fiscal'
import { useFecharComEsc } from '../ganchos'

// ---------------------------------------------------------------- tipos (iguais aos da API /api/fiscal)
interface Grupo { aliquota: string | null; aliquota_efetiva: string | null; reducao: string | null; valor: string | null; memoria: string | null }
interface ItemRes {
  numero: number; descricao: string; produto_codigo: string | null; ncm: string | null; nbs: string | null
  cst: string; cclass_trib: string; quantidade: string; unidade: string | null; preco_unitario: string; base: string
  estado: 'CALCULADO' | 'CALCULO_SIMULADO' | 'INCONSISTENCIA_ENTRADA' | 'NAO_IMPLEMENTADO' | 'FALHA_TECNICA' | string
  cbs: Grupo | null; ibs_uf: Grupo | null; ibs_mun: Grupo | null; ibs: string | null; is: string | null
  memoria_is?: string | null; tributos: string; preco_final: string | null
  erros: { codigo: string | null; titulo: string | null; detalhe: string | null }[]
  base_legal?: { curto: string | null; texto: string | null; referencia: string | null } | null
}
interface Totais { base: string; cbs: string; ibs: string; is: string; tributos: string; preco_final: string; custo_liquido_cliente: string | null }
interface Resultado {
  id: number; versao_calculadora: string; simulado: boolean; itens_com_erro: number; itens: ItemRes[]; totais: Totais
  titulo?: string | null; por?: string; criado_em?: string; entrada?: { data?: string; uf?: string; municipio?: number; tipo_cliente?: string; modo?: string; margem?: string }
}
interface Linha {
  id: number; criado_em: string; titulo: string | null; por: string; valor_base: string | null
  valor_total_tributos: string | null; itens: number; itens_com_erro: number; versao_calculadora: string
}
interface ItemForm {
  chave: number; produto_codigo: string | null; status?: ProdutoFiscal['status']; descricao: string
  tipo: 'ncm' | 'nbs'; codigo: string; cst: string; cclass_trib: string; quantidade: string; unidade: string; valor: string
}

const num = (t: string) => Number(String(t).replace(/\./g, '').replace(',', '.'))
const valorNum = (t: string) => (t.includes(',') ? num(t) : Number(t))
const hoje = () => new Date().toLocaleDateString('sv-SE')
let seq = 1
const novoItem = (p?: ProdutoFiscal): ItemForm => ({
  chave: seq++, produto_codigo: p?.codigo ?? null, status: p?.status, descricao: p?.descricao ?? '',
  tipo: p?.nbs ? 'nbs' : 'ncm', codigo: p?.nbs ?? p?.ncm ?? '', cst: p?.cst ?? '', cclass_trib: p?.cclass_trib ?? '',
  quantidade: '1', unidade: p?.unidade ?? 'UN', valor: '',
})
const lerLocal = (k: string) => { try { return localStorage.getItem(k) } catch { return null } }
const gravarLocal = (k: string, v: string) => { try { localStorage.setItem(k, v) } catch { /* sem armazenamento */ } }

/** Simulador fiscal: CBS, IBS e IS de uma operação pela calculadora oficial da Receita. */
export function FiscalSimulador() {
  const status = useStatusCalculadora()
  const { tabela } = useTabelaCst()
  const [titulo, setTitulo] = useState('')
  const [data, setData] = useState(hoje())
  const [uf, setUf] = useState(() => lerLocal('fiscal.uf') ?? 'SP')
  const [municipio, setMunicipio] = useState(() => lerLocal('fiscal.municipio') ?? '')
  const [ufs, setUfs] = useState<{ sigla: string; nome: string }[]>([])
  const [municipios, setMunicipios] = useState<{ codigo: number; nome: string }[]>([])
  const [tipoCliente, setTipoCliente] = useState<'PJ' | 'PF'>('PJ')
  const [modo, setModo] = useState<'valor' | 'margem'>('valor')
  const [margem, setMargem] = useState('')
  const [aliq, setAliq] = useState({ cbs: '', ibs_uf: '', ibs_mun: '' })
  const [itens, setItens] = useState<ItemForm[]>([])
  const [escolher, setEscolher] = useState(false)
  const [erro, setErro] = useState('')
  const [ocupado, setOcupado] = useState(false)
  const [resultado, setResultado] = useState<Resultado | null>(null)
  const [historico, setHistorico] = useState<Linha[] | null>(null)

  const ano = Number(data.slice(0, 4))
  const pedeAliquotas = ano >= 2027

  useEffect(() => {
    if (!status?.online) return
    let vivo = true
    api.get<{ sigla: string; nome: string }[]>('/fiscal/tabelas/ufs').then((x) => { if (vivo) setUfs(x) }).catch(() => {})
    return () => { vivo = false }
  }, [status?.online])
  useEffect(() => {
    if (!status?.online || !uf) return
    let vivo = true
    api.get<{ codigo: number; nome: string }[]>(`/fiscal/tabelas/municipios?uf=${uf}`).then((x) => { if (vivo) setMunicipios(x) }).catch(() => {})
    return () => { vivo = false }
  }, [status?.online, uf])
  const recarregarHistorico = () => api.get<Linha[]>('/fiscal/calculos').then(setHistorico).catch(() => setHistorico([]))
  useEffect(() => {
    let vivo = true
    api.get<Linha[]>('/fiscal/calculos').then((x) => { if (vivo) setHistorico(x) }).catch(() => { if (vivo) setHistorico([]) })
    return () => { vivo = false }
  }, [])

  const mudarItem = (chave: number, mud: Partial<ItemForm>) => setItens((l) => l.map((i) => (i.chave === chave ? { ...i, ...mud } : i)))

  const calcular = async (e: FormEvent) => {
    e.preventDefault()
    if (!itens.length) { setErro('Adicione pelo menos um item.'); return }
    if (!municipio) { setErro('Escolha o município de destino.'); return }
    for (const i of itens) {
      const d = soDigitos(i.codigo)
      if (!i.descricao.trim()) { setErro('Preencha a descrição de todos os itens.'); return }
      if (d.length !== (i.tipo === 'ncm' ? 8 : 9)) { setErro(`${i.descricao}: ${i.tipo === 'ncm' ? 'NCM com 8 dígitos' : 'NBS com 9 dígitos'}.`); return }
      if (!i.cst || !i.cclass_trib) { setErro(`${i.descricao}: escolha o CST e a classificação tributária.`); return }
      if (!(valorNum(i.quantidade) > 0)) { setErro(`${i.descricao}: quantidade inválida.`); return }
      if (!(valorNum(i.valor) >= 0) || i.valor === '') { setErro(`${i.descricao}: informe o ${modo === 'valor' ? 'valor unitário' : 'custo unitário'}.`); return }
    }
    if (modo === 'margem' && !(valorNum(margem) >= 0 && valorNum(margem) < 95)) { setErro('Margem entre 0 e 95%.'); return }
    if (pedeAliquotas && (aliq.cbs === '' || aliq.ibs_uf === '' || aliq.ibs_mun === '')) { setErro('A partir de 2027 informe as três alíquotas.'); return }
    setErro(''); setOcupado(true)
    gravarLocal('fiscal.uf', uf); gravarLocal('fiscal.municipio', municipio)
    try {
      const r = await api.post<Resultado>('/fiscal/simular', {
        titulo: titulo.trim() || null, data, uf, municipio: Number(municipio), tipo_cliente: tipoCliente, modo,
        margem: modo === 'margem' ? valorNum(margem) : null,
        aliquotas: pedeAliquotas ? { cbs: valorNum(aliq.cbs), ibs_uf: valorNum(aliq.ibs_uf), ibs_mun: valorNum(aliq.ibs_mun) } : null,
        itens: itens.map((i) => ({
          produto_codigo: i.produto_codigo, descricao: i.descricao.trim(),
          ncm: i.tipo === 'ncm' ? soDigitos(i.codigo) : null, nbs: i.tipo === 'nbs' ? soDigitos(i.codigo) : null,
          cst: i.cst, cclass_trib: i.cclass_trib, quantidade: valorNum(i.quantidade), unidade: i.unidade || 'UN',
          valor_unitario: modo === 'valor' ? valorNum(i.valor) : null, custo_unitario: modo === 'margem' ? valorNum(i.valor) : null,
        })),
      })
      setResultado({ ...r, titulo: titulo.trim() || null })
      recarregarHistorico()
      setTimeout(() => document.getElementById('fiscal-resultado')?.scrollIntoView({ behavior: 'smooth', block: 'start' }), 50)
    } catch (err) {
      setErro(err instanceof ErroApi ? err.message : 'Não foi possível calcular.')
    } finally {
      setOcupado(false)
    }
  }

  const abrir = async (id: number) => {
    try {
      setResultado(await api.get<Resultado>(`/fiscal/calculos/${id}`))
      setTimeout(() => document.getElementById('fiscal-resultado')?.scrollIntoView({ behavior: 'smooth', block: 'start' }), 50)
    } catch (err) {
      setErro(err instanceof ErroApi ? err.message : 'Não foi possível abrir o cálculo.')
    }
  }

  const fora = status && !status.online
  return (
    <div className="aparecer fiscal">
      <div className="pagina-cabecalho">
        <div className="pagina-titulo">
          <h1>Simulador fiscal</h1>
        </div>
        <StatusCalculadora s={status} />
      </div>
      <p className="sub fiscal-intro">CBS, IBS e Imposto Seletivo calculados pela calculadora oficial da Receita Federal (Reforma Tributária, LC 214/2025).
        Todo número deve ser validado pelo contador antes de uso em decisões.</p>
      {fora && <div className="alerta alerta-vermelho"><AlertCircle size={16} />{status?.erro || 'A calculadora fiscal está indisponível.'} Nenhum valor é calculado sem ela.</div>}

      <form className="cartao vidro fiscal-form" onSubmit={calcular}>
        <div className="fiscal-linha">
          <div className="campo fiscal-titulo">
            <label htmlFor="fs-titulo">Título (opcional)</label>
            <input id="fs-titulo" className="entrada" value={titulo} maxLength={150} onChange={(e) => setTitulo(e.target.value)} placeholder="Ex.: Orçamento Metalúrgica Monte Aço" />
          </div>
          <div className="campo">
            <label htmlFor="fs-data">Data da operação</label>
            <input id="fs-data" type="date" className="entrada" value={data} min="2026-01-01" max="2033-12-31" onChange={(e) => setData(e.target.value)} />
          </div>
          <div className="campo">
            <label htmlFor="fs-uf">UF de destino</label>
            <select id="fs-uf" className="entrada" value={uf} onChange={(e) => { setUf(e.target.value); setMunicipio('') }}>
              {(ufs.length ? ufs : [{ sigla: uf, nome: uf }]).map((x) => <option key={x.sigla} value={x.sigla}>{x.sigla}</option>)}
            </select>
          </div>
          <div className="campo fiscal-municipio">
            <label htmlFor="fs-mun">Município de destino</label>
            <select id="fs-mun" className="entrada" value={municipio} onChange={(e) => setMunicipio(e.target.value)}>
              <option value="">{municipios.length ? 'Escolha' : 'Carregando…'}</option>
              {municipios.map((m) => <option key={m.codigo} value={m.codigo}>{m.nome}</option>)}
            </select>
          </div>
        </div>

        <div className="fiscal-linha">
          <fieldset className="grupo-escolha">
            <legend>Cliente</legend>
            <div className="pilulas">
              {(['PJ', 'PF'] as const).map((t) => (
                <button type="button" key={t} className={`pilula ${tipoCliente === t ? 'ativa' : ''}`} aria-pressed={tipoCliente === t} onClick={() => setTipoCliente(t)}>
                  {t === 'PJ' ? 'Empresa (PJ)' : 'Pessoa física'}</button>
              ))}
            </div>
          </fieldset>
          <fieldset className="grupo-escolha">
            <legend>Calcular a partir de</legend>
            <div className="pilulas">
              <button type="button" className={`pilula ${modo === 'valor' ? 'ativa' : ''}`} aria-pressed={modo === 'valor'} onClick={() => setModo('valor')}>Preço de venda</button>
              <button type="button" className={`pilula ${modo === 'margem' ? 'ativa' : ''}`} aria-pressed={modo === 'margem'} onClick={() => setModo('margem')}>Custo + margem</button>
            </div>
          </fieldset>
          {modo === 'margem' && (
            <div className="campo fiscal-margem">
              <label htmlFor="fs-margem">Margem desejada (%)</label>
              <input id="fs-margem" className="entrada num" inputMode="decimal" value={margem} onChange={(e) => setMargem(e.target.value)} placeholder="Ex.: 25" />
            </div>
          )}
        </div>
        {modo === 'margem' && <p className="mini">Preço sem tributos = custo ÷ (1 − margem). A CBS e o IBS são cobrados “por fora”, em cima desse preço.</p>}

        {pedeAliquotas && (
          <div className="fiscal-aliquotas">
            <div className="alerta alerta-laranja"><TriangleAlert size={16} />
              <span>A partir de 2027 a calculadora ainda não tem as alíquotas oficiais. Informe as alíquotas (%) que quer simular:
                o resultado sai marcado como <b>simulado</b>, não oficial.</span></div>
            <div className="fiscal-linha">
              {([['cbs', 'CBS (%)'], ['ibs_uf', 'IBS estadual (%)'], ['ibs_mun', 'IBS municipal (%)']] as const).map(([k, n]) => (
                <div className="campo" key={k}>
                  <label htmlFor={`fs-${k}`}>{n}</label>
                  <input id={`fs-${k}`} className="entrada num" inputMode="decimal" value={aliq[k]} onChange={(e) => setAliq({ ...aliq, [k]: e.target.value })} />
                </div>
              ))}
            </div>
          </div>
        )}

        <div className="fiscal-itens-topo">
          <h2>Itens</h2>
          <div className="fiscal-acoes">
            <button type="button" className="botao botao-sutil" onClick={() => setEscolher(true)}><Search size={15} /> Produto cadastrado</button>
            <button type="button" className="botao botao-sutil" onClick={() => setItens((l) => [...l, novoItem()])}><Plus size={15} /> Item avulso</button>
          </div>
        </div>
        {itens.length === 0 && <p className="sub">Adicione um produto cadastrado (já vem com a classificação fiscal) ou um item avulso.</p>}
        <div className="fiscal-itens">
          {itens.map((i, n) => {
            const classes = tabela?.find((c) => c.codigo === i.cst)?.classificacoes ?? []
            return (
              <div className="fiscal-item" key={i.chave}>
                <div className="fiscal-item-topo">
                  <span className="mini">Item {n + 1}{i.produto_codigo ? ` · cód. ${i.produto_codigo}` : ' · avulso'}</span>
                  {i.status && i.status !== 'validado' && (
                    <span className={`tag tag-${STATUS_PRODUTO[i.status].tom}`}><TriangleAlert size={12} /> Classificação {i.status === 'pendente' ? 'não validada' : 'não cadastrada'}</span>
                  )}
                  <button type="button" className="botao botao-texto botao-icone" aria-label="Tirar item" onClick={() => setItens((l) => l.filter((x) => x.chave !== i.chave))}><Trash2 size={16} /></button>
                </div>
                <div className="fiscal-item-campos">
                  <div className="campo largo">
                    <label>Descrição</label>
                    <input className="entrada" value={i.descricao} maxLength={200} onChange={(e) => mudarItem(i.chave, { descricao: e.target.value })} />
                  </div>
                  <div className="campo">
                    <label>
                      <select className="seletor-mini" value={i.tipo} onChange={(e) => mudarItem(i.chave, { tipo: e.target.value as 'ncm' | 'nbs' })} aria-label="NCM ou NBS">
                        <option value="ncm">NCM</option><option value="nbs">NBS</option>
                      </select>
                    </label>
                    <input className="entrada num" inputMode="numeric" value={i.codigo} maxLength={12} onChange={(e) => mudarItem(i.chave, { codigo: e.target.value })}
                      placeholder={i.tipo === 'ncm' ? '8516.80.90' : '9 dígitos'} />
                  </div>
                  <div className="campo">
                    <label>CST</label>
                    <select className="entrada" value={i.cst} onChange={(e) => mudarItem(i.chave, { cst: e.target.value, cclass_trib: '' })}>
                      <option value="">Escolha</option>
                      {tabela?.map((c) => <option key={c.codigo} value={c.codigo}>{c.codigo} · {c.descricao}</option>)}
                      {i.cst && !tabela?.some((c) => c.codigo === i.cst) && <option value={i.cst}>{i.cst}</option>}
                    </select>
                  </div>
                  <div className="campo">
                    <label>cClassTrib</label>
                    <select className="entrada" value={i.cclass_trib} disabled={!i.cst} onChange={(e) => mudarItem(i.chave, { cclass_trib: e.target.value })}>
                      <option value="">Escolha</option>
                      {classes.map((c) => <option key={c.codigo} value={c.codigo}>{c.codigo} · {c.descricao}</option>)}
                      {i.cclass_trib && !classes.some((c) => c.codigo === i.cclass_trib) && <option value={i.cclass_trib}>{i.cclass_trib}</option>}
                    </select>
                  </div>
                  <div className="campo">
                    <label>Quantidade</label>
                    <input className="entrada num" inputMode="decimal" value={i.quantidade} onChange={(e) => mudarItem(i.chave, { quantidade: e.target.value })} />
                  </div>
                  <div className="campo">
                    <label>{modo === 'valor' ? 'Preço unitário (R$, sem tributos)' : 'Custo unitário (R$)'}</label>
                    <input className="entrada num" inputMode="decimal" value={i.valor} onChange={(e) => mudarItem(i.chave, { valor: e.target.value })} placeholder="0,00" />
                  </div>
                </div>
              </div>
            )
          })}
        </div>

        {erro && <div className="erro-caixa" role="alert"><AlertCircle size={18} />{erro}</div>}
        <div className="fiscal-enviar">
          <button className="botao botao-primario" disabled={ocupado || !!fora}>
            {ocupado ? <Loader2 size={16} className="girando" /> : <Calculator size={16} />} Calcular tributos
          </button>
          <span className="mini">Cada cálculo fica guardado no histórico, com a versão da calculadora.</span>
        </div>
      </form>

      {resultado && <ResultadoFiscal r={resultado} onFechar={() => setResultado(null)} />}

      <section className="cartao vidro tabela-cartao fiscal-historico">
        <h2><History size={18} /> Histórico de cálculos</h2>
        {!historico ? <div className="vazio pequeno"><Loader2 className="girando" size={18} /></div>
          : historico.length === 0 ? <p className="sub">Nenhum cálculo ainda.</p> : (
            <table className="tabela tabela-dados tabela-clicavel">
              <thead><tr><th>Quando</th><th>Título</th><th>Quem</th><th className="dir">Base</th><th className="dir">Tributos</th><th>Calculadora</th></tr></thead>
              <tbody>
                {historico.map((h) => (
                  <tr key={h.id} onClick={() => abrir(h.id)} tabIndex={0} onKeyDown={(e) => { if (e.key === 'Enter') abrir(h.id) }}>
                    <td data-rotulo="Quando" className="num">{new Date(h.criado_em).toLocaleString('pt-BR', { day: '2-digit', month: '2-digit', year: '2-digit', hour: '2-digit', minute: '2-digit' })}</td>
                    <td data-rotulo="Título">{h.titulo || <span className="mini">Cálculo nº {h.id}</span>}<span className="mini"> · {h.itens} {h.itens === 1 ? 'item' : 'itens'}</span>
                      {h.itens_com_erro > 0 && <span className="tag tag-laranja"> {h.itens_com_erro} com erro</span>}</td>
                    <td data-rotulo="Quem">{h.por}</td>
                    <td data-rotulo="Base" className="dir num">{moeda(Number(h.valor_base ?? 0), true)}</td>
                    <td data-rotulo="Tributos" className="dir num">{moeda(Number(h.valor_total_tributos ?? 0), true)}</td>
                    <td data-rotulo="Calculadora" className="mini">{h.versao_calculadora}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
      </section>

      {escolher && <EscolherProduto onFechar={() => setEscolher(false)} onEscolher={(p) => { setItens((l) => [...l, novoItem(p)]); setEscolher(false) }} />}
    </div>
  )
}

const ESTADO: Record<string, { nome: string; tom: string }> = {
  CALCULADO: { nome: 'Calculado', tom: 'verde' }, CALCULO_SIMULADO: { nome: 'Simulado', tom: 'laranja' },
  INCONSISTENCIA_ENTRADA: { nome: 'Dados inconsistentes', tom: 'vermelho' }, NAO_IMPLEMENTADO: { nome: 'Não implementado', tom: 'vermelho' },
  FALHA_TECNICA: { nome: 'Falha técnica', tom: 'vermelho' },
}
const pct = (g: Grupo | null) => (g ? `${(g.aliquota_efetiva ?? g.aliquota ?? '—').toString().replace('.', ',')}%${g.reducao ? ` (redução ${g.reducao.replace('.', ',')}%)` : ''}` : '—')

function ResultadoFiscal({ r, onFechar }: { r: Resultado; onFechar: () => void }) {
  const t = r.totais
  const e = r.entrada
  return (
    <section id="fiscal-resultado" className="cartao vidro fiscal-resultado aparecer">
      <div className="fiscal-resultado-topo">
        <div>
          <h2>{r.titulo || `Cálculo nº ${r.id}`}</h2>
          <p className="mini">Nº {r.id}{r.por ? ` · ${r.por}` : ''}{r.criado_em ? ` · ${new Date(r.criado_em).toLocaleString('pt-BR')}` : ''}
            {e?.data ? ` · operação em ${e.data.split('-').reverse().join('/')}` : ''}{e?.uf ? ` · ${e.uf}` : ''} · Calculadora {r.versao_calculadora}</p>
        </div>
        <div className="fiscal-acoes nao-imprimir">
          <a className="botao botao-sutil" href={`/api/fiscal/calculos/${r.id}/csv`}><Download size={15} /> CSV</a>
          <button type="button" className="botao botao-sutil" onClick={() => window.print()}><Printer size={15} /> Imprimir / PDF</button>
          <button type="button" className="botao botao-texto botao-icone" onClick={onFechar} aria-label="Fechar resultado"><X size={18} /></button>
        </div>
      </div>
      {r.simulado && <div className="alerta alerta-laranja"><TriangleAlert size={16} />Cálculo SIMULADO: usa alíquotas informadas, não oficiais. É uma estimativa.</div>}
      {r.itens_com_erro > 0 && <div className="alerta alerta-vermelho"><AlertCircle size={16} />{r.itens_com_erro} {r.itens_com_erro === 1 ? 'item não foi calculado' : 'itens não foram calculados'} (veja abaixo). Os totais somam só os itens calculados.</div>}

      <div className="fiscal-totais">
        <div><span className="mini">Base (sem tributos)</span><b className="num">{moeda(Number(t.base), true)}</b></div>
        <div><span className="mini">CBS</span><b className="num">{moeda(Number(t.cbs), true)}</b></div>
        <div><span className="mini">IBS</span><b className="num">{moeda(Number(t.ibs), true)}</b></div>
        {Number(t.is) > 0 && <div><span className="mini">Imposto Seletivo</span><b className="num">{moeda(Number(t.is), true)}</b></div>}
        <div><span className="mini">Total de tributos</span><b className="num">{moeda(Number(t.tributos), true)}</b></div>
        <div className="destaque"><span className="mini">Preço final (com tributos)</span><b className="num">{moeda(Number(t.preco_final), true)}</b></div>
        {t.custo_liquido_cliente != null && (
          <div><span className="mini" title="Se o cliente for do regime regular e puder tomar o crédito de CBS/IBS">Custo líquido p/ cliente PJ*</span>
            <b className="num">{moeda(Number(t.custo_liquido_cliente), true)}</b></div>
        )}
      </div>
      {t.custo_liquido_cliente != null && <p className="mini">* Para cliente empresa do regime regular, que pode tomar crédito da CBS e do IBS pagos (o Imposto Seletivo não gera crédito).</p>}

      <div className="fiscal-res-itens">
        {r.itens.map((i) => {
          const st = ESTADO[i.estado] ?? { nome: i.estado, tom: 'cinza' }
          return (
            <div className="fiscal-res-item" key={i.numero}>
              <div className="fiscal-res-cab">
                <div><b>{i.numero}. {i.descricao}</b>
                  <span className="mini"> · {i.ncm ? `NCM ${ncmFormatado(i.ncm)}` : `NBS ${i.nbs}`} · CST {i.cst} · cClassTrib {i.cclass_trib} · {String(i.quantidade).replace('.', ',')} {i.unidade ?? ''} × {moeda(Number(i.preco_unitario), true)}</span></div>
                <span className={`tag tag-${st.tom}`}>{st.nome}</span>
              </div>
              {i.erros.length > 0 ? i.erros.map((x, k) => (
                <div className="alerta alerta-vermelho" key={k}><AlertCircle size={16} /><span><b>{x.codigo}</b> {x.titulo}: {x.detalhe}</span></div>
              )) : (
                <>
                  <table className="tabela fiscal-tabela-item">
                    <thead><tr><th>Tributo</th><th className="dir">Alíquota</th><th className="dir">Valor</th></tr></thead>
                    <tbody>
                      <tr><td>CBS</td><td className="dir num">{pct(i.cbs)}</td><td className="dir num">{moeda(Number(i.cbs?.valor ?? 0), true)}</td></tr>
                      <tr><td>IBS estadual</td><td className="dir num">{pct(i.ibs_uf)}</td><td className="dir num">{moeda(Number(i.ibs_uf?.valor ?? 0), true)}</td></tr>
                      <tr><td>IBS municipal</td><td className="dir num">{pct(i.ibs_mun)}</td><td className="dir num">{moeda(Number(i.ibs_mun?.valor ?? 0), true)}</td></tr>
                      {Number(i.is ?? 0) > 0 && <tr><td>Imposto Seletivo</td><td /><td className="dir num">{moeda(Number(i.is), true)}</td></tr>}
                      <tr className="total-linha"><td>Base {moeda(Number(i.base), true)} + tributos</td><td className="dir num">{moeda(Number(i.tributos), true)}</td><td className="dir num"><b>{moeda(Number(i.preco_final ?? 0), true)}</b></td></tr>
                    </tbody>
                  </table>
                  <details className="fiscal-memoria">
                    <summary><ChevronDown size={14} /> Memória de cálculo e base legal</summary>
                    {i.base_legal && <p><b>Base legal:</b> {i.base_legal.curto}{i.base_legal.texto ? ` · ${i.base_legal.texto}` : ''}</p>}
                    {([['CBS', i.cbs], ['IBS estadual', i.ibs_uf], ['IBS municipal', i.ibs_mun]] as const).map(([n, g]) => g?.memoria && <p key={n}><b>{n}:</b> {g.memoria}</p>)}
                    {i.memoria_is && <p><b>Imposto Seletivo:</b> {i.memoria_is}</p>}
                    {i.base_legal?.referencia && <pre>{i.base_legal.referencia}</pre>}
                  </details>
                </>
              )}
            </div>
          )
        })}
      </div>
      <p className="mini fiscal-aviso-final">Cálculo da calculadora oficial da Receita Federal (fase beta). A legislação da transição ainda pode mudar: valide com o contador antes de usar.</p>
    </section>
  )
}

function EscolherProduto({ onFechar, onEscolher }: { onFechar: () => void; onEscolher: (p: ProdutoFiscal) => void }) {
  const [busca, setBusca] = useState('')
  const [feita, setFeita] = useState('')
  const [lista, setLista] = useState<ProdutoFiscal[] | null>(null)
  const [erro, setErro] = useState('')
  useFecharComEsc(onFechar)
  useEffect(() => { const t = setTimeout(() => setFeita(busca.trim()), 300); return () => clearTimeout(t) }, [busca])
  useEffect(() => {
    let vivo = true
    api.get<{ produtos: ProdutoFiscal[] }>(`/fiscal/produtos?status=todos&busca=${encodeURIComponent(feita)}`)
      .then((x) => { if (vivo) { setLista(x.produtos); setErro('') } })
      .catch((e) => { if (vivo) setErro(e instanceof ErroApi ? e.message : 'Não foi possível carregar.') })
    return () => { vivo = false }
  }, [feita])
  const ordenada = useMemo(() => lista ?? [], [lista])
  return (
    <div className="modal-fundo" role="dialog" aria-modal="true" aria-labelledby="ep-titulo" onClick={onFechar}>
      <div className="modal modal-largo vidro vidro-forte aparecer" onClick={(e) => e.stopPropagation()}>
        <div className="modal-cabecalho">
          <div><h2 id="ep-titulo">Produto cadastrado</h2><p className="sub">Vem com a classificação fiscal (NCM, CST e cClassTrib).</p></div>
          <button type="button" className="botao botao-texto botao-icone" onClick={onFechar} aria-label="Fechar"><X size={20} /></button>
        </div>
        <label className="busca vidro">
          <Search size={16} />
          <input autoFocus value={busca} onChange={(e) => setBusca(e.target.value)} placeholder="Código, descrição ou NCM" aria-label="Buscar produto" />
        </label>
        {erro && <div className="erro-caixa" role="alert"><AlertCircle size={18} />{erro}</div>}
        {!lista && !erro && <div className="vazio pequeno"><Loader2 className="girando" size={18} /></div>}
        <ul className="fiscal-escolha">
          {ordenada.map((p) => {
            const st = STATUS_PRODUTO[p.status]
            return (
              <li key={p.codigo}>
                <button type="button" onClick={() => onEscolher(p)}>
                  <span><b>{p.descricao}</b><span className="mini"> · {p.codigo}{p.ncm ? ` · NCM ${ncmFormatado(p.ncm)}` : p.nbs ? ` · NBS ${p.nbs}` : ''}{p.cclass_trib ? ` · ${p.cst}/${p.cclass_trib}` : ''}</span></span>
                  <span className={`tag tag-${st.tom}`}>{st.nome}</span>
                </button>
              </li>
            )
          })}
          {lista && lista.length === 0 && <li className="sub">Nenhum produto encontrado.</li>}
        </ul>
      </div>
    </div>
  )
}
