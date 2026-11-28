import { AlertCircle, Check, Copy, Loader2, Plug, ShieldCheck, Unplug, X } from 'lucide-react'
import { useEffect, useState, type ReactNode } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { api, ErroApi } from '../api'
import { avisar } from '../componentes/Aviso'
import { NomeMarca, Simbolo } from '../componentes/Marca'
import { BlocoConfig } from '../componentes/BlocoConfig'
import { Segmentado } from '../componentes/Segmentado'

/**
 * Conectar uma IA (aba de Configurações + tela de aprovação): o Kairos é um servidor MCP (padrão aberto de conectores) com login OAuth em <site>/mcp.
 * Funciona com qualquer assistente que aceite conectores MCP remotos com OAuth: Claude, ChatGPT, Copilot,
 * Gemini, Cursor... O assistente usa uma sessão normal da pessoa: vê só o que ela vê.
 * API em /api/claude (o nome ficou do primeiro assistente; o banco usa o canal 'claude' para essas sessões).
 */

const PODE = [
  'Buscar clientes e leads e abrir a ficha (só os que você já vê no Kairos)',
  'Ver suas tarefas, sua carteira, os negócios do funil e o painel de vendas',
  'Criar tarefas, notas e negócios em seu nome (o assistente pede sua confirmação antes)',
]

/** Tela de aprovação: o assistente mandou a pessoa para cá (OAuth). Fica fora do menu, centralizada. */
export function ConectarIA() {
  const [params] = useSearchParams()
  const pid = params.get('pedido') ?? ''
  const [info, setInfo] = useState<{ programa: string; destino: string; usuario: string } | null>(null)
  const [erroApi, setErro] = useState('')
  const [ocupado, setOcupado] = useState(false)
  const erro = pid ? erroApi : 'Endereço incompleto. Comece a conexão de novo pelo assistente de IA.'

  useEffect(() => {
    let vivo = true
    if (!pid) return
    api.get<{ programa: string; destino: string; usuario: string }>(`/claude/pedido/${encodeURIComponent(pid)}`)
      .then((x) => { if (vivo) setInfo(x) })
      .catch((e) => { if (vivo) setErro(e instanceof ErroApi ? e.message : 'Não foi possível carregar o pedido.') })
    return () => { vivo = false }
  }, [pid])

  const responder = async (acao: 'aprovar' | 'recusar') => {
    setOcupado(true)
    try {
      const r = await api.post<{ redirect: string }>(`/claude/pedido/${encodeURIComponent(pid)}/${acao}`, {})
      window.location.href = r.redirect
    } catch (e) {
      setErro(e instanceof ErroApi ? e.message : 'Não foi possível concluir.')
      setOcupado(false)
    }
  }

  return (
    <div className="conectar-ia">
      <div className="conectar-ia-cartao vidro vidro-forte aparecer">
        <div className="conectar-ia-marca"><Simbolo tamanho={30} /><NomeMarca altura={22} /></div>
        {erro ? (
          <>
            <div className="erro-caixa" role="alert"><AlertCircle size={18} />{erro}</div>
            <Link to="/" className="botao botao-vidro">Ir para o Kairos</Link>
          </>
        ) : !info ? <div className="vazio pequeno"><Loader2 className="girando" /></div> : (
          <>
            <h1><Plug size={22} /> Conectar o {info.programa}</h1>
            <p>O <b>{info.programa}</b> quer acessar o Kairos <b>como {info.usuario}</b>, com as mesmas permissões que você tem aqui.</p>
            <ul className="conectar-ia-lista">
              {PODE.map((t) => <li key={t}><Check size={15} /> {t}</li>)}
              <li className="nao"><X size={15} /> Não apaga nada e não vê o que você não vê</li>
            </ul>
            <p className="mini"><ShieldCheck size={13} /> Depois de permitir, você volta para <b>{info.destino}</b>. Dá para desligar quando quiser em
              Configurações → Conectar uma IA.</p>
            <div className="conectar-ia-botoes">
              <button type="button" className="botao botao-vidro" onClick={() => responder('recusar')} disabled={ocupado}>Não permitir</button>
              <button type="button" className="botao botao-primario" onClick={() => responder('aprovar')} disabled={ocupado} autoFocus>
                {ocupado && <Loader2 size={16} className="girando" />} Permitir</button>
            </div>
          </>
        )}
      </div>
    </div>
  )
}

interface Conexao { id: number; programa: string; criado_em: string; ultimo_uso: string | null; ativa: boolean }
type Assistente = 'claude' | 'chatgpt' | 'copilot' | 'outros'
const ASSISTENTES: { chave: Assistente; nome: string }[] = [
  { chave: 'claude', nome: 'Claude' }, { chave: 'chatgpt', nome: 'ChatGPT' },
  { chave: 'copilot', nome: 'Copilot (VS Code)' }, { chave: 'outros', nome: 'Outros' },
]

