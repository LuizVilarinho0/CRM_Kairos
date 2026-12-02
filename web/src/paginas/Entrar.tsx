import { AlertCircle, ArrowLeft, CheckCircle2, Eye, EyeOff, KeyRound, Loader2, PlayCircle, ShieldCheck, Smartphone } from 'lucide-react'
import { useEffect, useState, type FormEvent } from 'react'
import { api, ErroApi, type RespostaEntrar, type Usuario } from '../api'
import { CodigoOTP } from '../componentes/CodigoOTP'
import { IconeApp, NomeMarca } from '../componentes/Marca'
import { useSessao } from '../sessao'
import { regrasSenha } from '../senha'

type Etapa =
  | { tipo: 'senha' }
  | { tipo: 'codigo'; nome: string }
  | { tipo: 'cadastrar'; nome: string; qr: string; chave: string }
  | { tipo: 'trocar'; usuario: Usuario }
  | { tipo: 'recuperar' }      // Esqueceu a senha? 1: usuário + código do app
  | { tipo: 'nova-senha' }     // Esqueceu a senha? 2: nova senha

export function Entrar() {
  const { aviso, entrou } = useSessao()
  const [etapa, setEtapa] = useState<Etapa>({ tipo: 'senha' })
  const [erro, setErro] = useState('')
  const [ocupado, setOcupado] = useState(false)
  const [sucesso, setSucesso] = useState('')
  // nome da empresa e demonstração ligada vêm do servidor: a mesma versão do site serve todos os clientes
  const [publico, setPublico] = useState<{ empresa: string; demonstracao: boolean } | null>(null)
  useEffect(() => { api.get<{ empresa: string; demonstracao: boolean }>('/publico').then(setPublico).catch(() => undefined) }, [])

  const executar = async (acao: () => Promise<void>) => {
    setErro('')
    setOcupado(true)
    try {
      await acao()
    } catch (e) {
      setErro(e instanceof ErroApi ? e.message : 'Não foi possível concluir. Tente de novo.')
      if (e instanceof ErroApi && e.status === 401 && etapa.tipo === 'nova-senha') setEtapa({ tipo: 'recuperar' })
      else if (e instanceof ErroApi && e.status === 401 && etapa.tipo !== 'senha') setEtapa({ tipo: 'senha' })
    } finally {
      setOcupado(false)
    }
  }

  const concluir = (u: Usuario) => (u.trocar_senha ? setEtapa({ tipo: 'trocar', usuario: u }) : entrou(u))

  return (
    <main className="entrada-pagina">
      <section className="entrada-cartao vidro vidro-forte aparecer" aria-live="polite">
        <header className="entrada-marca">
          <IconeApp tamanho={56} />
          <div>
            <h1><NomeMarca altura={30} /></h1>
            {publico?.empresa && <p className="sub">{publico.empresa}</p>}
          </div>
        </header>

        {aviso && etapa.tipo === 'senha' && !sucesso && <div className="aviso-caixa"><AlertCircle size={18} />{aviso}</div>}
        {sucesso && etapa.tipo === 'senha' && <div className="sucesso-caixa" role="status"><CheckCircle2 size={18} />{sucesso}</div>}
        {erro && <div className="erro-caixa" role="alert"><AlertCircle size={18} />{erro}</div>}

        {etapa.tipo === 'senha' && (
          <FormSenha ocupado={ocupado} onEsqueci={() => { setErro(''); setSucesso(''); setEtapa({ tipo: 'recuperar' }) }}
            onEnviar={(login, senha) => executar(async () => {
            setSucesso('')
            const r = await api.post<RespostaEntrar>('/sessao/entrar', { login, senha })
            if (r.etapa === 'pronto') concluir(r.usuario)
            else setEtapa(r.etapa === 'codigo' ? { tipo: 'codigo', nome: r.nome }
              : { tipo: 'cadastrar', nome: r.nome, qr: r.qr_svg, chave: r.chave })
          })} />
        )}

        {etapa.tipo === 'senha' && publico?.demonstracao && (
          <div className="entrada-demo">
            <button type="button" className="botao botao-vidro" disabled={ocupado}
              onClick={() => executar(async () => {
                setSucesso('')
                try {
                  const r = await api.post<{ usuario: Usuario }>('/sessao/demo')
                  entrou(r.usuario)
                } catch (e) {
                  throw e instanceof ErroApi && e.status === 409 ? new ErroApi(409, mensagemDemo(e)) : e
                }
              })}>
              <PlayCircle size={18} /> Experimentar a demonstração
            </button>
            <p className="mini">Sem cadastro: 10 minutos com dados fictícios, uma pessoa por vez.</p>
          </div>
        )}

        {(etapa.tipo === 'codigo' || etapa.tipo === 'cadastrar') && (
          <FormCodigo
            etapa={etapa}
            ocupado={ocupado}
            onVoltar={() => { setErro(''); setEtapa({ tipo: 'senha' }) }}
            onEnviar={(codigo, confiar) => executar(async () => {
              const r = await api.post<{ usuario: Usuario }>('/sessao/codigo', { codigo, confiar })
              concluir(r.usuario)
            })}
          />
        )}

        {etapa.tipo === 'recuperar' && (
          <FormRecuperar ocupado={ocupado} onVoltar={() => { setErro(''); setEtapa({ tipo: 'senha' }) }}
            onEnviar={(login, codigo) => executar(async () => {
              await api.post('/sessao/recuperar/codigo', { login, codigo })
              setEtapa({ tipo: 'nova-senha' })
            })} />
        )}

        {etapa.tipo === 'nova-senha' && (
          <FormNovaSenha ocupado={ocupado} onEnviar={(nova) => executar(async () => {
            await api.post('/sessao/recuperar/senha', { nova })
            setSucesso('Senha alterada. Entre com a nova senha.')
            setEtapa({ tipo: 'senha' })
          })} />
        )}

        {etapa.tipo === 'trocar' && (
          <FormTrocarSenha ocupado={ocupado} nome={etapa.usuario.nome} onEnviar={(atual, nova) => executar(async () => {
            await api.post('/sessao/senha', { atual, nova })
            entrou({ ...etapa.usuario, trocar_senha: false })
          })} />
        )}

        <footer className="entrada-rodape mini">
          <ShieldCheck size={14} /> Conexão protegida · verificação em duas etapas
        </footer>
      </section>
    </main>
  )
}

