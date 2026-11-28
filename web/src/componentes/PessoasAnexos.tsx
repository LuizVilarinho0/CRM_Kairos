import {
  AlertCircle, Download, FileArchive, FileImage, FileSpreadsheet, FileText, Loader2, Mail, Paperclip, Pencil, Phone, Plus,
  Star, Trash2, Upload, UserRound, X,
} from 'lucide-react'
import { useEffect, useRef, useState, type ChangeEvent, type FormEvent } from 'react'
import { api, ErroApi } from '../api'
import { useFecharComEsc } from '../ganchos'
import { avisar } from './Aviso'
import { IconeWhatsApp } from './IconeWhatsApp'
import { linkWhatsApp } from './Pecas'

type TipoFicha = 'clientes' | 'leads'

// ---------------------------------------------------------------- contatos (pessoas)
interface Pessoa {
  id: number; nome: string; cargo: string | null; telefone: string | null; whatsapp: boolean; email: string | null
  obs: string | null; principal: boolean; criado_por: string | null; pode_excluir: boolean
}

/** Pessoas de contato da empresa (cliente ou lead): várias, com uma principal. */
export function PessoasDaFicha({ tipo, id }: { tipo: TipoFicha; id: number }) {
  const [lista, setLista] = useState<Pessoa[] | null>(null)
  const [editando, setEditando] = useState<Pessoa | 'novo' | null>(null)
  const [versao, setVersao] = useState(0)
  useEffect(() => {
    let vivo = true
    api.get<Pessoa[]>(`/${tipo}/${id}/pessoas`).then((x) => { if (vivo) setLista(x) }).catch(() => { if (vivo) setLista(null) })
    return () => { vivo = false }
  }, [tipo, id, versao])
  if (lista === null) return null   // banco sem a migração 034 (ou sem acesso): o cartão não aparece
  const excluir = async (p: Pessoa) => {
    if (!window.confirm(`Excluir o contato ${p.nome}?`)) return
    try {
      await api.post(`/pessoas/${p.id}/excluir`, {})
      avisar('Contato excluído')
      setVersao((v) => v + 1)
    } catch (e) {
      avisar(e instanceof ErroApi ? e.message : 'Não foi possível excluir.', true)
    }
  }
  return (
    <section className="cartao vidro pessoas-ficha">
      <div className="cartao-topo-acao">
        <h2><UserRound size={18} /> Pessoas de contato</h2>
        <button type="button" className="botao botao-sutil" onClick={() => setEditando('novo')}><Plus size={15} /> Contato</button>
      </div>
      {lista.length === 0 ? <p className="sub">Nenhuma pessoa cadastrada. Cadastre quem compra, quem aprova, o técnico…</p> : (
        <ul className="pessoas-lista">
          {lista.map((p) => {
            const zap = p.whatsapp ? linkWhatsApp(p.telefone) : null
            return (
              <li key={p.id}>
                <div className="pessoa-texto">
                  <b>{p.nome}{p.principal && <span className="tag tag-azul pessoa-principal"><Star size={11} /> Principal</span>}</b>
                  {p.cargo && <span className="mini">{p.cargo}</span>}
                  {p.obs && <span className="mini pessoa-obs">{p.obs}</span>}
                </div>
                <div className="pessoa-acoes">
                  {p.telefone && <a className="botao botao-texto botao-icone" href={`tel:${p.telefone.replace(/[^\d+]/g, '')}`} title={`Ligar: ${p.telefone}`} aria-label={`Ligar para ${p.nome}`}><Phone size={15} /></a>}
                  {zap && <a className="botao botao-whatsapp botao-icone" href={zap} target="_blank" rel="noopener noreferrer" title={`WhatsApp: ${p.telefone}`} aria-label={`WhatsApp de ${p.nome}`}><IconeWhatsApp size={15} /></a>}
                  {p.email && <a className="botao botao-texto botao-icone" href={`mailto:${p.email}`} title={p.email} aria-label={`E-mail para ${p.nome}`}><Mail size={15} /></a>}
                  <button type="button" className="botao botao-texto botao-icone" onClick={() => setEditando(p)} title="Editar" aria-label={`Editar ${p.nome}`}><Pencil size={14} /></button>
                  {p.pode_excluir && <button type="button" className="botao botao-texto botao-icone" onClick={() => excluir(p)} title="Excluir" aria-label={`Excluir ${p.nome}`}><Trash2 size={14} /></button>}
                </div>
                <span className="mini pessoa-contato">{[p.telefone, p.email].filter(Boolean).join(' · ')}</span>
              </li>
            )
          })}
        </ul>
      )}
      {editando && <EditarPessoa tipo={tipo} id={id} p={editando === 'novo' ? null : editando} primeira={lista.length === 0}
        onFechar={() => setEditando(null)} onSalvo={() => { setEditando(null); setVersao((v) => v + 1) }} />}
    </section>
  )
}

