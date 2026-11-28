import { AlertCircle, Check, CircleCheck, Loader2, ShieldCheck, TriangleAlert, X } from 'lucide-react'
import { useEffect, useRef, useState, type FormEvent } from 'react'
import { api, ErroApi } from '../api'
import { moeda } from '../formato'
import { useFecharComEsc } from '../ganchos'

interface Restricao { nome: string; quantidade: number; valor: number | null; ultima: string | null }
interface Detalhes {
  nome: string | null; situacao: string | null; restricoes: Restricao[]; secoes: string[]
  total_restricoes: number; valor_total: number; consultas_recentes: number | null; nada_consta: boolean
  alertas?: string[]; dias_consultas?: number | null; probabilidade_inadimplencia?: number | null; risco?: string | null
  base_incompleta?: boolean
}
export interface ConsultaSpc {
  consulta_id: number; em: string; origem: 'spc' | 'teste' | 'simulado' | 'cache'; status: 'ok' | 'erro' | 'pendente'
  score: number | null; faixa: string | null; telefone: string | null; email: string | null; erro: string | null
  tipo: 'CPF' | 'CNPJ'; detalhes: Detalhes | null; resposta?: unknown; por: string | null
  reaproveitada?: boolean; reaproveitada_de?: string
}
interface Situacao {
  pode: boolean; ligado: boolean; modo: 'desligado' | 'simulado' | 'teste' | 'producao'; aviso: string | null
  motivos: string[]; usadas?: number; limite?: number; cache_dias?: number; custo?: number; ultima?: ConsultaSpc | null
}

const quando = (iso: string) =>
  new Date(iso).toLocaleString('pt-BR', { day: '2-digit', month: '2-digit', year: '2-digit', hour: '2-digit', minute: '2-digit' })
const dataBr = (iso: string) => iso.slice(0, 10).split('-').reverse().join('/')

/** Ficha do cliente ou do lead: análise de crédito no SPC (só consulta). O documento vem do cadastro, nunca da tela.
 *  caminho: '/clientes/123/spc' ou '/leads/45/spc'. */
export function CartaoSpc({ caminho, nome }: { caminho: string; nome: string }) {
  const [s, setS] = useState<Situacao | null>(null)
  const [erro, setErro] = useState('')
  const [abrir, setAbrir] = useState(false)
  useEffect(() => {
    let vivo = true
    api.get<Situacao>(caminho)
      .then((x) => { if (vivo) setS(x) })
      .catch((e) => { if (vivo) setErro(e instanceof ErroApi ? e.message : 'Não foi possível carregar.') })
    return () => { vivo = false }
  }, [caminho])

  const ultima = s?.ultima ?? null
  // uma consulta boa vale pelo prazo do reaproveitamento: consultar de novo daria o mesmo resultado
  const podeConsultar = !!s?.pode && s.ligado && (!ultima || ultima.status === 'erro')
  return (
    <section className="cartao vidro cartao-spc">
      <h2><ShieldCheck size={18} /> Análise de crédito (SPC)</h2>
      {erro && <p className="sub">{erro}</p>}
      {!s && !erro && <div className="vazio pequeno"><Loader2 className="girando" size={18} /></div>}
      {s && !s.pode && <p className="sub">Para consultar o SPC, peça autorização ao administrador.</p>}
      {s?.pode && !s.ligado && <p className="sub">{s.aviso}</p>}
      {s?.pode && s.ligado && !ultima && (
        <p className="sub">Nenhuma consulta nos últimos {s.cache_dias ?? 30} dias.</p>
      )}
      {ultima && <ResultadoSpc r={ultima} />}
      {s?.pode && s.ligado && (
        <div className="spc-rodape">
          {podeConsultar
            ? <button className="botao botao-sutil" onClick={() => setAbrir(true)}><ShieldCheck size={15} /> {ultima ? 'Consultar de novo' : 'Consultar SPC'}</button>
            : <span className="mini">Vale por {s.cache_dias ?? 30} dias. Depois disso dá para consultar de novo.</span>}
          {s.modo === 'producao' && s.limite != null && <span className="mini">{s.usadas} de {s.limite} consultas no mês</span>}
        </div>
      )}
      {abrir && s && (
        <ConfirmarSpc caminho={caminho} nome={nome} s={s} onFechar={() => setAbrir(false)}
          onPronto={(r) => { setAbrir(false); setS({ ...s, ultima: r, usadas: (s.usadas ?? 0) + (r.origem === 'spc' && r.status === 'ok' ? 1 : 0) }) }} />
      )}
    </section>
  )
}

