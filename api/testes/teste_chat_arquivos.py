"""Conversas: fotos, vídeos, voz, documentos e enquetes (migração 041) com o banco simulado.  Rodar: testar.bat

As regras do banco (limites, espaço total, quem abre, votos) também foram testadas num PostgreSQL de verdade.
Aqui: a conferência do tipo PELO CONTEÚDO, os limites de tamanho, a entrega em pedaços (vídeo no iPhone),
enquete/voto e os cabeçalhos de segurança (câmera e microfone liberados só para o Kairos).
"""
import secrets
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from fastapi.testclient import TestClient  # noqa: E402

import banco_falso  # noqa: E402
import banco_falso_chat as bc  # noqa: E402
import banco_falso_leads as bl  # noqa: E402
from kairos.principal import app  # noqa: E402
from kairos.rotas import conversas  # noqa: E402

bl.instalar()
URL = "http://localhost:8080"
H = {"Origin": URL, "X-Kairos": "1"}
HB = H | {"Content-Type": "application/octet-stream"}
falhas = 0


def ok(cond, msg):
    global falhas
    print(("OK    " if cond else "FALHA ") + msg)
    falhas += 0 if cond else 1


def cliente(login):
    token = {"beatriz": "a7" * 32, "helena": "b8" * 32, "admin": "c9" * 32}[login]
    banco_falso.SESSOES[token] = {"login": login, "pendente": False}
    c = TestClient(app, base_url=URL)
    c.cookies.set("kairos_sessao", token)
    return c


beatriz, helena, admin = cliente("beatriz"), cliente("helena"), cliente("admin")
CA = banco_falso.USUARIOS["helena"]["id"]
d = beatriz.post("/api/chat/direta", json={"usuario_id": CA}, headers=H).json()["id"]
U = f"/api/chat/conversas/{d}/arquivos"

JPG = b"\xff\xd8\xff\xe0" + secrets.token_bytes(200_000)
r = beatriz.post(f"{U}?categoria=imagem&nome=foto.jpg&largura=1200&altura=900", content=JPG, headers=HB)
ok(r.status_code == 200 and r.json()["tipo"] == "arquivo" and r.json()["arquivo"]["tipo"] == "image/jpeg"
   and r.json()["arquivo"]["largura"] == 1200, "foto enviada (tipo conferido pelo conteúdo)")
foto = r.json()["arquivo"]["id"]
ok(beatriz.post(f"{U}?categoria=imagem&nome=foto.jpg", content=b"\x89PNG\r\n\x1a\n" + b"x" * 100, headers=HB).status_code == 400,
   "PNG com nome .jpg: recusado (o conteúdo não bate com a extensão)")
ok(beatriz.post(f"{U}?categoria=documento&nome=virus.exe", content=b"MZ" + b"x" * 100, headers=HB).status_code == 400,
   "programa (.exe) não é aceito")
ok(beatriz.post(f"{U}?categoria=documento&nome=proposta.pdf", content=b"MZ\x90\x00", headers=HB).status_code == 400,
   "programa disfarçado de .pdf: recusado")
ok(beatriz.post(f"{U}?categoria=video&nome=v.avi", content=b"RIFF" + b"x" * 50, headers=HB).status_code == 400, "formato de vídeo não aceito")
ok(beatriz.post(f"{U}?categoria=nada&nome=a.jpg", content=JPG, headers=HB).status_code == 422, "categoria inventada: 422")
ok(beatriz.post(f"{U}?categoria=imagem&nome=g.jpg", content=b"\xff\xd8\xff" + b"x" * (5 * 1024 * 1024), headers=HB).status_code == 413,
   "foto acima de 5 MB: 413")
ok(beatriz.post(f"{U}?categoria=imagem&nome=v.jpg", content=b"", headers=HB).status_code == 400, "arquivo vazio: 400")
ok(beatriz.post(f"/api/chat/conversas/{d}/mensagens", content=b"x" * 70_000, headers=HB).status_code == 413,
   "outras rotas continuam com o limite de 64 KB")
ok(beatriz.post(f"{U}?categoria=imagem&nome=a.jpg", content=JPG, headers={"Content-Type": "application/octet-stream"}).status_code == 403,
   "sem o cabeçalho anti-CSRF: 403")

