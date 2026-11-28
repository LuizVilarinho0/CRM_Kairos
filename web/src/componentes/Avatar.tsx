import { iniciais } from '../formato'

/** Foto da pessoa (JPEG em base64 vindo do banco) ou as iniciais na cor do perfil. */
export function Avatar({ nome, foto, cor, tamanho = 38 }: {
  nome: string; foto?: string | null; cor?: string | null; tamanho?: number
}) {
  const estilo = { width: tamanho, height: tamanho, fontSize: tamanho * 0.4 }
  // o PostgreSQL (encode(..., 'base64')) quebra a linha a cada 76 caracteres: tira antes de conferir
  const b64 = foto?.replace(/\s+/g, '')
  if (b64 && /^[A-Za-z0-9+/=]+$/.test(b64)) {
    const tipo = b64.startsWith('iVBOR') ? 'png' : 'jpeg'
    return <img className="avatar" style={estilo} src={`data:image/${tipo};base64,${b64}`} alt="" />
  }
  return (
    <span className="avatar" style={{ ...estilo, background: cor || '#5B6472' }} aria-hidden="true">
      {iniciais(nome)}
    </span>
  )
}
