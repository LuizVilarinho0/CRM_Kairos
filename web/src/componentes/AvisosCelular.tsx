import { Bell, Loader2, Smartphone } from 'lucide-react'
import { useEffect, useState } from 'react'
import { desligarPush, estadoPush, lerEscolha, lerGuardado, ligarPush, type EstadoPush } from '../push'
import { avisar } from './Aviso'

const INSTALAR_IPHONE = 'No iPhone, os avisos só funcionam com o Kairos instalado: abra o site no Safari, toque em '
  + 'Compartilhar e em "Adicionar à Tela de Início". Depois, abra pelo ícone e ligue os avisos.'

function useEstado() {
  const [estado, setEstado] = useState<EstadoPush | null>(null)
  useEffect(() => { estadoPush().then(setEstado).catch(() => setEstado('sem-suporte')) }, [])
  return [estado, setEstado] as const
}

/** Configurações: ligar/desligar os avisos de mensagem neste aparelho. */
export function ControleAvisos() {
  const [estado, setEstado] = useEstado()
  const [ocupado, setOcupado] = useState(false)

  const mudar = async (ligar: boolean) => {
    setOcupado(true)
    try {
      if (ligar) { await ligarPush(); avisar('Avisos ligados neste aparelho') } else { await desligarPush(); avisar('Avisos desligados neste aparelho') }
    } catch (e) {
      avisar(e instanceof Error ? e.message : 'Não foi possível concluir.', true)
    }
    setEstado(await estadoPush().catch(() => 'sem-suporte' as const))
    setOcupado(false)
  }

  if (!estado) return <Loader2 className="girando" size={18} aria-label="Carregando" />
  if (estado === 'instalar-iphone') return <p className="sub config-aviso-texto"><Smartphone size={16} aria-hidden="true" /> {INSTALAR_IPHONE}</p>
  if (estado === 'sem-suporte') return <p className="sub">Este navegador não recebe avisos. Use o Chrome, Edge, Firefox ou Safari atualizado.</p>
  if (estado === 'bloqueado') {
    return <p className="sub">O navegador bloqueou os avisos do Kairos. Para liberar, abra as permissões do site (o cadeado ao lado do endereço, ou as configurações de notificação do celular) e permita as notificações.</p>
  }
  const ligada = estado === 'ligado'
  return (
    <div className="config-chaves">
      <button type="button" role="switch" aria-checked={ligada} className="config-chave" disabled={ocupado} onClick={() => mudar(!ligada)}>
        <span className="config-opcao-texto">
          <b>Receber avisos neste aparelho</b>
          <span className="mini">Cada mensagem nova das Conversas chega como um aviso, com quem mandou e o texto. Conversa silenciada não avisa.</span>
        </span>
        <span className="config-interruptor" aria-hidden="true"><span /></span>
      </button>
      {ligada && (lerGuardado()
        ? <p className="mini config-aviso-texto">Este aparelho está guardado: os avisos chegam mesmo com o Kairos fechado.</p>
        : <p className="mini config-aviso-texto">Este aparelho não está guardado: os avisos param quando você sair ou ficar 1 hora sem usar.
            Para receber com o Kairos fechado, entre marcando "Confiar neste dispositivo por 30 dias".</p>)}
    </div>
  )
}

/** Conversas: convite discreto para ligar os avisos (aparece até a pessoa responder). */
export function ConviteAvisos() {
  const [estado, setEstado] = useEstado()
  const [fechado, setFechado] = useState(() => lerEscolha() !== null || lerDispensa())
  const [ocupado, setOcupado] = useState(false)
  if (fechado || (estado !== 'desligado' && estado !== 'instalar-iphone')) return null

  const dispensar = () => { gravarDispensa(); setFechado(true) }
  if (estado === 'instalar-iphone') {
    return (
      <div className="chat-convite">
        <Smartphone size={16} aria-hidden="true" />
        <span>{INSTALAR_IPHONE}</span>
        <span className="chat-convite-botoes">
          <button type="button" className="botao botao-fantasma botao-mini" onClick={dispensar}>Entendi</button>
        </span>
      </div>
    )
  }
  const ligar = async () => {
    setOcupado(true)
    try {
      await ligarPush()
      avisar('Pronto: as mensagens novas vão chegar neste aparelho')
      setFechado(true)
    } catch (e) {
      avisar(e instanceof Error ? e.message : 'Não foi possível ligar os avisos.', true)
      setEstado(await estadoPush().catch(() => 'sem-suporte' as const))
    }
    setOcupado(false)
  }
  return (
    <div className="chat-convite">
      <Bell size={16} aria-hidden="true" />
      <span>Receber avisos de mensagens neste aparelho, mesmo com o Kairos fechado?</span>
      <span className="chat-convite-botoes">
        <button type="button" className="botao botao-texto botao-mini" onClick={ligar} disabled={ocupado}>
          {ocupado && <Loader2 size={14} className="girando" />} Ativar
        </button>
        <button type="button" className="botao botao-fantasma botao-mini" onClick={dispensar} disabled={ocupado}>Agora não</button>
      </span>
    </div>
  )
}

function lerDispensa() {
  try { return localStorage.getItem('avisos-convite') === 'fechado' } catch { return true }
}
function gravarDispensa() {
  try { localStorage.setItem('avisos-convite', 'fechado') } catch { /* navegação privada */ }
}
