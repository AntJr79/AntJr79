"""Orquestra: preparar (transcrição + quadros) → plano → montagem → composição → MP4."""
from __future__ import annotations

import time
from fractions import Fraction
from pathlib import Path

from PIL import Image, ImageDraw

from . import texto as tx
from .catalogo import MODELOS, validar_modelo
from .estilo import estilo_para, carregar_perfil
from .midia import sondar, detectar_rostos, extrair_quadro, InfoVideo
from .montagem import montar, resolucao_trabalho
from .plano import montar_linha_tempo, palavras_saida, duracao_saida, validar, blocos_legenda
from .transcricao import transcrever, texto_entre
from .util import (ler_json, gravar_json, caminho_livre, pasta_saida, fmt_tempo, ErroEditor)


# ------------------------------------------------------------------ preparação

def preparar(video: Path, modelo_whisper: str | None = None, forcar: bool = False) -> dict:
    video = Path(video)
    pasta = pasta_saida(video)
    info = sondar(video)
    perfil = carregar_perfil()
    if info.duracao > 200:
        print(f"Aviso: a gravação tem {info.duracao:.0f}s (o fluxo foi pensado para 1–3 min).")
    analise_p = pasta / "analise.json"
    analise = ler_json(analise_p)
    if not analise or forcar or analise.get("arquivo") != video.name:
        print("Analisando enquadramento (rosto) e extraindo quadros...")
        rosto = detectar_rostos(video, info)
        quadros = _folha_contato(video, info, pasta / "quadros")
        analise = {"arquivo": video.name, "info": info.dict(), "rosto_original": rosto,
                   "folha_contato": str(quadros.relative_to(pasta))}
        gravar_json(analise_p, analise)
    modelo = modelo_whisper or perfil.get("transcricao", {}).get("modelo", "medium")
    disp = perfil.get("transcricao", {}).get("dispositivo", "auto")
    transc = transcrever(video, pasta / "transcricao.json", modelo, disp,
                         perfil.get("transcricao", {}).get("vocabulario"), forcar)
    return {"pasta": pasta, "info": info, "analise": analise, "transc": transc}


