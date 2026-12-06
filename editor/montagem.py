"""Monta os trechos escolhidos (imagem + áudio) num intermediário sincronizado.

Cada pedaço é extraído com número exato de quadros e o áudio com o número exato
de amostras correspondente (n_quadros / fps * 48000), então não há deriva de
sincronia por mais cortes que existam. A rotação do celular é aplicada pelo
FFmpeg na decodificação (autorotate). Depois normaliza o volume da voz (-14 LUFS).
"""
from __future__ import annotations

import hashlib
import json
from fractions import Fraction
from pathlib import Path

from .midia import InfoVideo
from .plano import Peca
from .util import rodar, ffmpeg_args

TAXA_AUDIO = 48000
ALVO_LUFS = -14.0


def resolucao_trabalho(info: InfoVideo) -> tuple[int, int]:
    """Resolução do intermediário: recorte 9:16 do original, guardando até 1,5× de 1080
    de largura para que as aproximações continuem nítidas."""
    w, h = info.largura, info.altura
    if w / h > 9 / 16:       # mais largo que 9:16: recorta as laterais
        cw, ch = h * 9 / 16, h
    else:
        cw, ch = w, w * 16 / 9
    larg = min(int(cw), 1620)
    larg -= larg % 2
    alt = int(round(larg * 16 / 9))
    alt -= alt % 2
    return max(larg, 360), max(alt, 640)


def _chave(video: Path, pecas: list[Peca], fps: str, res) -> str:
    dados = json.dumps([str(video), Path(video).stat().st_mtime, fps, res,
                        [(p.frame_ini, p.n_frames) for p in pecas]])
    return hashlib.sha1(dados.encode()).hexdigest()[:12]


def montar(video: Path, info: InfoVideo, pecas: list[Peca], pasta_tmp: Path,
           centro_x: float = 0.5) -> Path:
    pasta_tmp.mkdir(parents=True, exist_ok=True)
    w, h = resolucao_trabalho(info)
    chave = _chave(video, pecas, info.fps, (w, h))
    final = pasta_tmp / f"montagem_{chave}.mkv"
    if final.exists():
        return final
    fr = Fraction(info.fps)
    # recorte 9:16 centrado no rosto (horizontal) e escala para a resolução de trabalho
    if info.largura / info.altura > 9 / 16 + 0.01:
        cw = int(info.altura * 9 / 16) // 2 * 2
        x = int(min(max(centro_x * info.largura - cw / 2, 0), info.largura - cw))
        crop = f"crop={cw}:{info.altura}:{x}:0,"
    elif info.largura / info.altura < 9 / 16 - 0.01:
        ch = int(info.largura * 16 / 9) // 2 * 2
        crop = f"crop={info.largura}:{ch}:0:(ih-{ch})/2,"
    else:
        crop = ""
    vf = f"fps={info.fps},{crop}scale={w}:{h}:flags=lanczos,setsar=1"
    lista = []
    for i, p in enumerate(pecas):
        parte = pasta_tmp / f"parte_{chave}_{i:03d}.mkv"
        n_amostras = int(round(p.n_frames / fr * TAXA_AUDIO))
        t0 = float(Fraction(p.frame_ini) / fr)
        # -ss antes de -i com recodificação é preciso no quadro; um pouco de folga
        # antes garante que o filtro fps alinhe a grade.
        pre = max(0.0, t0 - 1.0)
        args = ["-ss", f"{pre:.6f}", "-i", str(video),
                "-filter_complex",
                f"[0:v]trim=start={t0 - pre:.6f},setpts=PTS-STARTPTS,{vf}[v];"
                + (f"[0:a]aresample={TAXA_AUDIO},atrim=start={t0 - pre:.6f},asetpts=PTS-STARTPTS,"
                   f"apad,atrim=end_sample={n_amostras},aformat=channel_layouts=stereo[a]"
                   if info.tem_audio else
                   f"anullsrc=r={TAXA_AUDIO}:cl=stereo,atrim=end_sample={n_amostras}[a]"),
                "-map", "[v]", "-map", "[a]", "-frames:v", str(p.n_frames),
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "14", "-pix_fmt", "yuv420p",
                "-c:a", "pcm_s16le", str(parte)]
        rodar(ffmpeg_args(*args))
        lista.append(parte)
    txt = pasta_tmp / f"lista_{chave}.txt"
    txt.write_text("".join(f"file '{p.name}'\n" for p in lista), encoding="utf-8")
    bruto = pasta_tmp / f"bruto_{chave}.mkv"
    rodar(ffmpeg_args("-f", "concat", "-safe", "0", "-i", txt.name, "-c", "copy", bruto.name),
          cwd=pasta_tmp)
    _normalizar_volume(bruto, final)
    for p in lista:
        p.unlink(missing_ok=True)
    bruto.unlink(missing_ok=True)
    txt.unlink(missing_ok=True)
    return final


def medir_loudness(caminho: Path, filtro_extra: str = "") -> dict:
    from .util import exe
    proc = rodar([exe("ffmpeg"), "-hide_banner", "-loglevel", "info", "-y", "-i", str(caminho),
                  "-vn", "-af", f"{filtro_extra}loudnorm=I={ALVO_LUFS}:TP=-1.5:LRA=11:print_format=json",
                  "-f", "null", "-"])
    err = proc.stderr.decode("utf-8", "replace")
    js = err[err.rfind("{"): err.rfind("}") + 1]
    return json.loads(js)


def _normalizar_volume(origem: Path, destino: Path) -> None:
    try:
        m = medir_loudness(origem)
        ganho_ok = float(m["input_i"]) > -70
    except Exception:
        m, ganho_ok = None, False
    if ganho_ok:
        af = (f"loudnorm=I={ALVO_LUFS}:TP=-1.5:LRA=11:measured_I={m['input_i']}:"
              f"measured_TP={m['input_tp']}:measured_LRA={m['input_lra']}:"
              f"measured_thresh={m['input_thresh']}:offset={m['target_offset']}:linear=true,"
              f"aresample={TAXA_AUDIO}")
    else:
        af = f"aresample={TAXA_AUDIO}"
    rodar(ffmpeg_args("-i", str(origem), "-map", "0:v", "-map", "0:a", "-c:v", "copy",
                      "-af", af, "-c:a", "pcm_s16le", "-ar", str(TAXA_AUDIO), str(destino)))