r = helena.get(f"/api/chat/arquivos/{foto}")
ok(r.status_code == 200 and r.content == JPG and r.headers["content-type"] == "image/jpeg"
   and r.headers["content-disposition"].startswith("inline") and r.headers["accept-ranges"] == "bytes",
   "a outra pessoa abre a foto (na tela, não baixa)")
ok("default-src 'none'" in r.headers["content-security-policy"] and r.headers["x-content-type-options"] == "nosniff",
   "o arquivo não roda script nenhum (CSP fechada, nosniff)")
ok(helena.get(f"/api/chat/arquivos/{foto}?baixar=true").headers["content-disposition"].startswith("attachment"), "?baixar: baixa")
ok(admin.get(f"/api/chat/arquivos/{foto}").status_code == 404, "quem não participa da conversa: 404")

VIDEO = b"\x00\x00\x00\x20ftypisom" + secrets.token_bytes(5 * 1024 * 1024)
r = beatriz.post(f"{U}?categoria=video&nome=obra.mp4&duracao=8000", content=VIDEO, headers=HB)
ok(r.status_code == 200 and r.json()["arquivo"]["categoria"] == "video", "vídeo MP4 enviado")
vid = r.json()["arquivo"]["id"]
r = helena.get(f"/api/chat/arquivos/{vid}", headers={"Range": "bytes=0-1"})
ok(r.status_code == 206 and r.content == VIDEO[:2] and r.headers["content-range"] == f"bytes 0-1/{len(VIDEO)}",
   "iPhone pede os 2 primeiros bytes: 206 com Content-Range")
r = helena.get(f"/api/chat/arquivos/{vid}", headers={"Range": "bytes=1000-"})
ok(r.status_code == 206 and len(r.content) == 2 * 1024 * 1024 and r.content == VIDEO[1000:1000 + 2 * 1024 * 1024],
   "pedido 'do byte 1000 em diante': entrega no máximo 2 MB por vez")
r = helena.get(f"/api/chat/arquivos/{vid}", headers={"Range": "bytes=-100"})
ok(r.status_code == 206 and r.content == VIDEO[-100:], "os últimos 100 bytes")
ok(helena.get(f"/api/chat/arquivos/{vid}", headers={"Range": f"bytes={len(VIDEO) + 5}-"}).status_code == 416, "pedaço fora do arquivo: 416")

VOZ = b"\x00\x00\x00\x18ftypM4A " + b"a" * 3000
r = beatriz.post(f"{U}?categoria=voz&nome=mensagem-de-voz.m4a&duracao=12400", content=VOZ, headers=HB)
ok(r.status_code == 200 and r.json()["arquivo"]["duracao_ms"] == 12400, "mensagem de voz (M4A do iPhone)")
WEBM = b"\x1a\x45\xdf\xa3" + b"o" * 3000
ok(beatriz.post(f"{U}?categoria=voz&nome=mensagem-de-voz.webm&duracao=3000", content=WEBM, headers=HB).status_code == 200,
   "mensagem de voz (WEBM do Chrome/Android)")
PDF = b"%PDF-1.7\n" + b"p" * 2000
r = beatriz.post(f"{U}?categoria=documento&nome=Proposta%20Metal%C3%BArgica.pdf&legenda=segue%20a%20proposta", content=PDF, headers=HB)
ok(r.status_code == 200 and r.json()["texto"] == "segue a proposta" and r.json()["arquivo"]["nome"] == "Proposta Metalúrgica.pdf",
   "documento com legenda (nome com acento)")
pdf = r.json()["arquivo"]["id"]
ok(helena.get(f"/api/chat/arquivos/{pdf}").headers["content-disposition"].startswith("inline"), "PDF abre no navegador")
XLSX = b"PK\x03\x04" + b"z" * 500
r = beatriz.post(f"{U}?categoria=documento&nome=tabela.xlsx", content=XLSX, headers=HB)
ok(helena.get(f"/api/chat/arquivos/{r.json()['arquivo']['id']}").headers["content-disposition"].startswith("attachment"),
   "planilha baixa (não abre no navegador)")

