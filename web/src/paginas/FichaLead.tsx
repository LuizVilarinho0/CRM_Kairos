import {
  AlertCircle, ArrowLeft, ArrowRightLeft, Bot, Building2, History, Loader2, Mail, NotebookPen, Phone,
  RefreshCw, RotateCcw, Trash2, TriangleAlert, Unlock,
} from 'lucide-react'
import { useCallback, useEffect, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { api, ErroApi } from '../api'
import { dataHora } from '../atividades'
import { avisar } from '../componentes/Aviso'
import { CartaoSpc } from '../componentes/CartaoSpc'
import { NegociosDaFicha } from '../componentes/Negocio'
import { AnexosDaFicha, PessoasDaFicha } from '../componentes/PessoasAnexos'
import { IconeWhatsApp } from '../componentes/IconeWhatsApp'
import { Confirmar, FormularioModal } from '../componentes/FormularioModal'
import { Dono, RegistrarContatoLead, Telefones, type Vendedor } from '../componentes/Leads'
import { diasTexto, linkWhatsApp, Prioridade } from '../componentes/Pecas'
import { dataCurta } from '../formato'
import { celular, cnpjFormatado, TOM_SITUACAO, type LeadFicha, type Ramo } from '../leads'
import { useSessao } from '../sessao'

const RAMOS: Record<Ramo, string> = { geral: 'Geral', plastico: 'Indústria plástica', borracha: 'Indústria da borracha', alimenticio: 'Indústria alimentícia' }
const msgErro = (e: unknown, padrao: string) => (e instanceof ErroApi ? e.message : padrao)

/** Ficha do lead (OpenBot ou importado): o mesmo formato da ficha do cliente. */
export function FichaLead() {
  const { id } = useParams()
  const navegar = useNavigate()
  const { usuario } = useSessao()
  const gestor = usuario?.perfil === 'gestor'
  const [l, setL] = useState<LeadFicha | null>(null)
  const [erro, setErro] = useState('')
  const [registrar, setRegistrar] = useState(false)
  const [vendedores, setVendedores] = useState<Vendedor[]>([])
  const [passar, setPassar] = useState<Vendedor | null>(null)
  const [descartar, setDescartar] = useState(false)
  const [consultando, setConsultando] = useState(false)

  const carregar = useCallback(() => {
    setErro('')
    api.get<LeadFicha>(`/leads/${id}`).then(setL).catch((e) => setErro(msgErro(e, 'Não foi possível abrir o lead.')))
  }, [id])
  useEffect(carregar, [carregar])
  useEffect(() => {
    if (gestor) api.get<Vendedor[]>('/vendedores').then(setVendedores).catch(() => setVendedores([]))
  }, [gestor])

  const voltar = () => (window.history.length > 1 ? navegar(-1) : navegar('/oportunidades'))
  const acao = async (url: string, corpo: unknown, msg: string) => {
    try {
      await api.post(url, corpo)
      avisar(msg)
      carregar()
    } catch (e) {
      avisar(msgErro(e, 'Não foi possível concluir.'), true)
    }
  }
  const consultarReceita = async () => {
    setConsultando(true)
    try {
      setL(await api.post<LeadFicha>(`/leads/${id}/receita`))
      avisar('Receita consultada')
    } catch (e) {
      avisar(msgErro(e, 'Não foi possível consultar a Receita.'), true)
    } finally {
      setConsultando(false)
    }
  }

  if (erro) {
    return (
      <div className="aparecer">
        <button className="botao botao-texto voltar" onClick={voltar}><ArrowLeft size={16} /> Voltar</button>
        <div className="cartao vidro estado-erro">
          <AlertCircle size={22} /><div><b>Não foi possível abrir</b><p className="sub">{erro}</p></div>
          <button className="botao botao-vidro" onClick={carregar}><RefreshCw size={16} /> Tentar de novo</button>
        </div>
      </div>
    )
  }
  if (!l) return <div className="vazio"><Loader2 className="girando" /></div>

  const s = TOM_SITUACAO[l.situacao]
  const r = l.receita
  const tel = l.telefones[0] ?? null
  const zap = linkWhatsApp(l.telefones.find(celular) ?? null)
  const email = r?.email ?? null
  const descartado = !!l.descartado_em
  const irregular = r?.situacao && r.situacao.toLowerCase() !== 'ativa'
  return (
    <div className="aparecer">
      <button className="botao botao-texto voltar" onClick={voltar}><ArrowLeft size={16} /> Voltar</button>

      <section className="cartao vidro ficha-topo">
        <div className="ficha-titulo">
          <h1>{l.nome}</h1>
          <p className="sub">
            {l.origem}{l.rodada ? ` · ${l.rodada}` : ''} · {l.cnpj ? `CNPJ ${cnpjFormatado(l.cnpj)}` : 'sem CNPJ'}
            {l.cidade ? ` · ${l.cidade}${l.uf ? `/${l.uf}` : ''}` : ''}
          </p>
          <div className="linha-tags">
            <span className="tag tag-azul"><Bot size={12} aria-hidden="true" /> {l.origem}</span>
            <span className={`tag tag-${s.tom}`}>{s.nome}</span>
            {l.status !== 'Novo' && <span className="tag tag-cinza">{l.status}</span>}
            {l.categoria !== 'geral' && <span className="tag tag-azul">{RAMOS[l.categoria]}</span>}
            {descartado ? <span className="tag tag-vermelho">Descartado</span> : <Dono l={l} />}
            {irregular && <span className="tag tag-vermelho">Receita: {r!.situacao}</span>}
          </div>
          {gestor && (
            <label className="categoria-cliente mini">Ramo:
              <select className="entrada" value={l.categoria_manual ?? ''} aria-label="Ramo do lead"
                onChange={(e) => acao(`/leads/${l.id}/ramo`, { categoria: e.target.value || null }, 'Ramo do lead alterado')}>
                <option value="">Automático ({RAMOS[l.categoria_auto ?? 'geral']}{l.categoria_auto ? ', pelo CNAE' : ''})</option>
                {Object.entries(RAMOS).map(([k, n]) => <option key={k} value={k}>{n}</option>)}
              </select>
            </label>
          )}
          <div className="acoes-rapidas">
            {tel && <a className="botao botao-vidro" href={`tel:+55${tel}`}><Phone size={16} /> Ligar</a>}
            {zap && <a className="botao botao-whatsapp" href={zap} target="_blank" rel="noopener noreferrer" title="Abrir a conversa no WhatsApp"><IconeWhatsApp size={17} /> WhatsApp</a>}
            {email && <a className="botao botao-vidro" href={`mailto:${email}`}><Mail size={16} /> E-mail</a>}
            {l.acesso.pode && (
              <button className="botao botao-primario" onClick={() => setRegistrar(true)}><NotebookPen size={16} /> Registrar contato</button>
            )}
            {gestor && !descartado && l.contato_feito_por && (
              <button className="botao botao-vidro" onClick={() => acao(`/leads/${l.id}/liberar`, {}, 'Lead liberado para todos')}>
                <Unlock size={16} /> Liberar
              </button>
            )}
            {gestor && !descartado && (
              <label className="passar vidro">
                <ArrowRightLeft size={15} />
                <select value="" aria-label="Passar o lead para um vendedor"
                  onChange={(e) => {
                    if (e.target.value === 'livre') { acao(`/leads/${l.id}/passar`, { vendedor_id: null }, 'Lead devolvido: livre para todos'); return }
                    const v = vendedores.find((x) => x.id === Number(e.target.value))
                    if (v) setPassar(v)
                  }}>
                  <option value="">Passar para…</option>
                  {vendedores.filter((v) => v.ativo).map((v) => <option key={v.id} value={v.id}>{v.nome}</option>)}
                  {l.vendedor_id && <option value="livre">Devolver (livre)</option>}
                </select>
              </label>
            )}
            {gestor && (descartado
              ? <button className="botao botao-vidro" onClick={() => acao(`/leads/${l.id}/restaurar`, {}, 'Lead restaurado')}><RotateCcw size={16} /> Restaurar</button>
              : <button className="botao botao-vidro" onClick={() => setDescartar(true)}><Trash2 size={16} /> Descartar</button>)}
          </div>
          {!l.acesso.pode && l.acesso.motivo && <div className="aviso-caixa"><AlertCircle size={18} />{l.acesso.motivo}</div>}
          {descartado && <div className="aviso-caixa"><AlertCircle size={18} />Descartado: {l.descarte_motivo}</div>}
        </div>
        <div className="ficha-prioridade">
          <Prioridade valor={l.prioridade} motivo={l.motivo_prioridade} grande />
          <span className="rotulo">Prioridade</span>
          <span className="mini centro">{l.motivo_prioridade}</span>
        </div>
      </section>

      <div className="ficha-grade">
        <div className="coluna-ficha">
          <section className="cartao vidro indicacao-ficha">
            <h2><Bot size={18} /> Pesquisa do {l.origem}</h2>
            <dl className="campos">
              <Campo nome="Nota do Qualificador" valor={l.nota ? `${l.nota} de 5` : null} />
              <Campo nome="Recebido" valor={`${dataHora(l.recebido_em)}${l.recebimentos > 1 ? ` (${l.recebimentos} vezes)` : ''}`} />
            </dl>
            {l.oferta && <p><b>Oferecer primeiro:</b> {l.oferta}</p>}
            {l.observacao && <p className="texto-longo">{l.observacao}</p>}
          </section>

          <section className="cartao vidro">
            <h2><Building2 size={18} /> Dados do lead</h2>
            <dl className="campos">
              <div><dt>Telefones</dt><dd><Telefones lista={l.telefones} /></dd></div>
              <Campo nome="Cidade" valor={l.cidade ? `${l.cidade}${l.uf ? `/${l.uf}` : ''}` : null} />
              <Campo nome="CNPJ" valor={l.cnpj ? cnpjFormatado(l.cnpj) : 'não informado'} />
              <Campo nome="Status" valor={l.status} />
              <Campo nome="Próximo contato" valor={l.proximo_contato ? dataCurta(l.proximo_contato) : null} />
              <Campo nome="Com quem está" valor={l.vendedor ?? l.cliente?.vendedor ?? l.contato_feito_por_nome ?? 'livre'} />
            </dl>
            <p className="mini">Situação no ERP: {l.rotulo}</p>
            {l.cliente && (
              <div className={`cliente-lead ${l.correspondencia === 'cnpj' ? '' : 'provavel'}`}>
                <Building2 size={18} />
                <div>
                  <b>{l.correspondencia === 'cnpj' ? 'Cadastrado no ERP' : `Talvez seja este cliente (mesmo ${l.correspondencia === 'telefone' ? 'telefone' : 'nome e cidade'})`}</b>
                  <span><Link to={`/clientes/${l.cliente.codigo}`}>{l.cliente.nome}</Link> · Cód. {l.cliente.codigo}</span>
                  <span className="mini">Última compra {diasTexto(l.cliente.dias_sem_comprar)}
                    {l.cliente.vendedor ? ` · carteira de ${l.cliente.vendedor}` : ' · sem vendedor'}</span>
                </div>
              </div>
            )}
          </section>

          <PessoasDaFicha tipo="leads" id={l.id} />

          <section className="cartao vidro">
            <h2><History size={18} /> Histórico</h2>
            {l.contatos.length === 0 ? <p className="sub">Nenhum contato ainda.</p> : (
              <div className="historico-lead">
                <ol>
                  {l.contatos.map((c) => (
                    <li key={c.id}>
                      <span><b>{c.resultado}</b> · {c.canal}</span>
                      <span className="mini">{c.autor} · {dataHora(c.em)}</span>
                      {c.obs && <span>{c.obs}</span>}
                    </li>
                  ))}
                </ol>
              </div>
            )}
          </section>
        </div>

        <div className="coluna-ficha">
          <NegociosDaFicha alvo={{ tipo: 'lead', id: l.id, nome: l.nome }} />
          <AnexosDaFicha tipo="leads" id={l.id} />
          <section className="cartao vidro">
            <h2><Building2 size={18} /> Receita Federal</h2>
            {!l.cnpj ? <p className="sub">Sem CNPJ: peça ao Pesquisador do OpenBot para trazer o CNPJ da empresa.</p>
              : !r ? <p className="sub">Ainda não consultado na Receita.</p>
                : r.situacao == null && r.cnae == null ? <p className="sub">{r.status}</p> : (
                  <dl className="campos uma-coluna">
                    <Campo nome="Situação cadastral" valor={r.situacao} />
                    {r.nome_fantasia && <Campo nome="Nome fantasia" valor={r.nome_fantasia} />}
                    <Campo nome="Atividade principal (CNAE)" valor={r.cnae} />
                    <Campo nome="Cidade" valor={r.cidade_uf} />
                  </dl>
                )}
            {irregular && <div className="alerta alerta-vermelho"><TriangleAlert size={16} />Situação irregular na Receita: confira antes de vender.</div>}
            {(r?.socios.length ?? 0) > 0 && (
              <div className="caixa-socios vidro-sutil">
                <span className="rotulo">{r!.socios.length === 1 ? 'Responsável' : 'Sócios'}</span>
                {r!.socios.map((x) => <span key={x.nome}><b>{x.nome}</b> <span className="mini">· {x.qualificacao}</span></span>)}
              </div>
            )}
            {(r?.telefone || r?.email) && (
              <div className="sugestao">
                <b>Contato na Receita</b>
                {r.telefone && <span>Telefone: <a href={`tel:${r.telefone.replace(/[^\d+]/g, '')}`}>{r.telefone}</a></span>}
                {r.email && <span>E-mail: <a href={`mailto:${r.email}`}>{r.email}</a></span>}
              </div>
            )}
            {r && <p className="mini">{r.status}</p>}
            {gestor && l.cnpj && (
              <button className="botao botao-vidro" onClick={consultarReceita} disabled={consultando}>
                {consultando ? <Loader2 size={16} className="girando" /> : <RefreshCw size={16} />} {r ? 'Consultar de novo' : 'Consultar agora'}
              </button>
            )}
          </section>
          {l.cnpj && <CartaoSpc caminho={`/leads/${l.id}/spc`} nome={l.nome} />}
        </div>
      </div>

      {registrar && (
        <RegistrarContatoLead lead={l} onFechar={() => setRegistrar(false)} onSalvo={() => { setRegistrar(false); carregar() }} />
      )}
      {passar && (
        <Confirmar titulo="Passar o lead?" rotulo="Passar"
          texto={<><b>{l.nome}</b> fica só com <b>{passar.nome}</b>.
            {l.contato_feito_por ? ` A marcação de ${l.contato_feito_por_nome} é removida.` : ''}</>}
          onFechar={() => setPassar(null)}
          onConfirmar={async () => {
            await api.post(`/leads/${l.id}/passar`, { vendedor_id: passar.id })
            avisar(`${l.nome} passou para ${passar.nome}`)
            setPassar(null)
            carregar()
          }} />
      )}
      {descartar && (
        <FormularioModal titulo="Descartar lead?" rotuloSalvar="Descartar"
          sub={`${l.nome} sai da lista de todos. Dá para restaurar depois.`}
          campos={[{ chave: 'motivo', rotulo: 'Motivo', tipo: 'area', obrigatorio: true, max: 300, largo: true }]}
          onFechar={() => setDescartar(false)}
          onSalvar={async (v) => {
            await api.post(`/leads/${l.id}/descartar`, { motivo: v.motivo.trim() })
            avisar('Lead descartado')
            setDescartar(false)
            carregar()
          }} />
      )}
    </div>
  )
}

function Campo({ nome, valor }: { nome: string; valor: string | null }) {
  return <div><dt>{nome}</dt><dd>{valor || '—'}</dd></div>
}
