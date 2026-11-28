import { RefreshCw } from 'lucide-react'
import { useEffect, useState } from 'react'

/**
 * Versão nova do Kairos publicada: o app instalado no celular fica aberto em segundo plano e não recarrega
 * sozinho (a pessoa continuaria na versão antiga). Aqui o site confere de tempos em tempos:
 * - voltou para o app depois de 1 minuto fora e há versão nova: recarrega sozinho (não há nada em andamento);
 * - está usando: mostra "Atualizar" no canto, para a pessoa escolher a hora.
 * Em desenvolvimento (sem o arquivo /assets/index-*.js) não faz nada.
 */
const ARQUIVO = /\/assets\/index-[A-Za-z0-9_-]+\.js/
const INTERVALO_MS = 5 * 60_000

function versaoAtual() {
  const s = document.querySelector<HTMLScriptElement>('script[type="module"][src*="/assets/index-"]')
  return s ? (s.src.match(ARQUIVO)?.[0] ?? null) : null
}

async function versaoPublicada() {
  try {
    const r = await fetch('/', { cache: 'no-store', credentials: 'same-origin' })
    return (await r.text()).match(ARQUIVO)?.[0] ?? null
  } catch {
    return null   // sem internet: confere de novo depois
  }
}

export function AvisoAtualizacao() {
  const [nova, setNova] = useState(false)
  useEffect(() => {
    const atual = versaoAtual()
    if (!atual) return
    let escondidoEm = 0
    const conferir = async (voltou: boolean) => {
      const publicada = await versaoPublicada()
      if (!publicada || publicada === atual) return
      if (voltou) window.location.reload()
      else setNova(true)
    }
    const visibilidade = () => {
      if (document.hidden) { escondidoEm = Date.now(); return }
      void conferir(escondidoEm > 0 && Date.now() - escondidoEm > 60_000)
    }
    document.addEventListener('visibilitychange', visibilidade)
    const t = window.setInterval(() => { if (!document.hidden) void conferir(false) }, INTERVALO_MS)
    void conferir(false)
    return () => { document.removeEventListener('visibilitychange', visibilidade); window.clearInterval(t) }
  }, [])
  if (!nova) return null
  return (
    <div className="atualizar-aviso" role="status">
      <span>Há uma versão nova do Kairos.</span>
      <button type="button" className="botao botao-primario botao-mini" onClick={() => window.location.reload()}>
        <RefreshCw size={14} /> Atualizar
      </button>
    </div>
  )
}
