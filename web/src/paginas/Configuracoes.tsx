import { Bell, Camera, Check, KeyRound, Loader2, Palette, Plug, RotateCcw, ShieldCheck, UserRound } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { useSearchParams } from 'react-router-dom'
import { api, ErroApi } from '../api'
import { Avatar } from '../componentes/Avatar'
import { BlocoConfig as Bloco } from '../componentes/BlocoConfig'
import { avisar } from '../componentes/Aviso'
import { ControleAvisos } from '../componentes/AvisosCelular'
import { EditorFoto } from '../componentes/EditorFoto'
import {
  mudarPreferencia, restaurarPreferencias, usePreferencias, type Densidade, type Letra, type Tema,
} from '../preferencias'
import { regrasSenha } from '../senha'
import { useSessao } from '../sessao'
import { ConexoesIA } from './AssistentesIA'
import { telasDo } from '../telas'

type Aba = 'perfil' | 'aparencia' | 'ia'
const ABAS: { chave: Aba; nome: string; curto: string; icone: typeof UserRound }[] = [
  { chave: 'perfil', nome: 'Perfil e segurança', curto: 'Perfil', icone: UserRound },
  { chave: 'aparencia', nome: 'Aparência e acessibilidade', curto: 'Aparência', icone: Palette },
  { chave: 'ia', nome: 'Conectar uma IA', curto: 'IA', icone: Plug },
]

/**
 * Configurações da própria pessoa: perfil (foto, dados, senha, verificação em 2 etapas), aparência
 * (tema, tamanho do texto, densidade, movimento e contraste; ficam neste aparelho, em preferencias.ts) e
 * Conectar uma IA (conector MCP: Claude, ChatGPT, Copilot...; paginas/AssistentesIA.tsx). ?aba=aparencia | ia
 * Em Perfil, os avisos de mensagens das Conversas neste aparelho (push.ts).
 * Todo mundo que entra tem esta tela (não depende do perfil). Visual em estilos/configuracoes.css.
 */
export function Configuracoes() {
  const [busca, setBusca] = useSearchParams()
  const pedida = busca.get('aba')
  const aba: Aba = pedida === 'aparencia' || pedida === 'ia' ? pedida : 'perfil'
  const escolher = (a: Aba) => setBusca(a === 'perfil' ? {} : { aba: a }, { replace: true })

  return (
    <div className="configuracoes aparecer">
      <div className="pagina-cabecalho">
        <div>
          <h1>Configurações</h1>
          <p className="sub">Sua conta e o jeito que o Kairos aparece para você.</p>
        </div>
      </div>

      <div className="config-grade">
        <nav className="config-abas" role="tablist" aria-label="Seções">
          {ABAS.map((a) => (
            <button key={a.chave} type="button" role="tab" id={`aba-${a.chave}`} aria-selected={aba === a.chave}
              aria-controls={`painel-${a.chave}`} aria-label={a.nome} className="config-aba" onClick={() => escolher(a.chave)}>
              <a.icone size={17} strokeWidth={1.8} aria-hidden="true" />
              <span className="config-aba-nome">{a.nome}</span><span className="config-aba-curto" aria-hidden="true">{a.curto}</span>
            </button>
          ))}
        </nav>

        <div role="tabpanel" id={`painel-${aba}`} aria-labelledby={`aba-${aba}`} className="config-painel" key={aba}>
          {aba === 'perfil' ? <PerfilSeguranca /> : aba === 'aparencia' ? <Aparencia /> : <ConexoesIA />}
        </div>
      </div>
    </div>
  )
}

/* ================================================================ perfil e segurança */

