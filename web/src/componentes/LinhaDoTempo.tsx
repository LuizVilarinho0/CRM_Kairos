import {
  CheckSquare, Info, Loader2, MessageSquare, MoreHorizontal, NotebookPen, Pencil, Phone, Plus, Square, StickyNote, Trash2,
} from 'lucide-react'
import { useCallback, useEffect, useMemo, useState, type FormEvent, type ReactNode } from 'react'
import { api, ErroApi, type Ficha } from '../api'
import { dataHora, haQuanto, prazoTexto, useOpcoes, type Atividade, type Opcoes } from '../atividades'
import { avisar } from './Aviso'
import { Confirmar, FormularioModal, type CampoForm } from './FormularioModal'
import { Iniciais } from './Iniciais'
import { ItemMenu, Suspenso } from './Suspenso'
import { hojeIso } from '../formato'

type Contato = Ficha['historico'][number]
type Item = { tipo: 'contato'; em: string; c: Contato } | { tipo: Atividade['tipo']; em: string; a: Atividade }
type Aba = 'tudo' | 'contatos' | 'comentarios' | 'tarefas' | 'notas'
const NOMES: Record<Aba, string> = { tudo: 'Tudo', contatos: 'Contatos', comentarios: 'Comentários', tarefas: 'Tarefas', notas: 'Notas' }
const PRIORIDADES = ['Baixa', 'Média', 'Alta']
const SITUACOES = ['A fazer', 'Em andamento', 'Concluída', 'Cancelada']

/**
 * Linha do tempo do cliente, em abas: Tudo, Contatos (os registrados na ficha), Comentários, Tarefas e Notas.
 * Se o servidor ainda não tem a migração 015, mostra só os contatos (como antes) e um aviso discreto.
 */