function EditarPessoa({ tipo, id, p, primeira, onFechar, onSalvo }: {
  tipo: TipoFicha; id: number; p: Pessoa | null; primeira: boolean; onFechar: () => void; onSalvo: () => void
}) {
  const [v, setV] = useState({
    nome: p?.nome ?? '', cargo: p?.cargo ?? '', telefone: p?.telefone ?? '', whatsapp: p?.whatsapp ?? true,
    email: p?.email ?? '', obs: p?.obs ?? '', principal: p?.principal ?? primeira,
  })
  const [erro, setErro] = useState('')
  const [ocupado, setOcupado] = useState(false)
  useFecharComEsc(onFechar, ocupado)
  const salvar = async (e: FormEvent) => {
    e.preventDefault()
    if (!v.nome.trim()) { setErro('Informe o nome.'); return }
    if (!v.telefone.trim() && !v.email.trim()) { setErro('Informe o telefone ou o e-mail.'); return }
    setErro(''); setOcupado(true)
    try {
      await api.post(p ? `/${tipo}/${id}/pessoas/${p.id}` : `/${tipo}/${id}/pessoas`, {
        nome: v.nome.trim(), cargo: v.cargo.trim() || null, telefone: v.telefone.trim() || null, whatsapp: v.whatsapp && !!v.telefone.trim(),
        email: v.email.trim() || null, obs: v.obs.trim() || null, principal: v.principal,
      })
      avisar(p ? 'Contato atualizado' : 'Contato cadastrado')
      onSalvo()
    } catch (err) {
      setErro(err instanceof ErroApi ? err.message : 'Não foi possível salvar.')
      setOcupado(false)
    }
  }
  return (
    <div className="modal-fundo" role="dialog" aria-modal="true" aria-labelledby="ep-pessoa" onClick={() => !ocupado && onFechar()}>
      <form className="modal vidro vidro-forte aparecer" onClick={(e) => e.stopPropagation()} onSubmit={salvar}>
        <div className="modal-cabecalho">
          <h2 id="ep-pessoa">{p ? 'Editar contato' : 'Nova pessoa de contato'}</h2>
          <button type="button" className="botao botao-texto botao-icone" onClick={onFechar} aria-label="Fechar"><X size={20} /></button>
        </div>
        <div className="duas-colunas">
          <div className="campo"><label htmlFor="pe-nome">Nome</label>
            <input id="pe-nome" className="entrada" autoFocus value={v.nome} maxLength={100} onChange={(e) => setV({ ...v, nome: e.target.value })} /></div>
          <div className="campo"><label htmlFor="pe-cargo">Cargo / função</label>
            <input id="pe-cargo" className="entrada" value={v.cargo} maxLength={80} placeholder="Compras, manutenção, engenharia…" onChange={(e) => setV({ ...v, cargo: e.target.value })} /></div>
          <div className="campo"><label htmlFor="pe-tel">Telefone (com DDD)</label>
            <input id="pe-tel" className="entrada" inputMode="tel" value={v.telefone} maxLength={30} onChange={(e) => setV({ ...v, telefone: e.target.value })} />
            <label className="caixa-marcar"><input type="checkbox" checked={v.whatsapp} onChange={(e) => setV({ ...v, whatsapp: e.target.checked })} /> É WhatsApp</label></div>
          <div className="campo"><label htmlFor="pe-email">E-mail</label>
            <input id="pe-email" className="entrada" type="email" value={v.email} maxLength={120} onChange={(e) => setV({ ...v, email: e.target.value })} /></div>
        </div>
        <div className="campo"><label htmlFor="pe-obs">Observação (opcional)</label>
          <input id="pe-obs" className="entrada" value={v.obs} maxLength={500} placeholder="Ex.: prefere WhatsApp à tarde" onChange={(e) => setV({ ...v, obs: e.target.value })} /></div>
        <label className="caixa-marcar"><input type="checkbox" checked={v.principal} onChange={(e) => setV({ ...v, principal: e.target.checked })} /> Contato principal</label>
        {erro && <div className="erro-caixa" role="alert"><AlertCircle size={18} />{erro}</div>}
        <div className="modal-botoes">
          <button type="button" className="botao botao-vidro" onClick={onFechar} disabled={ocupado}>Cancelar</button>
          <button className="botao botao-primario" disabled={ocupado}>{ocupado && <Loader2 size={16} className="girando" />} Salvar</button>
        </div>
      </form>
    </div>
  )
}

// ---------------------------------------------------------------- anexos
interface Anexo { id: number; nome: string; tipo: string; tamanho: number; descricao: string | null; enviado_por: string | null; enviado_em: string; pode_excluir: boolean }