/** "Ocupada" ou "já usou": diz em quanto tempo libera. */
function mensagemDemo(e: ErroApi) {
  const d = (e.dados ?? {}) as { livre_em?: string | null }
  const min = d.livre_em ? Math.max(1, Math.ceil((Date.parse(d.livre_em) - Date.now()) / 60_000)) : null
  return min ? `${e.message} Tente de novo em ${min} ${min === 1 ? 'minuto' : 'minutos'}.` : e.message
}

function FormSenha({ ocupado, onEnviar, onEsqueci }: {
  ocupado: boolean; onEnviar: (l: string, s: string) => void; onEsqueci: () => void
}) {
  const [login, setLogin] = useState('')
  const [senha, setSenha] = useState('')
  const [ver, setVer] = useState(false)
  const enviar = (e: FormEvent) => {
    e.preventDefault()
    if (login.trim() && senha) onEnviar(login.trim(), senha)
  }
  return (
    <form className="coluna" onSubmit={enviar}>
      <h2 className="entrada-titulo">Entrar</h2>
      <div className="campo">
        <label htmlFor="login">Usuário</label>
        <input id="login" className="entrada" autoComplete="username" autoCapitalize="none" spellCheck={false}
          value={login} onChange={(e) => setLogin(e.target.value)} autoFocus maxLength={50} />
      </div>
      <div className="campo">
        <label htmlFor="senha">Senha</label>
        <div className="entrada-com-botao">
          <input id="senha" className="entrada" type={ver ? 'text' : 'password'} autoComplete="current-password"
            value={senha} onChange={(e) => setSenha(e.target.value)} maxLength={200} />
          <button type="button" className="botao botao-texto botao-icone" onClick={() => setVer(!ver)}
            aria-label={ver ? 'Esconder senha' : 'Mostrar senha'}>
            {ver ? <EyeOff size={18} /> : <Eye size={18} />}
          </button>
        </div>
      </div>
      <button className="botao botao-primario" disabled={ocupado || !login.trim() || !senha}>
        {ocupado ? <Loader2 size={18} className="girando" /> : null} Continuar
      </button>
      <button type="button" className="botao botao-texto" onClick={onEsqueci}>Esqueceu a senha?</button>
    </form>
  )
}

