"""Modelos de apresentação. Cada função recebe o Contexto da versão e devolve uma Cena.

Os textos em tela vêm do plano (elementos) e as legendas, das palavras da
transcrição remapeadas para a saída. Nada aqui inventa fala.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from fractions import Fraction
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from . import texto as tx
from .compositor import (Cena, CamadaVideo, CamadaSprite, CamadaFuncao, CamadaFundo, Sprite,
                         Zoom, Camada, suave)
from .estilo import cor
from .plano import blocos_legenda, tempo_elemento
from .util import LARGURA as W, ALTURA as H, ErroEditor

AMPLIACAO_MAX = 1.5   # acima disso a aproximação perde nitidez visível


@dataclass
class Contexto:
    plano: dict
    estilo: dict
    transc: dict
    pecas: list
    palavras: list
    dur: float
    fps: str
    rosto: dict            # centro/altura do rosto em coordenadas da montagem (0–1)
    res: tuple             # resolução da montagem
    montagem: Path | None
    pasta: Path
    avisos: list = field(default_factory=list)
    _audio: np.ndarray | None = None

    @property
    def n_quadros(self) -> int:
        return int(round(self.dur * Fraction(self.fps)))

    def elementos(self, *tipos) -> list[tuple[dict, float, float]]:
        r = []
        for el in self.plano.get("elementos", []):
            if el.get("tipo") in tipos:
                tt = tempo_elemento(el, self.pecas, self.transc, self.dur)
                if tt is None:
                    self.avisos.append(f"Elemento '{el.get('texto', el.get('tipo'))}' ficou fora dos "
                                       "trechos usados e foi omitido.")
                    continue
                r.append((el, tt[0], tt[1]))
        return sorted(r, key=lambda x: x[1])

    def c(self, nome: str) -> str:
        return cor(self.estilo, nome)

    def fonte(self, papel: str) -> str:
        return tx.nome_fonte(self.estilo, papel)

    def zoom_maximo(self, w_dest: int, h_dest: int) -> float:
        """Maior zoom que mantém a ampliação ≤ AMPLIACAO_MAX para essa região."""
        Wm, Hm = self.res
        a = w_dest / h_dest
        cw = Hm * a if Wm / Hm > a else Wm
        return max(1.0, AMPLIACAO_MAX * cw / w_dest)

    def centro_rosto(self, dy: float = 0.0) -> tuple[float, float]:
        cx, cy = self.rosto["centro"]
        return (cx, cy + dy)

    def audio(self) -> np.ndarray:
        if self._audio is None:
            from .midia import ler_audio
            self._audio = ler_audio(self.montagem, 48000)
        return self._audio


# ======================================================================= peças comuns

class CamadaLegenda(Camada):
    """Legendas palavra a palavra, só com o que foi efetivamente dito."""

    def __init__(self, ctx: Contexto, y_centro: int | None = None, largura: int = 860,
                 ocultar: list[tuple] | None = None, x_centro: int | None = None,
                 sobre_claro: bool = False, **kw):
        super().__init__(**kw)
        e = dict(ctx.estilo["legenda"])
        if sobre_claro:   # fundo claro: texto escuro, sem contorno
            e.update({"cor": ctx.c("texto_escuro"), "contorno": 0, "sombra": False,
                      "destaque": ctx.c("primaria")})
        self.e, self.ctx = e, ctx
        self.blocos = blocos_legenda(ctx.palavras, int(e["max_caracteres"]), int(e["max_linhas"]), ocultar)
        m = ctx.estilo["margens"]
        self.x_centro = x_centro or (m["esquerda"] + (W - m["direita"])) // 2 + 10
        self.y_centro = y_centro if y_centro is not None else int(e.get("y") or 1290)
        self.largura = min(largura, W - m["esquerda"] - m["direita"])
        self.cache: dict = {}
        self.bloco_cache = -1

    def _sprite(self, i: int, j: int | None) -> Sprite:
        if i != self.bloco_cache:
            self.cache.clear()
            self.bloco_cache = i
        if j not in self.cache:
            e = self.e
            txt = " ".join(p["w"] for p in self.blocos[i]["palavras"])
            if e.get("maiusculas"):
                txt = txt.upper()
            img = tx.bloco_texto(
                txt, self.ctx.fonte(e.get("fonte", "legenda")), int(e["tamanho"]), self.largura,
                cor=e["cor"], max_linhas=int(e["max_linhas"]) + 1, contorno=int(e.get("contorno", 0)),
                sombra=bool(e.get("sombra")), fundo=e["cor_caixa"] if e.get("caixa") else None,
                destaque_idx=j, cor_destaque=self.ctx.c(e.get("destaque", "destaque")),
                minimo=max(34, int(int(e["tamanho"]) * 0.75)), margem=(28, 14))
            self.cache[j] = Sprite(img)
        return self.cache[j]

    def ativa(self, t):
        return bool(self.blocos)

    def desenhar(self, tela, t, quadro):
        for i, b in enumerate(self.blocos):
            if b["inicio"] <= t < b["fim"]:
                j = None
                if self.e.get("realce_palavra"):
                    for k, p in enumerate(b["palavras"]):
                        if p["inicio"] <= t:
                            j = k
                sp = self._sprite(i, j)
                sp.desenhar(tela, self.x_centro - sp.w // 2, self.y_centro - sp.h // 2)
                return


def letreiro(cena: Cena, ctx: Contexto, textov: str, t0: float, t1: float, y: int | None = None,
             tamanho: int | None = None, registro: dict | None = None) -> None:
    e = ctx.estilo["letreiro"]
    img = tx.bloco_texto(textov, ctx.fonte("titulo"), int(tamanho or e["tamanho"]), int(e["largura"]),
                         cor=e["cor"], fundo=ctx.c(e["fundo"]), max_linhas=3, margem=(40, 26),
                         minimo=48)
    m = ctx.estilo["margens"]
    x = (m["esquerda"] + W - m["direita"]) // 2 - img.width // 2 + 10
    yy = int(y if y is not None else e["y"])
    cena.add(CamadaSprite(img, x, yy, entrada="pop", t0=t0, t1=t1, z=5),
             {"tipo": "letreiro", "texto": textov, "posicao": [x, yy, img.width, img.height],
              **(registro or {})})


def letreiro_inicial(cena: Cena, ctx: Contexto, y: int | None = None) -> None:
    txt = ctx.plano.get("letreiro_inicial")
    if txt:
        d = float(ctx.estilo["letreiro"]["duracao"])
        letreiro(cena, ctx, txt, 0.0, min(d, ctx.dur), y)
    for el, t0, t1 in ctx.elementos("letreiro"):
        letreiro(cena, ctx, el["texto"], t0, t1, el.get("y", y), el.get("tamanho"))


def eventos_zoom(ctx: Contexto, w: int, h: int) -> list[dict]:
    zmax = ctx.zoom_maximo(w, h)
    ev = []
    for el, t0, t1 in ctx.elementos("zoom"):
        z = float(el.get("zoom", ctx.estilo["ritmo"]["zoom"]))
        if z > zmax:
            ctx.avisos.append(f"Aproximação {z:.2f}× limitada a {zmax:.2f}× para manter a nitidez.")
            z = zmax
        ev.append({"inicio": t0, "fim": t1, "zoom": z, "centro": ctx.centro_rosto(0.02),
                   "corte_seco": el.get("corte_seco", True)})
    return ev


def zoom_rosto(ctx: Contexto, w: int, h: int, altura_alvo: float) -> float:
    """Zoom para o rosto ocupar 'altura_alvo' da região, respeitando a nitidez."""
    Wm, Hm = ctx.res
    a = w / h
    ch = Hm if Wm / Hm > a else Wm / a
    rosto_px = ctx.rosto["altura_rosto"] * Hm
    z = (altura_alvo * ch) / max(rosto_px, 1)
    return float(min(max(z, 1.0), ctx.zoom_maximo(w, h)))


def video_cheio(cena: Cena, ctx: Contexto, zoom_eventos: bool = True) -> CamadaVideo:
    z = Zoom(float(ctx.estilo["enquadramento"]["zoom_base"]), ctx.centro_rosto(0.12),
             eventos_zoom(ctx, W, H) if zoom_eventos else [], float(ctx.estilo["ritmo"]["transicao_zoom"]))
    cam = CamadaVideo(0, 0, W, H, z)
    cena.add(cam)
    for ev in z.eventos:
        cena.registro.append({"tipo": "aproximacao", "zoom": round(ev["zoom"], 2),
                              "saida_inicio": round(ev["inicio"], 3), "saida_fim": round(ev["fim"], 3)})
    return cam


# ======================================================================= modelos

def fala_direta(ctx: Contexto) -> Cena:
    cena = Cena()
    video_cheio(cena, ctx)
    letreiro_inicial(cena, ctx)
    cena.add(CamadaLegenda(ctx, z=8))
    return cena


def dinamico(ctx: Contexto) -> Cena:
    """Base do estilo viral: vídeo cheio + letreiros pedidos; o resto vem de dinamico.turbinar."""
    cena = Cena()
    video_cheio(cena, ctx)
    for el, t0, t1 in ctx.elementos("letreiro"):
        letreiro(cena, ctx, el["texto"], t0, t1, el.get("y"), el.get("tamanho"))
    return cena


def lofi(ctx: Contexto) -> Cena:
    cena = Cena()
    video_cheio(cena, ctx, zoom_eventos=False)
    letreiro_inicial(cena, ctx)
    cena.add(CamadaLegenda(ctx, z=8))
    return cena


def caixinha(ctx: Contexto) -> Cena:
    cena = Cena()
    video_cheio(cena, ctx)
    e = ctx.estilo["cartao"]
    pergunta = ctx.plano.get("pergunta")
    if not pergunta:
        raise ErroEditor("O modelo caixinha precisa de \"pergunta\" no plano.")
    rotulo = ctx.plano.get("rotulo_pergunta", e.get("rotulo", "PERGUNTA EDITORIAL"))
    d = min(float(e.get("duracao_destaque", 3.2)), ctx.dur)

    def cartao(escala: float) -> Image.Image:
        larg = int(820 * escala)
        corpo = tx.bloco_texto(pergunta, ctx.fonte("titulo"), int(int(e["tamanho"]) * escala), larg - 80,
                               cor=ctx.c("texto_escuro"), max_linhas=4, minimo=int(40 * escala))
        rot = tx.bloco_texto(rotulo, ctx.fonte("texto"), int(30 * escala), larg - 80,
                             cor=ctx.c("primaria"), minimo=22)
        hh = rot.height + corpo.height + int(70 * escala)
        img = tx.retangulo(larg, hh, ctx.c("cartao"), raio=int(36 * escala))
        faixa = tx.retangulo(larg, int(14 * escala), ctx.c("secundaria"), raio=0)
        img.alpha_composite(faixa, (0, 0))
        img.alpha_composite(rot, ((larg - rot.width) // 2, int(26 * escala)))
        img.alpha_composite(corpo, ((larg - corpo.width) // 2, int(26 * escala) + rot.height + int(14 * escala)))
        return img

    grande, pequeno = cartao(1.0), cartao(0.68)
    escurecer = np.zeros((H, W, 4), np.uint8)
    escurecer[..., 3] = 90
    cena.add(CamadaSprite(Sprite(escurecer), 0, 0, entrada="fade", t0=0, t1=d, z=3))
    m = ctx.estilo["margens"]
    cx = (m["esquerda"] + W - m["direita"]) // 2 + 10
    # cartão grande abaixo do rosto e acima da legenda (não cobre o rosto)
    rosto_base = int((ctx.rosto["centro"][1] + ctx.rosto["altura_rosto"] * 0.6) * H)
    leg_topo = int(ctx.estilo["legenda"].get("y") or 1290) - 80
    yg = max(rosto_base + 20, min(leg_topo - grande.height, 980))
    if yg + grande.height > leg_topo:
        yg = max(m["topo"], leg_topo - grande.height)
    cena.add(CamadaSprite(grande, cx - grande.width // 2, yg, entrada="pop", t0=0, t1=d, z=6),
             {"tipo": "cartao_pergunta", "texto": pergunta, "rotulo": rotulo,
              "origem": ctx.plano.get("origem_pergunta", "editorial"),
              "posicao": [cx - grande.width // 2, yg, grande.width, grande.height]})
    cena.add(CamadaSprite(pequeno, cx - pequeno.width // 2, m["topo"], entrada="fade", t0=d, z=6),
             {"tipo": "cartao_pergunta_topo", "texto": pergunta,
              "posicao": [cx - pequeno.width // 2, m["topo"], pequeno.width, pequeno.height]})
    for el, t0, t1 in ctx.elementos("letreiro"):
        letreiro(cena, ctx, el["texto"], t0, t1, el.get("y"))
    cena.add(CamadaLegenda(ctx, z=8))
    return cena


# ---------------------------------------------------------------- tela dividida

def _painel_itens(cena: Cena, ctx: Contexto, area: tuple, titulo: str | None, tipo: str,
                  teste: bool = False) -> int | None:
    """Painel com itens revelados um a um, no instante em que são falados."""
    x0, y0, x1, y1 = area
    e = ctx.estilo["painel"]
    corp = ctx.c("texto_escuro")
    y = y0
    if titulo:
        img = tx.bloco_texto(titulo, ctx.fonte("titulo"), int(e["tamanho_titulo"]), x1 - x0, cor=corp,
                             max_linhas=2, alinhamento="esquerda", minimo=40)
        cena.add(CamadaSprite(img, x0 - 8, y, entrada="fade", t0=0, z=4),
                 {"tipo": "titulo_painel", "texto": titulo, "posicao": [x0, y, img.width, img.height]})
        y += img.height + 18
    itens = ctx.elementos("item")
    if not itens:
        return None
    if teste and tipo in ("grafico", "comparacao"):
        return 1
    if tipo == "grafico":
        _grafico(cena, ctx, (x0, y, x1, y1), itens)
        return
    if tipo == "comparacao":
        _comparacao(cena, ctx, (x0, y, x1, y1), itens)
        return
    disponivel = y1 - y
    espaco = int(e.get("espaco", 30))
    minimo = int(e.get("minimo_item", 52))       # menor corpo legível no celular (1080 px)
    larg = lambda t: x1 - x0 - (int(t * 0.95) + 26)

    def medir(lista, tam):
        imgs = [tx.bloco_texto(el["texto"], ctx.fonte("texto"), tam, larg(tam), cor=corp, max_linhas=3,
                               alinhamento="esquerda", minimo=minimo) for el, _, _ in lista]
        return imgs, sum(i.height for i in imgs) + espaco * (len(imgs) - 1)

    # 1) tudo numa página: tamanho configurado, reduzindo só até o mínimo legível
    tam = int(e["tamanho_item"])
    imgs, total = medir(itens, tam)
    while total > disponivel and tam > minimo:
        tam = max(minimo, int(tam * 0.92))
        imgs, total = medir(itens, tam)
    if total <= disponivel:
        while tam < int(e.get("tamanho_max_item", tam)):
            prova, tot2 = medir(itens, tam + 4)
            if tot2 > disponivel * 0.85:
                break
            tam, imgs, total = tam + 4, prova, tot2
        paginas = [(itens, imgs, total)]
    else:
        # 2) não cabe legível: pagina (a página troca quando o próximo item é falado)
        tam = int(e["tamanho_item"])
        while True:
            paginas, atual = [], []
            for it in itens:
                prova = atual + [it]
                if atual and medir(prova, tam)[1] > disponivel:
                    paginas.append(atual)
                    atual = [it]
                else:
                    atual = prova
            paginas.append(atual)
            if all(medir(pg, tam)[1] <= disponivel for pg in paginas) or tam <= minimo:
                break
            tam = max(minimo, int(tam * 0.92))
        paginas = [(pg, *medir(pg, tam)) for pg in paginas]
    if teste:
        return len(paginas)
    if any(tot > disponivel for _, _, tot in paginas):
        ctx.avisos.append("Um item do painel não cabe legível nem sozinho: encurte o texto.")
    if len(paginas) > 1:
        ctx.avisos.append(f"Painel paginado em {len(paginas)} telas para manter a fonte legível ({tam}px).")
    marcador_tam = int(tam * 0.95)
    k = 0
    for p_idx, (lista, imgs_pg, total_pg) in enumerate(paginas):
        ini_pg = 0.0 if p_idx == 0 else lista[0][1]
        fim_pg = paginas[p_idx + 1][0][0][1] if p_idx + 1 < len(paginas) else 1e9
        yy = y + max(0, (disponivel - total_pg) // 3)
        for (el, t0, t1), img in zip(lista, imgs_pg):
            if tipo == "checklist":
                vazio = tx.caixa_selecao(marcador_tam, ctx.c("primaria"), False, ctx.c("secundaria"))
                cheio = tx.caixa_selecao(marcador_tam, ctx.c("primaria"), True, ctx.c("secundaria"))
                if t0 > ini_pg:
                    cena.add(CamadaSprite(vazio, x0, yy + 6, entrada="fade", t0=ini_pg, t1=t0, z=4))
                cena.add(CamadaSprite(cheio, x0, yy + 6, entrada="pop", t0=t0, t1=fim_pg, z=4))
            else:
                num = tx.bloco_texto(str(k + 1), ctx.fonte("titulo"), marcador_tam, marcador_tam * 2,
                                     cor="#FFFFFF", fundo=ctx.c("primaria"), margem=(16, 2), raio=16, minimo=30)
                cena.add(CamadaSprite(num, x0, yy, entrada="pop", t0=t0, t1=fim_pg, z=4))
            tx_x = x0 + marcador_tam + 26
            cena.add(CamadaSprite(img, tx_x - 8, yy, entrada="subir", dur=0.3, t0=t0, t1=fim_pg, z=4),
                     {"tipo": "item", "texto": el["texto"], "pagina": p_idx + 1, "tamanho_fonte": tam,
                      "posicao": [tx_x, yy, img.width, img.height]})
            yy += img.height + espaco
            k += 1
    return tam


def _comparacao(cena, ctx, area, itens):
    x0, y0, x1, y1 = area
    e = ctx.estilo["painel"]
    meio = (x0 + x1) // 2
    cols = {"a": [], "b": []}
    for it in itens:
        cols["b" if it[0].get("coluna") == "b" else "a"].append(it)
    cabec = ctx.plano.get("painel", {}).get("colunas", ["", ""])
    for idx, (lado, xs) in enumerate((("a", x0), ("b", meio + 12))):
        y = y0
        if cabec[idx]:
            img = tx.bloco_texto(cabec[idx], ctx.fonte("titulo"), int(e["tamanho_item"]), meio - x0 - 20,
                                 cor="#FFFFFF", fundo=ctx.c("primaria" if idx == 0 else "secundaria"),
                                 margem=(20, 10), raio=18, minimo=34)
            cena.add(CamadaSprite(img, xs, y, t0=0, z=4))
            y += img.height + 20
        for el, t0, t1 in cols[lado]:
            img = tx.bloco_texto(el["texto"], ctx.fonte("texto"), int(e["tamanho_item"] * 0.9), meio - x0 - 30,
                                 cor=ctx.c("texto_escuro"), max_linhas=3, alinhamento="esquerda", minimo=34)
            cena.add(CamadaSprite(img, xs - 8, y, entrada="subir", t0=t0, z=4),
                     {"tipo": "item", "coluna": lado, "texto": el["texto"], "posicao": [xs, y, img.width, img.height]})
            y += img.height + 16
    linha = tx.retangulo(4, y1 - y0, ctx.c("primaria"), raio=2)
    cena.add(CamadaSprite(linha, meio, y0, t0=0, z=4))


def _grafico(cena, ctx, area, itens):
    """Barras só com valores ditos na gravação (o validador confere os números)."""
    x0, y0, x1, y1 = area
    e = ctx.estilo["painel"]
    vals = [float(str(el.get("valor", 0)).replace(",", ".")) for el, _, _ in itens]
    vmax = max(vals) or 1
    alt_barra = min(110, (y1 - y0) // max(1, len(itens)) - 30)
    y = y0 + 10
    for (el, t0, t1), v in zip(itens, vals):
        rot = tx.bloco_texto(f"{el['texto']}", ctx.fonte("texto"), int(e["tamanho_item"] * 0.8), x1 - x0,
                             cor=ctx.c("texto_escuro"), alinhamento="esquerda", minimo=32)
        cena.add(CamadaSprite(rot, x0 - 8, y, t0=t0, z=4), {"tipo": "item", "texto": el["texto"]})
        y += rot.height
        larg = int((x1 - x0 - 180) * v / vmax)
        barra = tx.retangulo(max(larg, 12), alt_barra // 2, ctx.c("primaria"), raio=12)
        val = tx.bloco_texto(el.get("rotulo_valor", f"{v:g}"), ctx.fonte("titulo"), int(e["tamanho_item"] * 0.8),
                             200, cor=ctx.c("texto_escuro"), minimo=30)

        def cresce(tela, t, q, barra=Sprite(barra), x=x0, yy=y, t0=t0):
            barra.desenhar(tela, x, yy, revelar=suave((t - t0) / 0.6))
        cena.add(CamadaFuncao(cresce, t0=t0, z=4))
        cena.add(CamadaSprite(val, x0 + larg + 16, y - 6, t0=t0 + 0.5, z=4))
        y += alt_barra // 2 + 30


def tela_dividida(ctx: Contexto) -> Cena:
    var = ctx.plano.get("variante") or "rosto_cima"
    painel = ctx.plano.get("painel", {})
    tipo = painel.get("tipo", "checklist")
    cena = Cena(cor_fundo=ctx.c(ctx.estilo["painel"].get("fundo", "painel")))
    m = ctx.estilo["margens"]

    def area_para(hv):
        if var == "rosto_cima":
            return (m["esquerda"], hv + 50, W - m["direita"], H - m["base"])
        return (m["esquerda"], m["topo"], W - m["direita"], H - hv - 40)

    # o rosto cede altura (até 780 px) antes de a fonte do painel diminuir
    # o rosto cede altura (até 780 px) para o painel precisar do menor número de telas
    # com a fonte legível; empate → rosto maior
    melhor = None
    for cand in (960, 900, 840, 780):
        n = _painel_itens(Cena(), ctx, area_para(cand), painel.get("titulo"), tipo, teste=True) or 1
        if melhor is None or n < melhor[0]:
            melhor = (n, cand)
        if n == 1:
            break
    hv = melhor[1]
    yv = 0 if var == "rosto_cima" else H - hv
    z = zoom_rosto(ctx, W, hv, 0.42)
    ev = eventos_zoom(ctx, W, hv)
    for e in ev:
        e["zoom"] = min(z * 1.18, ctx.zoom_maximo(W, hv))
    cena.add(CamadaVideo(0, yv, W, hv, Zoom(z, ctx.centro_rosto(0.06), ev)))
    faixa = tx.retangulo(W, 8, ctx.c("secundaria"), raio=0)
    cena.add(CamadaSprite(faixa, 0, hv - 4 if var == "rosto_cima" else yv - 4, t0=0, entrada=None, z=3))
    area = area_para(hv)
    y_leg = hv - 120 if var == "rosto_cima" else H - hv + 130
    _painel_itens(cena, ctx, area, painel.get("titulo"), tipo)
    leg = ctx.estilo["legenda"]
    cena.add(CamadaLegenda(ctx, y_centro=int(leg.get("y") or y_leg), z=8))
    cena.registro.append({"tipo": "layout", "variante": var, "rosto": [0, yv, W, hv],
                          "painel": list(area), "legenda_y": y_leg})
    return cena


def duplicada(ctx: Contexto) -> Cena:
    """Mesmo instante em dois recortes sincronizados (aberto + close), uma só voz."""
    cena = Cena()
    hv = H // 2
    var = ctx.plano.get("variante") or "aberto_cima"
    z_close = zoom_rosto(ctx, W, hv, 0.62)
    z_aberto = 1.0
    cima, baixo = (z_aberto, z_close) if var == "aberto_cima" else (z_close, z_aberto)
    cena.add(CamadaVideo(0, 0, W, hv, Zoom(cima, ctx.centro_rosto(0.10 if cima == z_aberto else 0.03))))
    cena.add(CamadaVideo(0, hv, W, hv, Zoom(baixo, ctx.centro_rosto(0.10 if baixo == z_aberto else 0.03))))
    cena.add(CamadaSprite(tx.retangulo(W, 8, ctx.c("secundaria"), raio=0), 0, hv - 4, entrada=None, t0=0, z=3))
    cena.registro.append({"tipo": "layout", "variante": var, "zoom_aberto": z_aberto,
                          "zoom_close": round(z_close, 2), "regioes": [[0, 0, W, hv], [0, hv, W, hv]]})
    letreiro_inicial(cena, ctx)
    leg = ctx.estilo["legenda"]
    cena.add(CamadaLegenda(ctx, y_centro=int(leg.get("y") or hv + 150), z=8))
    return cena


# ---------------------------------------------------------------- miniaula

def _cartao_cheio(ctx: Contexto, numero: str | None, titulo: str, sub: str | None, total: int | None) -> np.ndarray:
    fundo = tx.gradiente(W, H, ctx.c("primaria"), ctx.c("fundo"))
    img = Image.fromarray(fundo).convert("RGBA")
    e = ctx.estilo["cartao"]
    m = ctx.estilo["margens"]
    larg = W - m["esquerda"] - m["direita"]
    y = 560
    if numero:
        n = tx.bloco_texto(numero, ctx.fonte("titulo"), 70, larg, cor=ctx.c("primaria"),
                           fundo=ctx.c("secundaria"), margem=(30, 10), raio=20)
        img.alpha_composite(n, (m["esquerda"], y))
        y += n.height + 40
    t = tx.bloco_texto(titulo, ctx.fonte("titulo"), int(e["tamanho"]), larg, cor="#FFFFFF", max_linhas=4,
                       alinhamento="esquerda", minimo=52)
    img.alpha_composite(t, (m["esquerda"] - 8, y))
    y += t.height + 30
    if sub:
        s = tx.bloco_texto(sub, ctx.fonte("texto"), 50, larg, cor=ctx.c("destaque"), max_linhas=3,
                           alinhamento="esquerda", minimo=38)
        img.alpha_composite(s, (m["esquerda"] - 8, y))
    return np.asarray(img.convert("RGB")).copy()


def miniaula(ctx: Contexto) -> Cena:
    cena = Cena()
    video_cheio(cena, ctx)
    cartoes = ctx.elementos("cartao", "etapa")
    janelas = []
    total = len([c for c in cartoes if c[0].get("tipo") == "etapa"])
    k = 0
    for el, t0, t1 in cartoes:
        num = None
        if el.get("tipo") == "etapa":
            k += 1
            num = el.get("rotulo", f"ETAPA {k}" + (f" DE {total}" if total else ""))
        img = _cartao_cheio(ctx, num, el["texto"], el.get("subtexto"), total)
        cena.add(CamadaFundo(img, t0=t0, t1=t1, z=4),
                 {"tipo": el["tipo"], "texto": el["texto"], "rotulo": num, "posicao": "tela_cheia"})
        janelas.append((t0, t1))
    letreiro_inicial(cena, ctx)
    cena.add(CamadaLegenda(ctx, ocultar=janelas, z=8))
    return cena


# ---------------------------------------------------------------- audiograma

def _bandas_audio(ctx: Contexto, n_barras: int) -> np.ndarray:
    a = ctx.audio()
    fr = float(Fraction(ctx.fps))
    n = ctx.n_quadros
    jan = 2048
    pad = np.concatenate([np.zeros(jan), a, np.zeros(jan)])
    freqs = np.fft.rfftfreq(jan, 1 / 48000)
    limites = np.geomspace(90, 7000, n_barras + 1)
    idx = [np.where((freqs >= limites[i]) & (freqs < limites[i + 1]))[0] for i in range(n_barras)]
    hann = np.hanning(jan)
    saida = np.zeros((n, n_barras), np.float32)
    for i in range(n):
        c = int(i / fr * 48000) + jan
        bloco = pad[c - jan // 2:c + jan // 2] * hann
        mag = np.abs(np.fft.rfft(bloco))
        saida[i] = [mag[ix].mean() if len(ix) else 0 for ix in idx]
    saida = np.log1p(saida * 4)
    ref = np.percentile(saida, 98) or 1
    saida = np.clip(saida / ref, 0, 1)
    # ataque rápido, queda suave
    for i in range(1, n):
        saida[i] = np.maximum(saida[i], saida[i - 1] * 0.82)
    return saida


def _onda(ctx: Contexto, area: tuple, estilo_onda: str):
    x0, y0, x1, y1 = area
    e = ctx.estilo["onda"]
    nb = int(e.get("barras", 48))
    cor_onda = tx.hex_rgba(ctx.c(e.get("cor", "destaque")))[:3]
    fr = float(Fraction(ctx.fps))
    if estilo_onda == "linha":
        a = ctx.audio()

        def desenhar(tela, t, q):
            c = int(t * 48000)
            seg = a[max(0, c - 2400):c + 2400]
            if len(seg) < 10:
                return
            img = Image.new("RGBA", (x1 - x0, y1 - y0), (0, 0, 0, 0))
            d = ImageDraw.Draw(img)
            xs = np.linspace(0, x1 - x0 - 1, 400)
            amostras = seg[np.linspace(0, len(seg) - 1, 400).astype(int)]
            ganho = (y1 - y0) / 2 / max(0.05, float(np.abs(a).max()) * 0.8)
            ys = (y1 - y0) / 2 - amostras * ganho
            d.line(list(zip(xs, ys)), fill=cor_onda + (255,), width=6, joint="curve")
            Sprite(img).desenhar(tela, x0, y0)
        return desenhar

    bandas = _bandas_audio(ctx, nb)
    passo = (x1 - x0) / nb
    larg = max(4, int(passo * 0.62))
    meio = (y0 + y1) // 2
    hmax = (y1 - y0) // 2

    def desenhar(tela, t, q):
        i = min(len(bandas) - 1, int(round(t * fr)))
        v = bandas[i]
        # espelha para ficar simétrico (graves no centro)
        ordem = np.concatenate([v[::2][::-1], v[1::2]])
        for k, val in enumerate(ordem):
            h = max(6, int(val * hmax))
            x = int(x0 + k * passo + (passo - larg) / 2)
            tela[meio - h:meio + h, x:x + larg] = cor_onda
    return desenhar


def audiograma(ctx: Contexto) -> Cena:
    var = ctx.plano.get("variante") or "retrato_topo"
    e = ctx.estilo
    cena = Cena(fundo=tx.gradiente(W, H, ctx.c("fundo"), ctx.c("primaria")))
    m = e["margens"]
    titulo = ctx.plano.get("titulo") or ctx.plano.get("letreiro_inicial") or ""
    estilo_onda = e["onda"].get("estilo", "barras")
    if var == "retrato_topo":
        d = 520
        cena.add(CamadaVideo((W - d) // 2, m["topo"] + 10, d, d, Zoom(zoom_rosto(ctx, d, d, 0.55), ctx.centro_rosto()),
                             circulo=True, borda=(ctx.c("secundaria"), 10)))
        y_tit, onda_area, y_leg = m["topo"] + d + 60, (m["esquerda"], 1010, W - m["direita"], 1170), 1320
    elif var == "retrato_lateral":
        d = 300
        cena.add(CamadaVideo(m["esquerda"], m["topo"] + 20, d, d, Zoom(zoom_rosto(ctx, d, d, 0.55), ctx.centro_rosto()),
                             circulo=True, borda=(ctx.c("secundaria"), 8)))
        y_tit, onda_area, y_leg = m["topo"] + d + 80, (m["esquerda"], 900, W - m["direita"], 1120), 1300
    else:  # video_onda: vídeo em cima, onda embaixo
        hv = 1060
        cena.add(CamadaVideo(0, 0, W, hv, Zoom(zoom_rosto(ctx, W, hv, 0.3), ctx.centro_rosto(0.08))))
        y_tit, onda_area, y_leg = None, (m["esquerda"], hv + 40, W - m["direita"], hv + 200), hv + 330
    if titulo:
        larg = W - m["esquerda"] - m["direita"]
        img = tx.bloco_texto(titulo, ctx.fonte("titulo"), 70, larg, cor="#FFFFFF", max_linhas=3, minimo=48,
                             fundo=ctx.c("primaria") if y_tit is None else None)
        yt = y_tit if y_tit is not None else m["topo"]
        x = (m["esquerda"] + W - m["direita"]) // 2 - img.width // 2 + 10
        cena.add(CamadaSprite(img, x, yt, t0=0, z=5),
                 {"tipo": "titulo", "texto": titulo, "posicao": [x, yt, img.width, img.height]})
    cena.add(CamadaFuncao(_onda(ctx, onda_area, estilo_onda), t0=0, z=4),
             {"tipo": "onda", "estilo": estilo_onda, "posicao": list(onda_area)})
    leg = e["legenda"]
    cena.add(CamadaLegenda(ctx, y_centro=int(leg.get("y") or y_leg) if var != "video_onda" else y_leg, z=8))
    marca = e["marca"].get("arroba") or e["marca"].get("nome")
    if marca:
        img = tx.bloco_texto(marca, ctx.fonte("texto"), 40, 800, cor=ctx.c("destaque"))
        cena.add(CamadaSprite(img, (W - img.width) // 2, H - m["base"] + 10, t0=0, z=5))
    cena.registro.append({"tipo": "layout", "variante": var})
    return cena


# ---------------------------------------------------------------- linha do tempo

def _linha_tempo(cena: Cena, ctx: Contexto, area: tuple, cor_texto: str, cor_linha: str) -> None:
    x0, y0, x1, y1 = area
    marcos = ctx.elementos("marco")
    if not marcos:
        raise ErroEditor("O modelo linha do tempo precisa de elementos do tipo \"marco\".")
    n = len(marcos)
    passo = (y1 - y0) / max(1, n)
    tam = int(ctx.estilo["linha"]["tamanho_marco"])
    xl = x0 + 40
    raio = 22
    posicoes = []
    for k, (el, t0, t1) in enumerate(marcos):
        y = int(y0 + passo * k + passo / 2)
        posicoes.append((y, t0))
        partes = []
        if el.get("data"):
            partes.append(el["data"])
        rot = tx.bloco_texto(el["texto"], ctx.fonte("texto"), tam, x1 - xl - 80, cor=cor_texto,
                             max_linhas=2, alinhamento="esquerda", minimo=36)
        yy = y - rot.height // 2
        if el.get("data"):
            dimg = tx.bloco_texto(el["data"], ctx.fonte("titulo"), int(tam * 0.75), 400,
                                  cor=ctx.c("primaria"), fundo=ctx.c("secundaria"), margem=(16, 4), raio=12)
            cena.add(CamadaSprite(dimg, xl + 50, yy - dimg.height - 4, entrada="subir", t0=t0, z=5))
        cena.add(CamadaSprite(rot, xl + 42, yy, entrada="subir", t0=t0, z=5),
                 {"tipo": "marco", "texto": el["texto"], "data": el.get("data"),
                  "posicao": [xl + 50, yy, rot.width, rot.height]})
    cl = tx.hex_rgba(cor_linha)[:3]
    ca = tx.hex_rgba(ctx.c("secundaria"))[:3]
    mask = tx.mascara_circulo(2 * raio)[..., None].astype(np.uint16)

    def desenhar(tela, t, q):
        ativos = [p for p in posicoes if p[1] <= t]
        ytop = posicoes[0][0]
        # trilho apagado inteiro + trecho percorrido aceso
        tela[ytop:posicoes[-1][0], xl - 3:xl + 3] = (np.array(cl) * 0.45).astype(np.uint8)
        if ativos:
            yfim = ativos[-1][0]
            k = suave((t - ativos[-1][1]) / 0.4)
            ant = ativos[-2][0] if len(ativos) > 1 else ytop
            ycur = int(ant + (yfim - ant) * k)
            tela[ytop:ycur, xl - 4:xl + 4] = ca
        for i, (y, t0) in enumerate(posicoes):
            c = np.array(ca if t0 <= t else (np.array(cl) * 0.6), np.uint16)
            r = raio if (ativos and y == ativos[-1][0]) else int(raio * 0.7)
            reg = tela[y - raio:y + raio, xl - raio:xl + raio]
            mm = mask if r == raio else np.pad(tx.mascara_circulo(2 * r), raio - r)[..., None].astype(np.uint16)
            reg[:] = ((reg.astype(np.uint16) * (255 - mm) + c * mm) // 255).astype(np.uint8)
    cena.add(CamadaFuncao(desenhar, t0=0, z=4))


def linha_do_tempo(ctx: Contexto) -> Cena:
    var = ctx.plano.get("variante") or "fala_cima"
    m = ctx.estilo["margens"]
    claro = ctx.c("painel")
    if var in ("fala_cima", "fala_baixo"):
        cena = Cena(cor_fundo=claro)
        hv = 860
        yv = 0 if var == "fala_cima" else H - hv
        cena.add(CamadaVideo(0, yv, W, hv, Zoom(zoom_rosto(ctx, W, hv, 0.42), ctx.centro_rosto(0.06))))
        area = (m["esquerda"], hv + 40, W - m["direita"], H - m["base"]) if var == "fala_cima" else \
            (m["esquerda"], m["topo"], W - m["direita"], H - hv - 30)
        _linha_tempo(cena, ctx, area, ctx.c("texto_escuro"), ctx.c("primaria"))
        y_leg = hv - 110 if var == "fala_cima" else H - hv + 120
    elif var == "circulo":
        cena = Cena(fundo=tx.gradiente(W, H, ctx.c("fundo"), ctx.c("primaria")))
        d = 380
        cena.add(CamadaVideo((W - d) // 2, m["topo"], d, d, Zoom(zoom_rosto(ctx, d, d, 0.55), ctx.centro_rosto()),
                             circulo=True, borda=(ctx.c("secundaria"), 8)))
        area = (m["esquerda"], m["topo"] + d + 40, W - m["direita"], H - m["base"] - 150)
        _linha_tempo(cena, ctx, area, "#FFFFFF", "#FFFFFF")
        y_leg = H - m["base"] - 60
    else:  # tela_cheia
        cena = Cena(fundo=tx.gradiente(W, H, ctx.c("fundo"), ctx.c("primaria")))
        topo = m["topo"] + 40
        if ctx.plano.get("titulo"):
            e = ctx.estilo["letreiro"]
            alt_tit = tx.bloco_texto(ctx.plano["titulo"], ctx.fonte("titulo"), int(e["tamanho"]), int(e["largura"]),
                                     fundo="#000000", max_linhas=3, margem=(40, 26), minimo=48).height
            topo = m["topo"] + alt_tit + 60
        area = (m["esquerda"], topo, W - m["direita"], H - m["base"] - 170)
        _linha_tempo(cena, ctx, area, "#FFFFFF", "#FFFFFF")
        y_leg = H - m["base"] - 60
    titulo = ctx.plano.get("titulo")
    if titulo and var in ("tela_cheia",):
        letreiro(cena, ctx, titulo, 0, ctx.dur, m["topo"])
    leg = ctx.estilo["legenda"]
    cena.add(CamadaLegenda(ctx, y_centro=int(leg.get("y") or y_leg) if leg.get("y") and var == "tela_cheia" else y_leg, z=8))
    cena.registro.append({"tipo": "layout", "variante": var, "area_linha": list(area)})
    return cena


# ---------------------------------------------------------------- lousa

def _lousa(cena: Cena, ctx: Contexto, area: tuple, tinta: str, destaque: str, giz: bool) -> None:
    """Palavras, caixas e setas reveladas no ritmo da explicação, com paginação automática."""
    x0, y0, x1, y1 = area
    e = ctx.estilo["lousa"]
    itens = ctx.elementos("lousa_palavra", "lousa_caixa")
    if not itens:
        raise ErroEditor("A lousa precisa de elementos 'lousa_palavra' ou 'lousa_caixa'.")
    fnt = ctx.fonte("manuscrita")
    tam = int(e["tamanho"])
    larg = x1 - x0
    # mede e pagina
    blocos = []
    for el, t0, t1 in itens:
        caixa = el["tipo"] == "lousa_caixa"
        img = tx.bloco_texto(el["texto"], fnt, tam, larg - (80 if caixa else 20), cor=tinta, max_linhas=2,
                             peso="Bold", minimo=int(e.get("minimo", 60)))
        if caixa:
            # folga extra à direita: a letra manuscrita inclinada passa da caixa do texto
            moldura = Image.new("RGBA", (img.width + 80, img.height + 30), (0, 0, 0, 0))
            d = ImageDraw.Draw(moldura)
            d.rounded_rectangle([3, 3, moldura.width - 4, moldura.height - 4], radius=22,
                                outline=tx.hex_rgba(destaque), width=7)
            moldura.alpha_composite(img, (30, 15))
            img = moldura
        blocos.append((el, t0, img))
    seta_h = 70
    paginas, atual, alt = [], [], 0
    for b in blocos:
        h = b[2].height + (seta_h if b[0].get("seta") and atual else 24)
        if (atual and alt + h > (y1 - y0)) or (b[0].get("nova_pagina") and atual):
            paginas.append(atual)
            atual, alt = [], 0
            h = b[2].height + 24
        atual.append(b)
        alt += h
    paginas.append(atual)
    for p_idx, pag in enumerate(paginas):
        fim_pag = paginas[p_idx + 1][0][1] if p_idx + 1 < len(paginas) else 1e9
        total = sum(b[2].height for b in pag) + sum(seta_h if b[0].get("seta") and i else 24
                                                     for i, b in enumerate(pag))
        y = y0 + max(0, ((y1 - y0) - total) // 3)
        for i, (el, t0, img) in enumerate(pag):
            if el.get("seta") and i:
                s = tx.seta(60, seta_h - 10, destaque, 8)
                cena.add(CamadaSprite(s, (x0 + x1) // 2 - 30, y, entrada="escrever", dur=0.3,
                                      t0=max(0, t0 - 0.3), t1=fim_pag, z=4))
                y += seta_h
            elif i:
                y += 24
            x = (x0 + x1) // 2 - img.width // 2
            cena.add(CamadaSprite(img, x, y, entrada="escrever", dur=0.55, t0=t0, t1=fim_pag, z=4),
                     {"tipo": el["tipo"], "texto": el["texto"], "pagina": p_idx + 1, "seta": bool(el.get("seta")),
                      "posicao": [x, y, img.width, img.height]})
            y += img.height


def lousa(ctx: Contexto) -> Cena:
    var = ctx.plano.get("variante") or "quadro_negro"
    m = ctx.estilo["margens"]
    if var == "claro":
        cena = Cena(cor_fundo="#F7F5EF")
        y0 = m["topo"] + (170 if ctx.plano.get("titulo") else 40)
        _lousa(cena, ctx, (m["esquerda"], y0, W - m["direita"], H - m["base"] - 200),
               ctx.c("texto_escuro"), ctx.c("primaria"), False)
        y_leg = H - m["base"] - 80
        cena.add(CamadaLegenda(ctx, y_centro=y_leg, sobre_claro=True, z=8))
    elif var == "caderno":
        cena = Cena(cor_fundo="#FFFDF6")
        hv = 860
        cena.add(CamadaVideo(0, 0, W, hv, Zoom(zoom_rosto(ctx, W, hv, 0.42), ctx.centro_rosto(0.06))))
        pauta = np.full((H - hv, W, 3), 255, np.uint8)
        pauta[:] = (255, 253, 246)
        for yy in range(60, H - hv, 70):
            pauta[yy:yy + 2] = (186, 208, 232)
        pauta[:, 120:123] = (232, 160, 160)
        cena.fundo[hv:] = pauta
        _lousa(cena, ctx, (150, hv + 60, W - m["direita"], H - m["base"]), "#1D3557", ctx.c("primaria"), False)
        y_leg = hv - 110
        cena.add(CamadaLegenda(ctx, y_centro=y_leg, z=8))
    else:  # quadro_negro com rosto em círculo
        fundo = np.zeros((H, W, 3), np.uint8)
        fundo[:] = (34, 58, 46)
        ruido = (np.random.default_rng(7).normal(0, 5, (H, W, 1))).astype(np.int16)
        fundo = np.clip(fundo.astype(np.int16) + ruido, 0, 255).astype(np.uint8)
        fundo[:24], fundo[-24:], fundo[:, :24], fundo[:, -24:] = (120, 84, 52), (120, 84, 52), (120, 84, 52), (120, 84, 52)
        cena = Cena(fundo=fundo)
        d = 300
        cena.add(CamadaVideo(W - m["direita"] - d + 40, m["topo"], d, d,
                             Zoom(zoom_rosto(ctx, d, d, 0.55), ctx.centro_rosto()),
                             circulo=True, borda=("#F2EFE6", 8)))
        _lousa(cena, ctx, (m["esquerda"], m["topo"] + d + 40, W - m["direita"], H - m["base"] - 170),
               "#F2EFE6", "#FFD54A", True)
        y_leg = H - m["base"] - 70
        cena.add(CamadaLegenda(ctx, y_centro=y_leg, z=8))
    titulo = ctx.plano.get("titulo")
    if titulo and var != "caderno":
        img = tx.bloco_texto(titulo, ctx.fonte("titulo"), 62, 560 if var == "quadro_negro" else 860,
                             cor="#F2EFE6" if var == "quadro_negro" else ctx.c("primaria"), max_linhas=3,
                             alinhamento="esquerda", minimo=40)
        cena.add(CamadaSprite(img, m["esquerda"] - 8, m["topo"] + 10, t0=0, z=5),
                 {"tipo": "titulo", "texto": titulo})
    cena.registro.append({"tipo": "layout", "variante": var, "legenda_y": y_leg})
    return cena


RENDERIZADORES = {
    "fala_direta": fala_direta,
    "dinamico": dinamico,
    "lofi": lofi,
    "caixinha": caixinha,
    "tela_dividida": tela_dividida,
    "duplicada": duplicada,
    "miniaula": miniaula,
    "audiograma": audiograma,
    "linha_do_tempo": linha_do_tempo,
    "lousa": lousa,
}
