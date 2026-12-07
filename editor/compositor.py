"""Compositor quadro a quadro (numpy + Pillow).

Uma Cena tem um fundo 1080×1920 e camadas ativas em janelas de tempo da saída.
O mesmo código gera o MP4 completo, a prévia de poucos segundos e o quadro PNG.
"""
from __future__ import annotations

import time
from fractions import Fraction
from pathlib import Path

import numpy as np
from PIL import Image

from .midia import LeitorQuadros, EscritorMP4
from .texto import mascara_circulo, hex_rgba
from .util import LARGURA, ALTURA


def suave(x: float) -> float:
    x = min(1.0, max(0.0, x))
    return x * x * (3 - 2 * x)


class Sprite:
    """Imagem RGBA pré-multiplicada para mistura rápida."""

    def __init__(self, img: Image.Image | np.ndarray):
        a = np.asarray(img.convert("RGBA") if isinstance(img, Image.Image) else img)
        self.h, self.w = a.shape[:2]
        alfa = a[..., 3:4].astype(np.uint16)
        self.pre = a[..., :3].astype(np.uint16) * alfa
        self.alfa = alfa
        self.inv = 255 - alfa

    def desenhar(self, tela: np.ndarray, x: int, y: int, opacidade: float = 1.0,
                 revelar: float | None = None) -> None:
        x, y = int(round(x)), int(round(y))
        H, W = tela.shape[:2]
        x0, y0 = max(0, x), max(0, y)
        x1, y1 = min(W, x + self.w), min(H, y + self.h)
        if revelar is not None:
            x1 = min(x1, x + int(self.w * max(0.0, min(1.0, revelar))))
        if x1 <= x0 or y1 <= y0 or opacidade <= 0.01:
            return
        sx, sy = x0 - x, y0 - y
        reg = tela[y0:y1, x0:x1]
        pre = self.pre[sy:sy + (y1 - y0), sx:sx + (x1 - x0)]
        if opacidade >= 0.99:
            inv = self.inv[sy:sy + (y1 - y0), sx:sx + (x1 - x0)]
            reg[:] = ((reg.astype(np.uint16) * inv + pre) // 255).astype(np.uint8)
        else:
            op = int(opacidade * 256)
            alfa = (self.alfa[sy:sy + (y1 - y0), sx:sx + (x1 - x0)] * op) >> 8
            pre = (pre * op) >> 8
            reg[:] = ((reg.astype(np.uint16) * (255 - alfa) + pre) // 255).astype(np.uint8)


class Camada:
    def __init__(self, t0: float = 0.0, t1: float = 1e9, z: int = 0):
        self.t0, self.t1, self.z = t0, t1, z

    def ativa(self, t: float) -> bool:
        return self.t0 <= t < self.t1

    def desenhar(self, tela: np.ndarray, t: float, quadro: np.ndarray) -> None:  # pragma: no cover
        raise NotImplementedError


class Zoom:
    """Enquadramento animado: base + aproximações pontuais com transição suave."""

    def __init__(self, base: float, centro: tuple, eventos: list[dict] | None = None,
                 transicao: float = 0.3):
        self.base, self.centro = base, centro
        self.eventos = eventos or []
        self.tr = transicao

    def em(self, t: float) -> tuple[float, float, float]:
        z, cx, cy = self.base, self.centro[0], self.centro[1]
        for ev in self.eventos:
            a, b = ev["inicio"], ev["fim"]
            if a - 0.001 <= t <= b + self.tr:
                if ev.get("corte_seco", True):
                    k = 1.0 if t <= b else 0.0
                else:
                    k = suave((t - a) / self.tr) if t < a + self.tr else (
                        1.0 if t <= b else 1 - suave((t - b) / self.tr))
                zz = ev.get("zoom", 1.3)
                c = ev.get("centro", self.centro)
                z = z + (zz - z) * k
                cx = cx + (c[0] - cx) * k
                cy = cy + (c[1] - cy) * k
        return z, cx, cy


class CamadaVideo(Camada):
    """Desenha um recorte do quadro da gravação numa região da tela."""

    def __init__(self, x: int, y: int, w: int, h: int, zoom: Zoom, circulo: bool = False,
                 borda: tuple | None = None, **kw):
        super().__init__(**kw)
        self.x, self.y, self.w, self.h = x, y, w, h
        self.zoom = zoom
        self.mask = mascara_circulo(w)[..., None].astype(np.uint16) if circulo else None
        self.borda = None
        if borda:
            cor, esp = borda
            from PIL import ImageDraw
            img = Image.new("RGBA", (w + 2 * esp, h + 2 * esp), (0, 0, 0, 0))
            d = ImageDraw.Draw(img)
            if circulo:
                d.ellipse([0, 0, w + 2 * esp - 1, h + 2 * esp - 1], outline=hex_rgba(cor), width=esp)
            else:
                d.rectangle([0, 0, w + 2 * esp - 1, h + 2 * esp - 1], outline=hex_rgba(cor), width=esp)
            self.borda = (Sprite(img), esp)
        self.ampliacao_max = 0.0
        self.lut = None   # curva de cor opcional (pacote dinâmico)

    def recorte(self, t: float, W: int, H: int) -> tuple[int, int, int, int]:
        z, cx, cy = self.zoom.em(t)
        a = self.w / self.h
        if W / H > a:
            ch, cw = H, H * a
        else:
            cw, ch = W, W / a
        cw, ch = cw / z, ch / z
        x0 = min(max(cx * W - cw / 2, 0), W - cw)
        y0 = min(max(cy * H - ch / 2, 0), H - ch)
        return int(x0), int(y0), int(round(cw)), int(round(ch))

    def desenhar(self, tela, t, quadro):
        H, W = quadro.shape[:2]
        x0, y0, cw, ch = self.recorte(t, W, H)
        rec = quadro[y0:y0 + ch, x0:x0 + cw]
        self.ampliacao_max = max(self.ampliacao_max, self.w / max(cw, 1))
        if (cw, ch) != (self.w, self.h):
            img = Image.fromarray(rec)
            filtro = Image.BILINEAR if cw < self.w * 1.6 else Image.BOX
            rec = np.asarray(img.resize((self.w, self.h), filtro))
        if self.lut is not None:
            rec = _aplicar_lut(rec, self.lut)
        X0, Y0 = max(0, self.x), max(0, self.y)
        X1, Y1 = min(tela.shape[1], self.x + self.w), min(tela.shape[0], self.y + self.h)
        sub = rec[Y0 - self.y:Y1 - self.y, X0 - self.x:X1 - self.x]
        if self.mask is None:
            tela[Y0:Y1, X0:X1] = sub
        else:
            m = self.mask[Y0 - self.y:Y1 - self.y, X0 - self.x:X1 - self.x]
            reg = tela[Y0:Y1, X0:X1]
            reg[:] = ((reg.astype(np.uint16) * (255 - m) + sub.astype(np.uint16) * m) // 255).astype(np.uint8)
        if self.borda:
            sp, esp = self.borda
            sp.desenhar(tela, self.x - esp, self.y - esp)


def _aplicar_lut(rec: np.ndarray, lut: np.ndarray) -> np.ndarray:
    try:
        import cv2
        return cv2.LUT(np.ascontiguousarray(rec), lut.reshape(256, 1, 3))
    except Exception:
        return lut[rec, np.arange(3)]


class CamadaSprite(Camada):
    """Imagem fixa (letreiro, cartão, item de painel) com entrada animada."""

    def __init__(self, sprite: Sprite | Image.Image, x: int, y: int, entrada: str | None = "fade",
                 saida: str | None = "fade", dur: float = 0.25, **kw):
        super().__init__(**kw)
        self.sp = sprite if isinstance(sprite, Sprite) else Sprite(sprite)
        self.x, self.y, self.entrada, self.saida, self.dur = x, y, entrada, saida, dur

    def desenhar(self, tela, t, quadro):
        op, dy, rev = 1.0, 0, None
        k = (t - self.t0) / self.dur if self.dur > 0 else 1
        if k < 1:
            if self.entrada == "fade":
                op = suave(k)
            elif self.entrada == "subir":
                op, dy = suave(k), int((1 - suave(k)) * 40)
            elif self.entrada == "escrever":
                rev = suave(k)
            elif self.entrada == "pop":
                op = suave(k * 1.5)
        if self.saida == "fade" and self.t1 < 1e8:
            k2 = (self.t1 - t) / 0.18
            if k2 < 1:
                op *= suave(k2)
        self.sp.desenhar(tela, self.x, self.y + dy, op, rev)


class CamadaFuncao(Camada):
    def __init__(self, fn, **kw):
        super().__init__(**kw)
        self.fn = fn

    def desenhar(self, tela, t, quadro):
        self.fn(tela, t, quadro)


class CamadaFundo(Camada):
    """Fundo cheio (cartões em tela cheia) por cima do vídeo."""

    def __init__(self, img: np.ndarray, **kw):
        super().__init__(**kw)
        self.img = img

    def desenhar(self, tela, t, quadro):
        k = min(1.0, (t - self.t0) / 0.15, (self.t1 - t) / 0.15)
        if k >= 1:
            tela[:] = self.img
        else:
            tela[:] = (tela.astype(np.float32) * (1 - k) + self.img.astype(np.float32) * k).astype(np.uint8)


class Cena:
    def __init__(self, fundo: np.ndarray | None = None, cor_fundo: str = "#000000"):
        if fundo is None:
            fundo = np.zeros((ALTURA, LARGURA, 3), np.uint8)
            fundo[:] = hex_rgba(cor_fundo)[:3]
        self.fundo = fundo
        self.camadas: list[Camada] = []
        self.registro: list[dict] = []   # o que aparece e quando (vai para o plano renderizado)

    def add(self, camada: Camada, registro: dict | None = None) -> Camada:
        self.camadas.append(camada)
        if registro:
            r = dict(registro)
            r.setdefault("saida_inicio", round(camada.t0, 3))
            r.setdefault("saida_fim", round(min(camada.t1, 1e6), 3))
            self.registro.append(r)
        return camada

    def compor(self, t: float, quadro: np.ndarray) -> np.ndarray:
        tela = self.fundo.copy()
        for c in sorted(self.camadas, key=lambda c: c.z):
            if c.ativa(t):
                c.desenhar(tela, t, quadro)
        return tela

    def renderizar(self, montagem: Path | None, res_trab: tuple, fps: str, destino: Path,
                   n_quadros: int, inicio: float = 0.0, audio_de: Path | None = None,
                   progresso: bool = True) -> dict:
        fr = Fraction(fps)
        i0 = int(round(inicio * fr))
        leitor = None
        if montagem is not None:
            leitor = LeitorQuadros(montagem, res_trab[0], res_trab[1],
                                   inicio=float(Fraction(i0) / fr) if i0 else None,
                                   duracao=float(Fraction(n_quadros) / fr) + 0.5)
        escritor = EscritorMP4(destino, fps, audio_de if audio_de is not None else montagem,
                               inicio_audio=float(Fraction(i0) / fr) if i0 else None,
                               duracao=float(Fraction(n_quadros) / fr))
        vazio = np.zeros((res_trab[1], res_trab[0], 3), np.uint8)
        t_ini = time.time()
        try:
            for i in range(n_quadros):
                t = float(Fraction(i0 + i) / fr)
                q = leitor.proximo() if leitor else vazio
                escritor.escrever(self.compor(t, q))
                if progresso and i % max(1, int(fr) * 5) == 0:
                    pct = 100 * i / n_quadros
                    print(f"\r   compondo {pct:5.1f}%  ({i}/{n_quadros} quadros)", end="", flush=True)
        finally:
            if leitor:
                leitor.fechar()
        escritor.fechar()
        if progresso:
            print(f"\r   compondo 100.0%  ({n_quadros} quadros, {time.time() - t_ini:.0f}s)          ")
        amp = max([c.ampliacao_max for c in self.camadas if isinstance(c, CamadaVideo)] or [0])
        return {"ampliacao_max": round(amp, 3)}

    def quadro_png(self, montagem: Path | None, res_trab: tuple, fps: str, t: float, destino: Path):
        from .midia import quadro_numpy
        q = quadro_numpy(montagem, t, res_trab[0], res_trab[1]) if montagem else \
            np.zeros((res_trab[1], res_trab[0], 3), np.uint8)
        Image.fromarray(self.compor(t, q)).save(destino)
        return destino
