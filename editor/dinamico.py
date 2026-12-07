"""Pacote "Dinâmico": técnicas de retenção usadas por editores de vídeos curtos.

- Gancho (título de atenção) nos primeiros segundos, com entrada animada.
- Legenda dinâmica: 1–3 palavras por vez, letras grandes, palavra falada destacada e
  palavras-chave (números, negativas, condições, siglas, vocabulário do perfil) em cor.
- Ritmo de enquadramento: aproximação alternada a cada corte (esconde o "pulo" do
  corte), aproximação lenta contínua e "punch" nas trocas de trecho — sempre dentro do
  limite de nitidez (ampliação ≤ 1,5×).
- Números falados em destaque (cartão com o valor final desde o 1º quadro; contagem animada só com
  "contagem": true no plano — prazos, artigos e valores nunca aparecem com número intermediário).
- Ícones animados (alerta automático em "atenção/cuidado/importante"; check, X,
  documento, calendário, dinheiro e igreja quando o plano pedir).
- Imagens da pasta apoio inseridas na fala: tela dividida (imagem em cima, você
  embaixo), tela cheia com movimento ou janela. Sem plano, casa o nome do arquivo
  com palavras ditas (ex.: "templo.jpg" entra quando você fala "templo").
- Barra de progresso, nome/cargo (se preenchidos no perfil), flash nas trocas de
  trecho, realce leve de contraste.
- Efeitos sonoros sintetizados aqui (whoosh e pop; sem direitos de terceiros) e
  música de fundo opcional (apoio/trilha.*) com abaixamento automático sob a voz.

Fidelidade: nenhum texto novo é inventado. Gancho e rótulos vêm do plano (validados
contra a fala) ou são recortes literais; números só aparecem quando foram ditos.
"""
from __future__ import annotations

import bisect
import math
import re
import wave
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from . import texto as tx
from .compositor import Cena, Camada, CamadaVideo, CamadaSprite, CamadaFuncao, Sprite, Zoom, suave
from .util import LARGURA as W, ALTURA as H, APOIO, EXT_IMAGEM, normalizar, rodar, ffmpeg_args

NEGATIVAS = {"nao", "nunca", "nem", "jamais", "sem", "nenhum", "nenhuma", "proibido", "vedado"}
CONDICOES = {"desde", "exceto", "salvo", "somente", "apenas", "caso", "se", "quando", "mas", "porem"}
ALERTA = {"atencao", "cuidado", "importante", "alerta", "risco", "perigo"}
FRACAS = {"a", "o", "as", "os", "de", "da", "do", "das", "dos", "e", "que", "um", "uma", "em", "no", "na",
          "para", "por", "com", "se"}

PADRAO = {
    "legenda": {"tamanho": 92, "max_caracteres": 16, "y": 1250, "cor": "#FFFFFF", "cor_ativa": "#FFD54A",
                "cor_chave": "#7EE081", "contorno": 9, "maiusculas": True, "pop": 0.12},
    "gancho": {"tamanho": 88, "y": 300, "fundo": "#FFD54A", "cor": "#111111", "duracao": 3.0, "inclinacao": -2.0},
    "ritmo": {"punch": 0.12, "punch_trecho": 0.2, "deriva": 0.012},
    "barra": {"altura": 12, "cor": "#FFD54A"},
    "numero": {"tamanho": 190, "duracao": 1.6, "y": 360, "intervalo": 2.5},
    "icone": {"tamanho": 210, "duracao": 1.5},
    "imagem": {"duracao": 2.6},
    "sons": {"whoosh_db": -17.0, "pop_db": -15.0},
    "musica": {"volume_db": -26.0, "abaixar_db": -9.0},
    "realce": True,
    "flash": True,
}


def rosto_saida(ctx) -> tuple[float, float, float]:
    """Centro (x, y) e altura aproximados do rosto na tela final (vídeo cheio)."""
    cx, cy = ctx.rosto["centro"]
    return cx * W, cy * H, ctx.rosto.get("altura_rosto", 0.22) * H


def config(ctx) -> dict:
    from .estilo import mesclar
    c = mesclar(PADRAO, ctx.estilo.get("dinamico"))
    return mesclar(c, ctx.plano.get("dinamico") if isinstance(ctx.plano.get("dinamico"), dict) else None)


# ======================================================================= palavras-chave

def palavras_chave(ctx) -> set[int]:
    vocab = {normalizar(v) for v in (ctx.estilo.get("_vocabulario") or [])}
    chaves = set()
    for i, p in enumerate(ctx.palavras):
        w = p["w"].strip(".,;:!?…\"'()")
        n = normalizar(w)
        if (re.search(r"\d", w) or n in NEGATIVAS or n in CONDICOES or n in ALERTA or
                (len(w) >= 2 and w.isupper()) or (n in vocab and len(n) > 3)):
            chaves.add(i)
    return chaves


