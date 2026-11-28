import {
  AlertCircle, Camera, KeyRound, Laptop, Loader2, MoreHorizontal, Pencil, Plus, Power, RefreshCw, ShieldCheck, ShieldOff,
  Smartphone, Trash2, UserPlus, X,
} from 'lucide-react'
import { useCallback, useEffect, useMemo, useState, type FormEvent, type ReactNode } from 'react'
import { api, ErroApi } from '../api'
import { Avatar } from '../componentes/Avatar'
import { avisar } from '../componentes/Aviso'
import { EditorFoto } from '../componentes/EditorFoto'
import { Confirmar } from '../componentes/FormularioModal'
import { HorarioAcesso } from '../componentes/HorarioAcesso'
import { Integracoes } from '../componentes/Integracoes'
import { ItemMenu, Suspenso } from '../componentes/Suspenso'
import { dataCurta } from '../formato'
import { useSessao } from '../sessao'
import { TELAS } from '../telas'
import { useFecharComEsc } from '../ganchos'

// ---------------------------------------------------------------- tipos e regras (as mesmas do banco)
interface UsuarioAdm {
  id: number; login: string; nome: string; perfil: 'gestor' | 'vendedor'; ativo: boolean; trocar_senha: boolean
  bloqueado: boolean; ultimo_acesso: string | null; pode_consultar_spc: boolean; vendedor_id: number | null
  vendedor: string | null; vendedor_ativo: boolean; telas: string[]; telas_mais?: string[]; telas_menos?: string[]
  admin: boolean; perfil_id: number | null; nome_perfil: string; cor_perfil: string | null; foto: string | null
}
interface Perfil { id: number; nome: string; tipo: 'gestor' | 'vendedor'; sistema: 'admin' | 'vendedor' | null; cor: string; telas: string[]; usuarios: number }
interface Vendedor { id: number; nome: string; ativo: boolean }
interface Dados {
  usuarios: UsuarioAdm[]; perfis: Perfil[]; vendedores: Vendedor[]; mfa: Record<string, string> | null
  dispositivos?: Record<string, number> | null   // dispositivos confiáveis ativos por usuário (migração 017)
  recuperacoes?: { id: number; nome: string; login: string; em: string }[]   // "Esqueceu a senha?" ainda não vistos (018)
  eu: number
}

/** Telas que cada tipo de perfil pode ter (o banco confere de novo). */
const POSSIVEIS: Record<'gestor' | 'vendedor', string[]> = {
  gestor: ['dashboard', 'relatorio', 'ultimas', 'funil', 'carteira', 'oportunidades', 'campanhas', 'metas', 'spc',
    'fiscal_simulador', 'fiscal_classificacao'],
  vendedor: ['dashboard', 'relatorio', 'ultimas', 'funil', 'carteira', 'oportunidades', 'contatos', 'campanhas'],
}
const NOME_TELA: Record<string, string> = Object.fromEntries([...TELAS.map((t) => [t.chave, t.nome]), ['usuarios', 'Usuários e acessos']])
const GRUPO_TELA: Record<string, string> = Object.fromEntries([...TELAS.map((t) => [t.chave, t.grupo]), ['usuarios', 'GESTÃO']])
const CORES = ['#0A66E8', '#64748B', '#111827', '#6D28D9', '#15803D', '#C2410C', '#B91C1C', '#0E7490', '#A21CAF', '#CA8A04']
const dataHora = (iso: string | null) => (iso ? `${dataCurta(iso)}/${iso.slice(2, 4)} ${iso.slice(11, 16)}` : 'nunca')
const semAcento = (t: string) => t.normalize('NFD').replace(/[̀-ͯ]/g, '')

function situacao(u: UsuarioAdm): { texto: string; tom: string } {
  if (!u.ativo) return { texto: 'Desativado', tom: 'cinza' }
  if (u.bloqueado) return { texto: 'Bloqueado', tom: 'vermelho' }
  if (u.trocar_senha) return { texto: 'Senha pendente', tom: 'laranja' }
  return { texto: 'Ativo', tom: 'verde' }
}

function ajustes(u: UsuarioAdm) {
  const mais = (u.telas_mais ?? []).filter((t) => u.telas.includes(t)).map((t) => NOME_TELA[t] ?? t)
  const menos = (u.telas_menos ?? []).filter((t) => !u.telas.includes(t)).map((t) => NOME_TELA[t] ?? t)
  return [...(mais.length ? [`+ ${mais.join(', ')}`] : []), ...(menos.length ? [`− ${menos.join(', ')}`] : [])].join(' · ')
}

