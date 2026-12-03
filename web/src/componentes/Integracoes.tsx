import { AlertCircle, Check, Copy, KeyRound, Loader2, Plus, RefreshCw, ShieldCheck, X } from 'lucide-react'
import { useCallback, useEffect, useState } from 'react'
import { createPortal } from 'react-dom'
import { api, ErroApi } from '../api'
import { dataHora } from '../atividades'
import { avisar } from './Aviso'
import { Confirmar, FormularioModal, type CampoForm } from './FormularioModal'

interface Chave {
  id: number; nome: string; prefixo: string; escopos: string[]; criada_por: string | null; criada_em: string
  ultimo_uso: string | null; usos: number; revogada_em: string | null
}
interface NovaChave { id: number; nome: string; prefixo: string; chave: string; escopos: string[] }

/** O que cada chave pode fazer (o banco confere de novo a cada pedido). */
const PERMISSOES = [
  { escopo: 'leads', nome: 'Enviar leads', tag: 'Envia', detalhe: 'manda as empresas pesquisadas para a aba Oportunidades' },
  { escopo: 'consulta', nome: 'Consultar leads', tag: 'Consulta',
    detalhe: 'lê os leads da aba Oportunidades e o andamento de cada um (status, contatos, descarte). Só leitura' },
  { escopo: 'whatsapp', nome: 'WhatsApp (kairos AWH)', tag: 'WhatsApp',
    detalhe: 'lê as pessoas de contato marcadas com WhatsApp e registra na ficha cada mensagem enviada e quem pediu para sair' },
]

