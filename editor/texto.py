"""Desenho de textos e formas com Pillow (cartões, legendas, caixas, setas)."""
from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter

from .util import FONTES

PASTAS_SISTEMA = [Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts",
                  Path("/usr/share/fonts"), Path("/Library/Fonts"), Path.home() / ".fonts"]


def hex_rgba(h: str, alfa: int | None = None) -> tuple:
    h = h.lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    a = int(h[6:8], 16) if len(h) >= 8 else 255
    return (r, g, b, alfa if alfa is not None else a)


@lru_cache(maxsize=None)
def _arquivo_fonte(nome: str) -> str:
    p = Path(nome)
    if p.is_file():
        return str(p)
    if (FONTES / nome).is_file():
        return str(FONTES / nome)
    for pasta in PASTAS_SISTEMA:
        if pasta.exists():
            for c in pasta.rglob(nome):
                return str(c)
    return str(FONTES / "Inter-Bold.otf")


@lru_cache(maxsize=256)
def fonte(nome: str, tamanho: int, peso: str | None = None) -> ImageFont.FreeTypeFont:
    f = ImageFont.truetype(_arquivo_fonte(nome), int(tamanho))
    if peso:
        try:
            f.set_variation_by_name(peso)
        except Exception:
            pass
    return f


def nome_fonte(estilo: dict, papel: str) -> str:
    return estilo["fontes"].get(papel, papel)


def quebrar(texto: str, f: ImageFont.FreeTypeFont, largura: int) -> list[str]:
    linhas = []
    for paragrafo in texto.split("\n"):
        atual = ""
        for palavra in paragrafo.split():
            teste = (atual + " " + palavra).strip()
            if f.getlength(teste) <= largura or not atual:
                atual = teste
            else:
                linhas.append(atual)
                atual = palavra
        linhas.append(atual)
    return linhas


def ajustar(texto: str, nome: str, tamanho: int, largura: int, max_linhas: int,
            minimo: int = 34, peso: str | None = None) -> tuple[ImageFont.FreeTypeFont, list[str]]:
    """Reduz a fonte até caber; nunca abaixo do mínimo legível no celular."""
    t = tamanho
    while True:
        f = fonte(nome, t, peso)
        linhas = quebrar(texto, f, largura)
        if len(linhas) <= max_linhas or t <= minimo:
            return f, linhas
        t = max(minimo, int(t * 0.92))


def bloco_texto(texto: str, nome: str, tamanho: int, largura: int, cor: str = "#FFFFFF",
                max_linhas: int = 4, alinhamento: str = "centro", contorno: int = 0,
                cor_contorno: str = "#000000", sombra: bool = False, fundo: str | None = None,
                raio: int = 28, margem: tuple = (36, 24), entrelinha: float = 1.18,
                destaque_idx: int | None = None, cor_destaque: str = "#FFD54A",
                peso: str | None = None, minimo: int = 34, largura_fixa: bool = False) -> Image.Image:
    """Renderiza um bloco de texto como imagem RGBA recortada."""
    f, linhas = ajustar(texto, nome, tamanho, largura, max_linhas, minimo, peso)
    asc, desc = f.getmetrics()
    alt_linha = int((asc + desc) * entrelinha)
    larg_linhas = [f.getlength(l) for l in linhas]
    lw = int(max(larg_linhas) if larg_linhas else 10)
    if largura_fixa:
        lw = largura
    px, py = margem if fundo else (contorno + 8, contorno + 6)
    W = lw + 2 * px
    H = alt_linha * len(linhas) - int((asc + desc) * (entrelinha - 1)) + 2 * py
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    if fundo:
        d.rounded_rectangle([0, 0, W - 1, H - 1], radius=raio, fill=hex_rgba(fundo))
    if sombra:
        sombra_img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        ds = ImageDraw.Draw(sombra_img)
    idx_palavra = 0
    for i, linha in enumerate(linhas):
        y = py + i * alt_linha
        if alinhamento == "centro":
            x = (W - larg_linhas[i]) / 2
        elif alinhamento == "direita":
            x = W - px - larg_linhas[i]
        else:
            x = px
        if destaque_idx is None:
            if sombra:
                ds.text((x + 3, y + 4), linha, font=f, fill=(0, 0, 0, 200))
            d.text((x, y), linha, font=f, fill=hex_rgba(cor), stroke_width=contorno,
                   stroke_fill=hex_rgba(cor_contorno))
        else:
            for palavra in linha.split(" "):
                c = cor_destaque if idx_palavra == destaque_idx else cor
                d.text((x, y), palavra, font=f, fill=hex_rgba(c), stroke_width=contorno,
                       stroke_fill=hex_rgba(cor_contorno))
                x += f.getlength(palavra + " ")
                idx_palavra += 1
    if sombra:
        sombra_img = sombra_img.filter(ImageFilter.GaussianBlur(4))
        sombra_img.alpha_composite(img)
        img = sombra_img
    return img