export function LinhaDoTempo({ codigo, contatos, acaoContato }: { codigo: number; contatos: Contato[]; acaoContato?: ReactNode }) {
  const opcoes = useOpcoes()
  const [aba, setAba] = useState<Aba>('tudo')
  const [atividades, setAtividades] = useState<Atividade[] | null>(null)
  const [indisponivel, setIndisponivel] = useState('')
  const [editar, setEditar] = useState<{ tipo: 'nota' | 'tarefa'; item?: Atividade } | null>(null)
  const [excluir, setExcluir] = useState<Atividade | null>(null)
  const base = `/clientes/${codigo}/atividades`

  const carregar = useCallback(() => {
    api.get<Atividade[]>(base).then((r) => { setAtividades(r); setIndisponivel('') })
      .catch((e) => { setAtividades([]); setIndisponivel(e instanceof ErroApi ? e.message : 'Não foi possível carregar.') })
  }, [base])
  useEffect(() => { setAtividades(null); carregar() }, [carregar])

  const itens = useMemo<Item[]>(() => [
    ...contatos.map((c) => ({ tipo: 'contato' as const, em: c.em, c })),
    ...(atividades ?? []).map((a) => ({ tipo: a.tipo, em: a.em, a })),
  ].sort((x, y) => y.em.localeCompare(x.em)), [contatos, atividades])

  const de: Record<Aba, Item[]> = {
    tudo: itens,
    contatos: itens.filter((i) => i.tipo === 'contato'),
    comentarios: itens.filter((i) => i.tipo === 'comentario'),
    tarefas: itens.filter((i) => i.tipo === 'tarefa'),
    notas: itens.filter((i) => i.tipo === 'nota'),
  }
  const pendentes = (atividades ?? []).filter((a) => a.tipo === 'tarefa' && (a.situacao === 'A fazer' || a.situacao === 'Em andamento')).length
  const podeEscrever = !indisponivel

  const alternarTarefa = async (a: Atividade) => {
    try {
      await api.post(`${base}/${a.id}`, { situacao: a.situacao === 'Concluída' ? 'A fazer' : 'Concluída' })
      carregar()
    } catch (e) {
      avisar(e instanceof ErroApi ? e.message : 'Não foi possível alterar a tarefa.', true)
    }
  }
  const menu = (a: Atividade) => (a.pode_editar || a.pode_excluir) ? (
    <Suspenso alinhar="fim" largura={170} gatilho={({ alternar }) => (
      <button type="button" className="botao botao-fantasma botao-icone botao-mini" onClick={alternar} aria-label="Mais opções">
        <MoreHorizontal size={16} />
      </button>
    )}>
      {(fechar) => (
        <>
          {a.pode_editar && a.tipo !== 'comentario' && (
            <ItemMenu icone={<Pencil size={15} />} onClick={() => { fechar(); setEditar({ tipo: a.tipo as 'nota' | 'tarefa', item: a }) }}>Editar</ItemMenu>
          )}
          {a.pode_excluir && <ItemMenu perigo icone={<Trash2 size={15} />} onClick={() => { fechar(); setExcluir(a) }}>Excluir</ItemMenu>}
        </>
      )}
    </Suspenso>
  ) : null

  const lista = de[aba]
  return (
    <section className="linha-do-tempo">
      <div className="abas" role="tablist" aria-label="Linha do tempo">
        {(Object.keys(NOMES) as Aba[]).map((a) => (
          <button key={a} role="tab" aria-selected={aba === a} className={aba === a ? 'ativa' : ''} onClick={() => setAba(a)}>
            {NOMES[a]}
            {a === 'tarefas' && pendentes > 0 ? <span className="num destaque-aba">{pendentes}</span>
              : a !== 'tudo' && de[a].length > 0 && <span className="num">{de[a].length}</span>}
          </button>
        ))}
      </div>

      <div className="aba-topo">
        <h2>{aba === 'tudo' ? 'Linha do tempo' : NOMES[aba]}</h2>
        <div className="linha">
          {(aba === 'tudo' || aba === 'contatos') && acaoContato}
          {podeEscrever && (aba === 'tudo' || aba === 'notas') && (
            <button className="botao botao-sutil" onClick={() => setEditar({ tipo: 'nota' })}>{aba === 'notas' ? <Plus size={15} /> : <StickyNote size={15} />} Nota</button>
          )}
          {podeEscrever && (aba === 'tudo' || aba === 'tarefas') && (
            <button className="botao botao-sutil" onClick={() => setEditar({ tipo: 'tarefa' })}>{aba === 'tarefas' ? <Plus size={15} /> : <CheckSquare size={15} />} Tarefa</button>
          )}
        </div>
      </div>

      {indisponivel && (
        <p className="aviso-discreto"><Info size={15} /> Comentários, notas e tarefas: {indisponivel.replace(/\.$/, '').toLowerCase()}. Os contatos aparecem normalmente.</p>
      )}
      {podeEscrever && (aba === 'comentarios' || aba === 'tudo') && <NovoComentario base={base} aoSalvar={carregar} />}
      {!atividades && <div className="vazio"><Loader2 className="girando" /></div>}

      {atividades && lista.length === 0 && (
        <div className="vazio-aba">
          {aba === 'tarefas' ? <CheckSquare size={24} /> : aba === 'notas' ? <StickyNote size={24} /> : aba === 'contatos' ? <Phone size={24} /> : <MessageSquare size={24} />}
          <b>{{ tudo: 'Nada registrado ainda', contatos: 'Nenhum contato registrado', comentarios: 'Nenhum comentário', tarefas: 'Nenhuma tarefa', notas: 'Nenhuma nota' }[aba]}</b>
        </div>
      )}

      {atividades && lista.length > 0 && aba === 'notas' && (
        <ul className="grade-notas">
          {lista.map((i) => i.tipo === 'nota' && (
            <li key={i.a.id} className="nota">
              <div className="nota-topo"><b>{i.a.titulo}</b>{menu(i.a)}</div>
              {i.a.texto && <p>{i.a.texto}</p>}
              <span className="mini nota-pe"><Iniciais nome={i.a.autor} tamanho={18} /> {i.a.autor} · <time title={dataHora(i.a.em)}>{haQuanto(i.a.em)}</time></span>
            </li>
          ))}
        </ul>
      )}

      {atividades && lista.length > 0 && aba === 'tarefas' && (
        <ul className="lista-tarefas">
          {lista.map((i) => i.tipo === 'tarefa' && <Tarefa key={i.a.id} a={i.a} alternar={alternarTarefa} menu={menu(i.a)} />)}
        </ul>
      )}

      {atividades && lista.length > 0 && aba !== 'notas' && aba !== 'tarefas' && (
        <ol className="trilha">
          {lista.map((i) => (
            <li key={i.tipo === 'contato' ? `c${i.c.id}` : `a${i.a.id}`} className={`trilha-item trilha-${i.tipo}`}>
              <span className="trilha-icone" aria-hidden="true">
                {i.tipo === 'contato' ? <Phone size={14} /> : i.tipo === 'comentario' ? <MessageSquare size={14} />
                  : i.tipo === 'nota' ? <StickyNote size={14} /> : <CheckSquare size={14} />}
              </span>
              <div className="trilha-corpo">
                {i.tipo === 'contato' && (
                  <div className="balao">
                    <div className="balao-topo"><span><b>{i.c.autor}</b> registrou contato por {i.c.canal}<Quando em={i.c.em} /></span></div>
                    <b>{i.c.resultado}</b>{i.c.campanha && <span className="tag tag-azul">{i.c.campanha}</span>}
                    {i.c.obs && <p>{i.c.obs}</p>}
                  </div>
                )}
                {i.tipo === 'comentario' && (
                  <div className="balao">
                    <div className="balao-topo"><span><b>{i.a.autor}</b> comentou<Quando em={i.a.em} editado={i.a.editado_em} /></span>{menu(i.a)}</div>
                    <p>{i.a.texto}</p>
                  </div>
                )}
                {i.tipo === 'nota' && (
                  <div className="balao">
                    <div className="balao-topo"><span><b>{i.a.autor}</b> escreveu uma nota<Quando em={i.a.em} editado={i.a.editado_em} /></span>{menu(i.a)}</div>
                    <b>{i.a.titulo}</b>
                    {i.a.texto && <p>{i.a.texto}</p>}
                  </div>
                )}
                {i.tipo === 'tarefa' && (
                  <div className="balao">
                    <div className="balao-topo"><span><b>{i.a.autor}</b> criou uma tarefa<Quando em={i.a.em} /></span></div>
                    <ul className="lista-tarefas dentro"><Tarefa a={i.a} alternar={alternarTarefa} menu={menu(i.a)} /></ul>
                  </div>
                )}
              </div>
            </li>
          ))}
        </ol>
      )}

      {editar && (
        <EditarAtividade base={base} tipo={editar.tipo} item={editar.item} opcoes={opcoes}
          onFechar={() => setEditar(null)} onSalvo={() => { setEditar(null); carregar() }} />
      )}
      {excluir && (
        <Confirmar titulo="Excluir?" rotulo="Excluir" onFechar={() => setExcluir(null)}
          texto={<>Excluir {excluir.tipo === 'comentario' ? 'este comentário' : <>“<b>{excluir.titulo}</b>”</>}? Não dá para desfazer.</>}
          onConfirmar={async () => { await api.post(`/atividades/${excluir.id}/excluir`); setExcluir(null); carregar() }} />
      )}
    </section>
  )
}