# ======================================================================= legenda dinâmica

class CamadaLegendaDinamica(Camada):
    """1–3 palavras por vez, palavra falada destacada; só o que foi dito."""

    def __init__(self, ctx, cfg: dict, y_por_tempo=None, **kw):
        super().__init__(**kw)
        from .plano import blocos_legenda
        self.ctx, self.e = ctx, cfg["legenda"]
        self.blocos = blocos_legenda(ctx.palavras, int(self.e["max_caracteres"]), 1)
        self.idx = {(round(p["inicio"], 3), p["w"]): i for i, p in enumerate(ctx.palavras)}
        self.chaves = palavras_chave(ctx)
        self.y_por_tempo = y_por_tempo
        m = ctx.estilo["margens"]
        self.largura = W - m["esquerda"] - m["direita"] - 20
        self.xc = (m["esquerda"] + W - m["direita"]) // 2 + 10
        self.cache: dict = {}
        self.fonte = ctx.fonte("titulo")

    def _imagem(self, i: int, ativa: int | None) -> Image.Image:
        chave = (i, ativa)
        if chave in self.cache:
            return self.cache[chave]
        if len(self.cache) > 24:
            self.cache.clear()
        e = self.e
        pal = self.blocos[i]["palavras"]
        textos = [p["w"].upper() if e.get("maiusculas") else p["w"] for p in pal]
        tam = int(e["tamanho"])
        cont = int(e["contorno"])
        while True:
            f = tx.fonte(self.fonte, tam)
            fa = tx.fonte(self.fonte, int(tam * 1.12))
            esp = f.getlength(" ")
            larg = [(fa if k == ativa else f).getlength(t) for k, t in enumerate(textos)]
            total = sum(larg) + esp * (len(textos) - 1)
            if total + 2 * cont <= self.largura or tam <= 54:
                break
            tam -= 6
        alt = int(tam * 1.12 * 1.35) + 2 * cont
        img = Image.new("RGBA", (int(total) + 2 * cont + 24, alt + 16), (0, 0, 0, 0))
        sombra = Image.new("RGBA", img.size, (0, 0, 0, 0))
        d, ds = ImageDraw.Draw(img), ImageDraw.Draw(sombra)
        base = int(alt * 0.78)
        x = cont + 12
        for k, t in enumerate(textos):
            fk = fa if k == ativa else f
            ip = self.idx.get((round(pal[k]["inicio"], 3), pal[k]["w"]))
            corp = e["cor_ativa"] if k == ativa else (e["cor_chave"] if ip in self.chaves else e["cor"])
            ds.text((x + 4, base + 6), t, font=fk, anchor="ls", fill=(0, 0, 0, 150),
                    stroke_width=cont, stroke_fill=(0, 0, 0, 150))
            d.text((x, base), t, font=fk, anchor="ls", fill=tx.hex_rgba(corp),
                   stroke_width=cont, stroke_fill=(0, 0, 0, 255))
            x += larg[k] + esp
        sombra = sombra.filter(ImageFilter.GaussianBlur(5))
        sombra.alpha_composite(img)
        self.cache[chave] = sombra
        return sombra

    def ativa(self, t):
        return bool(self.blocos)

    def desenhar(self, tela, t, quadro):
        for i, b in enumerate(self.blocos):
            if b["inicio"] <= t < b["fim"]:
                ativa = None
                for k, p in enumerate(b["palavras"]):
                    if p["inicio"] <= t:
                        ativa = k
                img = self._imagem(i, ativa)
                k = (t - b["inicio"]) / max(float(self.e["pop"]), 0.01)
                if k < 1:
                    esc = 0.78 + 0.22 * suave(k) + 0.05 * math.sin(math.pi * min(k, 1.0))
                    img = img.resize((max(1, int(img.width * esc)), max(1, int(img.height * esc))),
                                     Image.BILINEAR)
                sp = Sprite(img)
                y = self.y_por_tempo(t) if self.y_por_tempo else int(self.e["y"])
                sp.desenhar(tela, self.xc - sp.w // 2, y - sp.h // 2)
                return


# ======================================================================= ritmo de enquadramento

class ZoomRitmo(Zoom):
    """Zoom de base × fator por pedaço (alternado) × deriva lenta, limitado à nitidez."""

    def __init__(self, zoom: Zoom, pecas: list, zmax: float, centro_rosto: tuple, cfg: dict):
        super().__init__(zoom.base, zoom.centro, zoom.eventos, zoom.tr)
        self.zmax = zmax
        self.face = centro_rosto
        self.inicios = [p.saida_ini for p in pecas]
        self.fatores = []
        alterna = False
        trecho_ant = None
        for p in pecas:
            if trecho_ant is not None and p.trecho != trecho_ant:
                f = 1.0 + float(cfg["punch_trecho"])
            else:
                f = 1.0 + (float(cfg["punch"]) if alterna else 0.0)
            alterna = not alterna
            self.fatores.append(f)
            trecho_ant = p.trecho
        self.deriva = float(cfg["deriva"])

    def em(self, t):
        z, cx, cy = super().em(t)
        i = max(0, bisect.bisect_right(self.inicios, t) - 1) if self.inicios else 0
        f = self.fatores[i] if self.fatores else 1.0
        local = t - (self.inicios[i] if self.inicios else 0.0)
        z2 = min(self.zmax, z * f * (1.0 + self.deriva * min(local, 8.0)))
        # quanto mais perto, mais o centro vai para o rosto
        k = min(1.0, max(0.0, (z2 / max(self.base, 1e-6) - 1.0) / 0.3))
        cx = cx + (self.face[0] - cx) * k
        cy = cy + (self.face[1] - cy) * k
        return z2, cx, cy


def aplicar_ritmo(cena: Cena, ctx, cfg: dict) -> None:
    for c in cena.camadas:
        if isinstance(c, CamadaVideo) and not isinstance(c.zoom, ZoomRitmo):
            zmax = ctx.zoom_maximo(c.w, c.h)
            c.zoom = ZoomRitmo(c.zoom, ctx.pecas, zmax, ctx.centro_rosto(0.03), cfg["ritmo"])


def realce(cena: Cena) -> None:
    """Curva leve de contraste e calor (LUT) aplicada só ao vídeo da gravação."""
    x = np.arange(256, dtype=np.float32) / 255.0
    s = x + 0.10 * (x - 0.5) * (1 - np.abs(2 * x - 1))       # curva em S suave
    lut = np.stack([np.clip(s * 1.015, 0, 1), s, np.clip(s * 0.985, 0, 1)], axis=1)
    lut = (lut * 255 + 0.5).astype(np.uint8)
    for c in cena.camadas:
        if isinstance(c, CamadaVideo):
            c.lut = lut


# ======================================================================= elementos gráficos

def barra_progresso(cena: Cena, ctx, cfg: dict) -> None:
    alt, corb = int(cfg["barra"]["altura"]), tx.hex_rgba(cfg["barra"]["cor"])[:3]
    dur = max(ctx.dur, 0.01)

    def desenhar(tela, t, q):
        w = int(W * min(1.0, t / dur))
        tela[0:alt, :, :] = (tela[0:alt, :, :] * 0.55).astype(np.uint8)
        if w > 0:
            tela[0:alt, :w] = corb

    cena.add(CamadaFuncao(desenhar, z=20), {"tipo": "barra_progresso"})


def flash_trechos(cena: Cena, ctx) -> list[float]:
    """Flash branco curto nas trocas de trecho; devolve os tempos (para o som)."""
    tempos = []
    ant = None
    for p in ctx.pecas:
        if ant is not None and p.trecho != ant:
            tempos.append(p.saida_ini)
        ant = p.trecho
    for t0 in tempos:
        def desenhar(tela, t, q, t0=t0):
            a = 0.55 * (1 - (t - t0) / 0.12)
            if a > 0:
                tela[:] = (tela * (1 - a) + 255 * a).astype(np.uint8)
        cena.add(CamadaFuncao(desenhar, t0=t0, t1=t0 + 0.12, z=19), {"tipo": "flash", "saida_inicio": round(t0, 3)})
    return tempos


def gancho(cena: Cena, ctx, cfg: dict) -> tuple[str, float] | None:
    txt = ctx.plano.get("gancho") or ctx.plano.get("letreiro_inicial")
    if not txt and ctx.plano.get("gancho_automatico", True):
        # recorte literal: a primeira frase dita no vídeo, se for curta
        pal = []
        for p in ctx.palavras[:10]:
            pal.append(p["w"])
            if p["w"].rstrip().endswith(("?", ".", "!")):
                break
        if pal and len(pal) <= 8 and pal[-1].rstrip().endswith(("?", ".", "!")):
            txt = " ".join(pal).rstrip(".!")
    if not txt:
        return None
    g = cfg["gancho"]
    dur = min(float(g["duracao"]), ctx.dur)
    topo = ctx.estilo["margens"]["topo"] + 10
    _, fy, fh = rosto_saida(ctx)
    limite = fy - fh * 0.62 - 10            # alto da cabeça, aproximado
    tam = int(g["tamanho"])
    while True:
        img = tx.bloco_texto(txt.upper(), ctx.fonte("titulo"), tam, 900, cor=g["cor"],
                             fundo=g["fundo"], max_linhas=2, margem=(40, 24), minimo=48)
        img = img.rotate(float(g["inclinacao"]), resample=Image.BICUBIC, expand=True)
        if topo + img.height <= limite or tam <= 60:
            break
        tam -= 6
    x = W // 2 - img.width // 2
    y = topo if topo + img.height <= limite or limite < topo + 120 else topo
    sp = Sprite(img)

    def desenhar(tela, t, q):
        k = t / 0.22
        if k < 1:   # entra crescendo com leve "quique"
            esc = 0.6 + 0.4 * suave(k) + 0.08 * math.sin(math.pi * k)
            im = img.resize((max(1, int(img.width * esc)), max(1, int(img.height * esc))), Image.BILINEAR)
            s2 = Sprite(im)
            s2.desenhar(tela, W // 2 - s2.w // 2, y + img.height // 2 - s2.h // 2)
        else:
            op = min(1.0, (dur - t) / 0.2)
            sp.desenhar(tela, x, y, op)

    cena.add(CamadaFuncao(desenhar, t0=0.0, t1=dur, z=15),
             {"tipo": "gancho", "texto": txt, "posicao": [x, y, img.width, img.height]})
    return txt, dur


def nome_cargo(cena: Cena, ctx) -> None:
    marca = ctx.estilo.get("marca") or {}
    nome = (marca.get("nome") or "").strip()
    if not nome or ctx.dur < 8:
        return
    sub = (marca.get("cargo") or marca.get("arroba") or "").strip()
    f1 = tx.fonte(ctx.fonte("titulo"), 54)
    f2 = tx.fonte(ctx.fonte("texto"), 38)
    w = int(max(f1.getlength(nome), f2.getlength(sub) if sub else 0)) + 80
    h = 150 if sub else 100
    img = Image.new("RGBA", (w + 14, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([14, 0, w + 13, h - 1], 22, fill=tx.hex_rgba(ctx.c("primaria"), 235))
    d.rectangle([0, 0, 13, h - 1], fill=tx.hex_rgba(ctx.c("secundaria")))
    d.text((50, 22), nome, font=f1, fill=(255, 255, 255, 255))
    if sub:
        d.text((50, 88), sub, font=f2, fill=tx.hex_rgba(ctx.c("destaque")))
    m = ctx.estilo["margens"]
    cena.add(CamadaSprite(img, m["esquerda"], 1400, entrada="subir", t0=3.2, t1=min(ctx.dur, 7.2), z=12),
             {"tipo": "nome_cargo", "texto": nome})


def _cartao_numero(txt: str, cfg: dict, ctx) -> Image.Image:
    f = tx.fonte(ctx.fonte("titulo"), int(cfg["tamanho"]))
    w = int(f.getlength(txt)) + 90
    h = int(cfg["tamanho"] * 1.25)
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([0, 0, w - 1, h - 1], 36, fill=(15, 18, 26, 225))
    d.text((w // 2, h // 2), txt, font=f, anchor="mm", fill=tx.hex_rgba(ctx.c("destaque")),
           stroke_width=4, stroke_fill=(0, 0, 0, 255))
    return img


def numeros(cena: Cena, ctx, cfg: dict, ocupado: list) -> list[float]:
    c = cfg["numero"]
    tempos, ultimo = [], -99.0
    _, fy, fh = rosto_saida(ctx)
    yleg = int(cfg["legenda"]["y"])
    yc = int(min(max(fy + fh * 0.95, yleg - 420), yleg - 215))   # abaixo do queixo, acima da legenda
    pedidos = {normalizar(str(el.get("palavra", ""))): el for el, *_ in ctx.elementos("numero")}
    for p in ctx.palavras:
        w = p["w"].strip(".,;:!?…()")
        m = re.fullmatch(r"(R\$)?\d[\d.]*(%)?", w)
        if not m:
            continue
        digitos = re.sub(r"\D", "", w)
        ano = len(digitos) == 4 and 1800 <= int(digitos) <= 2100
        if len(digitos) < 2 and normalizar(w) not in pedidos:
            continue   # "passo 1" não precisa de cartão
        t0 = p["inicio"]
        if t0 - ultimo < float(c["intervalo"]) or any(a <= t0 < b for a, b in ocupado):
            continue
        t1 = min(ctx.dur, t0 + float(c["duracao"]))
        alvo = int(digitos)
        contar = bool(ctx.plano.get("contagem")) and not ano and alvo <= 100000 and w.isdigit()
        cache: dict = {}

        def desenhar(tela, t, q, t0=t0, t1=t1, w=w, alvo=alvo, contar=contar, cache=cache, yc=yc):
            k = (t - t0) / 0.45
            txt = str(int(alvo * suave(min(k, 1.0)))) if contar and k < 1 else w
            if txt not in cache:
                cache[txt] = _cartao_numero(txt, c, ctx)
            img = cache[txt]
            kp = (t - t0) / 0.18
            esc = (0.7 + 0.3 * suave(kp) + 0.06 * math.sin(math.pi * kp)) if kp < 1 else 1.0
            if esc != 1.0:
                img = img.resize((max(1, int(img.width * esc)), max(1, int(img.height * esc))), Image.BILINEAR)
            op = min(1.0, (t1 - t) / 0.2)
            sp = Sprite(img)
            sp.desenhar(tela, W // 2 - sp.w // 2, yc - sp.h // 2, op)

        cena.add(CamadaFuncao(desenhar, t0=t0, t1=t1, z=14),
                 {"tipo": "numero", "texto": w, "saida_inicio": round(t0, 3)})
        tempos.append(t0)
        ultimo = t0
    return tempos


# ------------------------------------------------------------------ ícones

def icone(nome: str, tam: int) -> Image.Image:
    s = tam * 2   # desenha grande e reduz (bordas suaves)
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    lw = s // 12
    if nome in ("check", "x"):
        corf = (46, 175, 90, 255) if nome == "check" else (220, 53, 69, 255)
        d.ellipse([lw, lw, s - lw, s - lw], fill=corf, outline=(255, 255, 255, 255), width=lw // 2)
        if nome == "check":
            d.line([(s * .28, s * .52), (s * .44, s * .68), (s * .73, s * .35)], fill="white", width=lw, joint="curve")
        else:
            d.line([(s * .32, s * .32), (s * .68, s * .68)], fill="white", width=lw)
            d.line([(s * .68, s * .32), (s * .32, s * .68)], fill="white", width=lw)
    elif nome == "alerta":
        d.polygon([(s / 2, s * .06), (s * .96, s * .9), (s * .04, s * .9)], fill=(255, 193, 7, 255),
                  outline=(20, 20, 20, 255))
        d.line([(s / 2, s * .34), (s / 2, s * .64)], fill=(20, 20, 20, 255), width=lw)
        d.ellipse([s / 2 - lw * .7, s * .72, s / 2 + lw * .7, s * .72 + lw * 1.4], fill=(20, 20, 20, 255))
    elif nome == "documento":
        d.rounded_rectangle([s * .2, s * .08, s * .8, s * .92], s // 20, fill="white", outline=(30, 58, 95, 255),
                            width=lw // 2)
        for i in range(5):
            y = s * (.25 + i * .12)
            d.line([(s * .3, y), (s * .7 - (i == 4) * s * .15, y)], fill=(30, 58, 95, 255), width=lw // 2)
    elif nome == "calendario":
        d.rounded_rectangle([s * .1, s * .16, s * .9, s * .9], s // 16, fill="white", outline=(30, 58, 95, 255),
                            width=lw // 2)
        d.rectangle([s * .1, s * .16, s * .9, s * .36], fill=(220, 53, 69, 255))
        for i in range(3):
            for j in range(3):
                x, y = s * (.24 + j * .2), s * (.46 + i * .14)
                d.rectangle([x, y, x + s * .1, y + s * .08], fill=(30, 58, 95, 255))
    elif nome == "dinheiro":
        d.ellipse([lw, lw, s - lw, s - lw], fill=(46, 175, 90, 255), outline=(255, 255, 255, 255), width=lw // 2)
        f = tx.fonte("Inter-Black.otf", int(s * .42))
        d.text((s / 2, s / 2), "R$", font=f, anchor="mm", fill="white")
    elif nome == "igreja":
        cor_i = (255, 255, 255, 255)
        d.polygon([(s * .5, s * .12), (s * .78, s * .42), (s * .22, s * .42)], fill=cor_i)
        d.rectangle([s * .27, s * .42, s * .73, s * .9], fill=cor_i)
        d.rectangle([s * .44, s * .62, s * .56, s * .9], fill=(30, 58, 95, 255))
        d.line([(s * .5, s * .0 + lw), (s * .5, s * .14)], fill=cor_i, width=lw // 2)
        d.line([(s * .43, s * .06), (s * .57, s * .06)], fill=cor_i, width=lw // 2)
        img2 = Image.new("RGBA", (s, s), (0, 0, 0, 0))
        ImageDraw.Draw(img2).ellipse([0, 0, s - 1, s - 1], fill=(30, 58, 95, 255))
        img2.alpha_composite(img)
        img = img2
    else:
        raise ValueError(nome)
    return img.resize((tam, tam), Image.LANCZOS)


ICONES = ("check", "x", "alerta", "documento", "calendario", "dinheiro", "igreja")


def icones(cena: Cena, ctx, cfg: dict, ocupado: list) -> list[float]:
    c = cfg["icone"]
    tam = int(c["tamanho"])
    eventos = [(t0, min(t1, t0 + float(el.get("duracao", c["duracao"]))), el.get("icone", "alerta"))
               for el, t0, t1 in ctx.elementos("icone")]
    if ctx.plano.get("icones_automaticos", True):
        ultimo = -99.0
        for p in ctx.palavras:
            if normalizar(p["w"].strip(".,;:!?")) in ALERTA and p["inicio"] - ultimo > 4:
                eventos.append((p["inicio"], p["inicio"] + float(c["duracao"]), "alerta"))
                ultimo = p["inicio"]
    tempos = []
    for t0, t1, nome in sorted(eventos):
        if nome not in ICONES or any(a <= t0 < b for a, b in ocupado):
            continue
        img = icone(nome, tam)
        fx, fy, fh = rosto_saida(ctx)
        x = int(min(fx + fh * 0.55, W - ctx.estilo["margens"]["direita"] - tam))
        y = int(max(ctx.estilo["margens"]["topo"], fy - fh * 0.75))

        def desenhar(tela, t, q, t0=t0, t1=t1, img=img, x=x, y=y):
            k = (t - t0) / 0.2
            esc = (0.4 + 0.6 * suave(k) + 0.12 * math.sin(math.pi * k)) if k < 1 else \
                1.0 + 0.03 * math.sin((t - t0) * 6)
            im = img.resize((max(1, int(img.width * esc)), max(1, int(img.height * esc))), Image.BILINEAR)
            sp = Sprite(im)
            sp.desenhar(tela, x + tam // 2 - sp.w // 2, y + tam // 2 - sp.h // 2, min(1.0, (t1 - t) / 0.2))

        cena.add(CamadaFuncao(desenhar, t0=t0, t1=t1, z=14),
                 {"tipo": "icone", "icone": nome, "saida_inicio": round(t0, 3), "posicao": [x, y, tam, tam]})
        tempos.append(t0)
    return tempos


# ------------------------------------------------------------------ imagens de apoio

def _imagens_apoio() -> list[Path]:
    if not APOIO.exists():
        return []
    return sorted(p for p in APOIO.iterdir() if p.suffix.lower() in EXT_IMAGEM)


def eventos_imagem(ctx, cfg: dict) -> list[dict]:
    ev = []
    for el, t0, t1 in ctx.elementos("imagem"):
        arq = Path(el["arquivo"])
        if not arq.is_absolute():
            arq = APOIO / arq.name
        if not arq.exists():
            ctx.avisos.append(f"Imagem não encontrada na pasta apoio: {arq.name}")
            continue
        d = float(el.get("duracao", cfg["imagem"]["duracao"]))
        ev.append({"arquivo": arq, "inicio": t0, "fim": min(ctx.dur, t0 + d), "modo": el.get("modo", "dividida")})
    if not ev and ctx.plano.get("imagens_automaticas", True):
        # casa o nome do arquivo com uma palavra dita (ex.: templo.jpg ↔ "templo")
        usadas, modos = set(), ["dividida", "cheia"]
        for arq in _imagens_apoio():
            if arq.stem.lower().startswith(("trilha", "teste_")):
                continue
            tokens = {t for t in re.split(r"[\W_]+", normalizar(arq.stem)) if len(t) > 3}
            for p in ctx.palavras:
                n = normalizar(p["w"].strip(".,;:!?"))
                if n in tokens and p["inicio"] > 2.5 and all(abs(p["inicio"] - e["inicio"]) > 5 for e in ev):
                    d = float(cfg["imagem"]["duracao"])
                    ev.append({"arquivo": arq, "inicio": p["inicio"], "fim": min(ctx.dur, p["inicio"] + d),
                               "modo": modos[len(ev) % 2]})
                    usadas.add(arq)
                    break
    return sorted(ev, key=lambda e: e["inicio"])


def _cobrir(img: Image.Image, w: int, h: int, folga: float = 1.12) -> Image.Image:
    img = img.convert("RGB")
    e = max(w / img.width, h / img.height) * folga
    return img.resize((int(img.width * e) + 1, int(img.height * e) + 1), Image.LANCZOS)


def imagens(cena: Cena, ctx, cfg: dict) -> list[dict]:
    from .compositor import Zoom as Z
    ev = eventos_imagem(ctx, cfg)
    for e in ev:
        t0, t1, modo = e["inicio"], e["fim"], e["modo"]
        if modo == "dividida":
            area = (0, 0, W, H // 2)
        elif modo == "cheia":
            area = (0, 0, W, H)
        else:
            area = (W - ctx.estilo["margens"]["direita"] - 470, ctx.estilo["margens"]["topo"] + 30, 460, 460)
        x0, y0, w, h = area
        foto = Image.open(e["arquivo"]).convert("RGB")
        if modo == "cheia" and foto.width / foto.height > (w / h) * 1.3:
            fundo = _cobrir(foto, w, h, 1.0).crop((0, 0, w, h)).filter(ImageFilter.GaussianBlur(28))
            fundo = Image.eval(fundo, lambda v: int(v * 0.55))
            fw = w - 60
            fg = foto.resize((fw, int(foto.height * fw / foto.width)), Image.LANCZOS)
            tela_img = Image.new("RGB", (w + 120, h), (0, 0, 0))
            tela_img.paste(fundo.resize((w + 120, h)), (0, 0))
            tela_img.paste(fg, (60 + 30, (h - fg.height) // 2))
            grande = np.asarray(tela_img)
        else:
            grande = np.asarray(_cobrir(foto, w, h))
        gh, gw = grande.shape[:2]

        def desenhar(tela, t, q, t0=t0, t1=t1, grande=grande, gh=gh, gw=gw, x0=x0, y0=y0, w=w, h=h, modo=modo):
            k = (t - t0) / max(t1 - t0, 0.01)
            ox = int((gw - w) * (0.15 + 0.7 * k))        # movimento lento (pan)
            oy = int((gh - h) * 0.5)
            rec = grande[oy:oy + h, ox:ox + w]
            op = min(1.0, (t - t0) / 0.15, (t1 - t) / 0.15)
            if modo == "janela":
                kp = (t - t0) / 0.2
                if kp < 1:
                    op = min(op, suave(kp))
                tela[y0 - 8:y0 + h + 8, x0 - 8:x0 + w + 8] = (
                    tela[y0 - 8:y0 + h + 8, x0 - 8:x0 + w + 8] * (1 - op) + 255 * op).astype(np.uint8)
            reg = tela[y0:y0 + h, x0:x0 + w]
            reg[:] = (reg * (1 - op) + rec * op).astype(np.uint8) if op < 1 else rec
            if modo == "dividida":
                tela[H // 2 - 4:H // 2 + 4, :] = tx.hex_rgba(ctx.c("destaque"))[:3]

        cena.add(CamadaFuncao(desenhar, t0=t0, t1=t1, z=6),
                 {"tipo": "imagem_apoio", "arquivo": e["arquivo"].name, "modo": modo,
                  "saida_inicio": round(t0, 3), "saida_fim": round(t1, 3)})
        if modo == "dividida":   # você continua na metade de baixo
            zr = Z(1.0, ctx.centro_rosto(0.06), [], 0.2)
            cam = CamadaVideo(0, H // 2 + 4, W, H // 2 - 4, zr, t0=t0, t1=t1, z=5)
            from .modelos import zoom_rosto
            zr.base = zoom_rosto(ctx, W, H // 2, 0.42)
            cena.add(cam)
    return ev


# ======================================================================= som

def _tom_whoosh(sr: int, dur: float = 0.38) -> np.ndarray:
    n = int(sr * dur)
    rng = np.random.default_rng(7)
    ruido = rng.standard_normal(n).astype(np.float32)
    t = np.linspace(0, 1, n, dtype=np.float32)
    # filtro passa-baixa variável (varredura) por média móvel de janela decrescente
    saida = np.zeros(n, np.float32)
    acc = 0.0
    for i in range(n):
        a = 0.02 + 0.5 * math.sin(math.pi * t[i]) ** 2
        acc += a * (ruido[i] - acc)
        saida[i] = acc
    env = np.clip(np.sin(np.pi * t), 0, 1) ** 1.5
    s = saida * env
    return s / (np.abs(s).max() + 1e-9)


def _tom_pop(sr: int, dur: float = 0.09) -> np.ndarray:
    n = int(sr * dur)
    t = np.arange(n, dtype=np.float32) / sr
    f = 900 * np.exp(-t * 28) + 260
    fase = 2 * np.pi * np.cumsum(f) / sr
    s = np.sin(fase) * np.exp(-t * 38)
    return (s / (np.abs(s).max() + 1e-9)).astype(np.float32)


def _ler_estereo(caminho: Path, sr: int = 48000) -> np.ndarray:
    proc = rodar(ffmpeg_args("-i", str(caminho), "-vn", "-ac", "2", "-ar", str(sr), "-f", "f32le", "-"))
    return np.frombuffer(proc.stdout, dtype=np.float32).reshape(-1, 2).copy()


def mixar_audio(ctx, cfg: dict, whoosh: list[float], pops: list[float], musica: bool) -> Path | None:
    """Gera o áudio final: voz (já normalizada) + efeitos + música opcional abaixada sob a voz."""
    trilhas = sorted(p for p in APOIO.glob("trilha*") if p.suffix.lower() in (".mp3", ".wav", ".m4a", ".aac", ".ogg")) \
        if APOIO.exists() else []
    usar_musica = musica and bool(trilhas)
    if musica and not trilhas:
        ctx.avisos.append("Música de fundo pedida, mas não há arquivo 'trilha.*' na pasta apoio.")
    if not whoosh and not pops and not usar_musica:
        return None
    sr = 48000
    voz = _ler_estereo(ctx.montagem, sr)
    n = len(voz)
    extra = np.zeros((n, 2), np.float32)
    sons = cfg["sons"]
    if whoosh:
        wv = _tom_whoosh(sr) * 10 ** (float(sons["whoosh_db"]) / 20)
        for t in whoosh:
            i = max(0, int((t - 0.19) * sr))
            j = min(n, i + len(wv))
            if j > i:
                extra[i:j, 0] += wv[:j - i]
                extra[i:j, 1] += wv[:j - i] * 0.9
    if pops:
        pv = _tom_pop(sr) * 10 ** (float(sons["pop_db"]) / 20)
        for t in pops:
            i = int(t * sr)
            j = min(n, i + len(pv))
            if j > i:
                extra[i:j] += pv[:j - i, None]
    if usar_musica:
        mus = _ler_estereo(trilhas[0], sr)
        if len(mus):
            reps = int(np.ceil(n / len(mus)))
            mus = np.tile(mus, (reps, 1))[:n]
            # abaixa a música enquanto há voz (envelope da voz em janelas de 50 ms)
            janela = int(0.05 * sr)
            energia = np.sqrt(np.convolve((voz[:, 0] ** 2), np.ones(janela) / janela, mode="same"))
            ativo = (energia > 0.02).astype(np.float32)
            ativo = np.convolve(ativo, np.ones(int(0.3 * sr)) / int(0.3 * sr), mode="same")
            mcfg = cfg["musica"]
            ganho = 10 ** (float(mcfg["volume_db"]) / 20) * (10 ** (float(mcfg["abaixar_db"]) / 20)) ** np.clip(ativo, 0, 1)
            fade = np.ones(n, np.float32)
            nf = min(sr, n // 4)
            fade[:nf] = np.linspace(0, 1, nf)
            fade[-nf:] = np.linspace(1, 0, nf)
            extra += mus * (ganho * fade)[:, None]
    mix = np.clip(np.nan_to_num(voz + extra), -0.98, 0.98)
    destino = ctx.pasta / ".tmp" / f"audio_dinamico_{abs(hash((tuple(whoosh), tuple(pops), usar_musica, n))) % 10**10}.wav"
    destino.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(destino), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes((mix * 32767).astype("<i2").tobytes())
    return destino


# ======================================================================= aplicação

def turbinar(cena: Cena, ctx, completo: bool = False) -> dict:
    """Aplica o pacote numa cena. completo=True só no modelo 'dinamico' (layout livre)."""
    cfg = config(ctx)
    info: dict = {}
    whoosh: list[float] = []
    pops: list[float] = []
    divididas: list = []
    if completo:
        g = gancho(cena, ctx, cfg)
        if g:
            whoosh.append(0.02)
        ocupado = [(0.0, g[1])] if g else []
        ev = imagens(cena, ctx, cfg)
        whoosh += [e["inicio"] for e in ev]
        ocupado += [(e["inicio"], e["fim"]) for e in ev]
        pops += numeros(cena, ctx, cfg, ocupado)
        pops += icones(cena, ctx, cfg, ocupado + [(t, t + 1.6) for t in pops])
        nome_cargo(cena, ctx)
        divididas = [(e["inicio"], e["fim"]) for e in ev if e["modo"] == "dividida"]
    aplicar_ritmo(cena, ctx, cfg)
    if cfg.get("realce"):
        realce(cena)
    barra_progresso(cena, ctx, cfg)
    if cfg.get("flash"):
        whoosh += flash_trechos(cena, ctx)
    if completo:
        def y_legenda(t):
            return H // 2 + 20 if any(a <= t < b for a, b in divididas) else int(cfg["legenda"]["y"])

        cena.add(CamadaLegendaDinamica(ctx, cfg, y_legenda, z=16))
    if ctx.plano.get("efeitos_sonoros", True) or ctx.plano.get("musica"):
        if not ctx.plano.get("efeitos_sonoros", True):
            whoosh, pops = [], []
        info["audio"] = mixar_audio(ctx, cfg, whoosh, pops, bool(ctx.plano.get("musica")))
    return info