function ResultadoSpc({ r }: { r: ConsultaSpc }) {
  const d = r.detalhes
  const selo = r.origem === 'simulado' ? 'Simulação (resultado fictício)' : r.origem === 'teste' ? 'Ambiente de teste do SPC'
    : r.origem === 'cache' || r.reaproveitada ? 'Reaproveitada (sem custo)' : null
  return (
    <div className="spc-resultado">
      <div className="spc-quando">
        <span className="mini">Consultado em {quando(r.reaproveitada_de ?? r.em)}{r.por ? ` · ${r.por}` : ''}</span>
        {selo && <span className={`tag ${r.origem === 'simulado' || r.origem === 'teste' ? 'tag-laranja' : ''}`}>{selo}</span>}
      </div>
      {r.status === 'erro' ? (
        <div className="alerta alerta-vermelho"><AlertCircle size={16} />{r.erro || 'A consulta não deu certo.'}</div>
      ) : d && (
        <>
          {d.nada_consta ? (
            <div className="spc-destaque bom"><CircleCheck size={18} /><div><b>Nada consta</b>
              <span className="mini">{d.secoes.length ? `Sem ocorrências em: ${d.secoes.join(', ')}` : 'Sem restrições encontradas'}</span></div></div>
          ) : (
            <div className="spc-destaque ruim"><TriangleAlert size={18} /><div>
              <b>{d.total_restricoes} {d.total_restricoes === 1 ? 'restrição' : 'restrições'} · {moeda(d.valor_total, true)}</b>
              <span className="mini">Confira antes de vender a prazo.</span></div></div>
          )}
          {(d.alertas ?? []).map((a) => <div key={a} className="alerta alerta-laranja"><TriangleAlert size={16} />{a}</div>)}
          {d.base_incompleta && <div className="alerta alerta-cinza"><AlertCircle size={16} />Parte das bases do SPC estava fora do ar nesta consulta: o resultado pode estar incompleto.</div>}
          {d.restricoes.length > 0 && (
            <ul className="spc-lista">
              {d.restricoes.map((x) => (
                <li key={x.nome}>
                  <span>{x.nome}<span className="mini">{x.quantidade}×{x.ultima ? ` · última em ${dataBr(x.ultima)}` : ''}</span></span>
                  <b className="num">{x.valor != null ? moeda(x.valor, true) : '—'}</b>
                </li>
              ))}
            </ul>
          )}
          <dl className="campos uma-coluna spc-campos">
            {r.score != null && <div><dt>Score</dt><dd><span className="num">{r.score}</span>{r.faixa ? <span className="mini"> · {r.faixa}</span> : null}</dd></div>}
            {(d.risco || d.probabilidade_inadimplencia != null) && <div><dt>Risco de inadimplência</dt><dd>{[d.risco && d.risco.charAt(0) + d.risco.slice(1).toLowerCase(), d.probabilidade_inadimplencia != null && `${d.probabilidade_inadimplencia.toLocaleString('pt-BR')}% de chance`].filter(Boolean).join(' · ')}</dd></div>}
            {d.situacao && <div><dt>Situação do {r.tipo}</dt><dd>{d.situacao}</dd></div>}
            {d.nome && <div><dt>Nome no SPC</dt><dd>{d.nome}</dd></div>}
            {(r.telefone || r.email) && <div><dt>Contato no SPC</dt><dd>{[r.telefone, r.email].filter(Boolean).join(' · ')}</dd></div>}
            {d.consultas_recentes != null && <div><dt>Consultas de outras empresas{d.dias_consultas ? ` (${d.dias_consultas} dias)` : ''}</dt><dd>{d.consultas_recentes}</dd></div>}
          </dl>
        </>
      )}
      {r.resposta != null && (
        <details className="spc-bruto">
          <summary>Resposta completa do SPC (só no ambiente de teste)</summary>
          <pre>{JSON.stringify(r.resposta, null, 2)}</pre>
        </details>
      )}
    </div>
  )
}