function PerfilSeguranca() {
  const { usuario, atualizar } = useSessao()
  const [foto, setFoto] = useState(false)
  if (!usuario) return null
  const telas = telasDo(usuario.telas)

  return (
    <>
      <Bloco titulo="Seu perfil" texto="Nome, usuário e perfil são definidos pelo administrador.">
        <div className="config-perfil">
          <Avatar nome={usuario.nome} foto={usuario.foto} cor={usuario.cor_perfil} tamanho={64} />
          <div className="config-perfil-nome">
            <b>{usuario.nome}</b>
            <span className="mini">{usuario.login}</span>
          </div>
          <button type="button" className="botao botao-sutil" onClick={() => setFoto(true)}>
            <Camera size={16} /> {usuario.foto ? 'Trocar foto' : 'Colocar foto'}
          </button>
        </div>
        <dl className="config-dados">
          <div><dt>Perfil</dt><dd><span className="config-ponto" style={{ background: usuario.cor_perfil || 'var(--texto-3)' }} />{usuario.nome_perfil}</dd></div>
          <div><dt>Telas liberadas</dt><dd>{telas.length ? telas.map((t) => t.nome).join(', ') : 'Nenhuma'}</dd></div>
        </dl>
      </Bloco>

      <Bloco titulo="Senha" texto="Ao trocar, as outras sessões abertas (outros computadores e celulares) são encerradas."
        icone={<KeyRound size={18} />}>
        <TrocarSenha />
      </Bloco>

      <Bloco titulo="Verificação em 2 etapas" texto="Obrigatória para todos: depois da senha, o código do app autenticador do celular."
        icone={<ShieldCheck size={18} />}>
        <div className="config-situacao">
          <span className="config-selo-ok"><Check size={14} strokeWidth={2.5} /> Ativa</span>
          <p className="sub">Trocou ou perdeu o celular? Fale com o administrador para refazer o cadastro do app autenticador.</p>
        </div>
      </Bloco>

      <Bloco titulo="Avisos de mensagens" icone={<Bell size={18} />}
        texto="Vale só para este aparelho: ligue no celular e no computador que você usa.">
        <ControleAvisos />
      </Bloco>

      {foto && (
        <EditorFoto nome={usuario.nome} cor={usuario.cor_perfil} fotoAtual={usuario.foto} titulo="Minha foto" onFechar={() => setFoto(false)}
          onSalvar={async (f) => {
            try { await api.post('/sessao/foto', { foto: f }) } catch (e) { throw new Error(e instanceof ErroApi ? e.message : 'Não foi possível salvar.') }
            setFoto(false)
            avisar(f ? 'Foto atualizada' : 'Foto removida')
            atualizar()
          }} />
      )}
    </>
  )
}

function TrocarSenha() {
  const [atual, setAtual] = useState('')
  const [nova, setNova] = useState('')
  const [repetir, setRepetir] = useState('')
  const [ocupado, setOcupado] = useState(false)
  const [erro, setErro] = useState('')
  const regras = regrasSenha(nova, repetir)
  const valida = regras.every((r) => r.ok) && atual.length > 0

  const enviar = async (e: FormEvent) => {
    e.preventDefault()
    if (!valida || ocupado) return
    setOcupado(true)
    setErro('')
    try {
      await api.post('/sessao/senha', { atual, nova })
      setAtual(''); setNova(''); setRepetir('')
      avisar('Senha alterada')
    } catch (x) {
      setErro(x instanceof ErroApi ? x.message : 'Não foi possível trocar a senha.')
    } finally {
      setOcupado(false)
    }
  }

  return (
    <form className="config-senha" onSubmit={enviar}>
      <div className="campo">
        <label htmlFor="senha-atual">Senha atual</label>
        <input id="senha-atual" className="entrada" type="password" autoComplete="current-password" value={atual}
          onChange={(e) => setAtual(e.target.value)} maxLength={200} />
      </div>
      <div className="config-senha-novas">
        <div className="campo">
          <label htmlFor="senha-nova">Nova senha</label>
          <input id="senha-nova" className="entrada" type="password" autoComplete="new-password" value={nova}
            onChange={(e) => setNova(e.target.value)} maxLength={72} aria-describedby="senha-regras" />
        </div>
        <div className="campo">
          <label htmlFor="senha-repetir">Repita a nova senha</label>
          <input id="senha-repetir" className="entrada" type="password" autoComplete="new-password" value={repetir}
            onChange={(e) => setRepetir(e.target.value)} maxLength={72} />
        </div>
      </div>
      <ul className="regras-senha" id="senha-regras">
        {regras.map((r) => <li key={r.texto} data-ok={r.ok}>{r.texto}</li>)}
      </ul>
      {erro && <div className="erro-caixa" role="alert">{erro}</div>}
      <div>
        <button className="botao botao-primario" disabled={!valida || ocupado}>
          {ocupado && <Loader2 size={16} className="girando" />} Trocar senha
        </button>
      </div>
    </form>
  )
}

/* ================================================================ aparência e acessibilidade */

const TEMAS: { valor: Tema; nome: string }[] = [
  { valor: 'sistema', nome: 'Igual ao sistema' }, { valor: 'claro', nome: 'Claro' }, { valor: 'escuro', nome: 'Escuro' },
]
const LETRAS: { valor: Letra; nome: string; tamanho: number }[] = [
  { valor: 'normal', nome: 'Normal', tamanho: 14 }, { valor: 'grande', nome: 'Grande', tamanho: 16 }, { valor: 'maior', nome: 'Maior', tamanho: 18 },
]
const DENSIDADES: { valor: Densidade; nome: string; texto: string }[] = [
  { valor: 'confortavel', nome: 'Confortável', texto: 'Mais espaço entre as linhas' },
  { valor: 'compacta', nome: 'Compacta', texto: 'Mais linhas por tela' },
]

