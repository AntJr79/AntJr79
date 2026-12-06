"""Verificação técnica das entregas.

- ffprobe: duração, 1080×1920, H.264, AAC 48 kHz, presença de vídeo e áudio, cadência.
- Decodificação completa até o fim (erros e contagem de quadros).
- Quadros extraídos nos cortes e nos letreiros, para inspeção visual.
- Volume integrado (LUFS) e pico.
- Sincronia: o áudio de cada pedaço da saída é comparado (correlação cruzada) com o
  áudio do original no tempo previsto pelo plano; com a amostra de teste, o código
  de quadro gravado na imagem também é lido.
"""
from __future__ import annotations

import json
import re
from fractions import Fraction
from pathlib import Path

import numpy as np
from PIL import Image

from .midia import sondar, ler_audio, quadro_numpy
from .util import exe, rodar


def ffprobe_completo(arq: Path) -> dict:
    proc = rodar([exe("ffprobe"), "-v", "error", "-print_format", "json", "-show_streams",
                  "-show_format", str(arq)])
    return json.loads(proc.stdout.decode("utf-8", "replace"))


def decodificar_tudo(arq: Path) -> dict:
    proc = rodar([exe("ffmpeg"), "-hide_banner", "-v", "error", "-i", str(arq), "-map", "0:v:0",
                  "-map", "0:a:0", "-f", "null", "-"], checar=False)
    erros = proc.stderr.decode("utf-8", "replace").strip()
    proc2 = rodar([exe("ffprobe"), "-v", "error", "-count_frames", "-select_streams", "v:0",
                   "-show_entries", "stream=nb_read_frames", "-of", "csv=p=0", str(arq)])
    return {"ok": proc.returncode == 0 and not erros, "erros": erros[:500],
            "quadros_decodificados": int(proc2.stdout.decode().strip().split(",")[0] or 0)}


def loudness(arq: Path) -> dict:
    proc = rodar([exe("ffmpeg"), "-hide_banner", "-nostats", "-i", str(arq), "-vn",
                  "-af", "ebur128=peak=true", "-f", "null", "-"], checar=False)
    err = proc.stderr.decode("utf-8", "replace")
    i = re.findall(r"I:\s+(-?[\d.]+) LUFS", err)
    pk = re.findall(r"Peak:\s+(-?[\d.]+) dBFS", err)
    return {"lufs_integrado": float(i[-1]) if i else None, "pico_dbfs": float(pk[-1]) if pk else None}


# ---------------------------------------------------------------- código de quadro (amostra)

def ler_codigo_quadro(img: np.ndarray, bits: int = 14) -> int | None:
    """Lê o código de quadro desenhado na amostra de teste (moldura magenta)."""
    r, g, b = img[..., 0].astype(int), img[..., 1].astype(int), img[..., 2].astype(int)
    mag = (r > 200) & (b > 200) & (g < 80)
    ys, xs = np.nonzero(mag)
    if len(xs) < 200:
        return None
    x0, x1, y0, y1 = xs.min(), xs.max(), ys.min(), ys.max()
    larg = x1 - x0
    if larg < bits * 4:
        return None
    borda = larg * 12 / (bits * 44 + 24)
    xi, xf = x0 + borda, x1 - borda
    yc = int((y0 + y1) / 2)
    cel = (xf - xi) / bits
    valor = 0
    for k in range(bits):
        xc = int(xi + (k + 0.5) * cel)
        lum = img[yc - 2:yc + 3, xc - 2:xc + 3].mean()
        valor = (valor << 1) | (1 if lum > 128 else 0)
    return valor


# ---------------------------------------------------------------- sincronia por áudio

def atraso_audio(a: np.ndarray, b: np.ndarray, taxa: int, max_ms: float = 120) -> tuple[float, float]:
    """Atraso (ms) de b em relação a a, e correlação normalizada."""
    n = min(len(a), len(b))
    a, b = a[:n] - a[:n].mean(), b[:n] - b[:n].mean()
    if n < 100 or a.std() < 1e-4 or b.std() < 1e-4:
        return 0.0, 0.0
    m = int(max_ms / 1000 * taxa)
    fa, fb = np.fft.rfft(a, 2 * n), np.fft.rfft(b, 2 * n)
    cc = np.fft.irfft(fa * np.conj(fb))
    cc = np.concatenate([cc[-m:], cc[:m + 1]])
    k = int(np.argmax(cc)) - m
    corr = float(cc.max() / (np.linalg.norm(a) * np.linalg.norm(b)))
    return -k / taxa * 1000, corr


