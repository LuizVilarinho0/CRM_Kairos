import {
  AlertCircle, ArrowDownRight, ArrowUpRight, CalendarDays, ChevronLeft, ChevronRight, Loader2, RefreshCw,
} from 'lucide-react'
import { useCallback, useEffect, useState, type CSSProperties, type ReactNode } from 'react'
import { api, ErroApi } from '../api'
import { mesAtual, mesCurto, moeda, nomeMes, nomeMesTitulo, nomeProprio, pct, somarMes } from '../formato'
import { NumeroAnimado } from '../componentes/NumeroAnimado'
import { GraficoMes } from '../graficos/GraficoMes'
import { GraficoMeses } from '../graficos/GraficoMeses'
import { useSessao } from '../sessao'

interface Documentos { qtd: number; valor: number }
interface Ranking { id: number; nome: string; meta?: number | null; realizado?: number; pct: number | null; pct_projecao: number | null }
interface DadosPainel {
  mes: string; hoje: string; vendedor_id: number | null
  meta: number | null; realizado: number; projecao: number | null
  dias_uteis: number; dias_passados: number; por_dia_necessario: number | null
  mes_anterior: number; mesmo_mes_ano_passado: number
  diario: { dia: string; valor: number }[]
  meses: { mes: string; valor: number; meta: number | null }[]
  documentos: Record<'orcamento' | 'pedido' | 'faturado', Documentos>
  pedidos_em_aberto: Documentos
  ranking: Ranking[]
}

/**
 * Dashboard: uma faixa com os 5 números do mês em cima; embaixo o gráfico do mês com o ranking ao lado
 * e, por último, funil, 12 meses e comparativos. Grafite na interface, azul só nos dados.
 */
export function Painel() {
  const { usuario } = useSessao()
  const gestor = usuario?.perfil === 'gestor'
  const [mes, setMes] = useState(mesAtual)
  const [vendedor, setVendedor] = useState('')
  const [vendedores, setVendedores] = useState<{ id: number; nome: string; ativo: boolean }[]>([])
  const [dados, setDados] = useState<DadosPainel | null>(null)
  const [erro, setErro] = useState('')
  const [carregando, setCarregando] = useState(true)

  const carregar = useCallback(async () => {
    setCarregando(true)
    setErro('')
    try {
      const q = new URLSearchParams({ mes })
      if (vendedor) q.set('vendedor_id', vendedor)
      setDados(await api.get<DadosPainel>(`/painel?${q}`))
    } catch (e) {
      setErro(e instanceof ErroApi ? e.message : 'Não foi possível carregar.')
    } finally {
      setCarregando(false)
    }
  }, [mes, vendedor])

  useEffect(() => { carregar() }, [carregar])
  useEffect(() => {
    if (gestor) api.get<typeof vendedores>('/vendedores').then(setVendedores).catch(() => setVendedores([]))
  }, [gestor])

  const futuro = mes >= mesAtual()
  return (
    <div className="painel aparecer">
      <div className="pagina-cabecalho">
        <div className="pagina-titulo">
          <h1>Dashboard</h1>
        </div>
        <div className="filtros">
          <div className="seletor-mes vidro" role="group" aria-label="Mês">
            <button className="botao botao-texto botao-icone" onClick={() => setMes(somarMes(mes, -1))} aria-label="Mês anterior">
              <ChevronLeft size={18} />
            </button>
            <span className="seletor-mes-nome"><CalendarDays size={16} />{nomeMesTitulo(mes)}</span>
            <button className="botao botao-texto botao-icone" onClick={() => setMes(somarMes(mes, 1))} disabled={futuro}
              aria-label="Próximo mês">
              <ChevronRight size={18} />
            </button>
          </div>
          {gestor && (
            <select className="entrada vidro seletor-vendedor" value={vendedor} onChange={(e) => setVendedor(e.target.value)}
              aria-label="Vendedor">
              <option value="">Toda a empresa</option>
              {vendedores.filter((v) => v.ativo).map((v) => <option key={v.id} value={v.id}>{v.nome}</option>)}
            </select>
          )}
        </div>
      </div>

      {erro && (
        <div className="cartao vidro estado-erro">
          <AlertCircle size={22} />
          <div><b>Não foi possível carregar o Dashboard</b><p className="sub">{erro}</p></div>
          <button className="botao botao-vidro" onClick={carregar}><RefreshCw size={16} /> Tentar de novo</button>
        </div>
      )}

      {!dados && carregando && !erro && <Esqueleto />}

      {dados && (
        <div className={`painel-grade ${carregando ? 'atualizando' : ''}`} aria-busy={carregando}>
          <Numeros d={dados} />
          <VendasDoMes d={dados} />
          <RankingCartao itens={dados.ranking} meuId={dados.vendedor_id} gestor={gestor} />
          <Funil d={dados} />
          <section className="cartao vidro">
            <div className="cartao-topo">
              <div>
                <h2>Últimos 12 meses</h2>
                <p className="mini">Vendido em cada mês{dados.meses.some((m) => m.meta) ? ' e a meta' : ''}</p>
              </div>
            </div>
            <GraficoMeses meses={dados.meses} />
          </section>
          <Comparativos d={dados} />
        </div>
      )}
    </div>
  )
}