function Aparencia() {
  const p = usePreferencias()
  return (
    <>
      <Bloco titulo="Tema" texto="Claro, escuro ou o mesmo do Windows/celular (muda sozinho quando o sistema muda).">
        <div className="config-temas" role="radiogroup" aria-label="Tema">
          {TEMAS.map((t) => (
            <button key={t.valor} type="button" role="radio" aria-checked={p.tema === t.valor} className="config-tema"
              onClick={() => mudarPreferencia('tema', t.valor)}>
              <MiniaturaTema tema={t.valor} />
              <span className="config-tema-nome">
                <span className="config-radio" aria-hidden="true" />{t.nome}
              </span>
            </button>
          ))}
        </div>
      </Bloco>

      <Bloco titulo="Tamanho do texto" texto="Amplia textos, botões e tabelas em todas as telas.">
        <div className="config-opcoes" role="radiogroup" aria-label="Tamanho do texto">
          {LETRAS.map((l) => (
            <button key={l.valor} type="button" role="radio" aria-checked={p.letra === l.valor} className="config-opcao"
              onClick={() => mudarPreferencia('letra', l.valor)}>
              <span className="config-aa" style={{ fontSize: l.tamanho + 6 }} aria-hidden="true">Aa</span>
              <span>{l.nome}</span>
            </button>
          ))}
        </div>
      </Bloco>

      <Bloco titulo="Densidade" texto="Quanto espaço as listas e tabelas usam.">
        <div className="config-opcoes" role="radiogroup" aria-label="Densidade">
          {DENSIDADES.map((d) => (
            <button key={d.valor} type="button" role="radio" aria-checked={p.densidade === d.valor} className="config-opcao config-opcao-larga"
              onClick={() => mudarPreferencia('densidade', d.valor)}>
              <span className={`config-linhas ${d.valor}`} aria-hidden="true"><i /><i /><i /><i /></span>
              <span className="config-opcao-texto"><b>{d.nome}</b><span className="mini">{d.texto}</span></span>
            </button>
          ))}
        </div>
      </Bloco>

      <Bloco titulo="Acessibilidade">
        <div className="config-chaves">
          <Chave nome="Reduzir animações" texto="Telas, janelas e gráficos aparecem direto, sem movimento."
            ligada={p.movimento === 'reduzido'} aoMudar={(v) => mudarPreferencia('movimento', v ? 'reduzido' : 'sistema')} />
          <Chave nome="Alto contraste" texto="Textos mais escuros e bordas mais visíveis."
            ligada={p.contraste} aoMudar={(v) => mudarPreferencia('contraste', v)} />
        </div>
      </Bloco>

      <div className="config-rodape">
        <p className="mini">Estas preferências ficam salvas neste aparelho e navegador.</p>
        <button type="button" className="botao botao-fantasma" onClick={() => { restaurarPreferencias(); avisar('Aparência restaurada') }}>
          <RotateCcw size={15} /> Restaurar o padrão
        </button>
      </div>
    </>
  )
}

/** Desenho pequeno do tema: menu + cartões. "Igual ao sistema" mostra metade clara e metade escura. */
function MiniaturaTema({ tema }: { tema: Tema }) {
  if (tema === 'sistema') {
    return (
      <span className="config-mini dividida" aria-hidden="true">
        <span className="config-mini-metade claro"><Tela /></span>
        <span className="config-mini-metade escuro"><Tela /></span>
      </span>
    )
  }
  return <span className={`config-mini ${tema}`} aria-hidden="true"><Tela /></span>
}
function Tela() {
  return (
    <span className="config-mini-tela">
      <span className="config-mini-menu"><i className="ativo" /><i /><i /></span>
      <span className="config-mini-corpo"><i /><span><b /><b /></span></span>
    </span>
  )
}

function Chave({ nome, texto, ligada, aoMudar }: { nome: string; texto: string; ligada: boolean; aoMudar: (v: boolean) => void }) {
  return (
    <button type="button" role="switch" aria-checked={ligada} className="config-chave" onClick={() => aoMudar(!ligada)}>
      <span className="config-opcao-texto"><b>{nome}</b><span className="mini">{texto}</span></span>
      <span className="config-interruptor" aria-hidden="true"><span /></span>
    </button>
  )
}