/** Aba "Conectar uma IA" das Configurações: endereço, como conectar em cada assistente e as conexões (com Desligar). */
export function ConexoesIA() {
  const [endereco, setEndereco] = useState('')
  const [lista, setLista] = useState<Conexao[] | null>(null)
  const [versao, setVersao] = useState(0)
  const [copiado, setCopiado] = useState(false)
  const [qual, setQual] = useState<Assistente>('claude')
  useEffect(() => {
    let vivo = true
    api.get<{ endereco: string }>('/claude/info').then((x) => { if (vivo) setEndereco(x.endereco) }).catch(() => {})
    api.get<Conexao[]>('/claude/conexoes').then((x) => { if (vivo) setLista(x) }).catch(() => { if (vivo) setLista([]) })
    return () => { vivo = false }
  }, [versao])
  const copiar = async (t: string) => {
    try { await navigator.clipboard.writeText(t); setCopiado(true); setTimeout(() => setCopiado(false), 1500) } catch { /* sem área de transferência */ }
  }
  const desligar = async (c: Conexao) => {
    if (!window.confirm(`Desligar a conexão do ${c.programa}?`)) return
    try {
      await api.post(`/claude/conexoes/${c.id}/desligar`, {})
      avisar('Conexão desligada')
      setVersao((v) => v + 1)
    } catch (e) {
      avisar(e instanceof ErroApi ? e.message : 'Não foi possível desligar.', true)
    }
  }
  const quando = (iso: string | null) => (iso ? new Date(iso).toLocaleString('pt-BR', { day: '2-digit', month: '2-digit', year: '2-digit', hour: '2-digit', minute: '2-digit' }) : 'ainda não usou')
  const end = endereco || '<endereço>'
  const cod = (t: string) => <code>{t}</code>

  const passos: Record<Assistente, ReactNode> = {
    claude: (
      <>
        <ol className="ia-passos">
          <li><b>claude.ai ou aplicativo:</b> Configurações → Conectores → <i>Adicionar conector personalizado</i>. Nome: Kairos; URL: o endereço acima. Depois clique em <i>Conectar</i>.</li>
          <li><b>Claude Code:</b> no terminal, {cod(`claude mcp add --transport http kairos ${end}`)} e, dentro do Claude Code, {cod('/mcp')} para entrar.</li>
        </ol>
        <p className="mini">Em planos de empresa do Claude, o administrador da organização é quem adiciona o conector para todos.</p>
      </>
    ),
    chatgpt: (
      <>
        <ol className="ia-passos">
          <li>Configurações → <i>Apps e conectores</i> (ou <i>Conectores</i>) → <i>Avançado</i>: ligue o <b>Modo de desenvolvedor</b>.</li>
          <li>Volte e clique em <i>Criar</i>. Nome: Kairos; URL: o endereço acima; autenticação: <b>OAuth</b>.</li>
          <li>Numa conversa, ative o Kairos nas ferramentas e peça o que precisa.</li>
        </ol>
        <p className="mini">Disponível nos planos pagos do ChatGPT. Em contas de empresa, o administrador precisa liberar o modo de desenvolvedor
          antes. Em alguns planos o ChatGPT só usa as consultas (não cria tarefas nem notas).</p>
      </>
    ),
    copilot: (
      <>
        <ol className="ia-passos">
          <li><b>VS Code:</b> {cod('Ctrl+Shift+P')} → <i>MCP: Add Server</i> → <i>HTTP</i> → cole o endereço acima e dê o nome {cod('kairos')}.</li>
          <li><b>Copilot no terminal (CLI):</b> {cod(`copilot mcp add --transport http kairos ${end}`)}</li>
          <li>Use no chat do Copilot em modo agente.</li>
        </ol>
      </>
    ),
    outros: (
      <>
        <ol className="ia-passos">
          <li>Nas configurações do assistente, procure por <i>conector</i>, <i>app</i>, <i>integração</i> ou <i>servidor MCP</i>.</li>
          <li>Escolha um servidor <b>remoto (HTTP)</b> com login <b>OAuth</b> e cole o endereço acima.</li>
        </ol>
        <p className="mini">Funciona com assistentes que aceitam conectores MCP remotos com OAuth (Gemini, Cursor, Windsurf e outros).
          Os que só aceitam uma chave fixa não conectam: o Kairos sempre pede o seu login.</p>
      </>
    ),
  }

  return (
    <>
      <BlocoConfig titulo="Endereço do conector" icone={<Plug size={18} />}
        texto={<>Converse com o seu assistente de IA sobre clientes, tarefas e negócios. Ele consulta o Kairos <b>como você</b>:
          vê só o que você vê e cria tarefas, notas e negócios só depois de você confirmar.</>}>
        <div className="ia-endereco">
          <code>{endereco || '…'}</code>
          <button type="button" className="botao botao-sutil" onClick={() => copiar(endereco)} disabled={!endereco}>
            {copiado ? <Check size={15} /> : <Copy size={15} />} {copiado ? 'Copiado' : 'Copiar'}</button>
        </div>
      </BlocoConfig>

      <BlocoConfig titulo="Como conectar"
        texto="Adicione o endereço no seu assistente. Ele abre uma página do Kairos para você entrar (usuário, senha e o código do app autenticador) e clicar em Permitir.">
        <div className="config-ia-abas">
          <Segmentado abas={ASSISTENTES} ativo={qual} rotulo="Assistente" onEscolher={(c) => setQual(c as Assistente)} />
        </div>
        <div className="ia-passos-caixa" role="tabpanel" key={qual}>{passos[qual]}</div>
        <p className="mini">Os nomes dos menus mudam com frequência nos assistentes; se não encontrar, procure por “conector” ou “MCP”.</p>
      </BlocoConfig>

      <BlocoConfig titulo="Suas conexões" texto="A conexão cai sozinha se a sua senha mudar ou se o seu acesso for desativado.">
        {!lista ? <div className="vazio pequeno"><Loader2 className="girando" size={18} /></div>
          : lista.length === 0 ? <p className="sub">Nenhuma conexão ainda.</p> : (
            <ul className="ia-conexoes">
              {lista.map((c) => (
                <li key={c.id}>
                  <span><b>{c.programa}</b><span className="mini"> · conectado em {quando(c.criado_em)} · último uso: {quando(c.ultimo_uso)}</span></span>
                  {!c.ativa && <span className="tag tag-laranja">Expirada</span>}
                  <button type="button" className="botao botao-sutil" onClick={() => desligar(c)}><Unplug size={15} /> Desligar</button>
                </li>
              ))}
            </ul>
          )}
      </BlocoConfig>
    </>
  )
}
