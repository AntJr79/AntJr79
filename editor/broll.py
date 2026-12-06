"""B-roll sem fala: imagens/vídeos de apoio próprios ou licenciados (pasta apoio),
frase inicial na tela, 'Leia a descrição' e texto para a postagem.

Se não houver imagens adequadas, grava a lista de cenas a gravar e não gera o vídeo.
A variante 'cartoes' (só se pedida) usa cartões gráficos, identificados como tal.
"""
from __future__ import annotations

from fractions import Fraction
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps

from . import texto as tx
from .compositor import Cena, CamadaSprite, CamadaFuncao, Sprite
from .midia import EscritorMP4, LeitorQuadros
from .util import APOIO, EXT_IMAGEM, EXT_VIDEO, LARGURA as W, ALTURA as H, ErroEditor

CENAS_PADRAO = [
    "Plano detalhe das mãos folheando documentos ou a Bíblia sobre a mesa (5–8 s, vertical).",
    "Fachada ou interior do templo, câmera parada, luz natural (5–8 s).",
    "Você caminhando de costas ou de perfil, sem falar (5 s).",
    "Tela de computador/caderno com anotações ilegíveis, em foco suave (5 s).",
]


def midias_apoio(nomes: list[str] | None = None) -> list[Path]:
    if not APOIO.exists():
        return []
    todas = sorted(p for p in APOIO.iterdir() if p.suffix.lower() in EXT_IMAGEM | EXT_VIDEO)
    if nomes:
        alvo = {n.lower() for n in nomes}
        todas = [p for p in todas if p.name.lower() in alvo]
    return todas


def _cobrir(img: Image.Image) -> np.ndarray:
    return np.asarray(ImageOps.fit(img.convert("RGB"), (int(W * 1.12), int(H * 1.12)), Image.LANCZOS))


def renderizar_broll(plano: dict, estilo: dict, pasta: Path, destino: Path, fps: str = "30") -> dict:
    var = plano.get("variante") or "apoio"
    e = estilo["broll"]
    frase = plano.get("frase_inicial")
    if not frase:
        raise ErroEditor("O B-roll precisa de \"frase_inicial\" no plano.")
    texto_post = plano.get("texto_postagem", "")
    (pasta / "postagem_broll.txt").write_text(texto_post.strip() + "\n", encoding="utf-8")
    midias = midias_apoio(plano.get("imagens"))
    if var == "apoio" and not midias:
        cenas = plano.get("cenas_sugeridas") or CENAS_PADRAO
        (pasta / "broll_cenas_a_gravar.txt").write_text(
            "Não há imagens de apoio adequadas em 'apoio'. Grave (vertical, sem fala):\n"
            + "\n".join(f"- {c}" for c in cenas) + "\n", encoding="utf-8")
        return {"status": "sem_imagens", "cenas": cenas}
    dur = float(plano.get("duracao", e.get("duracao", 9.0)))
    fr = Fraction(fps)
    n = int(round(dur * fr))
    frases = plano.get("frases_tela") or []
    m = estilo["margens"]
    cena = Cena(cor_fundo=tx.misturar(estilo["cores"]["fundo"], "#000000", 0.2))
    registro_midias = []
    leitores = []
    if var == "cartoes":
        textos = [frase] + frases
        fatias = len(textos)
        for k, t in enumerate(textos):
            t0, t1 = dur * k / fatias, dur * (k + 1) / fatias
            fundo = tx.gradiente(W, H, estilo["cores"]["primaria"], estilo["cores"]["fundo"])
            from .compositor import CamadaFundo
            cena.add(CamadaFundo(fundo, t0=t0, t1=t1, z=0))
        registro_midias.append("cartões gráficos (alternativa identificada, sem imagens de apoio)")
    else:
        fatia = dur / len(midias)
        for k, p in enumerate(midias):
            t0, t1 = k * fatia, (k + 1) * fatia
            registro_midias.append(p.name)
            if p.suffix.lower() in EXT_IMAGEM:
                arr = _cobrir(Image.open(p))

                def kenburns(tela, t, q, arr=arr, t0=t0, t1=t1, k=k):
                    a = (t - t0) / max(0.01, t1 - t0)
                    z = 1.0 + 0.10 * (a if k % 2 == 0 else 1 - a)
                    hh, ww = arr.shape[:2]
                    cw = int(ww / z)
                    ch = int(cw * H / W)
                    x0, y0 = (ww - cw) // 2, (hh - ch) // 2
                    rec = Image.fromarray(arr[y0:y0 + ch, x0:x0 + cw]).resize((W, H), Image.BILINEAR)
                    tela[:] = np.asarray(rec)
                cena.add(CamadaFuncao(kenburns, t0=t0, t1=t1, z=0))
            else:
                lt = LeitorQuadros(p, W, H, fps=fps, duracao=t1 - t0 + 0.5,
                                   filtro_extra=f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H}")
                leitores.append(lt)

                def clipe(tela, t, q, lt=lt):
                    f = lt.proximo()
                    if f is not None:
                        tela[:] = f
                cena.add(CamadaFuncao(clipe, t0=t0, t1=t1, z=0))
    escuro = np.zeros((H, W, 4), np.uint8)
    escuro[..., 3] = 90
    cena.add(CamadaSprite(Sprite(escuro), 0, 0, entrada=None, t0=0, z=1))
    larg = W - m["esquerda"] - m["direita"]
    cx = (m["esquerda"] + W - m["direita"]) // 2 + 10
    textos = [frase] + frases
    fat = dur * (0.75 if e.get("leia_descricao", True) else 1.0) / len(textos)
    for k, t in enumerate(textos):
        img = tx.bloco_texto(t, tx.nome_fonte(estilo, "titulo"), int(e["tamanho_frase"]), larg,
                             cor="#FFFFFF", contorno=0, sombra=True, max_linhas=5, minimo=52)
        cena.add(CamadaSprite(img, cx - img.width // 2, 700 - img.height // 2 + 150, entrada="subir",
                              t0=k * fat, t1=(k + 1) * fat, z=5),
                 {"tipo": "frase_tela" if k else "frase_inicial", "texto": t})
    if e.get("leia_descricao", True):
        img = tx.bloco_texto("Leia a descrição", tx.nome_fonte(estilo, "texto"), 60, larg, cor=estilo["cores"]["texto_escuro"],
                             fundo=estilo["cores"]["destaque"], margem=(36, 18), raio=40)
        cena.add(CamadaSprite(img, cx - img.width // 2, 1180, entrada="pop", t0=dur * 0.72, z=6),
                 {"tipo": "leia_descricao", "texto": "Leia a descrição"})
    if var == "cartoes":
        tag = tx.bloco_texto("cartão gráfico", tx.nome_fonte(estilo, "regular"), 30, 400, cor="#FFFFFF99")
        cena.add(CamadaSprite(tag, m["esquerda"], m["topo"], t0=0, entrada=None, z=6))
    trilha = None
    trilhas = sorted(APOIO.glob("trilha*.*")) if APOIO.exists() else []
    if trilhas and plano.get("usar_trilha", True):
        trilha = trilhas[0]
    escritor = EscritorMP4(destino, fps, trilha, duracao=dur)
    vazio = np.zeros((H, W, 3), np.uint8)
    for i in range(n):
        escritor.escrever(cena.compor(float(Fraction(i) / fr), vazio))
    escritor.fechar()
    for lt in leitores:
        lt.fechar()
    return {"status": "ok", "midias": registro_midias, "trilha": trilha.name if trilha else None,
            "duracao": dur, "registro": cena.registro}