const MAX = 10 * 1024 * 1024
const ACEITA = '.pdf,.png,.jpg,.jpeg,.gif,.webp,.heic,.doc,.docx,.xls,.xlsx,.ppt,.pptx,.odt,.ods,.zip,.txt,.csv,.dwg,.dxf,.step,.stp'
const ABRE = /\.(pdf|png|jpe?g|gif|webp)$/i
const tamanho = (b: number) => (b < 1024 * 1024 ? `${Math.max(1, Math.round(b / 1024))} KB` : `${(b / 1024 / 1024).toFixed(1).replace('.', ',')} MB`)
const icone = (nome: string) => /\.(png|jpe?g|gif|webp|heic)$/i.test(nome) ? <FileImage size={18} />
  : /\.(xlsx?|ods|csv)$/i.test(nome) ? <FileSpreadsheet size={18} /> : /\.(zip)$/i.test(nome) ? <FileArchive size={18} /> : <FileText size={18} />

/** Anexos da ficha (propostas, desenhos, fotos, contratos): até 10 MB cada, guardados no banco. */
export function AnexosDaFicha({ tipo, id }: { tipo: TipoFicha; id: number }) {
  const [lista, setLista] = useState<Anexo[] | null>(null)
  const [enviando, setEnviando] = useState<string | null>(null)
  const [versao, setVersao] = useState(0)
  const [arrastando, setArrastando] = useState(false)
  const campo = useRef<HTMLInputElement>(null)
  useEffect(() => {
    let vivo = true
    api.get<Anexo[]>(`/${tipo}/${id}/anexos`).then((x) => { if (vivo) setLista(x) }).catch(() => { if (vivo) setLista(null) })
    return () => { vivo = false }
  }, [tipo, id, versao])
  if (lista === null) return null

  const enviar = async (arquivos: FileList | File[]) => {
    for (const f of Array.from(arquivos)) {
      if (f.size > MAX) { avisar(`${f.name}: maior que 10 MB.`, true); continue }
      if (f.size === 0) { avisar(`${f.name}: arquivo vazio.`, true); continue }
      setEnviando(f.name)
      try {
        await api.enviar(`/${tipo}/${id}/anexos?nome=${encodeURIComponent(f.name)}`, f)
        avisar(`${f.name} anexado`)
      } catch (e) {
        avisar(`${f.name}: ${e instanceof ErroApi ? e.message : 'não foi possível enviar.'}`, true)
      }
    }
    setEnviando(null)
    setVersao((v) => v + 1)
  }
  const escolher = (e: ChangeEvent<HTMLInputElement>) => { if (e.target.files?.length) enviar(e.target.files); e.target.value = '' }
  const excluir = async (a: Anexo) => {
    if (!window.confirm(`Excluir o anexo ${a.nome}?`)) return
    try {
      await api.post(`/anexos/${a.id}/excluir`, {})
      avisar('Anexo excluído')
      setVersao((v) => v + 1)
    } catch (e) {
      avisar(e instanceof ErroApi ? e.message : 'Não foi possível excluir.', true)
    }
  }

  return (
    <section className={`cartao vidro anexos-ficha ${arrastando ? 'arrastando' : ''}`}
      onDragOver={(e) => { if (e.dataTransfer.types.includes('Files')) { e.preventDefault(); setArrastando(true) } }}
      onDragLeave={(e) => { if (!e.currentTarget.contains(e.relatedTarget as Node)) setArrastando(false) }}
      onDrop={(e) => { e.preventDefault(); setArrastando(false); if (e.dataTransfer.files.length) enviar(e.dataTransfer.files) }}>
      <div className="cartao-topo-acao">
        <h2><Paperclip size={18} /> Anexos</h2>
        <button type="button" className="botao botao-sutil" onClick={() => campo.current?.click()} disabled={!!enviando}>
          {enviando ? <Loader2 size={15} className="girando" /> : <Upload size={15} />} Anexar</button>
        <input ref={campo} type="file" multiple accept={ACEITA} hidden onChange={escolher} />
      </div>
      {enviando && <p className="mini">Enviando {enviando}…</p>}
      {lista.length === 0 ? <p className="sub">Nenhum arquivo. Clique em Anexar ou arraste para cá (PDF, imagens, Office, DWG/DXF… até 10 MB).</p> : (
        <ul className="anexos-lista">
          {lista.map((a) => (
            <li key={a.id}>
              <span className="anexo-icone" aria-hidden="true">{icone(a.nome)}</span>
              <a className="anexo-nome" href={`/api/anexos/${a.id}/arquivo${ABRE.test(a.nome) ? '' : '?baixar=1'}`}
                target={ABRE.test(a.nome) ? '_blank' : undefined} rel="noopener noreferrer" title={ABRE.test(a.nome) ? 'Abrir' : 'Baixar'}>
                <b>{a.nome}</b>
                <span className="mini">{tamanho(a.tamanho)} · {a.enviado_por} · {new Date(a.enviado_em).toLocaleDateString('pt-BR')}</span>
              </a>
              <a className="botao botao-texto botao-icone" href={`/api/anexos/${a.id}/arquivo?baixar=1`} title="Baixar" aria-label={`Baixar ${a.nome}`}><Download size={15} /></a>
              {a.pode_excluir && <button type="button" className="botao botao-texto botao-icone" onClick={() => excluir(a)} title="Excluir" aria-label={`Excluir ${a.nome}`}><Trash2 size={14} /></button>}
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}
