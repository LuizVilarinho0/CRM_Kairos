import { AlertCircle, ImagePlus, Loader2, Trash2, X, ZoomIn } from 'lucide-react'
import { useRef, useState, type PointerEvent } from 'react'
import { Avatar } from './Avatar'
import { useFecharComEsc } from '../ganchos'

const SAIDA = 256          // a foto vai para o banco com 256 x 256 px (JPEG ~20-40 KB)
const AREA = 240           // tamanho do recorte na tela

/**
 * Escolher e enquadrar a foto: arrastar para mover, controle (ou roda do mouse) para o zoom.
 * Devolve JPEG em base64 (sem o "data:"), ou null para tirar a foto.
 */
export function EditorFoto({ nome, cor, fotoAtual, titulo = 'Foto', onFechar, onSalvar }: {
  nome: string
  cor?: string | null
  fotoAtual?: string | null
  titulo?: string
  onFechar: () => void
  onSalvar: (foto: string | null) => Promise<void>
}) {
  const [img, setImg] = useState<HTMLImageElement | null>(null)
  const [zoom, setZoom] = useState(1)
  const [pos, setPos] = useState({ x: 0, y: 0 })
  const [erro, setErro] = useState('')
  const [ocupado, setOcupado] = useState(false)
  const arrasto = useRef<{ x: number; y: number; px: number; py: number } | null>(null)
  const arquivo = useRef<HTMLInputElement>(null)

  useFecharComEsc(onFechar, ocupado)

  // escala para a imagem cobrir o recorte com zoom 1
  const base = img ? AREA / Math.min(img.naturalWidth, img.naturalHeight) : 1
  const larg = img ? img.naturalWidth * base * zoom : 0
  const alt = img ? img.naturalHeight * base * zoom : 0
  const limitar = (p: { x: number; y: number }, z = zoom) => {
    if (!img) return p
    const mx = Math.max(0, (img.naturalWidth * base * z - AREA) / 2)
    const my = Math.max(0, (img.naturalHeight * base * z - AREA) / 2)
    return { x: Math.min(mx, Math.max(-mx, p.x)), y: Math.min(my, Math.max(-my, p.y)) }
  }

  const escolher = (f: File | undefined) => {
    if (!f) return
    setErro('')
    if (!/^image\/(jpeg|png|webp)$/.test(f.type)) { setErro('Escolha uma imagem JPG, PNG ou WEBP.'); return }
    if (f.size > 15 * 1024 * 1024) { setErro('Imagem grande demais (máximo 15 MB).'); return }
    const url = URL.createObjectURL(f)
    const i = new Image()
    i.onload = () => { setImg(i); setZoom(1); setPos({ x: 0, y: 0 }) }
    i.onerror = () => { setErro('Não consegui abrir esta imagem.'); URL.revokeObjectURL(url) }
    i.src = url
  }

  const descer = (e: PointerEvent<HTMLDivElement>) => {
    if (!img) return
    e.currentTarget.setPointerCapture(e.pointerId)
    arrasto.current = { x: e.clientX, y: e.clientY, px: pos.x, py: pos.y }
  }
  const mover = (e: PointerEvent<HTMLDivElement>) => {
    const a = arrasto.current
    if (a) setPos(limitar({ x: a.px + e.clientX - a.x, y: a.py + e.clientY - a.y }))
  }
  const mudarZoom = (z: number) => {
    const novo = Math.min(4, Math.max(1, z))
    setZoom(novo)
    setPos((p) => limitar(p, novo))
  }

  const gerar = (): string => {
    const c = document.createElement('canvas')
    c.width = c.height = SAIDA
    const ctx = c.getContext('2d')!
    ctx.fillStyle = '#fff'
    ctx.fillRect(0, 0, SAIDA, SAIDA)
    const k = SAIDA / AREA
    ctx.imageSmoothingQuality = 'high'
    ctx.drawImage(img!, (AREA / 2 - larg / 2 + pos.x) * k, (AREA / 2 - alt / 2 + pos.y) * k, larg * k, alt * k)
    return c.toDataURL('image/jpeg', 0.86).split(',')[1]
  }

  const salvar = async (foto: string | null) => {
    setOcupado(true)
    setErro('')
    try {
      await onSalvar(foto)
    } catch (e) {
      setErro(e instanceof Error ? e.message : 'Não foi possível salvar a foto.')
      setOcupado(false)
    }
  }

  return (
    <div className="modal-fundo" role="dialog" aria-modal="true" aria-labelledby="foto-titulo"
      onMouseDown={(e) => { if (e.target === e.currentTarget && !ocupado) onFechar() }}>
      <div className="modal vidro vidro-forte aparecer editor-foto">
        <div className="modal-cabecalho">
          <div><h2 id="foto-titulo">{titulo}</h2><p className="sub">{nome}</p></div>
          <button type="button" className="botao botao-texto botao-icone" onClick={onFechar} aria-label="Fechar"><X size={18} /></button>
        </div>
        {img ? (
          <>
            <div className="recorte" style={{ width: AREA, height: AREA }} onPointerDown={descer} onPointerMove={mover}
              onPointerUp={() => { arrasto.current = null }} onPointerCancel={() => { arrasto.current = null }}
              onWheel={(e) => mudarZoom(zoom - e.deltaY / 600)} role="img" aria-label="Arraste para posicionar a foto">
              <img src={img.src} alt="" draggable={false}
                style={{ width: larg, height: alt, transform: `translate(${pos.x - larg / 2 + AREA / 2}px, ${pos.y - alt / 2 + AREA / 2}px)` }} />
            </div>
            <label className="zoom-foto"><ZoomIn size={16} />
              <input type="range" min={1} max={4} step={0.01} value={zoom} onChange={(e) => mudarZoom(Number(e.target.value))} aria-label="Zoom" />
            </label>
            <p className="mini centro">Arraste a foto para enquadrar o rosto no círculo.</p>
          </>
        ) : (
          <div className="foto-atual">
            <Avatar nome={nome} foto={fotoAtual} cor={cor} tamanho={120} />
            <button type="button" className="botao botao-primario" onClick={() => arquivo.current?.click()}><ImagePlus size={16} /> Escolher foto</button>
          </div>
        )}
        <input ref={arquivo} type="file" accept="image/jpeg,image/png,image/webp" hidden onChange={(e) => escolher(e.target.files?.[0])} />
        {erro && <div className="erro-caixa" role="alert"><AlertCircle size={18} />{erro}</div>}
        <div className="modal-botoes">
          {fotoAtual && !img && (
            <button type="button" className="botao botao-vidro perigo" disabled={ocupado} onClick={() => salvar(null)}><Trash2 size={15} /> Tirar foto</button>
          )}
          {img && <button type="button" className="botao botao-vidro" disabled={ocupado} onClick={() => arquivo.current?.click()}>Outra foto</button>}
          <button type="button" className="botao botao-vidro" onClick={onFechar} disabled={ocupado}>Cancelar</button>
          {img && (
            <button type="button" className="botao botao-primario" disabled={ocupado} onClick={() => salvar(gerar())}>
              {ocupado ? <Loader2 size={16} className="girando" /> : null} Salvar foto
            </button>
          )}
        </div>
      </div>
    </div>
  )
}