function FormCodigo({ etapa, ocupado, onEnviar, onVoltar }: {
  etapa: { tipo: 'codigo'; nome: string } | { tipo: 'cadastrar'; nome: string; qr: string; chave: string }
  ocupado: boolean
  onEnviar: (c: string, confiar: boolean) => void
  onVoltar: () => void
}) {
  const [codigo, setCodigo] = useState('')
  const [confiar, setConfiar] = useState(false)
  const enviar = (c = codigo) => { if (c.length === 6 && !ocupado) onEnviar(c, confiar) }
  return (
    <form className="coluna" onSubmit={(e) => { e.preventDefault(); enviar() }}>
      {etapa.tipo === 'cadastrar' ? (
        <>
          <h2 className="entrada-titulo">Ative a verificação em duas etapas</h2>
          <p className="sub">
            Olá, {etapa.nome.split(' ')[0]}. Para proteger sua conta, o Kairos pede um código do celular a cada
            entrada. É só fazer uma vez:
          </p>
          <ol className="passos">
            <li>Instale o <b>Google Authenticator</b> ou o <b>Microsoft Authenticator</b> no celular.</li>
            <li>No app, toque em <b>+</b> e leia o QR code abaixo.</li>
            <li>Digite o código de 6 dígitos que aparecer.</li>
          </ol>
          <div className="qr">
            <img src={etapa.qr} alt="QR code para cadastrar o Kairos no app autenticador" width={190} height={190} />
            <details>
              <summary className="mini">Não consegue ler o QR code?</summary>
              <p className="mini">No app, escolha "inserir chave" e digite:</p>
              <code className="chave num">{etapa.chave}</code>
            </details>
          </div>
        </>
      ) : (
        <>
          <div className="icone-etapa"><Smartphone size={26} /></div>
          <h2 className="entrada-titulo">Código de verificação</h2>
          <p className="sub">Abra o app autenticador no celular e digite o código do <b>Kairos</b>.</p>
        </>
      )}
      <label className="marcar confiar-dispositivo">
        <input type="checkbox" checked={confiar} onChange={(e) => setConfiar(e.target.checked)} disabled={ocupado} />
        <span>
          Confiar neste dispositivo por 30 dias
          <span className="mini">Não pede o código neste navegador. Não marque em computador compartilhado.</span>
        </span>
      </label>
      <CodigoOTP valor={codigo} onChange={setCodigo} onCompleto={enviar} desabilitado={ocupado} />
      <button className="botao botao-primario" disabled={ocupado || codigo.length !== 6}>
        {ocupado ? <Loader2 size={18} className="girando" /> : null}
        {etapa.tipo === 'cadastrar' ? 'Ativar e entrar' : 'Entrar'}
      </button>
      <button type="button" className="botao botao-texto" onClick={onVoltar}>
        <ArrowLeft size={16} /> Voltar
      </button>
      {etapa.tipo === 'codigo' && (
        <p className="mini centro">Perdeu ou trocou de celular? Fale com o administrador para refazer o cadastro.</p>
      )}
    </form>
  )
}

function FormTrocarSenha({ ocupado, nome, onEnviar }: {
  ocupado: boolean; nome: string; onEnviar: (atual: string, nova: string) => void
}) {
  const [atual, setAtual] = useState('')
  const [nova, setNova] = useState('')
  const [repetir, setRepetir] = useState('')
  const regras = regrasSenha(nova, repetir)
  const valida = regras.every((r) => r.ok) && atual.length > 0
  return (
    <form className="coluna" onSubmit={(e) => { e.preventDefault(); if (valida) onEnviar(atual, nova) }}>
      <div className="icone-etapa"><KeyRound size={26} /></div>
      <h2 className="entrada-titulo">Crie sua senha</h2>
      <p className="sub">{nome.split(' ')[0]}, no primeiro acesso troque a senha provisória por uma só sua.</p>
      <div className="campo">
        <label htmlFor="atual">Senha provisória</label>
        <input id="atual" className="entrada" type="password" autoComplete="current-password" value={atual}
          onChange={(e) => setAtual(e.target.value)} autoFocus maxLength={200} />
      </div>
      <div className="campo">
        <label htmlFor="nova">Nova senha</label>
        <input id="nova" className="entrada" type="password" autoComplete="new-password" value={nova}
          onChange={(e) => setNova(e.target.value)} maxLength={72} />
      </div>
      <div className="campo">
        <label htmlFor="repetir">Repita a nova senha</label>
        <input id="repetir" className="entrada" type="password" autoComplete="new-password" value={repetir}
          onChange={(e) => setRepetir(e.target.value)} maxLength={72} />
      </div>
      <ul className="regras-senha">
        {regras.map((r) => <li key={r.texto} data-ok={r.ok}>{r.texto}</li>)}
      </ul>
      <p className="mini">Dica: uma frase é fácil de lembrar e difícil de adivinhar, ex.: "Cafe-com-leite-as-9h".</p>
      <button className="botao botao-primario" disabled={ocupado || !valida}>
        {ocupado ? <Loader2 size={18} className="girando" /> : null} Salvar e entrar
      </button>
    </form>
  )
}


