import {
  AlertCircle, ArrowRightLeft, Bot, CalendarClock, Flag, Loader2, Phone, RotateCcw, Trash2,
  Unlock, X,
} from 'lucide-react'
import { useCallback, useMemo, useState, type FormEvent } from 'react'
import { createPortal } from 'react-dom'
import { Link } from 'react-router-dom'
import { api, ErroApi } from '../api'
import { dataCurta, hojeIso } from '../formato'
import { celular, cnpjFormatado, fone, lerTabela, TOM_SITUACAO, type Lead } from '../leads'
import { avisar } from './Aviso'
import { IconeWhatsApp } from './IconeWhatsApp'
import { Confirmar, FormularioModal } from './FormularioModal'
import { linkWhatsApp, Prioridade } from './Pecas'
import { useFecharComEsc } from '../ganchos'
import { CANAIS, RESULTADOS } from './RegistrarContato'

const msgErro = (e: unknown, padrao: string) => (e instanceof ErroApi ? e.message : padrao)

/** Com quem está o lead (etiqueta). */
export function Dono({ l }: { l: Lead }) {
  if (l.vendedor) return <span className="tag tag-roxo">Passado para {l.vendedor}</span>
  if (l.cliente?.vendedor) return <span className="tag tag-cinza">Carteira de {l.cliente.vendedor}</span>
  if (l.contato_feito_por) {
    return <span className={`tag ${l.acesso.pode && l.acesso.dono ? 'tag-verde' : 'tag-cinza'}`}>
      Contato feito por {l.contato_feito_por_nome}{l.contato_feito_em ? ` · ${dataCurta(l.contato_feito_em)}` : ''}
    </span>
  }
  return <span className="tag tag-verde">Livre</span>
}

export function Telefones({ lista }: { lista: string[] }) {
  if (!lista.length) return <span className="mini">Sem telefone</span>
  return (
    <span className="telefones-lead">
      {lista.map((t) => (
        <span key={t} className="telefone-lead">
          {celular(t) && linkWhatsApp(t) ? (
            <a href={linkWhatsApp(t)!} className="zap-mini" target="_blank" rel="noopener noreferrer" aria-label={`WhatsApp ${fone(t)}`}
              title="Abrir no WhatsApp"><IconeWhatsApp size={14} /></a>
          ) : <Phone size={14} aria-hidden="true" className="icone-telefone" />}
          <a href={`tel:+55${t}`} className="num" title="Ligar">{fone(t)}</a>
        </span>
      ))}
    </span>
  )
}

export type Vendedor = { id: number; nome: string; ativo: boolean }
export type LinhaLeadDados = Lead & { tipo: 'lead'; prioridade: number; motivo_prioridade: string }

/**
 * Janelas e ações dos leads dentro da lista de Oportunidades: abrir o detalhe, importar (gestor), passar e
 * descartar. `modais` vai no fim da página; o resto é passado para cada LinhaLead.
 */
export function useAcoesLead(onMudou: () => void) {
  const [contato, setContato] = useState<Lead | null>(null)
  const [importar, setImportar] = useState(false)
  const [passar, setPassar] = useState<{ l: Lead; v: Vendedor } | null>(null)
  const [descartar, setDescartar] = useState<Lead | null>(null)

  const acao = useCallback(async (url: string, corpo: unknown, msg: string) => {
    try {
      await api.post(url, corpo)
      avisar(msg)
      onMudou()
    } catch (e) {
      avisar(msgErro(e, 'Não foi possível concluir.'), true)
    }
  }, [onMudou])

  const modais = (
    <>
      {contato && <RegistrarContatoLead lead={contato} onFechar={() => setContato(null)}
        onSalvo={() => { setContato(null); onMudou() }} />}
      {importar && <ImportarLeads onFechar={() => setImportar(false)} onImportado={() => { setImportar(false); onMudou() }} />}
      {passar && (
        <Confirmar titulo="Passar o lead?" rotulo="Passar"
          texto={<><b>{passar.l.nome}</b> fica só com <b>{passar.v.nome}</b>.
            {passar.l.contato_feito_por ? ` A marcação de ${passar.l.contato_feito_por_nome} é removida.` : ''}</>}
          onFechar={() => setPassar(null)}
          onConfirmar={async () => {
            await api.post(`/leads/${passar.l.id}/passar`, { vendedor_id: passar.v.id })
            avisar(`${passar.l.nome} passou para ${passar.v.nome}`)
            setPassar(null)
            onMudou()
          }} />
      )}
      {descartar && (
        <FormularioModal titulo="Descartar lead?" rotuloSalvar="Descartar"
          sub={`${descartar.nome} sai da lista de todos. Dá para restaurar depois, em "Descartados".`}
          campos={[{ chave: 'motivo', rotulo: 'Motivo', tipo: 'area', obrigatorio: true, max: 300, largo: true }]}
          onFechar={() => setDescartar(null)}
          onSalvar={async (v) => {
            await api.post(`/leads/${descartar.id}/descartar`, { motivo: v.motivo.trim() })
            avisar('Lead descartado')
            setDescartar(null)
            onMudou()
          }} />
      )}
    </>
  )
  return { registrar: setContato, importar: () => setImportar(true), passar: (l: Lead, v: Vendedor) => setPassar({ l, v }),
    descartar: setDescartar, acao, modais }
}
export type AcoesLead = ReturnType<typeof useAcoesLead>