function ConfirmarSpc({ caminho, nome, s, onFechar, onPronto }: {
  caminho: string; nome: string; s: Situacao; onFechar: () => void; onPronto: (r: ConsultaSpc) => void
}) {
  const [motivos, setMotivos] = useState<string[]>([])
  const [senha, setSenha] = useState('')
  const [erro, setErro] = useState('')
  const [ocupado, setOcupado] = useState(false)
  const campoSenha = useRef<HTMLInputElement>(null)
  useFecharComEsc(onFechar, ocupado)
  const consultar = async (e: FormEvent) => {
    e.preventDefault()
    if (!motivos.length) { setErro('Escolha pelo menos um motivo da consulta.'); return }
    if (!senha) { setErro('Digite a sua senha para confirmar.'); campoSenha.current?.focus(); return }
    setErro('')
    setOcupado(true)
    try {
      onPronto(await api.post<ConsultaSpc>(caminho, { motivos: s.motivos.filter((x) => motivos.includes(x)), senha }))
    } catch (err) {
      setErro(err instanceof ErroApi ? err.message : 'Não foi possível consultar.')
      setSenha('')
      setOcupado(false)
      setTimeout(() => campoSenha.current?.focus(), 0)
    }
  }
  const real = s.modo === 'producao'
  return (
    <div className="modal-fundo" role="dialog" aria-modal="true" aria-labelledby="spc-titulo" onClick={() => !ocupado && onFechar()}>
      <form className="modal vidro vidro-forte aparecer" onClick={(e) => e.stopPropagation()} onSubmit={consultar}>
        <div className="modal-cabecalho">
          <div>
            <h2 id="spc-titulo">Consultar SPC</h2>
            <p className="sub">{nome}</p>
          </div>
          <button type="button" className="botao botao-texto botao-icone" onClick={onFechar} disabled={ocupado} aria-label="Fechar"><X size={20} /></button>
        </div>
        <div className="aviso-caixa"><AlertCircle size={18} /><span>
          {real
            ? <>Consulta real{s.custo ? `, com custo de ${moeda(s.custo, true)}` : ', com custo'}. Fica registrado quem consultou e o motivo.
              {s.limite != null && <> Este mês: {s.usadas} de {s.limite}.</>}</>
            : s.modo === 'teste' ? 'Ambiente de teste do SPC: os dados não são reais e não há custo.'
              : 'Simulação: o resultado é fictício, serve só para conhecer a tela.'}
          {' '}Se o mesmo documento foi consultado nos últimos {s.cache_dias ?? 30} dias, o resultado é reaproveitado sem custo.
        </span></div>
        <fieldset className="grupo-escolha">
          <legend>Motivo da consulta <span className="mini">(pode marcar mais de um)</span></legend>
          <div className="pilulas">
            {s.motivos.map((x) => (
              <button type="button" key={x} className={`pilula ${motivos.includes(x) ? 'ativa' : ''}`} aria-pressed={motivos.includes(x)}
                onClick={() => setMotivos((m) => (m.includes(x) ? m.filter((y) => y !== x) : [...m, x]))} disabled={ocupado}>
                {motivos.includes(x) && <Check size={14} />}{x}</button>
            ))}
          </div>
        </fieldset>
        <div className="campo spc-senha">
          <label htmlFor="spc-senha">Confirme a sua senha</label>
          <input id="spc-senha" ref={campoSenha} className="entrada" type="password" autoComplete="current-password"
            value={senha} maxLength={200} onChange={(e) => setSenha(e.target.value)} disabled={ocupado} />
          <span className="mini">A mesma senha de entrar no Kairos. Errar 5 vezes bloqueia o acesso por alguns minutos.</span>
        </div>
        {erro && <div className="erro-caixa" role="alert"><AlertCircle size={18} />{erro}</div>}
        <div className="modal-botoes">
          <button type="button" className="botao botao-vidro" onClick={onFechar} disabled={ocupado}>Cancelar</button>
          <button className="botao botao-primario" disabled={ocupado}>
            {ocupado ? <><Loader2 size={16} className="girando" /> Consultando…</> : 'Consultar'}
          </button>
        </div>
      </form>
    </div>
  )
}