// ---------------------------------------------------------------- tela
export function Usuarios() {
  const { atualizar } = useSessao()
  const [d, setD] = useState<Dados | null>(null)
  const [erro, setErro] = useState('')
  const [editar, setEditar] = useState<UsuarioAdm | 'novo' | null>(null)
  const [perfil, setPerfil] = useState<Perfil | 'novo' | null>(null)
  const [foto, setFoto] = useState<UsuarioAdm | null>(null)
  const [senha, setSenha] = useState<UsuarioAdm | null>(null)
  const [confirmar, setConfirmar] = useState<{ titulo: string; texto: string; rotulo: string; acao: () => Promise<void> } | null>(null)
  const [aba, setAba] = useState<'usuarios' | 'horario' | 'integracoes'>('usuarios')
  const [spcSalvando, setSpcSalvando] = useState<number[]>([])

  const carregar = useCallback(() => {
    setErro('')
    api.get<Dados>('/admin/usuarios').then(setD).catch((e) => setErro(e instanceof ErroApi ? e.message : 'Não foi possível carregar.'))
  }, [])
  useEffect(carregar, [carregar])

  const acao = async (url: string, corpo: unknown, msg: string) => {
    try {
      await api.post(url, corpo)
      avisar(msg)
      carregar()
    } catch (e) {
      avisar(e instanceof ErroApi ? e.message : 'Não foi possível concluir.', true)
    }
  }

  const definirSpc = async (id: number, pode: boolean) => {
    setSpcSalvando((ids) => [...ids, id])
    try {
      await api.post(`/admin/usuarios/${id}/spc`, { pode })
      setD((atual) => atual && { ...atual, usuarios: atual.usuarios.map((u) => u.id === id ? { ...u, pode_consultar_spc: pode } : u) })
      avisar(pode ? 'Consulta SPC autorizada' : 'Autorização SPC removida')
    } catch (e) {
      avisar(e instanceof ErroApi ? e.message : 'Não foi possível concluir.', true)
    } finally {
      setSpcSalvando((ids) => ids.filter((i) => i !== id))
    }
  }

  const semUsuario = useMemo(() => {
    if (!d) return []
    const com = new Set(d.usuarios.map((u) => u.vendedor_id))
    return d.vendedores.filter((v) => v.ativo && !com.has(v.id))
  }, [d])

  return (
    <div className="aparecer">
      <div className="pagina-cabecalho">
        <div className="pagina-titulo">
          <h1>Usuários e acessos</h1>
        </div>
        {aba === 'usuarios' && (
          <div className="filtros">
            <button className="botao botao-vidro" disabled={!d} onClick={() => setPerfil('novo')}><ShieldCheck size={16} /> Novo perfil</button>
            <button className="botao botao-primario" disabled={!d} onClick={() => setEditar('novo')}><UserPlus size={16} /> Novo usuário</button>
          </div>
        )}
      </div>

      {erro && (
        <div className="cartao vidro estado-erro"><AlertCircle size={22} /><div><b>Não foi possível carregar</b><p className="sub">{erro}</p></div>
          <button className="botao botao-vidro" onClick={carregar}><RefreshCw size={16} /> Tentar de novo</button></div>
      )}
      {!d && !erro && <div className="vazio"><Loader2 className="girando" /></div>}

      {d && (d.recuperacoes?.length ?? 0) > 0 && (
        <div className="aviso-recuperacao" role="status">
          <KeyRound size={18} />
          <div>
            <b>{d.recuperacoes!.length === 1 ? 'Um usuário redefiniu a própria senha' : 'Usuários redefiniram a própria senha'}</b>
            <ul>
              {d.recuperacoes!.map((r) => (
                <li key={`${r.id}-${r.em}`}>{r.nome} ({r.login}) em {dataHora(r.em)}, pelo "Esqueceu a senha?"</li>
              ))}
            </ul>
            <span className="mini">Se não foi a própria pessoa, desative o acesso e zere a verificação em 2 etapas.</span>
          </div>
          <button className="botao botao-vidro" onClick={() => acao('/admin/recuperacoes/vistas', {}, 'Aviso marcado como visto')}>
            Entendi
          </button>
        </div>
      )}

      {d && (
        <div className="abas abas-pagina" role="tablist" aria-label="Usuários e acessos">
          <button role="tab" aria-selected={aba === 'usuarios'} className={aba === 'usuarios' ? 'ativa' : ''}
            onClick={() => setAba('usuarios')}>Usuários e perfis</button>
          <button role="tab" aria-selected={aba === 'horario'} className={aba === 'horario' ? 'ativa' : ''}
            onClick={() => setAba('horario')}>Horário de acesso</button>
          <button role="tab" aria-selected={aba === 'integracoes'} className={aba === 'integracoes' ? 'ativa' : ''}
            onClick={() => setAba('integracoes')}>Integrações</button>
        </div>
      )}

      {d && aba === 'horario' && <HorarioAcesso pessoas={d.usuarios} />}
      {d && aba === 'integracoes' && <Integracoes />}

      {d && aba === 'usuarios' && (
        <>
          <section className="cartao vidro tabela-cartao">
            <table className="tabela tabela-dados tabela-usuarios">
              <thead><tr><th>Usuário</th><th>Perfil</th><th>Situação</th><th>2 etapas</th><th>Consulta SPC</th><th /></tr></thead>
              <tbody>
                {d.usuarios.map((u) => {
                  const s = situacao(u)
                  const aj = ajustes(u)
                  const eu = u.id === d.eu
                  const mfa = d.mfa ? d.mfa[String(u.id)] : undefined
                  const disp = d.dispositivos?.[String(u.id)] ?? 0
                  return (
                    <tr key={u.id} className={u.ativo ? '' : 'inativo'}>
                      <td data-rotulo="Usuário">
                        <div className="celula-usuario">
                          <Avatar nome={u.nome} foto={u.foto} cor={u.cor_perfil} tamanho={36} />
                          <div><b>{u.nome}{eu && <span className="mini"> (você)</span>}</b><span className="mini">{u.login}</span></div>
                        </div>
                      </td>
                      <td data-rotulo="Perfil">
                        <div className="celula-perfil" title={`Telas: ${u.telas.map((t) => NOME_TELA[t] ?? t).join(', ')}`}>
                          <span className="etiqueta-perfil" style={{ ['--cor' as string]: u.cor_perfil ?? '#64748B' }}>{u.nome_perfil}</span>
                          <span className={`mini ${aj ? 'ajuste' : ''}`}>{aj || (u.perfil === 'gestor' ? 'Empresa toda' : `Carteira: ${u.vendedor ?? 'sem carteira'}`)}</span>
                        </div>
                      </td>
                      <td data-rotulo="Situação">
                        <div className="celula-perfil"><span className={`tag tag-${s.tom}`}>{s.texto}</span>
                          <span className="mini">Últ. acesso: {dataHora(u.ultimo_acesso)}</span></div>
                      </td>
                      <td data-rotulo="2 etapas">
                        <div className="celula-perfil">
                          {d.mfa === null ? <span className="mini">—</span> : mfa
                            ? <span className="tag tag-verde" title={`Ativada em ${dataHora(mfa)}`}><Smartphone size={13} /> Ativa</span>
                            : <span className="tag tag-cinza">Não cadastrada</span>}
                          {disp > 0 && (
                            <span className="mini" title="Navegadores que entram sem o código por 30 dias">
                              {disp} {disp === 1 ? 'dispositivo confiável' : 'dispositivos confiáveis'}
                            </span>
                          )}
                        </div>
                      </td>
                      <td data-rotulo="Consulta SPC">
                        {u.admin ? <span className="mini">Sempre</span> : (
                          <label className="interruptor">
                            <input type="checkbox" checked={u.pode_consultar_spc} disabled={spcSalvando.includes(u.id)}
                              onChange={(e) => definirSpc(u.id, e.target.checked)} />
                            <span>{u.pode_consultar_spc ? 'Autorizado' : 'Não'}</span>
                          </label>
                        )}
                      </td>
                      <td data-rotulo="" className="dir">
                        <div className="acoes-linha">
                          <button className="botao botao-vidro" onClick={() => setEditar(u)}><Pencil size={15} /> Editar</button>
                          <Suspenso alinhar="fim" largura={250} gatilho={({ alternar, aberto }) => (
                            <button className="botao botao-vidro botao-icone" onClick={alternar} aria-expanded={aberto} aria-label={`Mais ações de ${u.nome}`}>
                              <MoreHorizontal size={17} /></button>
                          )}>
                            {(fechar) => (
                              <>
                                <ItemMenu icone={<Camera size={15} />} onClick={() => { fechar(); setFoto(u) }}>Foto</ItemMenu>
                                <ItemMenu icone={<KeyRound size={15} />} onClick={() => { fechar(); setSenha(u) }}>Redefinir senha</ItemMenu>
                                {!eu && mfa && (
                                  <ItemMenu icone={<ShieldOff size={15} />} onClick={() => {
                                    fechar()
                                    setConfirmar({ titulo: 'Zerar a verificação em duas etapas?', rotulo: 'Zerar',
                                      texto: `${u.nome} sai do sistema e, no próximo login, cadastra o app autenticador de novo (use quando a pessoa perdeu ou trocou de celular).`,
                                      acao: () => acao(`/admin/usuarios/${u.id}/zerar-2-etapas`, {}, 'Verificação em duas etapas zerada') })
                                  }}>Zerar verificação em 2 etapas</ItemMenu>
                                )}
                                {disp > 0 && (
                                  <ItemMenu icone={<Laptop size={15} />} onClick={() => {
                                    fechar()
                                    setConfirmar({ titulo: 'Esquecer os dispositivos confiáveis?', rotulo: 'Esquecer',
                                      texto: `No próximo login, ${u.nome} digita o código do celular de novo em qualquer navegador (use se a pessoa perdeu o notebook ou entrou num computador que não é dela).`,
                                      acao: () => acao(`/admin/usuarios/${u.id}/esquecer-dispositivos`, {}, 'Dispositivos esquecidos') })
                                  }}>Esquecer dispositivos confiáveis</ItemMenu>
                                )}
                                {!eu && !u.admin && (
                                  <ItemMenu icone={<Power size={15} />} perigo={u.ativo} onClick={() => {
                                    fechar()
                                    if (!u.ativo) { acao(`/admin/usuarios/${u.id}/ativo`, { ativo: true }, 'Acesso reativado'); return }
                                    setConfirmar({ titulo: `Desativar ${u.nome}?`, rotulo: 'Desativar',
                                      texto: 'A pessoa sai do sistema na hora e não consegue mais entrar. Dá para reativar depois.',
                                      acao: () => acao(`/admin/usuarios/${u.id}/ativo`, { ativo: false }, 'Acesso desativado') })
                                  }}>{u.ativo ? 'Desativar acesso' : 'Reativar acesso'}</ItemMenu>
                                )}
                              </>
                            )}
                          </Suspenso>
                        </div>
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
            <p className="mini dica-tabela">
              {semUsuario.length ? `Vendedores do ERP ainda sem usuário: ${semUsuario.map((v) => v.nome).join(', ')}.` : 'Todos os vendedores do ERP já têm usuário.'}
              {d.mfa === null && ' A situação da verificação em 2 etapas aparece depois da atualização do servidor (migração 016).'}
            </p>
          </section>

          <h2 className="titulo-secao">Perfis</h2>
          <p className="sub espaco-baixo">Vendedor e Administrador são perfis padrão: só a cor muda. Os outros você cria e edita como quiser.</p>
          <section className="cartao vidro tabela-cartao">
            <table className="tabela tabela-dados">
              <thead><tr><th>Perfil</th><th>Telas</th><th className="dir">Usuários</th><th /></tr></thead>
              <tbody>
                {d.perfis.map((p) => (
                  <tr key={p.id}>
                    <td data-rotulo="Perfil">
                      <div className="celula-perfil">
                        <span className="etiqueta-perfil" style={{ ['--cor' as string]: p.cor }}>{p.nome}</span>
                        <span className="mini">{p.sistema ? 'Padrão do sistema' : p.tipo === 'vendedor' ? 'Carteira do vendedor' : 'Empresa toda'}</span>
                      </div>
                    </td>
                    <td data-rotulo="Telas"><span className="mini">{p.telas.map((t) => NOME_TELA[t] ?? t).join(', ')}</span></td>
                    <td data-rotulo="Usuários" className="dir num">{p.usuarios}</td>
                    <td data-rotulo="" className="dir">
                      <div className="acoes-linha">
                        <button className="botao botao-vidro" onClick={() => setPerfil(p)}><Pencil size={15} /> {p.sistema ? 'Cor' : 'Editar'}</button>
                        {!p.sistema && (
                          <button className="botao botao-vidro botao-icone perigo" disabled={p.usuarios > 0} aria-label={`Excluir ${p.nome}`}
                            title={p.usuarios ? 'Passe os usuários para outro perfil antes de excluir' : 'Excluir perfil'}
                            onClick={() => setConfirmar({ titulo: `Excluir o perfil ${p.nome}?`, texto: 'Essa ação não pode ser desfeita.', rotulo: 'Excluir',
                              acao: () => acao(`/admin/perfis/${p.id}/excluir`, {}, 'Perfil excluído') })}>
                            <Trash2 size={15} />
                          </button>
                        )}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </section>
        </>
      )}

      {editar && d && (
        <DialogoUsuario usuario={editar === 'novo' ? null : editar} dados={d} onFechar={() => setEditar(null)}
          onSalvo={(msg) => { setEditar(null); avisar(msg); carregar(); atualizar() }} />
      )}
      {perfil && (
        <DialogoPerfil perfil={perfil === 'novo' ? null : perfil} onFechar={() => setPerfil(null)}
          onSalvo={(msg) => { setPerfil(null); avisar(msg); carregar(); atualizar() }} />
      )}
      {foto && d && (
        <EditorFoto nome={foto.nome} cor={foto.cor_perfil} fotoAtual={foto.foto} titulo="Foto do usuário" onFechar={() => setFoto(null)}
          onSalvar={async (f) => {
            try { await api.post(`/admin/usuarios/${foto.id}/foto`, { foto: f }) } catch (e) { throw new Error(e instanceof ErroApi ? e.message : 'Falhou.') }
            setFoto(null); avisar(f ? 'Foto salva' : 'Foto removida'); carregar(); if (foto.id === d.eu) atualizar()
          }} />
      )}
      {senha && <DialogoSenha usuario={senha} onFechar={() => setSenha(null)} onSalvo={() => { setSenha(null); avisar('Senha redefinida'); carregar() }} />}
      {confirmar && (
        <Confirmar titulo={confirmar.titulo} texto={confirmar.texto} rotulo={confirmar.rotulo} onFechar={() => setConfirmar(null)}
          onConfirmar={async () => { await confirmar.acao(); setConfirmar(null) }} />
      )}
    </div>
  )
}

// ---------------------------------------------------------------- janelas
function Janela({ titulo, sub, onFechar, children, onEnviar, ocupado, erro, rotulo }: {
  titulo: string; sub?: string; onFechar: () => void; children: ReactNode; onEnviar: (e: FormEvent) => void
  ocupado: boolean; erro: string; rotulo: string
}) {
  useFecharComEsc(onFechar, ocupado)
  return (
    <div className="modal-fundo" role="dialog" aria-modal="true" aria-labelledby="jan-titulo"
      onMouseDown={(e) => { if (e.target === e.currentTarget && !ocupado) onFechar() }}>
      <form className="modal modal-largo vidro vidro-forte aparecer" onSubmit={onEnviar} noValidate>
        <div className="modal-cabecalho">
          <div><h2 id="jan-titulo">{titulo}</h2>{sub && <p className="sub">{sub}</p>}</div>
          <button type="button" className="botao botao-texto botao-icone" onClick={onFechar} aria-label="Fechar"><X size={18} /></button>
        </div>
        {children}
        {erro && <div className="erro-caixa" role="alert"><AlertCircle size={18} />{erro}</div>}
        <div className="modal-botoes">
          <button type="button" className="botao botao-vidro" onClick={onFechar} disabled={ocupado}>Cancelar</button>
          <button className="botao botao-primario" disabled={ocupado}>{ocupado ? <Loader2 size={16} className="girando" /> : null} {rotulo}</button>
        </div>
      </form>
    </div>
  )
}

function GradeTelas({ possiveis, marcadas, base, travado, aoMudar }: {
  possiveis: string[]; marcadas: string[]; base?: string[]; travado?: boolean; aoMudar: (t: string[]) => void
}) {
  const grupos = ['VENDAS', 'CLIENTES', 'GESTÃO', 'FISCAL'].map((g) => ({ g, telas: possiveis.filter((t) => GRUPO_TELA[t] === g) })).filter((x) => x.telas.length)
  return (
    <div className="grade-telas">
      {grupos.map(({ g, telas }) => (
        <div key={g}>
          <span className="rotulo">{g}</span>
          {telas.map((t) => {
            const on = marcadas.includes(t)
            const diferente = base !== undefined && on !== base.includes(t)
            return (
              <label key={t} className={`marcar ${diferente ? 'diferente' : ''}`}
                title={diferente ? (on ? 'Liberada só para este usuário (o perfil não tem)' : 'Tirada só deste usuário (o perfil tem)') : undefined}>
                <input type="checkbox" checked={on} disabled={travado}
                  onChange={(e) => aoMudar(e.target.checked ? [...marcadas, t] : marcadas.filter((x) => x !== t))} />
                {NOME_TELA[t] ?? t}
              </label>
            )
          })}
        </div>
      ))}
    </div>
  )
}

function DialogoUsuario({ usuario: u, dados: d, onFechar, onSalvo }: {
  usuario: UsuarioAdm | null; dados: Dados; onFechar: () => void; onSalvo: (msg: string) => void
}) {
  const novo = u === null
  const travado = !!u && (u.admin || u.id === d.eu)   // admin e a própria conta: só o nome muda
  const padraoVendedor = d.perfis.find((p) => p.sistema === 'vendedor')
  const [nome, setNome] = useState(u?.nome ?? '')
  const [login, setLogin] = useState(u?.login ?? '')
  const [loginEditado, setLoginEditado] = useState(!novo)
  const [perfilId, setPerfilId] = useState<number | ''>(u?.perfil_id ?? padraoVendedor?.id ?? '')
  const [vendedor, setVendedor] = useState<number | ''>(u?.vendedor_id ?? '')
  const p = d.perfis.find((x) => x.id === perfilId)
  const possiveis = p ? (p.sistema === 'admin' ? p.telas : POSSIVEIS[p.tipo]) : []
  const [telas, setTelas] = useState<string[]>(u?.telas ?? p?.telas ?? [])
  const [spc, setSpc] = useState(u?.pode_consultar_spc ?? false)
  const [s1, setS1] = useState('')
  const [s2, setS2] = useState('')
  const [erro, setErro] = useState('')
  const [ocupado, setOcupado] = useState(false)
  const dono = useMemo(() => Object.fromEntries(d.usuarios.filter((x) => x.perfil === 'vendedor' && x.vendedor_id && x.id !== u?.id)
    .map((x) => [x.vendedor_id, x.nome])), [d, u])

  const mudarPerfil = (id: number) => {
    // os ajustes do usuário (liberadas/tiradas) acompanham a troca de perfil
    const antigo = p?.telas ?? []
    const mais = telas.filter((t) => !antigo.includes(t))
    const menos = antigo.filter((t) => !telas.includes(t))
    const np = d.perfis.find((x) => x.id === id)
    setPerfilId(id)
    if (np) {
      const pos = np.sistema === 'admin' ? np.telas : POSSIVEIS[np.tipo]
      setTelas(pos.filter((t) => (np.telas.includes(t) || mais.includes(t)) && !menos.includes(t)))
    }
  }
  const sugerir = (n: string) => {
    setNome(n)
    if (!loginEditado) setLogin(semAcento(n.trim().toLowerCase()).replace(/\s+/g, '.').replace(/[^a-z0-9._-]/g, '').slice(0, 50))
  }
  const diferentes = p ? possiveis.filter((t) => telas.includes(t) !== p.telas.includes(t)).length : 0

  const salvar = async (e: FormEvent) => {
    e.preventDefault()
    if (!nome.trim()) return setErro('Informe o nome.')
    if (!travado) {
      if (!/^[a-z0-9._-]{3,50}$/.test(login)) return setErro('Usuário (login): 3 a 50 caracteres entre letras sem acento, números, ponto, hífen ou _.')
      if (!p) return setErro('Escolha o perfil.')
      if (p.tipo === 'vendedor' && !vendedor) return setErro('Escolha a carteira (vendedor do ERP).')
      if (!telas.filter((t) => possiveis.includes(t)).length) return setErro('Marque pelo menos uma tela.')
      if (novo && (s1.length < 12 || !/[A-Za-zÀ-ÿ]/.test(s1) || !/\d/.test(s1))) return setErro('Senha provisória: pelo menos 12 caracteres, com letras e números.')
      if (novo && s1 !== s2) return setErro('As duas senhas não são iguais.')
    }
    setErro('')
    setOcupado(true)
    try {
      const corpo = travado
        ? { nome: nome.trim(), login: u!.login, perfil_id: u!.perfil_id ?? 1, vendedor_id: u!.vendedor_id, telas: null, pode_consultar_spc: u!.pode_consultar_spc }
        : { nome: nome.trim(), login, perfil_id: p!.id, vendedor_id: p!.tipo === 'vendedor' ? vendedor || null : null,
            telas: telas.filter((t) => possiveis.includes(t)), pode_consultar_spc: spc, senha: novo ? s1 : null }
      await api.post(novo ? '/admin/usuarios' : `/admin/usuarios/${u!.id}`, corpo)
      onSalvo(novo ? `Usuário ${nome.trim()} cadastrado` : 'Alterações salvas')
    } catch (err) {
      setErro(err instanceof ErroApi ? err.message : 'Não foi possível salvar.')
      setOcupado(false)
    }
  }

  return (
    <Janela titulo={novo ? 'Novo usuário' : `Editar ${u!.nome}`} onFechar={onFechar} onEnviar={salvar} ocupado={ocupado} erro={erro}
      rotulo={novo ? 'Cadastrar' : 'Salvar'}
      sub={travado ? 'A conta do administrador e a sua própria conta não mudam de perfil: aqui só dá para mudar o nome.'
        : novo ? 'As telas vêm do perfil; dá para liberar ou tirar telas só deste usuário.' : 'Mudar perfil, carteira ou login faz a pessoa entrar de novo.'}>
      <div className="duas-colunas">
        <div className="campo"><label htmlFor="u-nome">Nome</label>
          <input id="u-nome" className="entrada" value={nome} maxLength={100} onChange={(e) => sugerir(e.target.value)} autoFocus /></div>
        <div className="campo"><label htmlFor="u-login">Usuário (login)</label>
          <input id="u-login" className="entrada" value={login} maxLength={50} disabled={travado} autoCapitalize="none" spellCheck={false}
            onChange={(e) => { setLogin(e.target.value.toLowerCase()); setLoginEditado(true) }} /></div>
        <div className="campo"><label htmlFor="u-perfil">Perfil</label>
          <select id="u-perfil" className="entrada" value={perfilId} disabled={travado} onChange={(e) => mudarPerfil(Number(e.target.value))}>
            {travado ? <option value={u!.perfil_id ?? ''}>{u!.nome_perfil}</option>
              : d.perfis.filter((x) => x.sistema !== 'admin').map((x) => <option key={x.id} value={x.id}>{x.nome}</option>)}
          </select></div>
        {p?.tipo === 'vendedor' && !travado && (
          <div className="campo"><label htmlFor="u-cart">Carteira (vendedor do ERP)</label>
            <select id="u-cart" className="entrada" value={vendedor} onChange={(e) => setVendedor(e.target.value ? Number(e.target.value) : '')}>
              <option value="">Escolha…</option>
              {d.vendedores.filter((v) => v.ativo || v.id === u?.vendedor_id).map((v) => (
                <option key={v.id} value={v.id} disabled={!!dono[v.id]}>{v.nome}{dono[v.id] ? ` (já é de ${dono[v.id]})` : ''}</option>
              ))}
            </select></div>
        )}
      </div>
      {p && (
        <fieldset className="grupo-escolha caixa-telas">
          <legend>Telas deste usuário · {p.tipo === 'vendedor' ? 'carteira do vendedor' : 'empresa toda'}</legend>
          <GradeTelas possiveis={possiveis} marcadas={telas} base={p.telas} travado={travado} aoMudar={setTelas} />
          {!travado && (
            <p className="mini linha">
              {diferentes ? `Em azul: ${diferentes} tela(s) diferente(s) do perfil ${p.nome}, só para este usuário.` : `Iguais ao perfil ${p.nome}: se o perfil mudar, este usuário muda junto.`}
              {diferentes > 0 && <button type="button" className="botao botao-texto" onClick={() => setTelas(possiveis.filter((t) => p.telas.includes(t)))}>Voltar ao padrão</button>}
            </p>
          )}
        </fieldset>
      )}
      {!travado && (
        <label className="marcar"><input type="checkbox" checked={spc} onChange={(e) => setSpc(e.target.checked)} />
          Pode consultar o SPC (CPF na ficha do cliente) <span className="mini">· cada consulta tem custo</span></label>
      )}
      {novo && (
        <div className="duas-colunas">
          <div className="campo"><label htmlFor="u-s1">Senha provisória</label>
            <input id="u-s1" className="entrada" type="password" autoComplete="new-password" value={s1} maxLength={72} onChange={(e) => setS1(e.target.value)} /></div>
          <div className="campo"><label htmlFor="u-s2">Repita a senha</label>
            <input id="u-s2" className="entrada" type="password" autoComplete="new-password" value={s2} maxLength={72} onChange={(e) => setS2(e.target.value)} /></div>
          <p className="mini campo-largo">Pelo menos 12 caracteres, com letras e números. A pessoa troca no primeiro acesso e cadastra a verificação em duas etapas.</p>
        </div>
      )}
    </Janela>
  )
}

function DialogoPerfil({ perfil: p, onFechar, onSalvo }: { perfil: Perfil | null; onFechar: () => void; onSalvo: (msg: string) => void }) {
  const fixo = !!p?.sistema
  const tipo = p?.tipo ?? 'gestor'
  const possiveis = p?.sistema === 'admin' ? p.telas : POSSIVEIS[tipo]
  const [nome, setNome] = useState(p?.nome ?? '')
  const [cor, setCor] = useState((p?.cor ?? CORES[1]).toUpperCase())
  const [telas, setTelas] = useState<string[]>(p?.telas ?? POSSIVEIS.gestor)
  const [erro, setErro] = useState('')
  const [ocupado, setOcupado] = useState(false)

  const salvar = async (e: FormEvent) => {
    e.preventDefault()
    if (!fixo && !nome.trim()) return setErro('Informe o nome do perfil.')
    if (!fixo && !telas.length) return setErro('Marque pelo menos uma tela.')
    setErro('')
    setOcupado(true)
    try {
      await api.post(p ? `/admin/perfis/${p.id}` : '/admin/perfis', { nome: nome.trim(), cor, telas: fixo ? p!.telas : telas })
      onSalvo(p ? 'Perfil salvo' : `Perfil ${nome.trim()} criado`)
    } catch (err) {
      setErro(err instanceof ErroApi ? err.message : 'Não foi possível salvar.')
      setOcupado(false)
    }
  }
  return (
    <Janela titulo={p ? `Editar perfil ${p.nome}` : 'Novo perfil'} onFechar={onFechar} onEnviar={salvar} ocupado={ocupado} erro={erro}
      rotulo={p ? 'Salvar' : 'Criar perfil'}
      sub={fixo ? 'Perfil padrão do sistema: o nome e as telas não mudam, só a cor.'
        : 'Quem tem este perfil vê os dados da empresa toda nas telas marcadas. Se mudar as telas, muda para todos que usam o perfil.'}>
      <div className="duas-colunas">
        <div className="campo"><label htmlFor="p-nome">Nome do perfil</label>
          <input id="p-nome" className="entrada" value={nome} maxLength={40} disabled={fixo} placeholder="ex.: Financeiro, Diretor"
            onChange={(e) => setNome(e.target.value)} autoFocus={!fixo} /></div>
        <div className="campo"><span className="rotulo-campo">Prévia</span>
          <div className="linha"><Avatar nome={nome || 'Perfil'} cor={cor} tamanho={30} />
            <span className="etiqueta-perfil" style={{ ['--cor' as string]: cor }}>{nome || 'Perfil'}</span></div></div>
      </div>
      <fieldset className="grupo-escolha">
        <legend>Cor</legend>
        <div className="paleta">
          {CORES.map((c) => (
            <button key={c} type="button" className={`amostra ${cor === c ? 'escolhida' : ''}`} style={{ background: c }}
              onClick={() => setCor(c)} aria-label={`Cor ${c}`} aria-pressed={cor === c} />
          ))}
          <label className="amostra outra" title="Outra cor"><Plus size={14} />
            <input type="color" value={cor} onChange={(e) => setCor(e.target.value.toUpperCase())} aria-label="Outra cor" /></label>
        </div>
      </fieldset>
      <fieldset className="grupo-escolha caixa-telas">
        <legend>Telas que o perfil abre</legend>
        <GradeTelas possiveis={possiveis} marcadas={telas} travado={fixo} aoMudar={setTelas} />
      </fieldset>
    </Janela>
  )
}

function DialogoSenha({ usuario: u, onFechar, onSalvo }: { usuario: UsuarioAdm; onFechar: () => void; onSalvo: () => void }) {
  const [s1, setS1] = useState('')
  const [s2, setS2] = useState('')
  const [erro, setErro] = useState('')
  const [ocupado, setOcupado] = useState(false)
  const salvar = async (e: FormEvent) => {
    e.preventDefault()
    if (s1.length < 12 || !/[A-Za-zÀ-ÿ]/.test(s1) || !/\d/.test(s1)) return setErro('Pelo menos 12 caracteres, com letras e números.')
    if (s1 !== s2) return setErro('As duas senhas não são iguais.')
    setOcupado(true)
    try {
      await api.post(`/admin/usuarios/${u.id}/senha`, { senha: s1 })
      onSalvo()
    } catch (err) {
      setErro(err instanceof ErroApi ? err.message : 'Não foi possível salvar.')
      setOcupado(false)
    }
  }
  return (
    <Janela titulo={`Nova senha de ${u.nome}`} sub="A pessoa sai do sistema e troca a senha no próximo acesso." onFechar={onFechar}
      onEnviar={salvar} ocupado={ocupado} erro={erro} rotulo="Redefinir senha">
      <div className="duas-colunas">
        <div className="campo"><label htmlFor="r-s1">Senha provisória</label>
          <input id="r-s1" className="entrada" type="password" autoComplete="new-password" value={s1} maxLength={72} onChange={(e) => setS1(e.target.value)} autoFocus /></div>
        <div className="campo"><label htmlFor="r-s2">Repita a senha</label>
          <input id="r-s2" className="entrada" type="password" autoComplete="new-password" value={s2} maxLength={72} onChange={(e) => setS2(e.target.value)} /></div>
      </div>
    </Janela>
  )
}
