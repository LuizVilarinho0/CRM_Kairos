import { Clock } from 'lucide-react'
import { useEffect, useState } from 'react'
import { useSessao } from '../sessao'
import { CronometroDemo } from './CronometroDemo'

const hora = (ms: number) => new Date(ms).toLocaleTimeString('pt-BR', { hour: '2-digit', minute: '2-digit' })

/**
 * Fim do horário de acesso: X minutos antes (20, definido no banco) abre um aviso e, até sair, fica uma
 * faixa no topo com a contagem. Se o admin liberar mais tempo, a faixa some na próxima conferência (1 min).
 */
export function AvisoHorario() {
  const { fimSessao, usuario } = useSessao()
  const [agora, setAgora] = useState(Date.now())
  const [visto, setVisto] = useState<number | null>(null)   // fim já avisado (não reabre a janela)

  useEffect(() => {
    if (!fimSessao) return
    const t = window.setInterval(() => setAgora(Date.now()), 15_000)
    setAgora(Date.now())
    return () => window.clearInterval(t)
  }, [fimSessao])

  if (usuario?.visitante) return <CronometroDemo />
  if (!fimSessao) return null
  const restanteMs = fimSessao.em - agora
  if (restanteMs > fimSessao.avisoMinutos * 60_000 || restanteMs <= 0) return null
  const minutos = Math.max(1, Math.ceil(restanteMs / 60_000))
  const quando = `${minutos} ${minutos === 1 ? 'minuto' : 'minutos'}`

  return (
    <>
      <div className="faixa-horario" role="status">
        <Clock size={16} />
        <span>
          Sua sessão termina às <b>{hora(fimSessao.em)}</b> (em {quando}).
          Para ficar mais tempo, fale com o administrador.
        </span>
      </div>
      {visto !== fimSessao.em && (
        <div className="modal-fundo" role="alertdialog" aria-modal="true" aria-labelledby="horario-titulo"
          aria-describedby="horario-texto">
          <div className="modal vidro vidro-forte aparecer">
            <div className="icone-etapa"><Clock size={26} /></div>
            <h2 id="horario-titulo">Sua sessão vai terminar</h2>
            <p className="sub" id="horario-texto">
              Você será desconectado em <b>{quando}</b>, às {hora(fimSessao.em)}, porque é o fim do seu horário de
              acesso. Salve o que estiver fazendo. Se precisar ficar mais tempo, entre em contato com o administrador.
            </p>
            <div className="modal-botoes">
              <button className="botao botao-primario" onClick={() => setVisto(fimSessao.em)} autoFocus>Entendi</button>
            </div>
          </div>
        </div>
      )}
    </>
  )
}