# aviso no celular descreve o arquivo
enviados = []
conversas.chave_push = lambda: "x"
conversas.push.enviar = lambda a, dd, k, http=None: enviados.append(dd) or 201
bc.APARELHOS.clear()
helena.post("/api/sessao/avisos", json={"endpoint": "https://fcm.googleapis.com/fcm/send/abc123def456", "p256dh": "B" + "x" * 86,
                                       "auth": "a" * 22}, headers=H)
beatriz.post(f"{U}?categoria=voz&nome=voz.m4a&duracao=65000", content=VOZ, headers=HB)
ok(enviados and enviados[-1]["texto"] == "Mensagem de voz (1:05)", "aviso no celular: 'Mensagem de voz (1:05)'")
beatriz.post(f"{U}?categoria=imagem&nome=f.jpg&legenda=olha%20a%20pe%C3%A7a", content=JPG, headers=HB)
ok(enviados[-1]["texto"] == "Foto: olha a peça", "aviso no celular: 'Foto: legenda'")

# enquete
r = beatriz.post(f"/api/chat/conversas/{d}/enquetes", json={"pergunta": "Almoço?", "opcoes": ["Pizza", "Churrasco"]}, headers=H)
ok(r.status_code == 200 and r.json()["enquete"]["opcoes"] == ["Pizza", "Churrasco"] and r.json()["enquete"]["multipla"] is False,
   "criar enquete")
ok(enviados[-1]["texto"] == "Enquete: Almoço?", "aviso no celular da enquete")
e = r.json()["id"]
ok(beatriz.post(f"/api/chat/conversas/{d}/enquetes", json={"pergunta": "Uma?", "opcoes": ["A"]}, headers=H).status_code == 422,
   "menos de 2 opções: 422")
ok(beatriz.post(f"/api/chat/conversas/{d}/enquetes", json={"pergunta": "x", "opcoes": ["a"] * 13}, headers=H).status_code == 422,
   "mais de 12 opções: 422")
r = helena.post(f"/api/chat/mensagens/{e}/votar", json={"opcoes": [1]}, headers=H)
ok(r.status_code == 200 and r.json()["enquete"]["votos"] == [{"usuario_id": CA, "opcao": 1}], "votar")
ok(helena.post(f"/api/chat/mensagens/{e}/votar", json={"opcoes": [0, 1]}, headers=H).status_code == 400, "escolha única: não vota em duas")
ok(helena.post(f"/api/chat/mensagens/{e}/votar", json={"opcoes": [-1]}, headers=H).status_code == 400, "opção negativa: 400")
ok(admin.post(f"/api/chat/mensagens/{e}/votar", json={"opcoes": [0]}, headers=H).status_code == 400, "quem não participa não vota")
desde = beatriz.get(f"/api/chat/conversas/{d}/mensagens").json()["agora"]
helena.post(f"/api/chat/mensagens/{e}/votar", json={"opcoes": [0]}, headers=H)
nv = beatriz.get("/api/chat/novidades", params={"conversa": d, "depois": e + 50, "desde": desde}).json()
ok(any(m["id"] == e and m["enquete"]["votos"][0]["opcao"] == 0 for m in nv["aberta"]["alteradas"]), "o voto aparece para os outros")

# apagar
ok(beatriz.post(f"/api/chat/mensagens/{e}/apagar", headers=H).json()["apagada"], "apagar a enquete")
m_foto = next(m for m in bc.MENSAGENS.values() if m.get("tipo") == "arquivo")
beatriz.post(f"/api/chat/mensagens/{m_foto['id']}/apagar", headers=H)
ok(helena.get(f"/api/chat/arquivos/{foto}").status_code == 404, "apagou a mensagem: a foto não abre mais")

# cabeçalhos: câmera e microfone só para o próprio Kairos; vídeo/áudio gravado (blob:) pode tocar na prévia
h = beatriz.get("/api/chat/conversas").headers
ok("camera=(self)" in h["permissions-policy"] and "microphone=(self)" in h["permissions-policy"]
   and "geolocation=()" in h["permissions-policy"], "câmera e microfone liberados só para o Kairos")
ok("media-src 'self' blob:" in h["content-security-policy"], "a prévia da gravação (blob:) toca")

print("\nFALHAS:", falhas)
sys.exit(1 if falhas else 0)