function Quando({ em, editado }: { em: string; editado?: string | null }) {
  return <time className="quando" dateTime={em} title={dataHora(em)}> · {haQuanto(em)}{editado ? ' (editado)' : ''}</time>
}

function Tarefa({ a, alternar, menu }: { a: Atividade; alternar: (a: Atividade) => void; menu: ReactNode }) {
  const feita = a.situacao === 'Concluída'
  const parada = a.situacao === 'Cancelada'
  const prazo = feita || parada ? null : prazoTexto(a.prazo)
  return (
    <li className={`tarefa ${feita || parada ? 'feita' : ''}`}>
      <button type="button" className="marca-tarefa" onClick={() => alternar(a)} disabled={!a.pode_editar || parada}
        role="checkbox" aria-checked={feita} aria-label={feita ? 'Reabrir tarefa' : 'Concluir tarefa'}>
        {feita ? <CheckSquare size={18} /> : <Square size={18} />}
      </button>
      <div className="tarefa-texto">
        <b>{a.titulo}</b>
        {a.texto && <p>{a.texto}</p>}
        <span className="tarefa-dados">
          {a.situacao && a.situacao !== 'A fazer' && <span className={`tag tag-${feita ? 'verde' : parada ? 'cinza' : 'azul'}`}>{a.situacao}</span>}
          {prazo && <span className={`tag tag-${prazo.tom}`}>{prazo.texto}</span>}
          {a.prioridade && a.prioridade !== 'Média' && <span className={`tag tag-${a.prioridade === 'Alta' ? 'laranja' : 'cinza'}`}>Prioridade {a.prioridade.toLowerCase()}</span>}
          {a.responsavel && <span className="mini linha-mini"><Iniciais nome={a.responsavel} tamanho={18} /> {a.responsavel}</span>}
        </span>
      </div>
      {menu}
    </li>
  )
}

