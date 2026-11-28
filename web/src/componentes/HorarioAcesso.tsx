import { AlertCircle, Clock, Loader2, Plus, RefreshCw, X } from 'lucide-react'
import { useCallback, useEffect, useState } from 'react'
import { api, ErroApi } from '../api'
import { Avatar } from './Avatar'
import { avisar } from './Aviso'
import { Confirmar, FormularioModal } from './FormularioModal'

interface Liberacao {
  id: number; usuario_id: number; nome: string; login: string; foto: string | null; cor_perfil: string | null
  inicio: string; fim: string; motivo: string | null; criada_em: string; criada_por: string | null
  situacao: 'ativa' | 'agendada' | 'encerrada'
}
interface DadosHorario {
  agora: string
  expediente: { inicio: number; fim: number; aviso_minutos: number; texto: string }
  liberacoes: Liberacao[]
}
export interface PessoaHorario { id: number; nome: string; login: string; ativo: boolean; admin: boolean }

const FUSO = 'America/Sao_Paulo'   // o expediente é no horário de Brasília, onde quer que o admin esteja
const diaSP = (d: Date) => new Intl.DateTimeFormat('en-CA', { timeZone: FUSO }).format(d)   // AAAA-MM-DD
const horaSP = (iso: string) => new Date(iso).toLocaleTimeString('pt-BR', { timeZone: FUSO, hour: '2-digit', minute: '2-digit' })
const SITUACAO = { ativa: ['Liberado agora', 'verde'], agendada: ['Agendada', 'azul'], encerrada: ['Encerrada', 'cinza'] } as const

function quando(l: Liberacao) {
  const dia = diaSP(new Date(l.inicio))
  const hoje = diaSP(new Date())
  const amanha = diaSP(new Date(Date.now() + 86_400_000))
  const nome = dia === hoje ? 'Hoje' : dia === amanha ? 'Amanhã'
    : new Date(l.inicio).toLocaleDateString('pt-BR', { timeZone: FUSO, weekday: 'short', day: '2-digit', month: '2-digit' })
  return `${nome}, das ${horaSP(l.inicio)} às ${horaSP(l.fim)}`
}

