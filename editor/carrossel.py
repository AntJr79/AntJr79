"""Carrossel: sequência numerada de imagens estáticas (capa, uma ideia por página,
fechamento), com trechos da mesma transcrição."""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageOps

from . import texto as tx
from .midia import quadro_numpy
from .util import ErroEditor


def exportar(plano: dict, estilo: dict, transc: dict, pasta: Path, video: Path | None = None) -> list[Path]:
    e = estilo["carrossel"]
    W, H = int(e["largura"]), int(e["altura"])
    c = estilo["cores"]
    m = 90
    paginas = plano.get("paginas") or []
    if not plano.get("capa") or not paginas:
        raise ErroEditor("O carrossel precisa de \"capa\" e \"paginas\" no plano.")
    frases = {f["id"]: f for f in transc["frases"]}
    pasta.mkdir(parents=True, exist_ok=True)
    total = len(paginas) + 2
    saidas = []

    def base(escuro: bool) -> Image.Image:
        if escuro:
            return Image.fromarray(tx.gradiente(W, H, c["primaria"], c["fundo"])).convert("RGBA")
        img = Image.new("RGBA", (W, H), tx.hex_rgba(c["painel"]))
        return img

    def rodape(img: Image.Image, n: int, escuro: bool):
        cor_t = "#FFFFFF" if escuro else c["texto_escuro"]
        num = tx.bloco_texto(f"{n}/{total}", tx.nome_fonte(estilo, "texto"), 34, 300, cor=cor_t)
        img.alpha_composite(num, (W - m - num.width + 10, H - m - num.height + 20))
        marca = estilo["marca"].get("arroba") or estilo["marca"].get("nome")
        if marca:
            mm = tx.bloco_texto(marca, tx.nome_fonte(estilo, "texto"), 32, 600, cor=cor_t)
            img.alpha_composite(mm, (m - 10, H - m - mm.height + 20))
        if n < total:
            seta = tx.seta(70, 40, c["secundaria"], 7, "direita")
            img.alpha_composite(seta, (W - m - 70, H - m - 110))

    # capa
    capa = plano["capa"]
    img = base(True)
    if video is not None and capa.get("foto_em") is not None:
        q = quadro_numpy(video, float(capa["foto_em"]), 1080, 1920)
        foto = ImageOps.fit(Image.fromarray(q), (W, int(H * 0.55)), Image.LANCZOS, centering=(0.5, 0.3))
        img.paste(foto, (0, 0))
        y = int(H * 0.55) + 40
    else:
        y = int(H * 0.28)
    t = tx.bloco_texto(capa["titulo"], tx.nome_fonte(estilo, "titulo"), int(e["tamanho_titulo"]), W - 2 * m,
                       cor="#FFFFFF", max_linhas=4, alinhamento="esquerda", minimo=56)
    img.alpha_composite(t, (m - 10, y))
    y += t.height + 20
    if capa.get("subtitulo"):
        s = tx.bloco_texto(capa["subtitulo"], tx.nome_fonte(estilo, "texto"), 48, W - 2 * m, cor=c["destaque"],
                           max_linhas=3, alinhamento="esquerda", minimo=36)
        img.alpha_composite(s, (m - 10, y))
    rodape(img, 1, True)
    p = pasta / "01_capa.png"
    img.convert("RGB").save(p)
    saidas.append(p)

    for i, pg in enumerate(paginas, 2):
        img = base(False)
        y = m + 20
        tag = tx.bloco_texto(f"{i - 1:02d}", tx.nome_fonte(estilo, "titulo"), 64, 300, cor="#FFFFFF",
                             fundo=c["primaria"], margem=(26, 8), raio=18)
        img.alpha_composite(tag, (m, y))
        y += tag.height + 50
        if pg.get("titulo"):
            t = tx.bloco_texto(pg["titulo"], tx.nome_fonte(estilo, "titulo"), 70, W - 2 * m, cor=c["primaria"],
                               max_linhas=3, alinhamento="esquerda", minimo=48)
            img.alpha_composite(t, (m - 10, y))
            y += t.height + 30
        corpo = pg.get("texto")
        if not corpo and pg.get("frase"):
            corpo = frases[pg["frase"]]["texto"]
        if not corpo and pg.get("frases"):
            corpo = " ".join(frases[x]["texto"] for x in pg["frases"])
        if corpo:
            citacao = bool(pg.get("citacao"))
            txt = f"“{corpo}”" if citacao else corpo
            b = tx.bloco_texto(txt, tx.nome_fonte(estilo, "texto"), int(e["tamanho_texto"]), W - 2 * m,
                               cor=c["texto_escuro"], max_linhas=9, alinhamento="esquerda", minimo=38)
            img.alpha_composite(b, (m - 10, y))
        rodape(img, i, False)
        p = pasta / f"{i:02d}.png"
        img.convert("RGB").save(p)
        saidas.append(p)

    img = base(True)
    fech = plano.get("fechamento") or estilo["marca"].get("fechamento")
    t = tx.bloco_texto(fech, tx.nome_fonte(estilo, "titulo"), 76, W - 2 * m, cor="#FFFFFF", max_linhas=5,
                       alinhamento="esquerda", minimo=48)
    img.alpha_composite(t, (m - 10, int(H * 0.36)))
    rodape(img, total, True)
    p = pasta / f"{total:02d}_fechamento.png"
    img.convert("RGB").save(p)
    saidas.append(p)
    return saidas