/* ---------------------------------------------------------------- peças */

function Dinheiro({ v }: { v: number }) {
  return <NumeroAnimado valor={Number(v)} formatar={(x) => moeda(x)} />
}

/** Variação em texto colorido com seta: "↑ +4,2% vs. mês anterior". */
function Variacao({ atual, antes, nome }: { atual: number; antes: number; nome: string }) {
  if (!antes) return <span className="kpi-nota">Sem vendas {nome}</span>
  const v = ((atual - antes) / antes) * 100
  const sobe = v >= 0
  return (
    <span className="kpi-nota">
      <span className={sobe ? 'sobe' : 'desce'}>
        {sobe ? <ArrowUpRight size={14} /> : <ArrowDownRight size={14} />}{sobe ? '+' : ''}{pct(v)}
      </span>
      {' '}{nome}
    </span>
  )
}

/** Selo pequeno com fundo claro: verde (bom), vermelho (ruim), laranja (atenção) ou cinza. */
function Selo({ tom = 'neutro', children }: { tom?: 'bom' | 'ruim' | 'atencao' | 'neutro'; children: ReactNode }) {
  return <span className={`selo-num selo-${tom} num`}>{children}</span>
}

function Kpi({ rotulo, valor, nota, indice }: { rotulo: string; valor: ReactNode; nota: ReactNode; indice: number }) {
  return (
    <section className="cartao kpi" style={{ '--i': indice } as CSSProperties}>
      <span className="kpi-rotulo">{rotulo}</span>
      <div className="kpi-valor">{valor}</div>
      <div className="kpi-rodape">{nota}</div>
    </section>
  )
}

function Numeros({ d }: { d: DadosPainel }) {
  const p = d.meta ? (d.realizado / d.meta) * 100 : null
  const emAndamento = d.dias_uteis > 0 && d.dias_passados < d.dias_uteis
  const esperado = d.meta && emAndamento ? (d.meta * d.dias_passados) / d.dias_uteis : null
  const pProj = d.meta && d.projecao != null ? (d.projecao / d.meta) * 100 : null
  return (
    <div className="painel-numeros">
      <Kpi indice={0} rotulo={`Vendido em ${nomeMes(d.mes.slice(0, 7)).split(' ')[0]}`} valor={<Dinheiro v={d.realizado} />}
        nota={<Variacao atual={d.realizado} antes={d.mes_anterior} nome="vs. mês anterior" />} />
      <Kpi indice={1} rotulo="Meta do mês"
        valor={p != null ? <NumeroAnimado valor={p} formatar={(v) => pct(v)} /> : '—'}
        nota={d.meta ? (
          <div className="kpi-meta">
            <div className="medidor fino" role="meter" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(p ?? 0)}
              aria-label="Percentual da meta">
              <span style={{ width: `${Math.min(p ?? 0, 100)}%` }} data-batida={(p ?? 0) >= 100} />
              {esperado != null && (
                <i className="medidor-marca" style={{ left: `${(esperado / d.meta) * 100}%` }}
                  title={`Esperado até hoje: ${moeda(esperado)}`} />
              )}
            </div>
            <span className="kpi-nota">de {moeda(d.meta)}</span>
          </div>
        ) : <span className="kpi-nota">Sem meta cadastrada</span>} />
      <Kpi indice={2} rotulo="Projeção do mês" valor={d.projecao != null ? <Dinheiro v={d.projecao} /> : '—'}
        nota={pProj != null ? (
          <span className="kpi-nota">
            <span className={pProj >= 100 ? 'sobe' : 'desce'}>
              {pProj >= 100 ? <ArrowUpRight size={14} /> : <ArrowDownRight size={14} />}{pct(pProj)}
            </span>{' '}da meta
          </span>
        ) : <span className="kpi-nota">Ritmo dos dias úteis até hoje</span>} />
      {d.meta && d.realizado >= d.meta ? (
        /* meta batida: o banco manda 0 em "falta por dia"; mostra quanto passou da meta */
        <Kpi indice={3} rotulo="Acima da meta" valor={<Dinheiro v={d.realizado - d.meta} />}
          nota={<span className="kpi-nota"><span className="sobe"><ArrowUpRight size={14} />Meta batida</span> · {d.dias_passados} de {d.dias_uteis} dias úteis</span>} />
      ) : (
        <Kpi indice={3} rotulo="Falta vender por dia útil"
          valor={d.por_dia_necessario != null ? <Dinheiro v={d.por_dia_necessario} /> : '—'}
          nota={<span className="kpi-nota">{d.dias_passados} de {d.dias_uteis} dias úteis</span>} />
      )}
      <Kpi indice={4} rotulo="Pedidos em aberto" valor={<Dinheiro v={d.pedidos_em_aberto.valor} />}
        nota={<span className="kpi-nota">{d.pedidos_em_aberto.qtd} pedido(s) não faturados</span>} />
    </div>
  )
}