/** Um lead do OpenBot (ou importado) na lista de Oportunidades, no mesmo formato das linhas de cliente. */
export function LinhaLead({ l, gestor, vendedores, acoes }: {
  l: LinhaLeadDados; gestor: boolean; vendedores: Vendedor[]; acoes: AcoesLead
}) {
  const s = TOM_SITUACAO[l.situacao]
  const descartado = !!l.descartado_em
  return (
    <div className={`linha-cliente vidro ${descartado ? 'inativo' : ''}`}>
      <Prioridade valor={l.prioridade} motivo={l.motivo_prioridade} />
      <Link to={`/leads/${l.id}`} className="linha-cliente-info">
        <b className="linha-cliente-nome">{l.nome}</b>
        <span className="mini">
          {[l.cidade && `${l.cidade}${l.uf ? `/${l.uf}` : ''}`, l.cnpj && cnpjFormatado(l.cnpj),
            `${l.origem}${l.rodada ? ` · ${l.rodada}` : ''}`].filter(Boolean).join(' · ')}
        </span>
        {l.oferta && <span className="mini oferta-lead">Oferecer: {l.oferta}</span>}
        <span className="mini">{descartado ? `Descartado: ${l.descarte_motivo}` : l.rotulo}</span>
      </Link>
      <div className="linha-cliente-tags">
        <span className="tag tag-azul" title="Pesquisado pelo OpenBot (ou importado)"><Bot size={12} aria-hidden="true" /> {l.origem}</span>
        <span className={`tag tag-${s.tom}`}>{s.nome}</span>
        {l.nota && <span className="tag tag-cinza">Nota {l.nota}</span>}
        {l.status !== 'Novo' && <span className="tag tag-cinza">{l.status}</span>}
        {!descartado && <Dono l={l} />}
        {l.proximo_contato && <span className="tag tag-amarelo">Retornar {dataCurta(l.proximo_contato)}</span>}
      </div>
      <div className="linha-acoes">
        {descartado ? (
          <button className="botao botao-vidro" onClick={() => acoes.acao(`/leads/${l.id}/restaurar`, {}, 'Lead restaurado')}>
            <RotateCcw size={15} /> Restaurar
          </button>
        ) : (
          <>
            {!gestor && l.acesso.marca && (
              <button className="botao botao-primario" onClick={() => acoes.registrar(l)}><Flag size={16} /> Contato feito</button>
            )}
            {gestor && l.contato_feito_por && (
              <button className="botao botao-vidro" onClick={() => acoes.acao(`/leads/${l.id}/liberar`, {}, 'Lead liberado para todos')}>
                <Unlock size={15} /> Liberar
              </button>
            )}
            {gestor && (
              <label className="passar vidro">
                <ArrowRightLeft size={15} />
                <select value="" aria-label={`Passar ${l.nome} para um vendedor`}
                  onChange={(e) => {
                    if (e.target.value === 'livre') { acoes.acao(`/leads/${l.id}/passar`, { vendedor_id: null }, 'Lead devolvido: livre para todos'); return }
                    const v = vendedores.find((x) => x.id === Number(e.target.value))
                    if (v) acoes.passar(l, v)
                  }}>
                  <option value="">Passar para…</option>
                  {vendedores.filter((v) => v.ativo).map((v) => <option key={v.id} value={v.id}>{v.nome}</option>)}
                  {l.vendedor_id && <option value="livre">Devolver (livre)</option>}
                </select>
              </label>
            )}
            {gestor && (
              <button className="botao botao-texto botao-icone" aria-label={`Descartar ${l.nome}`} title="Descartar"
                onClick={() => acoes.descartar(l)}><Trash2 size={16} /></button>
            )}
          </>
        )}
      </div>
    </div>
  )
}

