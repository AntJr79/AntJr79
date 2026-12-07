"""Leitura de mídia: ffprobe, rotação, cadência, leitura/escrita de quadros por pipe,
áudio em numpy e detecção de rosto para enquadramento."""
from __future__ import annotations

import json
import queue
import subprocess
import threading
from dataclasses import dataclass, asdict
from fractions import Fraction
from pathlib import Path

import numpy as np

from .util import exe, rodar, ffmpeg_args, ErroEditor, SEM_JANELA

TAXAS_PADRAO = [Fraction(24000, 1001), Fraction(24), Fraction(25), Fraction(30000, 1001),
                Fraction(30), Fraction(48), Fraction(50), Fraction(60000, 1001), Fraction(60)]


@dataclass
class InfoVideo:
    caminho: str
    duracao: float
    largura: int          # já considerando a rotação (como é exibido)
    altura: int
    rotacao: int
    fps: str              # fração, ex. "30000/1001"
    fps_float: float
    tem_audio: bool
    codec_video: str
    codec_audio: str | None
    taxa_audio: int | None
    canais_audio: int | None
    vfr: bool

    def dict(self):
        return asdict(self)


def _frac(txt: str | None) -> Fraction | None:
    try:
        f = Fraction(txt)
        return f if f > 0 else None
    except Exception:
        return None


def cadencia(avg: Fraction | None, r: Fraction | None) -> Fraction:
    """Escolhe a cadência de saída preservando a da gravação."""
    if r in TAXAS_PADRAO and (avg is None or abs(float(avg) - float(r)) / float(r) < 0.01):
        return r
    base = avg or r or Fraction(30)
    p = min(TAXAS_PADRAO, key=lambda x: abs(float(base) - float(x)))
    if abs(float(base) - float(p)) / float(p) < 0.006:
        return p
    return Fraction(round(float(base)))


def sondar(caminho: Path) -> InfoVideo:
    proc = rodar([exe("ffprobe"), "-v", "error", "-print_format", "json",
                  "-show_streams", "-show_format", str(caminho)])
    dados = json.loads(proc.stdout.decode("utf-8", "replace"))
    sv = next((s for s in dados.get("streams", []) if s.get("codec_type") == "video"
               and not s.get("disposition", {}).get("attached_pic")), None)
    sa = next((s for s in dados.get("streams", []) if s.get("codec_type") == "audio"), None)
    if not sv:
        raise ErroEditor(f"{Path(caminho).name} não tem faixa de vídeo.")
    rot = 0
    for sd in sv.get("side_data_list", []) or []:
        if "rotation" in sd:
            rot = int(round(float(sd["rotation"])))
    if not rot and "rotate" in (sv.get("tags") or {}):
        rot = -int(sv["tags"]["rotate"])
    rot = ((rot % 360) + 360) % 360
    w, h = int(sv["width"]), int(sv["height"])
    if rot in (90, 270):
        w, h = h, w
    avg, r = _frac(sv.get("avg_frame_rate")), _frac(sv.get("r_frame_rate"))
    fps = cadencia(avg, r)
    dur = float(dados.get("format", {}).get("duration") or sv.get("duration") or 0)
    vfr = bool(avg and r and abs(float(avg) - float(r)) / float(r) > 0.01)
    return InfoVideo(
        caminho=str(caminho), duracao=dur, largura=w, altura=h, rotacao=rot,
        fps=f"{fps.numerator}/{fps.denominator}", fps_float=float(fps),
        tem_audio=sa is not None, codec_video=sv.get("codec_name", "?"),
        codec_audio=sa.get("codec_name") if sa else None,
        taxa_audio=int(sa["sample_rate"]) if sa and sa.get("sample_rate") else None,
        canais_audio=int(sa["channels"]) if sa and sa.get("channels") else None,
        vfr=vfr,
    )