function VendasDoMes({ d }: { d: DadosPainel }) {
  const emAndamento = d.dias_uteis > 0 && d.dias_passados < d.dias_uteis
  const esperado = d.meta && emAndamento ? (d.meta * d.dias_passados) / d.dias_uteis : null
  const diferenca = esperado != null ? d.realizado - esperado : null
  return (
    <section className="cartao vidro largo">
      <div className="cartao-topo">
        <div>
          <h2>Vendas do mês</h2>
          <p className="mini">Acumulado das notas faturadas{d.meta ? ' e o ritmo necessário para bater a meta' : ''}</p>
        </div>
        <div className="cartao-selos">
          {d.meta ? <Selo>Meta {moeda(d.meta)}</Selo> : null}
          {diferenca != null && (
            <Selo tom={diferenca >= 0 ? 'bom' : 'atencao'}>
              {diferenca >= 0 ? 'À frente do ritmo' : 'Abaixo do ritmo'} {diferenca >= 0 ? '+' : '−'}{moeda(Math.abs(diferenca))}
            </Selo>
          )}
        </div>
      </div>
      <GraficoMes mes={d.mes.slice(0, 7)} hoje={d.hoje.slice(0, 10)} diario={d.diario} meta={d.meta} />
    </section>
  )
}

function RankingCartao({ itens, meuId, gestor }: { itens: Ranking[]; meuId: number | null; gestor: boolean }) {
  return (
    <section className="cartao vidro ranking-cartao">
      <div className="cartao-topo">
        <div>
          <h2>Ranking da equipe</h2>
          <p className="mini">Pelo percentual da meta do mês{gestor ? '' : ' (dos colegas, só o percentual)'}</p>
        </div>
      </div>
      {itens.length === 0 ? <p className="sub">Sem vendedores com meta neste mês.</p> : (
        <>
          <div className="ranking-cabecalho" aria-hidden="true"><span>Vendedor</span><span>Da meta</span></div>
          <ol className="ranking">
            {itens.map((r, i) => (
              <li key={r.id} data-eu={r.id === meuId} style={{ '--i': i } as CSSProperties}>
                <span className="ranking-pos num">{i + 1}</span>
                <div className="ranking-info">
                  <b title={r.nome}>{nomeProprio(r.nome)}</b>
                  {r.realizado != null && <span className="mini num">{moeda(r.realizado)}{r.meta ? ` de ${moeda(r.meta)}` : ''}</span>}
                  <div className="medidor fino"><span style={{ width: `${Math.min(r.pct ?? 0, 100)}%` }} data-batida={(r.pct ?? 0) >= 100} /></div>
                </div>
                <Selo tom={r.pct == null ? 'neutro' : r.pct >= 100 ? 'bom' : 'neutro'}>{r.pct != null ? pct(r.pct) : 'sem meta'}</Selo>
              </li>
            ))}
          </ol>
        </>
      )}
    </section>
  )
}