function NovoComentario({ base, aoSalvar }: { base: string; aoSalvar: () => void }) {
  const [texto, setTexto] = useState('')
  const [ocupado, setOcupado] = useState(false)
  const enviar = async (e: FormEvent) => {
    e.preventDefault()
    if (!texto.trim()) return
    setOcupado(true)
    try {
      await api.post(base, { tipo: 'comentario', texto: texto.trim() })
      setTexto('')
      aoSalvar()
    } catch (err) {
      avisar(err instanceof ErroApi ? err.message : 'Não foi possível comentar.', true)
    } finally {
      setOcupado(false)
    }
  }
  return (
    <form className="novo-comentario" onSubmit={enviar}>
      <NotebookPen size={16} aria-hidden="true" />
      <textarea rows={1} maxLength={8000} placeholder="Escreva um comentário…" value={texto} aria-label="Novo comentário"
        onChange={(e) => setTexto(e.target.value)}
        onKeyDown={(e) => { if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) e.currentTarget.form?.requestSubmit() }} />
      <button className="botao botao-primario botao-mini" disabled={ocupado || !texto.trim()}>
        {ocupado ? <Loader2 size={14} className="girando" /> : null} Comentar
      </button>
    </form>
  )
}

function EditarAtividade({ base, tipo, item, opcoes, onFechar, onSalvo }: {
  base: string; tipo: 'nota' | 'tarefa'; item?: Atividade; opcoes: Opcoes | null; onFechar: () => void; onSalvo: () => void
}) {
  const campos: CampoForm[] = tipo === 'nota'
    ? [{ chave: 'titulo', rotulo: 'Título', obrigatorio: true, max: 200, largo: true },
       { chave: 'texto', rotulo: 'Anotação', tipo: 'area' }]
    : [{ chave: 'titulo', rotulo: 'O que fazer', obrigatorio: true, max: 200, largo: true },
       { chave: 'prazo', rotulo: 'Prazo', tipo: 'data' },
       { chave: 'prioridade', rotulo: 'Prioridade', tipo: 'selecao', opcoes: PRIORIDADES, obrigatorio: true },
       ...(item ? [{ chave: 'situacao', rotulo: 'Situação', tipo: 'selecao', opcoes: SITUACOES, obrigatorio: true } as CampoForm] : []),
       ...((opcoes?.usuarios.length ?? 0) > 1 ? [{
         chave: 'responsavel_id', rotulo: 'Responsável', tipo: 'selecao', obrigatorio: true,
         opcoes: opcoes!.usuarios.map((u) => ({ valor: String(u.id), nome: u.nome })),
       } as CampoForm] : []),
       { chave: 'texto', rotulo: 'Detalhes', tipo: 'area' }]
  const inicial = {
    titulo: item?.titulo ?? '', texto: item?.texto ?? '', prazo: item?.prazo?.slice(0, 10) ?? '',
    prioridade: item?.prioridade ?? 'Média', situacao: item?.situacao ?? 'A fazer',
    responsavel_id: String(item?.responsavel_id ?? opcoes?.eu ?? ''),
  }
  return (
    <FormularioModal titulo={item ? (tipo === 'nota' ? 'Editar nota' : 'Editar tarefa') : (tipo === 'nota' ? 'Nova nota' : 'Nova tarefa')}
      campos={campos} inicial={inicial} onFechar={onFechar}
      onSalvar={async (v) => {
        if (tipo === 'tarefa' && !item && v.prazo && v.prazo < hojeIso()) throw new ErroApi(400, 'O prazo já passou.')
        const corpo: Record<string, unknown> = { titulo: v.titulo, texto: v.texto ?? '' }
        if (tipo === 'tarefa') {
          corpo.prazo = v.prazo || null
          corpo.prioridade = v.prioridade
          if (item) corpo.situacao = v.situacao
          if (v.responsavel_id) corpo.responsavel_id = Number(v.responsavel_id)
        }
        if (item) await api.post(`${base}/${item.id}`, corpo)
        else await api.post(base, { tipo, ...corpo })
        onSalvo()
      }} />
  )
}