def verificar_sincronia(arq: Path, original: Path, pecas: list[dict], amostras: int = 12) -> dict:
    taxa = 16000
    sai = ler_audio(arq, taxa)
    ori = ler_audio(original, taxa)
    resultados = []
    escolhidas = pecas if len(pecas) <= amostras else [pecas[int(i * (len(pecas) - 1) / (amostras - 1))]
                                                         for i in range(amostras)]
    for p in escolhidas:
        s0, s1 = p["saida"]
        o0, _ = p["orig"]
        d = min(s1 - s0, 1.5)
        if d < 0.4:
            continue
        a = ori[int(o0 * taxa): int((o0 + d) * taxa)]
        b = sai[int(s0 * taxa): int((s0 + d) * taxa)]
        atraso, corr = atraso_audio(a, b, taxa)
        resultados.append({"saida": round(s0, 2), "orig": round(o0, 2), "atraso_ms": round(atraso, 1),
                           "correlacao": round(corr, 3)})
    validos = [r for r in resultados if r["correlacao"] > 0.5]
    pior = max((abs(r["atraso_ms"]) for r in validos), default=None)
    return {"pecas_testadas": len(resultados), "pecas_com_fala": len(validos), "pior_atraso_ms": pior,
            "ok": bool(validos) and pior is not None and pior <= 45, "detalhe": resultados}


def verificar_codigo(arq: Path, pecas: list[dict], fps: str, n: int = 16) -> dict:
    """Só para a amostra de teste: confere o quadro original exibido em cada instante."""
    fr = Fraction(fps)
    testes = []
    escolhidas = pecas if len(pecas) <= n else [pecas[int(i * (len(pecas) - 1) / (n - 1))] for i in range(n)]
    for p in escolhidas:
        s0, s1 = p["saida"]
        o0 = p["orig"][0]
        for t in (s0 + 0.5 / float(fr), (s0 + s1) / 2, s1 - 1.5 / float(fr)):
            img = quadro_numpy(arq, t, 1080, 1920)
            lido = ler_codigo_quadro(img)
            esperado = int(round((o0 + (t - s0)) * fr))
            testes.append({"t": round(t, 3), "esperado": esperado, "lido": lido})
    lidos = [x for x in testes if x["lido"] is not None]
    erros = [x for x in lidos if abs(x["lido"] - x["esperado"]) > 1]
    return {"leituras": len(lidos), "testes": len(testes), "divergentes": len(erros),
            "ok": bool(lidos) and not erros, "exemplos_divergentes": erros[:5]}


# ---------------------------------------------------------------- nitidez

def nitidez(img: np.ndarray, regiao: tuple | None = None) -> float:
    g = img.mean(axis=2) if img.ndim == 3 else img
    if regiao:
        x, y, w, h = regiao
        g = g[y:y + h, x:x + w]
    lap = g[1:-1, 1:-1] * 4 - g[:-2, 1:-1] - g[2:, 1:-1] - g[1:-1, :-2] - g[1:-1, 2:]
    return float(lap.var())


# ---------------------------------------------------------------- principal

def verificar(arq: Path, renderizado: dict | None = None, original: Path | None = None,
              pasta_quadros: Path | None = None, amostra_teste: bool = False) -> dict:
    arq = Path(arq)
    rel: dict = {"arquivo": str(arq)}
    pr = ffprobe_completo(arq)
    sv = next((s for s in pr["streams"] if s["codec_type"] == "video"), None)
    sa = next((s for s in pr["streams"] if s["codec_type"] == "audio"), None)
    dur = float(pr["format"]["duration"])
    rel["ffprobe"] = {
        "duracao": round(dur, 3),
        "video": bool(sv), "audio": bool(sa),
        "dimensoes": f"{sv['width']}x{sv['height']}" if sv else None,
        "codec_video": sv and sv["codec_name"], "perfil": sv and sv.get("profile"),
        "pix_fmt": sv and sv.get("pix_fmt"), "fps": sv and sv.get("r_frame_rate"),
        "codec_audio": sa and sa["codec_name"], "taxa_audio": sa and int(sa["sample_rate"]),
        "canais": sa and sa.get("channels"),
        "duracao_video": sv and round(float(sv.get("duration", 0)), 3),
        "duracao_audio": sa and round(float(sa.get("duration", 0)), 3),
    }
    f = rel["ffprobe"]
    checks = {
        "1080x1920": f["dimensoes"] == "1080x1920",
        "h264": f["codec_video"] == "h264",
        "aac_48k": f["codec_audio"] == "aac" and f["taxa_audio"] == 48000,
        "video_e_audio": f["video"] and f["audio"],
        "av_mesma_duracao": abs((f["duracao_video"] or 0) - (f["duracao_audio"] or 0)) < 0.1,
    }
    dec = decodificar_tudo(arq)
    rel["decodificacao"] = dec
    checks["decodifica_ate_o_fim"] = dec["ok"]
    if sv:
        fr = Fraction(sv["r_frame_rate"])
        esperado = round(float(sv.get("duration", dur)) * fr)
        checks["quadros_completos"] = abs(dec["quadros_decodificados"] - esperado) <= 2
    rel["volume"] = loudness(arq)
    lufs = rel["volume"]["lufs_integrado"]
    if renderizado and renderizado.get("modelo") != "broll":
        checks["volume_voz_-16_a_-12_LUFS"] = lufs is not None and -16.5 <= lufs <= -11.5
        checks["pico_abaixo_-1dBFS"] = (rel["volume"]["pico_dbfs"] or 0) <= -0.5
    if renderizado:
        if renderizado.get("duracao"):
            checks["duracao_igual_ao_plano"] = abs(dur - renderizado["duracao"]) < 0.08
        if renderizado.get("pecas") and original:
            rel["sincronia_audio"] = verificar_sincronia(arq, original, renderizado["pecas"])
            checks["sincronia_audio"] = rel["sincronia_audio"]["ok"]
        if amostra_teste and renderizado.get("pecas") and renderizado.get("modelo") in ("lofi", "fala_direta"):
            rel["codigo_quadro"] = verificar_codigo(arq, renderizado["pecas"], renderizado["fps"])
            checks["imagem_no_quadro_certo"] = rel["codigo_quadro"]["ok"]
        if pasta_quadros:
            rel["quadros_inspecao"] = extrair_quadros_inspecao(arq, renderizado, pasta_quadros)
    rel["checks"] = checks
    rel["ok"] = all(checks.values())
    return rel