function Funil({ d }: { d: DadosPainel }) {
  const etapas = [
    { nome: 'Orçamentos', ...d.documentos.orcamento },
    { nome: 'Pedidos', ...d.documentos.pedido },
    { nome: 'Faturado', ...d.documentos.faturado },
  ]
  const base = Number(etapas[0].valor)
  return (
    <section className="cartao vidro funil-cartao">
      <div className="cartao-topo">
        <div>
          <h2>Funil do mês</h2>
          <p className="mini">Documentos emitidos no mês (sem os cancelados)</p>
        </div>
      </div>
      <ol className="funil">
        {etapas.map((e, i) => (
          <li key={e.nome} style={{ '--i': i } as CSSProperties}>
            <div className="funil-linha">
              <span className="funil-nome">{e.nome}</span>
              <b className="num"><NumeroAnimado valor={e.qtd} formatar={(v) => String(Math.round(v))} /></b>
              <span className="funil-valor num">{moeda(Number(e.valor))}</span>
              {i > 0 && etapas[i - 1].qtd > 0
                ? <Selo>{pct((e.qtd / etapas[i - 1].qtd) * 100)}</Selo>
                : <span className="selo-vazio" />}
            </div>
            <div className="medidor fino">
              <span style={{ width: `${Math.max(2, base ? (Number(e.valor) / base) * 100 : 0)}%` }} />
            </div>
          </li>
        ))}
      </ol>
      {etapas[0].qtd > 0 && (
        <div className="funil-rodape">
          <span className="kpi-rotulo">Conversão do mês</span>
          <span><b className="num">{pct((etapas[2].qtd / etapas[0].qtd) * 100)}</b> dos orçamentos viraram nota</span>
          <span className="mini">O selo de cada etapa compara com a etapa anterior.</span>
        </div>
      )}
    </section>
  )
}

function Comparativos({ d }: { d: DadosPainel }) {
  const anteriores = d.meses.slice(0, -1).map((m) => ({ ...m, valor: Number(m.valor) })).filter((m) => m.valor > 0)
  const media = anteriores.length ? anteriores.reduce((s, m) => s + m.valor, 0) / anteriores.length : null
  const melhor = anteriores.reduce<(typeof anteriores)[number] | null>((b, m) => (!b || m.valor > b.valor ? m : b), null)
  const linhas: { nome: string; detalhe?: string; valor: number | null }[] = [
    { nome: 'Mês anterior', valor: Number(d.mes_anterior) },
    { nome: nomeMesTitulo(somarMes(d.mes.slice(0, 7), -12)), detalhe: 'Mesmo mês, ano passado', valor: Number(d.mesmo_mes_ano_passado) },
    { nome: 'Média mensal', detalhe: `${anteriores.length} meses anteriores`, valor: media },
    { nome: 'Melhor mês', detalhe: melhor ? mesCurto(melhor.mes) : undefined, valor: melhor?.valor ?? null },
  ]
  return (
    <section className="cartao vidro">
      <div className="cartao-topo">
        <div>
          <h2>Comparativos</h2>
          <p className="mini">O vendido em {nomeMes(d.mes.slice(0, 7)).split(' ')[0]} ({moeda(d.realizado)}) contra</p>
        </div>
      </div>
      <ul className="comparativos">
        {linhas.map((l) => {
          const v = l.valor ? ((d.realizado - l.valor) / l.valor) * 100 : null
          return (
            <li key={l.nome}>
              <div>
                <span className="comparativo-nome">{l.nome}</span>
                {l.detalhe && <span className="mini">{l.detalhe}</span>}
              </div>
              <span className="comparativo-valor num">{l.valor ? moeda(l.valor) : '—'}</span>
              {v != null
                ? <Selo tom={v >= 0 ? 'bom' : 'ruim'}>{v >= 0 ? '+' : ''}{pct(v)}</Selo>
                : <span className="selo-vazio" />}
            </li>
          )
        })}
      </ul>
    </section>
  )
}

function Esqueleto() {
  return (
    <div className="painel-grade" aria-label="Carregando">
      <div className="painel-numeros">
        {[0, 1, 2, 3, 4].map((i) => <section key={i} className="cartao vidro kpi esqueleto">{i === 0 && <Loader2 className="girando" />}</section>)}
      </div>
      <section className="cartao vidro largo esqueleto alto" />
      <section className="cartao vidro esqueleto alto" />
    </div>
  )
}