def retangulo(w: int, h: int, cor: str, raio: int = 32, borda: str | None = None,
              esp_borda: int = 0) -> Image.Image:
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([0, 0, w - 1, h - 1], radius=raio, fill=hex_rgba(cor),
                        outline=hex_rgba(borda) if borda else None, width=esp_borda)
    return img


def seta(w: int, h: int, cor: str, espessura: int = 10, direcao: str = "baixo") -> Image.Image:
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    c = hex_rgba(cor)
    if direcao == "baixo":
        cx = w // 2
        d.line([(cx, 4), (cx, h - espessura * 3)], fill=c, width=espessura)
        d.polygon([(cx - espessura * 2.4, h - espessura * 3.4), (cx + espessura * 2.4, h - espessura * 3.4),
                   (cx, h - 2)], fill=c)
    else:
        cy = h // 2
        d.line([(4, cy), (w - espessura * 3, cy)], fill=c, width=espessura)
        d.polygon([(w - espessura * 3.4, cy - espessura * 2.4), (w - espessura * 3.4, cy + espessura * 2.4),
                   (w - 2, cy)], fill=c)
    return img


def caixa_selecao(tam: int, cor: str, marcada: bool, cor_marca: str) -> Image.Image:
    img = Image.new("RGBA", (tam, tam), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    esp = max(4, tam // 10)
    d.rounded_rectangle([esp // 2, esp // 2, tam - esp // 2, tam - esp // 2], radius=tam // 5,
                        outline=hex_rgba(cor), width=esp)
    if marcada:
        d.line([(tam * 0.24, tam * 0.52), (tam * 0.43, tam * 0.72), (tam * 0.78, tam * 0.3)],
               fill=hex_rgba(cor_marca), width=esp + 3, joint="curve")
    return img


def mascara_circulo(d: int) -> np.ndarray:
    """Máscara alfa (0–255) circular com borda suavizada."""
    grande = Image.new("L", (d * 4, d * 4), 0)
    ImageDraw.Draw(grande).ellipse([0, 0, d * 4 - 1, d * 4 - 1], fill=255)
    return np.array(grande.resize((d, d), Image.LANCZOS))


def gradiente(w: int, h: int, c1: str, c2: str) -> np.ndarray:
    a = np.array(hex_rgba(c1)[:3], np.float32)
    b = np.array(hex_rgba(c2)[:3], np.float32)
    t = np.linspace(0, 1, h, dtype=np.float32)[:, None, None]
    return np.broadcast_to(a * (1 - t) + b * t, (h, w, 3)).astype(np.uint8).copy()


def misturar(c1: str, c2: str, t: float) -> str:
    a, b = hex_rgba(c1), hex_rgba(c2)
    return "#" + "".join(f"{int(a[i] * (1 - t) + b[i] * t):02X}" for i in range(3))
