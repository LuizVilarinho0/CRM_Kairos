import { useEffect } from 'react'

/** Janela aberta: Esc fecha (menos enquanto está salvando). */
export function useFecharComEsc(fechar: () => void, ocupado = false) {
  useEffect(() => {
    const esc = (e: KeyboardEvent) => { if (e.key === 'Escape' && !ocupado) fechar() }
    window.addEventListener('keydown', esc)
    return () => window.removeEventListener('keydown', esc)
  }, [ocupado, fechar])
}

/** Atalho do teclado: Ctrl+K (ou ⌘K no Mac) abre a busca de qualquer tela. */
export function useAtalhoBusca(abrir: () => void) {
  useEffect(() => {
    const f = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') { e.preventDefault(); abrir() }
    }
    window.addEventListener('keydown', f)
    return () => window.removeEventListener('keydown', f)
  }, [abrir])
}