def _folha_contato(video: Path, info: InfoVideo, pasta: Path, passo: float = 5.0) -> Path:
    pasta.mkdir(parents=True, exist_ok=True)
    ts = [min(info.duracao - 0.1, t + 0.5) for t in frange(0, info.duracao, passo)]
    miniaturas = []
    for t in ts:
        p = pasta / f"q_{t:07.2f}.jpg"
        extrair_quadro(video, t, p, 270)
        miniaturas.append((t, p))
    cols = 6
    w = 270
    h = int(w * info.altura / info.largura)
    linhas = (len(miniaturas) + cols - 1) // cols
    folha = Image.new("RGB", (cols * w, linhas * (h + 30)), "white")
    d = ImageDraw.Draw(folha)
    f = tx.fonte("Inter-Bold.otf", 22)
    for i, (t, p) in enumerate(miniaturas):
        x, y = (i % cols) * w, (i // cols) * (h + 30)
        folha.paste(Image.open(p).resize((w, h)), (x, y + 30))
        d.text((x + 6, y + 3), fmt_tempo(t), fill="black", font=f)
    destino = pasta / "folha_contato.jpg"
    folha.save(destino, quality=88)
    return destino


def frange(a, b, passo):
    t = a
    while t < b:
        yield t
        t += passo


def rosto_na_montagem(analise: dict, info: InfoVideo) -> dict:
    r = dict(analise["rosto_original"])
    cx, cy = r["centro"]
    w, h = info.largura, info.altura
    if w / h > 9 / 16 + 0.01:
        cw = int(h * 9 / 16) // 2 * 2
        x = min(max(cx * w - cw / 2, 0), w - cw)
        cx = (cx * w - x) / cw
    elif w / h < 9 / 16 - 0.01:
        ch = int(w * 16 / 9) // 2 * 2
        y = (h - ch) / 2
        cy = (cy * h - y) / ch
        r["altura_rosto"] = r["altura_rosto"] * h / ch
    r["centro"] = [cx, cy]
    return r


# ------------------------------------------------------------------ renderização

def carregar_plano(pasta: Path, versao: str) -> tuple[dict, Path]:
    p = Path(versao)
    if not p.is_file():
        cands = sorted((pasta / "planos").glob("*.json"))
        alvo = [c for c in cands if c.stem == versao] or [c for c in cands if versao.lower() in c.stem.lower()]
        if not alvo:
            raise ErroEditor(f"Plano '{versao}' não encontrado em {pasta / 'planos'}.")
        p = alvo[0]
    return ler_json(p), p


def sha_transcricao(transc: dict) -> str:
    from .publicar import sha_transcricao as f
    return f(transc)


def _barrar_erros(avisos: list[str], plano: dict) -> None:
    erros = [a for a in avisos if a.startswith("ERRO")]
    if erros and not plano.get("ignorar_erros"):
        raise ErroEditor("O plano tem textos que não correspondem à fala exibida:\n" + "\n".join(erros))


def renderizar(video: Path, plano: dict, prep: dict, previa: tuple | None = None,
               destino: Path | None = None) -> dict:
    """Renderiza uma versão. previa=(inicio_s, duracao_s) gera só um trecho curto."""
    pasta, info, transc = prep["pasta"], prep["info"], prep["transc"]
    modelo = validar_modelo(plano["modelo"])
    if modelo not in MODELOS:
        raise ErroEditor(f"Modelo desconhecido: {modelo}")
    estilo = estilo_para(modelo, plano.get("estilo"))
    versao = plano.get("versao") or modelo
    t_ini = time.time()
    if modelo in ("carrossel", "broll"):
        # sem montagem de vídeo da fala: os textos são conferidos contra as frases vinculadas
        av_txt = validar(plano, transc, None, estilo)
        _barrar_erros(av_txt, plano)
    if modelo == "carrossel":
        from .carrossel import exportar
        dest = caminho_livre(pasta / "carrossel" / versao)
        arquivos = exportar(plano, estilo, transc, dest, video)
        r = {"versao": versao, "modelo": modelo, "tipo": "imagens", "arquivos": [str(a) for a in arquivos],
             "pasta": str(dest), "avisos": av_txt}
        _gravar_renderizado(pasta, plano, r, dest)
        return r
    if modelo == "broll":
        from .broll import renderizar_broll
        dest = destino or caminho_livre(pasta / "videos" / f"{versao}.mp4")
        dest.parent.mkdir(parents=True, exist_ok=True)
        r = renderizar_broll(plano, estilo, pasta, dest, plano.get("fps", "30"))
        r.update({"versao": versao, "modelo": modelo, "arquivo": str(dest) if r["status"] == "ok" else None})
        r["avisos"] = list(dict.fromkeys(av_txt + r.get("avisos", [])))
        _gravar_renderizado(pasta, plano, r, dest)
        return r

    ritmo = dict(estilo["ritmo"])
    ritmo.update(plano.get("corte_pausas") or {})
    if plano.get("corte_pausas", {}).get("ativo") is False:
        ritmo["corte_pausas"] = False
    pecas, trechos = montar_linha_tempo(plano, transc, info.duracao, info.fps, ritmo)
    avisos = validar(plano, transc, pecas, estilo)   # antes de montar: falha cedo e barato
    _barrar_erros(avisos, plano)
    dur = duracao_saida(pecas)
    rosto = rosto_na_montagem(prep["analise"], info)
    print(f"→ {versao}: {len(trechos)} trecho(s), {len(pecas)} pedaço(s) após corte de pausas, {dur:.1f}s")
    montagem = montar(video, info, pecas, pasta / ".tmp", prep["analise"]["rosto_original"]["centro"][0])
    from .modelos import RENDERIZADORES, Contexto
    ctx = Contexto(plano=plano, estilo=estilo, transc=transc, pecas=pecas,
                   palavras=palavras_saida(pecas, transc), dur=dur, fps=info.fps, rosto=rosto,
                   res=resolucao_trabalho(info), montagem=montagem, pasta=pasta)
    cena = RENDERIZADORES[modelo](ctx)
    audio_de = None
    if modelo == "dinamico" or plano.get("dinamico"):
        from .dinamico import turbinar
        audio_de = turbinar(cena, ctx, completo=(modelo == "dinamico")).get("audio")
    fr = Fraction(info.fps)
    if previa:
        ini, d = previa
        ini = max(0.0, min(ini, dur - 0.5))
        n = int(round(min(d, dur - ini) * fr))
        dest = destino or caminho_livre(pasta / "previas" / f"{versao}_previa.mp4")
        dest.parent.mkdir(parents=True, exist_ok=True)
        stats = cena.renderizar(montagem, ctx.res, info.fps, dest, n, inicio=ini, audio_de=audio_de,
                                     progresso=False)
        png = dest.with_suffix(".png")
        cena.quadro_png(montagem, ctx.res, info.fps, ini + min(d, dur - ini) / 2, png)
        return {"versao": versao, "modelo": modelo, "arquivo": str(dest), "quadro": str(png),
                "inicio": ini, "duracao": n / float(fr)}
    dest = destino or caminho_livre(pasta / "videos" / f"{versao}.mp4")
    dest.parent.mkdir(parents=True, exist_ok=True)
    stats = cena.renderizar(montagem, ctx.res, info.fps, dest, ctx.n_quadros, audio_de=audio_de)
    if stats["ampliacao_max"] > 1.55:
        ctx.avisos.append(f"Ampliação máxima {stats['ampliacao_max']:.2f}× — pode perder nitidez.")
    leg = ctx.estilo["legenda"]
    resultado = {
        "versao": versao, "modelo": modelo, "variante": plano.get("variante"),
        "narrativa": plano.get("narrativa"), "modo": plano.get("modo"),
        "arquivo": str(dest), "duracao": round(dur, 3), "fps": info.fps,
        "trechos": [{"ordem": i + 1, "inicio_original": t["inicio"], "fim_original": t["fim"],
                     "papel": t.get("papel"), "texto": texto_entre(transc, t["inicio"], t["fim"])}
                    for i, t in enumerate(trechos)],
        "pecas": [{"orig": [round(p.orig_ini, 3), round(p.orig_fim, 3)],
                   "saida": [round(p.saida_ini, 3), round(p.saida_fim, 3)], "trecho": p.trecho + 1}
                  for p in pecas],
        "recursos_visuais": cena.registro,
        "legendas": [{"inicio": b["inicio"], "fim": b["fim"], "texto": " ".join(w["w"] for w in b["palavras"])}
                     for b in blocos_legenda(ctx.palavras, int(leg["max_caracteres"]), int(leg["max_linhas"]))],
        "estilo_usado": {k: estilo[k] for k in ("legenda", "ritmo", "cores", "fontes") if k in estilo},
        "ampliacao_max": stats["ampliacao_max"],
        "avisos": list(dict.fromkeys(avisos + ctx.avisos)),
        "tempo_render_s": round(time.time() - t_ini, 1),
        "transcricao_sha256": sha_transcricao(transc),   # o pacote de postagem confere a mesma revisão
    }
    _gravar_renderizado(pasta, plano, resultado, dest)
    return resultado


def _gravar_renderizado(pasta: Path, plano: dict, resultado: dict, dest: Path) -> None:
    gravar_json(pasta / "planos" / "renderizados" / f"{Path(dest).stem}.json",
                {"plano": plano, "resultado": resultado})