def ler_audio(caminho: Path, taxa: int = 16000, inicio: float | None = None,
              duracao: float | None = None) -> np.ndarray:
    args = []
    if inicio is not None:
        args += ["-ss", f"{inicio:.3f}"]
    args += ["-i", str(caminho)]
    if duracao is not None:
        args += ["-t", f"{duracao:.3f}"]
    args += ["-vn", "-ac", "1", "-ar", str(taxa), "-f", "f32le", "-"]
    proc = rodar(ffmpeg_args(*args))
    return np.frombuffer(proc.stdout, dtype=np.float32).copy()


def extrair_quadro(caminho: Path, t: float, destino: Path, largura: int | None = None) -> Path:
    vf = [f"scale={largura}:-2"] if largura else []
    args = ["-ss", f"{max(0, t):.3f}", "-i", str(caminho), "-frames:v", "1"]
    if vf:
        args += ["-vf", ",".join(vf)]
    rodar(ffmpeg_args(*args, str(destino)))
    return destino


def quadro_numpy(caminho: Path, t: float, largura: int, altura: int) -> np.ndarray:
    proc = rodar(ffmpeg_args("-ss", f"{max(0, t):.4f}", "-i", str(caminho), "-frames:v", "1",
                             "-vf", f"scale={largura}:{altura}", "-f", "rawvideo",
                             "-pix_fmt", "rgb24", "-"))
    buf = proc.stdout
    if len(buf) < largura * altura * 3:
        # perto do fim a busca rápida pode falhar: decodifica e busca na saída (exato)
        ini = max(0.0, t - 2.0)
        proc = rodar(ffmpeg_args("-ss", f"{ini:.4f}", "-i", str(caminho), "-ss", f"{t - ini:.4f}",
                                 "-frames:v", "1", "-vf", f"scale={largura}:{altura}", "-f", "rawvideo",
                                 "-pix_fmt", "rgb24", "-"))
        buf = proc.stdout
    if len(buf) < largura * altura * 3:
        raise ErroEditor(f"Não foi possível ler o quadro em {t:.2f}s")
    return np.frombuffer(buf[: largura * altura * 3], np.uint8).reshape(altura, largura, 3)