/** Esqueceu a senha? 1: usuário + código do app autenticador (o mesmo do login). */
function FormRecuperar({ ocupado, onEnviar, onVoltar }: {
  ocupado: boolean; onEnviar: (login: string, codigo: string) => void; onVoltar: () => void
}) {
  const [login, setLogin] = useState('')
  const [codigo, setCodigo] = useState('')
  const enviar = (c = codigo) => { if (login.trim() && c.length === 6 && !ocupado) onEnviar(login.trim(), c) }
  return (
    <form className="coluna" onSubmit={(e) => { e.preventDefault(); enviar() }}>
      <div className="icone-etapa"><KeyRound size={26} /></div>
      <h2 className="entrada-titulo">Esqueceu a senha?</h2>
      <p className="sub">
        Informe seu usuário e o código de 6 dígitos do <b>Kairos</b> no app autenticador do celular. Depois você
        cria uma senha nova.
      </p>
      <div className="campo">
        <label htmlFor="rec-login">Usuário</label>
        <input id="rec-login" className="entrada" autoComplete="username" autoCapitalize="none" spellCheck={false}
          value={login} onChange={(e) => setLogin(e.target.value)} autoFocus maxLength={50} />
      </div>
      <div className="campo">
        <span className="rotulo-campo">Código do app</span>
        <CodigoOTP valor={codigo} onChange={setCodigo} onCompleto={enviar} desabilitado={ocupado} />
      </div>
      <button className="botao botao-primario" disabled={ocupado || !login.trim() || codigo.length !== 6}>
        {ocupado ? <Loader2 size={18} className="girando" /> : null} Continuar
      </button>
      <button type="button" className="botao botao-texto" onClick={onVoltar}><ArrowLeft size={16} /> Voltar</button>
      <p className="mini centro">
        Perdeu o celular ou nunca ativou a verificação em duas etapas? Fale com o administrador para redefinir a senha.
      </p>
    </form>
  )
}

/** Esqueceu a senha? 2: nova senha (o código já foi conferido; vale por 10 minutos). */
function FormNovaSenha({ ocupado, onEnviar }: { ocupado: boolean; onEnviar: (nova: string) => void }) {
  const [nova, setNova] = useState('')
  const [repetir, setRepetir] = useState('')
  const regras = regrasSenha(nova, repetir)
  const valida = regras.every((r) => r.ok)
  return (
    <form className="coluna" onSubmit={(e) => { e.preventDefault(); if (valida) onEnviar(nova) }}>
      <div className="icone-etapa"><KeyRound size={26} /></div>
      <h2 className="entrada-titulo">Crie uma senha nova</h2>
      <p className="sub">Código conferido. Ao salvar, você sai de todos os lugares onde estava conectado.</p>
      <div className="campo">
        <label htmlFor="rec-nova">Nova senha</label>
        <input id="rec-nova" className="entrada" type="password" autoComplete="new-password" value={nova}
          onChange={(e) => setNova(e.target.value)} autoFocus maxLength={72} />
      </div>
      <div className="campo">
        <label htmlFor="rec-repetir">Repita a nova senha</label>
        <input id="rec-repetir" className="entrada" type="password" autoComplete="new-password" value={repetir}
          onChange={(e) => setRepetir(e.target.value)} maxLength={72} />
      </div>
      <ul className="regras-senha">
        {regras.map((r) => <li key={r.texto} data-ok={r.ok}>{r.texto}</li>)}
      </ul>
      <p className="mini">Dica: uma frase é fácil de lembrar e difícil de adivinhar, ex.: "Cafe-com-leite-as-9h".</p>
      <button className="botao botao-primario" disabled={ocupado || !valida}>
        {ocupado ? <Loader2 size={18} className="girando" /> : null} Salvar nova senha
      </button>
    </form>
  )
}
