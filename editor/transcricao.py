"""Transcrição local (faster-whisper) com marcação de tempo por palavra.

A transcrição é salva em saida/<vídeo>/transcricao.json e reaproveitada em
todos os formatos e em novas tentativas (não transcreve de novo).
"""
from __future__ import annotations

import os
import re
from pathlib import Path

import numpy as np

from .util import gravar_json, ler_json, rodar, ffmpeg_args, fmt_tempo, ErroEditor

# No Windows sem modo desenvolvedor o cache do modelo funciona sem symlinks; o aviso só assusta.
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")

FIM_FRASE = re.compile(r"[.!?…]$")


def _extrair_wav(video: Path, destino: Path) -> Path:
    rodar(ffmpeg_args("-i", str(video), "-vn", "-ac", "1", "-ar", "16000",
                      "-c:a", "pcm_s16le", str(destino)))
    return destino


def transcrever(video: Path, destino_json: Path, modelo: str = "medium",
                dispositivo: str = "auto", vocabulario: list[str] | None = None,
                forcar: bool = False) -> dict:
    existente = ler_json(destino_json)
    if existente and not forcar and existente.get("arquivo") == Path(video).name:
        return existente
    try:
        from faster_whisper import WhisperModel
    except ImportError as e:
        raise ErroEditor("faster-whisper não está instalado. Rode instalar.bat.") from e

    if dispositivo == "auto":
        try:
            import ctranslate2
            dispositivo = "cuda" if ctranslate2.get_cuda_device_count() > 0 else "cpu"
        except Exception:
            dispositivo = "cpu"
    tipo = "float16" if dispositivo == "cuda" else "int8"
    print(f"Transcrevendo com faster-whisper '{modelo}' em {dispositivo.upper()} ({tipo})...")
    try:
        m = WhisperModel(modelo, device=dispositivo, compute_type=tipo)
    except Exception as e:
        if dispositivo == "cpu":
            raise ErroEditor(f"Não foi possível carregar o modelo '{modelo}': {e}\n"
                             "Na primeira vez é preciso internet para baixá-lo (rode instalar.bat).") from e
        print(f"GPU indisponível ({e}); usando CPU.")
        dispositivo, tipo = "cpu", "int8"
        m = WhisperModel(modelo, device="cpu", compute_type="int8")
    prompt = None
    if vocabulario:
        prompt = "Vocabulário: " + ", ".join(vocabulario) + "."
    from .midia import ler_audio
    audio = ler_audio(Path(video), 16000)   # decodifica com o FFmpeg (não depende do PyAV)
    if True:
        segs, info = m.transcribe(
            audio, language="pt", word_timestamps=True, vad_filter=True,
            vad_parameters={"min_silence_duration_ms": 400}, beam_size=5,
            initial_prompt=prompt, condition_on_previous_text=False,
        )
        segmentos = []
        for i, s in enumerate(segs, 1):
            palavras = [{"w": w.word.strip(), "inicio": round(w.start, 3), "fim": round(w.end, 3),
                         "prob": round(w.probability, 3)} for w in (s.words or []) if w.word.strip()]
            segmentos.append({"id": f"S{i:02d}", "inicio": round(s.start, 3), "fim": round(s.end, 3),
                              "texto": s.text.strip(), "palavras": palavras})
    dados = {
        "arquivo": Path(video).name,
        "ajustes_tempo": 0,
        "idioma": "pt-BR",
        "modelo": modelo,
        "dispositivo": dispositivo,
        "duracao_audio": round(info.duration, 3),
        "segmentos": segmentos,
    }
    dados["ajustes_tempo"] = refinar_tempos(dados, audio)
    dados["frases"] = montar_frases(dados)
    gravar_json(destino_json, dados)
    gravar_txt(dados, Path(destino_json).with_suffix(".txt"))
    return dados


def todas_palavras(transc: dict) -> list[dict]:
    return [p for s in transc["segmentos"] for p in s["palavras"]]