class LeitorQuadros:
    """Lê quadros RGB de um vídeo por pipe, numa thread (sobrepõe decodificação e composição)."""

    def __init__(self, caminho: Path, largura: int, altura: int, fps: str | None = None,
                 inicio: float | None = None, duracao: float | None = None,
                 filtro_extra: str | None = None):
        self.w, self.h = largura, altura
        vf = []
        if fps:
            vf.append(f"fps={fps}")
        if filtro_extra:
            vf.append(filtro_extra)
        vf.append(f"scale={largura}:{altura}:flags=bicubic")
        args = []
        if inicio:
            args += ["-ss", f"{inicio:.4f}"]
        args += ["-i", str(caminho)]
        if duracao:
            args += ["-t", f"{duracao:.4f}"]
        args += ["-an", "-vf", ",".join(vf), "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
        self.proc = subprocess.Popen(ffmpeg_args(*args), stdout=subprocess.PIPE,
                                     stderr=subprocess.DEVNULL, bufsize=largura * altura * 3 * 2,
                                     creationflags=SEM_JANELA)
        self.fila: queue.Queue = queue.Queue(maxsize=8)
        self.t = threading.Thread(target=self._ler, daemon=True)
        self.t.start()
        self.ultimo = None

    def _ler(self):
        n = self.w * self.h * 3
        while True:
            buf = self.proc.stdout.read(n)
            if not buf or len(buf) < n:
                self.fila.put(None)
                break
            self.fila.put(np.frombuffer(buf, np.uint8).reshape(self.h, self.w, 3))

    def proximo(self) -> np.ndarray | None:
        q = self.fila.get()
        if q is None:
            self.fila.put(None)
            return self.ultimo  # repete o último quadro se acabar antes (segurança)
        self.ultimo = q
        return q

    def fechar(self):
        try:
            self.proc.kill()
        except Exception:
            pass


class EscritorMP4:
    """Recebe quadros RGB e grava MP4 H.264 + AAC 48 kHz (áudio de outro arquivo)."""

    def __init__(self, destino: Path, fps: str, audio_de: Path | None,
                 largura: int = 1080, altura: int = 1920, crf: int = 18,
                 preset: str = "medium", inicio_audio: float | None = None,
                 duracao: float | None = None):
        args = ["-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{largura}x{altura}",
                "-r", fps, "-i", "-"]
        # a duração é limitada na entrada de áudio (o vídeo chega com o número exato de quadros);
        # o áudio é completado com silêncio se faltar, para nunca encurtar o vídeo
        if audio_de:
            if inicio_audio:
                args += ["-ss", f"{inicio_audio:.4f}"]
            if duracao:
                args += ["-t", f"{duracao:.4f}"]
            args += ["-i", str(audio_de)]
        else:
            if duracao:
                args += ["-t", f"{duracao:.4f}"]
            args += ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo"]
        args += ["-map", "0:v:0", "-map", "1:a:0"]
        if duracao:
            args += ["-af", f"apad=whole_dur={duracao:.4f}"]
        args += ["-c:v", "libx264", "-preset", preset, "-crf", str(crf), "-pix_fmt", "yuv420p",
                 "-profile:v", "high", "-level", "4.2", "-r", fps,
                 "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
                 "-movflags", "+faststart", str(destino)]
        self.proc = subprocess.Popen(ffmpeg_args(*args), stdin=subprocess.PIPE,
                                     stderr=subprocess.PIPE, creationflags=SEM_JANELA)
        self.fila: queue.Queue = queue.Queue(maxsize=8)
        self.erro = None
        self.t = threading.Thread(target=self._escrever, daemon=True)
        self.t.start()

    def _escrever(self):
        while True:
            q = self.fila.get()
            if q is None:
                break
            try:
                self.proc.stdin.write(q.tobytes())
            except Exception as e:  # pragma: no cover
                self.erro = e
                break

    def escrever(self, quadro: np.ndarray):
        if self.erro:
            raise ErroEditor(f"Falha no codificador: {self.erro}")
        self.fila.put(np.ascontiguousarray(quadro))

    def fechar(self):
        self.fila.put(None)
        self.t.join()
        self.proc.stdin.close()
        err = self.proc.stderr.read().decode("utf-8", "replace")
        rc = self.proc.wait()
        if rc != 0:
            raise ErroEditor(f"FFmpeg falhou ao gravar o MP4:\n{err[-2000:]}")


# ---------------------------------------------------------------- rosto

def detectar_rostos(caminho: Path, info: InfoVideo, n: int = 12) -> dict:
    """Detecta o rosto em quadros espaçados e devolve o centro/tamanho médios,
    em coordenadas normalizadas (0–1) da imagem exibida."""
    try:
        import cv2
        casc = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
    except Exception:
        return {"metodo": "padrao", "centro": [0.5, 0.36], "altura_rosto": 0.22, "amostras": 0}
    w = 540
    h = int(round(w * info.altura / info.largura / 2) * 2)
    achados = []
    for i in range(n):
        t = info.duracao * (i + 0.5) / n
        try:
            q = quadro_numpy(Path(caminho), t, w, h)
        except ErroEditor:
            continue
        cinza = cv2.cvtColor(q, cv2.COLOR_RGB2GRAY)
        rs = casc.detectMultiScale(cinza, 1.1, 5, minSize=(w // 10, w // 10))
        if len(rs):
            x, y, rw, rh = max(rs, key=lambda r: r[2] * r[3])
            achados.append(((x + rw / 2) / w, (y + rh / 2) / h, rh / h))
    if not achados:
        return {"metodo": "padrao", "centro": [0.5, 0.36], "altura_rosto": 0.22, "amostras": 0}
    a = np.array(achados)
    med = np.median(a, axis=0)
    return {"metodo": "haar", "centro": [round(float(med[0]), 4), round(float(med[1]), 4)],
            "altura_rosto": round(float(med[2]), 4), "amostras": len(achados)}