/** Aba "Horário de acesso" da tela Usuários e acessos: o expediente e as liberações fora dele. */
export function HorarioAcesso({ pessoas }: { pessoas: PessoaHorario[] }) {
  const [d, setD] = useState<DadosHorario | null>(null)
  const [erro, setErro] = useState('')
  const [novo, setNovo] = useState(false)
  const [cancelar, setCancelar] = useState<Liberacao | null>(null)

  const carregar = useCallback(() => {
    setErro('')
    api.get<DadosHorario>('/admin/horario').then(setD)
      .catch((e) => setErro(e instanceof ErroApi ? e.message : 'Não foi possível carregar.'))
  }, [])
  useEffect(carregar, [carregar])

  const liberaveis = pessoas.filter((p) => p.ativo && !p.admin)
  const diaUtil = !['Sat', 'Sun'].includes(new Intl.DateTimeFormat('en-US', { timeZone: FUSO, weekday: 'short' }).format(new Date()))

  return (
    <>
      {erro && (
        <div className="cartao vidro estado-erro"><AlertCircle size={22} /><div><b>Não foi possível carregar</b><p className="sub">{erro}</p></div>
          <button className="botao botao-vidro" onClick={carregar}><RefreshCw size={16} /> Tentar de novo</button></div>
      )}
      {!d && !erro && <div className="vazio"><Loader2 className="girando" /></div>}

      {d && (
        <>
          <section className="cartao vidro horario-expediente">
            <div className="icone-etapa"><Clock size={22} /></div>
            <div>
              <b>Expediente: {d.expediente.texto} (horário de Brasília)</b>
              <p className="sub">
                Fora desse horário só o administrador entra. Quem estiver no sistema recebe um aviso
                {` ${d.expediente.aviso_minutos} minutos`} antes e sai automaticamente no fim. Para alguém trabalhar fora do
                horário, crie uma liberação abaixo.
              </p>
            </div>
            <button className="botao botao-primario" onClick={() => setNovo(true)} disabled={!liberaveis.length}>
              <Plus size={16} /> Liberar horário
            </button>
          </section>

          <h2 className="titulo-secao">Liberações</h2>
          <p className="sub espaco-baixo">Ativas, agendadas e as dos últimos 7 dias.</p>
          {d.liberacoes.length === 0 ? (
            <section className="cartao vidro vazio-aba">
              <Clock size={22} /><b>Nenhuma liberação</b>
              <span className="mini">Ex.: liberar alguém hoje até as 20h para fechar um pedido.</span>
            </section>
          ) : (
            <section className="cartao vidro tabela-cartao">
              <table className="tabela tabela-dados">
                <thead><tr><th>Usuário</th><th>Quando</th><th>Situação</th><th>Motivo</th><th /></tr></thead>
                <tbody>
                  {d.liberacoes.map((l) => {
                    const [texto, tom] = SITUACAO[l.situacao]
                    return (
                      <tr key={l.id} className={l.situacao === 'encerrada' ? 'inativo' : ''}>
                        <td data-rotulo="Usuário">
                          <div className="celula-usuario">
                            <Avatar nome={l.nome} foto={l.foto} cor={l.cor_perfil} tamanho={32} />
                            <div><b>{l.nome}</b><span className="mini">{l.login}</span></div>
                          </div>
                        </td>
                        <td data-rotulo="Quando"><span className="num">{quando(l)}</span></td>
                        <td data-rotulo="Situação"><span className={`tag tag-${tom}`}>{texto}</span></td>
                        <td data-rotulo="Motivo">
                          <div className="celula-perfil">
                            <span>{l.motivo || '—'}</span>
                            {l.criada_por && <span className="mini">por {l.criada_por}</span>}
                          </div>
                        </td>
                        <td data-rotulo="" className="dir">
                          {l.situacao !== 'encerrada' && (
                            <button className="botao botao-vidro" onClick={() => setCancelar(l)}><X size={15} /> Cancelar</button>
                          )}
                        </td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </section>
          )}
        </>
      )}

      {novo && (
        <FormularioModal
          titulo="Liberar horário"
          sub="A pessoa poderá entrar (e ficar) no sistema neste período, mesmo fora do expediente. Horário de Brasília."
          rotuloSalvar="Liberar"
          campos={[
            { chave: 'usuario', rotulo: 'Usuário', tipo: 'selecao', obrigatorio: true, largo: true,
              opcoes: liberaveis.map((p) => ({ valor: String(p.id), nome: `${p.nome} (${p.login})` })) },
            { chave: 'data', rotulo: 'Dia', tipo: 'data', obrigatorio: true, largo: true },
            { chave: 'de', rotulo: 'Das', tipo: 'hora', obrigatorio: true },
            { chave: 'ate', rotulo: 'Até', tipo: 'hora', obrigatorio: true },
            { chave: 'motivo', rotulo: 'Motivo (opcional)', max: 200, largo: true },
          ]}
          inicial={{ data: diaSP(new Date()), de: diaUtil ? '18:00' : '08:00', ate: '20:00' }}
          onFechar={() => setNovo(false)}
          onSalvar={async (v) => {
            await api.post('/admin/horario', { usuario_id: Number(v.usuario), data: v.data, de: v.de, ate: v.ate,
              motivo: v.motivo || null })
            setNovo(false)
            avisar('Horário liberado')
            carregar()
          }}
        />
      )}
      {cancelar && (
        <Confirmar titulo="Cancelar a liberação?" rotulo="Cancelar liberação"
          texto={`${cancelar.nome} perde a liberação (${quando(cancelar).toLowerCase()}). Se estiver no sistema fora do expediente, sai em seguida.`}
          onFechar={() => setCancelar(null)}
          onConfirmar={async () => {
            await api.post(`/admin/horario/${cancelar.id}/cancelar`)
            setCancelar(null)
            avisar('Liberação cancelada')
            carregar()
          }} />
      )}
    </>
  )
}