/** Aba "Integrações" de Usuários e acessos: chaves para outros sistemas (OpenBot) enviarem e consultarem leads. */
export function Integracoes() {
  const [lista, setLista] = useState<Chave[] | null>(null)
  const [erro, setErro] = useState('')
  const [criar, setCriar] = useState(false)
  const [nova, setNova] = useState<NovaChave | null>(null)
  const [cancelar, setCancelar] = useState<Chave | null>(null)
  const [editar, setEditar] = useState<Chave | null>(null)

  const carregar = useCallback(() => {
    setErro('')
    api.get<Chave[]>('/admin/integracoes').then(setLista)
      .catch((e) => setErro(e instanceof ErroApi ? e.message : 'Não foi possível carregar.'))
  }, [])
  useEffect(carregar, [carregar])

  return (
    <>
      <section className="cartao vidro horario-expediente integracoes-topo">
        <div className="icone-etapa"><KeyRound size={22} /></div>
        <div><b>Chaves de integração</b></div>
        <button className="botao botao-primario" onClick={() => setCriar(true)}><Plus size={16} /> Nova chave</button>
      </section>

      {erro && (
        <div className="cartao vidro estado-erro"><AlertCircle size={22} /><div><b>Não foi possível carregar</b><p className="sub">{erro}</p></div>
          <button className="botao botao-vidro" onClick={carregar}><RefreshCw size={16} /> Tentar de novo</button></div>
      )}
      {!lista && !erro && <div className="vazio"><Loader2 className="girando" /></div>}
      {lista && lista.length === 0 && (
        <section className="cartao vidro vazio-aba">
          <KeyRound size={22} /><b>Nenhuma chave ainda</b>
          <span className="mini">Crie uma chave "OpenBot" quando for ligar os agentes ao CRM.</span>
        </section>
      )}
      {lista && lista.length > 0 && (
        <section className="cartao vidro tabela-cartao">
          <table className="tabela tabela-dados">
            <thead><tr><th>Sistema</th><th>Chave</th><th>Permissões</th><th>Criada</th><th>Último uso</th><th>Situação</th><th /></tr></thead>
            <tbody>
              {lista.map((k) => (
                <tr key={k.id} className={k.revogada_em ? 'inativo' : ''}>
                  <td data-rotulo="Sistema"><b>{k.nome}</b></td>
                  <td data-rotulo="Chave"><code className="num">{k.prefixo}…</code></td>
                  <td data-rotulo="Permissões">
                    <div className="tags-permissao">
                      {PERMISSOES.filter((p) => k.escopos.includes(p.escopo)).map((p) =>
                        <span key={p.escopo} className="tag tag-azul" title={p.detalhe}>{p.tag}</span>)}
                    </div>
                  </td>
                  <td data-rotulo="Criada">
                    <div className="celula-perfil"><span>{dataHora(k.criada_em)}</span>{k.criada_por && <span className="mini">por {k.criada_por}</span>}</div>
                  </td>
                  <td data-rotulo="Último uso">
                    {k.ultimo_uso ? <div className="celula-perfil"><span>{dataHora(k.ultimo_uso)}</span><span className="mini">{k.usos} uso(s)</span></div>
                      : <span className="mini">Nunca usada</span>}
                  </td>
                  <td data-rotulo="Situação">
                    {k.revogada_em ? <span className="tag tag-cinza">Cancelada</span> : <span className="tag tag-verde">Ativa</span>}
                  </td>
                  <td data-rotulo="" className="dir">
                    {!k.revogada_em && (
                      <div className="acoes-chave">
                        <button className="botao botao-vidro" onClick={() => setEditar(k)}><ShieldCheck size={15} /> Permissões</button>
                        <button className="botao botao-vidro" onClick={() => setCancelar(k)}><X size={15} /> Cancelar</button>
                      </div>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      )}

      {criar && (
        <JanelaPermissoes titulo="Nova chave de integração" rotulo="Gerar chave" inicial={['leads', 'consulta']}
          sub="Dê o nome do sistema que vai usar a chave e o que ela pode fazer. A chave aparece uma única vez, logo depois."
          campos={[{ chave: 'nome', rotulo: 'Sistema', obrigatorio: true, max: 60, largo: true }]}
          onFechar={() => setCriar(false)}
          onSalvar={async (escopos, v) => {
            setNova(await api.post<NovaChave>('/admin/integracoes', { nome: v.nome.trim(), escopos }))
            setCriar(false)
            carregar()
          }} />
      )}
      {editar && (
        <JanelaPermissoes titulo={`Permissões do ${editar.nome}`} rotulo="Salvar" inicial={editar.escopos}
          sub="A chave continua a mesma: o sistema não precisa trocar nada. Vale a partir do próximo pedido."
          onFechar={() => setEditar(null)}
          onSalvar={async (escopos) => {
            await api.post(`/admin/integracoes/${editar.id}/permissoes`, { escopos })
            setEditar(null)
            avisar('Permissões salvas')
            carregar()
          }} />
      )}
      {nova && <ChaveGerada k={nova} onFechar={() => setNova(null)} />}
      {cancelar && (
        <Confirmar titulo="Cancelar a chave?" rotulo="Cancelar chave"
          texto={`${cancelar.nome} (${cancelar.prefixo}…) para de funcionar na hora. Para continuar recebendo leads, gere outra e cole no sistema.`}
          onFechar={() => setCancelar(null)}
          onConfirmar={async () => {
            await api.post(`/admin/integracoes/${cancelar.id}/cancelar`)
            setCancelar(null)
            avisar('Chave cancelada')
            carregar()
          }} />
      )}
    </>
  )
}

/** Formulário (o nome, quando é chave nova) + o que a chave pode fazer. */
function JanelaPermissoes({ titulo, sub, rotulo, inicial, campos = [], onFechar, onSalvar }: {
  titulo: string; sub: string; rotulo: string; inicial: string[]; campos?: CampoForm[]
  onFechar: () => void; onSalvar: (escopos: string[], valores: Record<string, string>) => Promise<void>
}) {
  const [escopos, setEscopos] = useState(inicial)
  return (
    <FormularioModal titulo={titulo} sub={sub} rotuloSalvar={rotulo} campos={campos} inicial={{ nome: 'OpenBot' }}
      onFechar={onFechar}
      onSalvar={async (v) => {
        if (!escopos.length) throw new ErroApi(400, 'Escolha pelo menos uma permissão.')
        await onSalvar(escopos, v)
      }}>
      <fieldset className="permissoes-chave">
        <legend className="rotulo">O que a chave pode fazer</legend>
        {PERMISSOES.map((p) => (
          <label key={p.escopo} className="marcar">
            <input type="checkbox" checked={escopos.includes(p.escopo)}
              onChange={(e) => setEscopos((a) => e.target.checked ? [...a, p.escopo] : a.filter((x) => x !== p.escopo))} />
            <span><b>{p.nome}</b> <span className="mini">· {p.detalhe}</span></span>
          </label>
        ))}
      </fieldset>
    </FormularioModal>
  )
}

function ChaveGerada({ k, onFechar }: { k: NovaChave; onFechar: () => void }) {
  const [copiada, setCopiada] = useState(false)
  const endereco = `${window.location.origin}/api/integracao/leads`
  const copiar = async () => {
    try {
      await navigator.clipboard.writeText(k.chave)
      setCopiada(true)
    } catch {
      avisar('Não foi possível copiar: selecione a chave e copie com Ctrl+C.', true)
    }
  }
  return createPortal(
    <div className="modal-fundo" role="dialog" aria-modal="true" aria-labelledby="chave-titulo">
      <div className="modal modal-largo vidro vidro-forte aparecer">
        <h2 id="chave-titulo">Chave do {k.nome}</h2>
        <div className="aviso-caixa"><AlertCircle size={18} />Copie agora: depois de fechar esta janela, a chave não aparece de novo.</div>
        <div className="chave-nova">
          <code className="chave num">{k.chave}</code>
          <button className="botao botao-vidro" onClick={copiar}>{copiada ? <Check size={16} /> : <Copy size={16} />} {copiada ? 'Copiada' : 'Copiar'}</button>
        </div>
        <p className="sub">No {k.nome}, configure as chamadas HTTP (uma vez só). Em todas vai o cabeçalho{' '}
          <code>Authorization: Bearer {k.prefixo}…</code> (a chave inteira).</p>
        <ul className="lista-config mini">
          {k.escopos.includes('leads') && (
            <li><b>Enviar leads:</b> <code>POST {endereco}</code> com o corpo (JSON){' '}
              <code>{'{"rodada": "Rodada 01", "leads": [{"nome": "...", "cnpj": "...", "cidade": "...", "uf": "SP", "nota": 5, "oferta": "...", "telefones": ["..."]}]}'}</code></li>
          )}
          {k.escopos.includes('consulta') && (
            <li><b>Consultar os leads da aba Oportunidades:</b> <code>GET {endereco}</code>. Filtros opcionais:{' '}
              <code>situacao</code> (novo, cliente_ativo, cliente_inativo, provavel_cliente, descartados, tudo),{' '}
              <code>status</code>, <code>cnpj</code>, <code>rodada</code>, <code>busca</code>,{' '}
              <code>desde</code> (só o que mudou depois, ex.: <code>2026-11-13T08:00</code>), <code>limite</code> (até 500)
              {' '}e <code>pagina</code>. Ex.: <code>GET {endereco}?situacao=descartados&limite=50</code></li>
          )}
          {k.escopos.includes('whatsapp') && (
            <li><b>kairos AWH:</b> no painel do AWH, em <b>Contatos › Kairos CRM</b>, cole o endereço{' '}
              <code>{window.location.origin}</code> e esta chave. O AWH importa as pessoas marcadas com WhatsApp e
              devolve cada mensagem enviada e cada pedido de SAIR para a ficha.</li>
          )}
          <li>Para testar a chave: <code>GET {window.location.origin}/api/integracao/ping</code>.</li>
        </ul>
        <div className="modal-botoes">
          <button className="botao botao-primario" onClick={onFechar}>{copiada ? 'Pronto' : 'Fechar'}</button>
        </div>
      </div>
    </div>,
    document.body,
  )
}