/** Ficha do cliente: o OpenBot indicou esta empresa (lead com o mesmo CNPJ). */
export function IndicacoesOpenBot({ lista }: { lista: Lead[] }) {
  if (!lista.length) return null
  return (
    <section className="cartao vidro indicacao-ficha">
      <h2><Bot size={18} /> Indicado pelo {lista[0].origem}</h2>
      {lista.map((l) => (
        <div key={l.id} className="indicacao-item">
          <div className="linha-tags">
            {l.nota && <span className="tag tag-azul">Nota {l.nota} de 5</span>}
            <span className="tag tag-cinza">{l.rodada ? `${l.rodada} · ` : ''}{dataCurta(l.recebido_em)}</span>
          </div>
          {l.oferta && <p><b>Oferecer primeiro:</b> {l.oferta}</p>}
          {l.observacao && <p className="texto-longo mini">{l.observacao}</p>}
          {l.telefones.length > 0 && <p className="mini">Telefones achados na pesquisa: <Telefones lista={l.telefones} /></p>}
        </div>
      ))}
    </section>
  )
}

/** Janela "Registrar contato" de um lead (lista de Oportunidades e ficha do lead). */
export function RegistrarContatoLead({ lead, onFechar, onSalvo }: {
  lead: Pick<Lead, 'id' | 'nome' | 'acesso'>; onFechar: () => void; onSalvo: () => void
}) {
  const [canal, setCanal] = useState<(typeof CANAIS)[number] | ''>('')
  const [resultado, setResultado] = useState<(typeof RESULTADOS)[number] | ''>('')
  const [obs, setObs] = useState('')
  const [proximo, setProximo] = useState('')
  const [erro, setErro] = useState('')
  const [ocupado, setOcupado] = useState(false)
  const [hoje] = useState(hojeIso)
  useFecharComEsc(onFechar, ocupado)

  const salvar = async (e: FormEvent) => {
    e.preventDefault()
    if (!canal || !resultado) { setErro('Escolha o canal e o resultado do contato.'); return }
    setErro('')
    setOcupado(true)
    try {
      const r = await api.post<{ marcou: boolean }>(`/leads/${lead.id}/contato`, {
        canal, resultado, obs: obs.trim() || null, proximo: proximo || null,
      })
      avisar(r.marcou ? 'Contato registrado: o lead agora é seu' : 'Contato registrado')
      onSalvo()
    } catch (err) {
      setErro(msgErro(err, 'Não foi possível salvar.'))
      setOcupado(false)
    }
  }

  return createPortal(
    <div className="modal-fundo" role="dialog" aria-modal="true" aria-labelledby="reg-lead-titulo"
      onMouseDown={(e) => { if (e.target === e.currentTarget && !ocupado) onFechar() }}>
      <form className="modal modal-largo vidro vidro-forte aparecer" onSubmit={salvar}>
        <div className="modal-cabecalho">
          <div>
            <h2 id="reg-lead-titulo">Registrar contato</h2>
            <p className="sub">{lead.nome}</p>
          </div>
          <button type="button" className="botao botao-texto botao-icone" onClick={onFechar} aria-label="Fechar"><X size={20} /></button>
        </div>
        {lead.acesso.marca && (
          <div className="aviso-caixa"><AlertCircle size={18} />Ao salvar, o lead fica no seu nome e os colegas deixam de vê-lo.</div>
        )}
        <fieldset className="grupo-escolha">
          <legend>Canal</legend>
          <div className="pilulas">
            {CANAIS.map((x) => (
              <button type="button" key={x} className={`pilula ${canal === x ? 'ativa' : ''}`} aria-pressed={canal === x}
                onClick={() => setCanal(x)}>{x}</button>
            ))}
          </div>
        </fieldset>
        <fieldset className="grupo-escolha">
          <legend>Resultado</legend>
          <div className="pilulas">
            {RESULTADOS.map((x) => (
              <button type="button" key={x} className={`pilula ${resultado === x ? 'ativa' : ''}`} aria-pressed={resultado === x}
                onClick={() => setResultado(x)}>{x}</button>
            ))}
          </div>
        </fieldset>
        <div className="campo">
          <label htmlFor="lead-obs">O que foi conversado (opcional)</label>
          <textarea id="lead-obs" className="entrada area" rows={3} maxLength={4000} value={obs} onChange={(e) => setObs(e.target.value)} />
        </div>
        <div className="campo">
          <label htmlFor="lead-prox"><CalendarClock size={14} /> Próximo contato (opcional)</label>
          <input id="lead-prox" className="entrada" type="date" min={hoje} value={proximo} onChange={(e) => setProximo(e.target.value)} />
        </div>
        {erro && <div className="erro-caixa" role="alert"><AlertCircle size={18} />{erro}</div>}
        <div className="modal-botoes">
          <button type="button" className="botao botao-vidro" onClick={onFechar} disabled={ocupado}>Cancelar</button>
          <button className="botao botao-primario" disabled={ocupado}>
            {ocupado ? <Loader2 size={16} className="girando" /> : null} Salvar contato
          </button>
        </div>
      </form>
    </div>,
    document.body,
  )
}

interface Resultado {
  criados: number; atualizados: number; erros: { indice: number; erro: string }[]
  leads: { indice: number; avisos: string[] }[]
}