def extrair_quadros_inspecao(arq: Path, renderizado: dict, pasta: Path) -> list[str]:
    """Quadros logo antes/depois de cada corte entre trechos e no meio de cada letreiro."""
    pasta.mkdir(parents=True, exist_ok=True)
    tempos = []
    pecas = renderizado.get("pecas", [])
    for a, b in zip(pecas, pecas[1:]):
        nome = "corte" if a["trecho"] != b["trecho"] else "pausa_cortada"
        tempos.append((b["saida"][0] - 0.05, f"antes_{nome}"))
        tempos.append((b["saida"][0] + 0.05, f"depois_{nome}"))
    for r in renderizado.get("recursos_visuais", []):
        if r.get("texto") and "saida_inicio" in r:
            fim = min(r["saida_fim"], renderizado.get("duracao", r["saida_fim"]))
            tempos.append((min(r["saida_inicio"] + 0.6, (r["saida_inicio"] + fim) / 2), r["tipo"]))
    tempos = sorted(set((round(t, 2), n) for t, n in tempos if t >= 0))
    saidas = []
    for t, nome in tempos[:60]:
        img = quadro_numpy(arq, t, 540, 960)
        p = pasta / f"{t:07.2f}_{nome}.jpg"
        Image.fromarray(img).save(p, quality=85)
        saidas.append(str(p))
    if saidas:
        _folha(saidas, pasta / "_folha.jpg")
    return saidas


def _folha(arqs: list[str], destino: Path, cols: int = 6) -> None:
    from PIL import ImageDraw
    from .texto import fonte
    w, h = 270, 480
    linhas = (len(arqs) + cols - 1) // cols
    folha = Image.new("RGB", (cols * w, linhas * (h + 28)), "white")
    d = ImageDraw.Draw(folha)
    for i, a in enumerate(arqs):
        x, y = (i % cols) * w, (i // cols) * (h + 28)
        folha.paste(Image.open(a).resize((w, h)), (x, y + 28))
        d.text((x + 4, y + 2), Path(a).stem[:30], fill="black", font=fonte("Inter-Bold.otf", 18))
    folha.save(destino, quality=85)


def comparar_mesmo_trecho(arquivos: list[Path]) -> dict:
    """No modo 'mesmo trecho', a fala deve ser idêntica: mesma duração e mesmo áudio."""
    taxa = 16000
    audios = [ler_audio(a, taxa) for a in arquivos]
    durs = [round(float(sondar(a).duracao), 3) for a in arquivos]
    ref = audios[0]
    comps = []
    for a, arq in zip(audios[1:], arquivos[1:]):
        n = min(len(ref), len(a))
        atraso, corr = atraso_audio(ref[:n], a[:n], taxa, 200)
        comps.append({"arquivo": Path(arq).name, "atraso_ms": round(atraso, 1), "correlacao": round(corr, 4)})
    ok = max(durs) - min(durs) < 0.05 and all(c["correlacao"] > 0.98 and abs(c["atraso_ms"]) < 5 for c in comps)
    return {"duracoes": durs, "comparacoes": comps, "ok": ok}
