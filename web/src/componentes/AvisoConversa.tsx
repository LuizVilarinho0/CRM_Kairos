import { X } from 'lucide-react'
import { useEffect } from 'react'
import { useNavigate } from 'react-router-dom'
import { useConversas } from '../conversas'
import { Avatar } from './Avatar'

/** Mensagem nova enquanto a pessoa está em outra tela: um aviso no canto, que abre a conversa. Some em 7 s. */
export function AvisoConversa() {
  const { aviso, fecharAviso } = useConversas()
  const navegar = useNavigate()
  useEffect(() => {
    if (!aviso) return
    const t = window.setTimeout(fecharAviso, 7000)
    return () => window.clearTimeout(t)
  }, [aviso, fecharAviso])
  if (!aviso) return null
  const texto = aviso.sistema ? `${aviso.autor} ${aviso.texto}` : aviso.texto
  return (
    <div className="chat-aviso" role="status" aria-live="polite">
      <button type="button" className="chat-aviso-abrir" onClick={() => { fecharAviso(); navegar(`/conversas/${aviso.conversa_id}`) }}
        aria-label={`Mensagem nova de ${aviso.autor}${aviso.grupo ? ` em ${aviso.grupo}` : ''}: ${texto}. Abrir a conversa`}>
        <Avatar nome={aviso.autor} tamanho={34} />
        <span>
          <b>{aviso.autor}{aviso.grupo && <span className="chat-aviso-grupo"> · {aviso.grupo}</span>}</b>
          <span className="chat-aviso-texto">{texto}</span>
        </span>
      </button>
      <button type="button" className="chat-aviso-fechar" onClick={fecharAviso} aria-label="Fechar aviso"><X size={15} /></button>
    </div>
  )
}