/** Gestor cola a tabela do Qualificador (Markdown) ou de uma planilha. */
export function ImportarLeads({ onFechar, onImportado }: { onFechar: () => void; onImportado: () => void }) {
  const [rodada, setRodada] = useState('')
  const [texto, setTexto] = useState('')
  const [erro, setErro] = useState('')
  const [ocupado, setOcupado] = useState(false)
  const lido = useMemo(() => lerTabela(texto), [texto])

  useFecharComEsc(onFechar, ocupado)

  const enviar = async () => {
    if (!lido.linhas.length) { setErro('Nenhuma linha reconhecida. A tabela precisa de um título "Empresa" (ou "Nome").'); return }
    if (lido.linhas.length > 100) { setErro('No máximo 100 leads por vez: divida a tabela.'); return }
    setErro('')
    setOcupado(true)
    try {
      const r = await api.post<Resultado>('/leads/importar', { rodada: rodada.trim() || null, leads: lido.linhas })
      const avisos = r.leads.reduce((n, x) => n + x.avisos.length, 0)
      avisar(`${r.criados} lead(s) novo(s), ${r.atualizados} atualizado(s)`
        + `${r.erros.length ? `, ${r.erros.length} com erro` : ''}${avisos ? ` · ${avisos} aviso(s) (CNPJ/telefone ignorados)` : ''}`,
      r.erros.length > 0)
      onImportado()
    } catch (e) {
      setErro(msgErro(e, 'Não foi possível importar.'))
      setOcupado(false)
    }
  }

  return createPortal(
    <div className="modal-fundo" role="dialog" aria-modal="true" aria-labelledby="imp-titulo"
      onMouseDown={(e) => { if (e.target === e.currentTarget && !ocupado) onFechar() }}>
      <div className="modal modal-largo modal-lead vidro vidro-forte aparecer">
        <div className="modal-cabecalho">
          <div>
            <h2 id="imp-titulo">Importar leads</h2>
            <p className="sub">Cole a tabela do Qualificador (Markdown) ou copie as linhas de uma planilha, com os títulos.
              Colunas aceitas: Empresa, CNPJ, Cidade, UF, Nota, Telefone, Linha para oferecer, Observação.</p>
          </div>
          <button type="button" className="botao botao-texto botao-icone" onClick={onFechar} aria-label="Fechar"><X size={20} /></button>
        </div>
        <div className="campo">
          <label htmlFor="imp-rodada">Rodada (opcional)</label>
          <input id="imp-rodada" className="entrada" maxLength={80} placeholder="Ex.: Rodada 01" value={rodada}
            onChange={(e) => setRodada(e.target.value)} />
        </div>
        <div className="campo">
          <label htmlFor="imp-texto">Tabela</label>
          <textarea id="imp-texto" className="entrada area texto-tabela" rows={8} value={texto} autoFocus
            placeholder={'| # | Empresa | Cidade | Nota | Linha para oferecer primeiro | Telefone |\n|---|---|---|---|---|---|\n| 1 | Extrusora Ribeira | Ribeirão Preto | 5 | Resistências de cartucho | (16) 4000-1006 |'}
            onChange={(e) => setTexto(e.target.value)} />
        </div>
        {texto.trim() && (
          <p className="mini">
            {lido.linhas.length
              ? `${lido.linhas.length} lead(s) reconhecido(s)${lido.ignoradas ? `, ${lido.ignoradas} linha(s) sem nome ignorada(s)` : ''}.`
              : 'Nenhum lead reconhecido ainda: confira se a primeira linha tem os títulos (Empresa, Cidade...).'}
          </p>
        )}
        {lido.linhas.length > 0 && (
          <div className="previa-lead">
            <table className="tabela">
              <thead><tr><th>Empresa</th><th>Cidade</th><th>Nota</th><th>Telefone</th><th>CNPJ</th></tr></thead>
              <tbody>
                {lido.linhas.slice(0, 50).map((x, i) => (
                  <tr key={i}>
                    <td>{x.nome}</td><td>{x.cidade ? `${x.cidade}${x.uf ? `/${x.uf}` : ''}` : '—'}</td>
                    <td className="num">{x.nota ?? '—'}</td><td className="num">{x.telefone ?? '—'}</td><td className="num">{x.cnpj ?? '—'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {erro && <div className="erro-caixa" role="alert"><AlertCircle size={18} />{erro}</div>}
        <div className="modal-botoes">
          <button type="button" className="botao botao-vidro" onClick={onFechar} disabled={ocupado}>Cancelar</button>
          <button className="botao botao-primario" onClick={enviar} disabled={ocupado || !lido.linhas.length}>
            {ocupado ? <Loader2 size={16} className="girando" /> : null} Importar {lido.linhas.length || ''} lead(s)
          </button>
        </div>
      </div>
    </div>,
    document.body,
  )
}