def montar_frases(transc: dict) -> list[dict]:
    """Agrupa palavras em frases (unidade mínima de corte: blocos completos de fala)."""
    frases, atual = [], []
    pal = todas_palavras(transc)
    for i, p in enumerate(pal):
        atual.append(p)
        prox = pal[i + 1] if i + 1 < len(pal) else None
        pausa = (prox["inicio"] - p["fim"]) if prox else 99
        if FIM_FRASE.search(p["w"]) or pausa > 1.2 or prox is None:
            frases.append(atual)
            atual = []
    saida = []
    for i, f in enumerate(frases, 1):
        saida.append({"id": f"F{i:02d}", "inicio": f[0]["inicio"], "fim": f[-1]["fim"],
                      "texto": " ".join(p["w"] for p in f)})
    return saida


def gravar_txt(transc: dict, destino: Path) -> None:
    linhas = [f"# Transcrição de {transc['arquivo']} (modelo {transc['modelo']})",
              "# Use os IDs de frase (F01...) nos planos de montagem.", ""]
    for f in transc["frases"]:
        linhas.append(f"[{f['id']} {fmt_tempo(f['inicio'])}–{fmt_tempo(f['fim'])}] {f['texto']}")
    Path(destino).write_text("\n".join(linhas) + "\n", encoding="utf-8")


def texto_entre(transc: dict, inicio: float, fim: float) -> str:
    return " ".join(p["w"] for p in todas_palavras(transc)
                    if p["inicio"] >= inicio - 0.05 and p["fim"] <= fim + 0.05)


def corrigir(transc: dict, correcoes: list[dict]) -> tuple[dict, list[str]]:
    """Corrige erros de reconhecimento preservando os tempos.

    correcoes: [{"de": "e tu", "para": "IPTU"}, {"de": "inquilida", "para": "inquilina", "frase": "F09"}]
    'de' pode ter várias palavras; a pontuação final da última palavra é mantida.
    """
    from .util import normalizar
    log = []
    frases = {f["id"]: f for f in transc.get("frases", [])}
    for c in correcoes:
        alvo = normalizar(c["de"]).split()
        novo = c["para"].split()
        janela = frases.get(c.get("frase")) if c.get("frase") else None
        n_feitas = 0
        for s in transc["segmentos"]:
            ws = s["palavras"]
            i = 0
            while i <= len(ws) - len(alvo):
                if janela and not (janela["inicio"] - 0.05 <= ws[i]["inicio"] <= janela["fim"] + 0.05):
                    i += 1
                    continue
                if [normalizar(w["w"]) for w in ws[i:i + len(alvo)]] == alvo:
                    bloco = ws[i:i + len(alvo)]
                    pont = re.search(r"[.,!?;:…]+$", bloco[-1]["w"])
                    ini, fim = bloco[0]["inicio"], bloco[-1]["fim"]
                    passo = (fim - ini) / len(novo)
                    novas = [{"w": w, "inicio": round(ini + k * passo, 3), "fim": round(ini + (k + 1) * passo, 3),
                              "prob": 1.0, "corrigida": True} for k, w in enumerate(novo)]
                    if pont and not re.search(r"[.,!?;:…]$", novas[-1]["w"]):
                        novas[-1]["w"] += pont.group(0)
                    ws[i:i + len(alvo)] = novas
                    n_feitas += 1
                    i += len(novas)
                else:
                    i += 1
            s["texto"] = " ".join(w["w"] for w in ws)
        log.append(f"'{c['de']}' → '{c['para']}': {n_feitas} ocorrência(s)")
    transc.setdefault("correcoes", []).extend(correcoes)
    ids_antigos = transc.get("frases", [])
    transc["frases"] = montar_frases(transc)
    if len(ids_antigos) != len(transc["frases"]):
        log.append("Atenção: a numeração das frases mudou; revise planos que usam IDs de frase.")
    return transc, log


def juntar_frases(transc: dict, ids: list[str]) -> dict:
    """Une frases que o reconhecimento separou por engano (ex.: 'Na' | 'prática...')."""
    frases = transc["frases"]
    sel = [f for f in frases if f["id"] in ids]
    if len(sel) < 2:
        return transc
    novo = {"id": sel[0]["id"], "inicio": sel[0]["inicio"], "fim": sel[-1]["fim"],
            "texto": " ".join(f["texto"] for f in sel)}
    resto = [f for f in frases if f["id"] not in ids or f is sel[0]]
    resto = [novo if f is sel[0] else f for f in resto]
    for i, f in enumerate(resto, 1):
        f["id"] = f"F{i:02d}"
    transc["frases"] = resto
    transc.setdefault("juncoes", []).append(ids)
    return transc


def refinar_tempos(transc: dict, audio: np.ndarray, taxa: int = 16000) -> int:
    """Ajusta palavras cujo tempo caiu no silêncio, usando a energia do áudio.

    Corrige o caso típico do reconhecedor marcar uma palavra no meio de uma pausa
    longa: isso atrasaria legendas e estragaria o corte de pausas.
    """
    passo = int(0.01 * taxa)
    n = len(audio) // passo
    if n == 0:
        return 0
    rms = np.sqrt(np.mean(audio[: n * passo].reshape(n, passo) ** 2, axis=1))
    limiar = max(1e-4, float(np.percentile(rms, 95)) * 0.08)
    voz = rms > limiar
    # fecha buracos curtos (consoantes surdas) e remove estalos isolados
    voz = np.convolve(voz.astype(float), np.ones(7) / 7, "same") > 0.3
    pal = todas_palavras(transc)
    ajustes = 0
    for i, p in enumerate(pal):
        a, b = int(p["inicio"] * 100), max(int(p["inicio"] * 100) + 1, int(p["fim"] * 100))
        if a >= n:
            continue
        frac = voz[a:min(b, n)].mean() if b > a else 1
        limite_dir = int(pal[i + 1]["inicio"] * 100) if i + 1 < len(pal) else n
        limite_esq = int(pal[i - 1]["fim"] * 100) if i else 0
        dur = p["fim"] - p["inicio"]
        if frac < 0.25:
            # procura a voz mais próxima entre as palavras vizinhas
            trecho = voz[a:limite_dir]
            inicio_busca = 0
            if len(trecho) and trecho[0]:
                # a voz no início é a cauda da palavra anterior: pula até o próximo ataque
                silencio = np.nonzero(~trecho)[0]
                inicio_busca = int(silencio[0]) if len(silencio) else len(trecho)
            depois = np.nonzero(trecho[inicio_busca:])[0] + inicio_busca
            if len(depois):
                ini = a + int(depois[0])
                fim_voz = ini + int(np.argmin(voz[ini:limite_dir])) if not voz[ini:limite_dir].all() else limite_dir
                p["inicio"] = round(ini / 100, 3)
                p["fim"] = round(min(fim_voz / 100 + 0.04, p["inicio"] + max(dur, 0.15), limite_dir / 100), 3)
                p["retemporizada"] = True
                ajustes += 1
            continue
        # apara silêncio nas bordas (mantém 40 ms de folga)
        seg = voz[a:min(b, n)]
        if len(seg) and not seg[0]:
            k = int(np.argmax(seg))
            if k > 4:
                p["inicio"] = round((a + k) / 100 - 0.04, 3)
                ajustes += 1
        if len(seg) and not seg[-1]:
            k = int(np.argmax(seg[::-1]))
            if k > 6:
                p["fim"] = round((min(b, n) - k) / 100 + 0.06, 3)
                ajustes += 1
        p["inicio"] = max(p["inicio"], limite_esq / 100)
    for s in transc["segmentos"]:
        if s["palavras"]:
            s["inicio"], s["fim"] = s["palavras"][0]["inicio"], s["palavras"][-1]["fim"]
    return ajustes
