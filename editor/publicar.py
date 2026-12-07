"""Pacote de postagem (item 12): para cada versão em vídeo, uma pasta pronta para publicar.

saida/<vídeo>/publicar/<versão>/
    <versão>.mp4        cópia do vídeo entregue (o original da entrega fica em videos/)
    capa.jpg            quadro nítido + título (capa_sem_texto.jpg: só o quadro)
    titulo.txt          título fiel (texto em tela já validado do plano, ou a 1ª frase dita)
    descricao.txt       descrição: texto do plano (B-roll/"descricao") ou a fala da montagem, literal
    legendas.srt        UTF-8, das palavras ditas com os tempos após todos os cortes (B-roll: sem SRT)
    manifesto.json      hashes, origem de cada texto, verificações (mesma revisão, SRT ≤ duração)

Nada é sobrescrito: um novo pacote da mesma versão vira <versão>_v2. A publicação é do usuário.
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
from datetime import datetime
from pathlib import Path

import numpy as np

from .util import ler_json, gravar_json, caminho_livre, fmt_tempo, normalizar, ErroEditor

SRT_MAX_CAR = 42          # por linha (padrão de legendas fechadas)
SRT_MAX_LINHAS = 2
DESCRICAO_MAX = 2200      # limite do Instagram/TikTok; acima disso, aviso
MARGEM_CORTE = 0.35       # a capa evita quadros perto de cortes (punch, flash, transição)


# ------------------------------------------------------------------ utilidades

def sha256(caminho: Path) -> str:
    h = hashlib.sha256()
    with open(caminho, "rb") as f:
        for bloco in iter(lambda: f.read(1 << 20), b""):
            h.update(bloco)
    return h.hexdigest()


def sha_transcricao(transc: dict) -> str:
    """Hash do que importa para as legendas: palavras e tempos."""
    from .transcricao import todas_palavras
    base = [(p["w"], p["inicio"], p["fim"]) for p in todas_palavras(transc)]
    return hashlib.sha256(json.dumps(base, ensure_ascii=False).encode("utf-8")).hexdigest()


def _renderizado(pasta: Path, versao: str) -> tuple[dict, Path]:
    p = pasta / "planos" / "renderizados" / f"{versao}.json"
    d = ler_json(p)
    if not d:
        raise ErroEditor(f"Não achei o registro da renderização de '{versao}' ({p.name}). Renderize antes.")
    return d, p


def _mp4_da_versao(pasta: Path, versao: str, res: dict) -> Path:
    candidatos = [pasta / "videos" / f"{versao}.mp4"]
    if res.get("arquivo"):
        candidatos.append(Path(res["arquivo"]))
    for c in candidatos:
        if c.exists():
            return c
    raise ErroEditor(f"O MP4 de '{versao}' não está em {pasta / 'videos'}.")


def versoes_de_video(pasta: Path) -> list[str]:
    """Versões em vídeo com registro de renderização e MP4 existente (as que podem virar pacote)."""
    out = []
    for r in sorted((pasta / "planos" / "renderizados").glob("*.json")):
        res = (ler_json(r) or {}).get("resultado", {})
        if res.get("tipo") == "imagens" or not res.get("arquivo"):
            continue
        if (pasta / "videos" / f"{r.stem}.mp4").exists():
            out.append(r.stem)
    return out


# ------------------------------------------------------------------ legendas (SRT)

def _pecas(res: dict):
    from .plano import Peca
    return [Peca(p["orig"][0], p["orig"][1], p["saida"][0], p["saida"][1], 0, 0, p["trecho"])
            for p in res.get("pecas", [])]


def _fmt_srt(t: float) -> str:
    ms = int(round(max(t, 0.0) * 1000))
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def _quebrar_linhas(txt: str, max_car: int = SRT_MAX_CAR) -> str:
    if len(txt) <= max_car:
        return txt
    palavras = txt.split()
    melhor, dif = txt, 10 ** 9
    for i in range(1, len(palavras)):
        a, b = " ".join(palavras[:i]), " ".join(palavras[i:])
        if len(a) <= max_car and len(b) <= max_car and abs(len(a) - len(b)) < dif:
            melhor, dif = a + "\n" + b, abs(len(a) - len(b))
    return melhor


def blocos_srt(res: dict, transc: dict, duracao: float) -> tuple[list[dict], str, list[str]]:
    """Blocos do SRT a partir das palavras ditas e dos pedaços do vídeo final.

    Mesma revisão: se a transcrição mudou depois da renderização (correções), usa as legendas
    gravadas no registro da renderização, que são o que de fato foi dito no vídeo naquele corte."""
    from .plano import palavras_saida, blocos_legenda
    avisos: list[str] = []
    origem = "palavras da transcrição remapeadas pelos cortes"
    sha_atual = sha_transcricao(transc)
    sha_render = res.get("transcricao_sha256")
    pecas = _pecas(res)
    blocos = []
    if pecas and (sha_render is None or sha_render == sha_atual):
        pal = palavras_saida(pecas, transc)
        blocos = [{"inicio": b["inicio"], "fim": b["fim"], "texto": " ".join(p["w"] for p in b["palavras"])}
                  for b in blocos_legenda(pal, SRT_MAX_CAR, SRT_MAX_LINHAS)]
        if sha_render is None and res.get("legendas"):
            # renderização antiga (sem hash): confere as palavras com as legendas gravadas
            a = normalizar(" ".join(b["texto"] for b in blocos)).split()
            b = normalizar(" ".join(x["texto"] for x in res["legendas"])).split()
            if a != b:
                blocos = []
                avisos.append("A transcrição foi corrigida depois desta renderização; o SRT usa as legendas "
                              "do vídeo como foi gerado. Para o texto corrigido, renderize de novo.")
    elif sha_render and sha_render != sha_atual:
        avisos.append("A transcrição foi corrigida depois desta renderização; o SRT usa as legendas do vídeo "
                      "como foi gerado. Para o texto corrigido, renderize de novo.")
    if not blocos and res.get("legendas"):
        origem = "legendas gravadas na renderização"
        blocos = [{"inicio": x["inicio"], "fim": x["fim"], "texto": x["texto"]} for x in res["legendas"]]
    # dentro da duração do MP4 e sem sobreposição
    out = []
    for b in blocos:
        ini, fim = float(b["inicio"]), min(float(b["fim"]), duracao)
        if out:
            ini = max(ini, out[-1]["fim"])
        if fim - ini < 0.05:
            continue
        out.append({"inicio": round(ini, 3), "fim": round(fim, 3), "texto": b["texto"].strip()})
    return out, origem, avisos


def gravar_srt(blocos: list[dict], destino: Path) -> None:
    linhas = []
    for i, b in enumerate(blocos, 1):
        linhas += [str(i), f"{_fmt_srt(b['inicio'])} --> {_fmt_srt(b['fim'])}", _quebrar_linhas(b["texto"]), ""]
    destino.write_text("\n".join(linhas), encoding="utf-8")


# ------------------------------------------------------------------ capa

def _cortes(res: dict) -> list[float]:
    return sorted({round(p["saida"][0], 3) for p in res.get("pecas", [])})


def tempo_original(res: dict, t: float) -> float | None:
    """Instante do original que aparece em t (segundos do vídeo final)."""
    for p in res.get("pecas", []):
        if p["saida"][0] <= t < p["saida"][1]:
            return p["orig"][0] + (t - p["saida"][0])
    return None


def fonte_capa(video: Path | None, mp4: Path, res: dict) -> str:
    """A capa sai do ORIGINAL (sem legendas nem letreiros queimados) quando a versão mostra a fala
    gravada; no B-roll (sem fala gravada) sai do próprio MP4."""
    if video is not None and Path(video).exists() and res.get("pecas") and res.get("modelo") != "broll":
        return "original"
    return "mp4"


def quadro_capa(video: Path | None, mp4: Path, res: dict, t: float, w: int = 1080, h: int = 1920) -> np.ndarray:
    from PIL import Image, ImageOps
    from .midia import sondar, quadro_numpy
    if fonte_capa(video, mp4, res) == "original":
        fonte, tt = Path(video), tempo_original(res, t)
        if tt is None:
            fonte, tt = mp4, t
    else:
        fonte, tt = mp4, t
    info = sondar(fonte)
    esc = max(w / info.largura, h / info.altura)
    lw, lh = max(2, int(round(info.largura * esc / 2)) * 2), max(2, int(round(info.altura * esc / 2)) * 2)
    q = quadro_numpy(fonte, float(tt), lw, lh)
    return np.asarray(ImageOps.fit(Image.fromarray(q), (w, h), Image.LANCZOS, centering=(0.5, 0.4)))


def imagens_broll(res: dict) -> list[Path]:
    from .broll import midias_apoio, EXT_IMAGEM
    return [p for p in midias_apoio(res.get("midias") or None) if p.suffix.lower() in EXT_IMAGEM]


def capa_broll(res: dict) -> Path | None:
    """B-roll: a imagem de apoio mais nítida usada no vídeo (o MP4 tem a frase queimada em todo quadro)."""
    import cv2
    melhor, nota = None, -1.0
    for p in imagens_broll(res):
        g = cv2.imdecode(np.fromfile(str(p), np.uint8), cv2.IMREAD_GRAYSCALE)
        if g is None:
            continue
        g = cv2.resize(g, (270, int(270 * g.shape[0] / g.shape[1])))
        v = float(cv2.Laplacian(g, cv2.CV_64F).var())
        if v > nota:
            melhor, nota = p, v
    return melhor


def candidatas_capa(video: Path | None, mp4: Path, res: dict, n: int = 6, amostras: int = 36) -> list[dict]:
    """Instantes (no vídeo final) com quadro mais nítido — variância do Laplaciano medida no quadro
    limpo (original), longe de cortes e flashes, espaçados pelo vídeo. Do melhor para o pior."""
    import cv2
    from .midia import sondar
    info = sondar(mp4)
    dur = info.duracao
    cortes = _cortes(res)
    ini, fim = min(1.0, dur * 0.1), max(dur - 0.8, 0.1)
    tempos = list(np.linspace(ini, fim, amostras)) if fim > ini else [dur / 2]
    tempos = [t for t in tempos if all(abs(t - c) > MARGEM_CORTE for c in cortes)] or tempos
    medidos = []
    for t in tempos:
        q = quadro_capa(video, mp4, res, float(t), 270, 480)
        g = cv2.cvtColor(q, cv2.COLOR_RGB2GRAY)
        regiao = g[int(480 * 0.12):int(480 * 0.72), :]     # área útil (fora das faixas dos botões)
        nitidez = float(cv2.Laplacian(regiao, cv2.CV_64F).var())
        medidos.append({"t": round(float(t), 2), "nitidez": round(nitidez, 1), "brilho": float(g.mean())})
    # descarta flashes: brilho muito acima da mediana
    med = float(np.median([m["brilho"] for m in medidos]))
    medidos = [m for m in medidos if m["brilho"] < med + 40] or medidos
    escolhidos: list[dict] = []
    espaco = max(dur / (n * 1.5), 1.5)
    for m in sorted(medidos, key=lambda x: -x["nitidez"]):
        if all(abs(m["t"] - e["t"]) >= espaco for e in escolhidos):
            to = tempo_original(res, m["t"]) if fonte_capa(video, mp4, res) == "original" else None
            escolhidos.append({"t": m["t"], "nitidez": m["nitidez"],
                               "t_original": None if to is None else round(to, 2)})
        if len(escolhidos) >= n:
            break
    return escolhidos


def miniaturas(video: Path | None, mp4: Path, res: dict, cands: list[dict], pasta: Path,
               largura: int = 216) -> list[Path]:
    from PIL import Image
    pasta.mkdir(parents=True, exist_ok=True)
    out = []
    for i, c in enumerate(cands, 1):
        p = pasta / f"capa_{i:02d}_{c['t']:.2f}s.jpg"
        Image.fromarray(quadro_capa(video, mp4, res, c["t"], largura, int(largura * 16 / 9))).save(p, quality=88)
        out.append(p)
    return out


def montar_capa(video: Path | None, mp4: Path, res: dict, t: float, titulo: str | None, estilo: dict,
                destino: Path) -> tuple[Path, Path]:
    """capa.jpg (quadro limpo + título dentro das margens seguras) e capa_sem_texto.jpg."""
    return _capa_de_quadro(quadro_capa(video, mp4, res, float(t)), titulo, estilo, destino)


def _capa_de_quadro(q: np.ndarray, titulo: str | None, estilo: dict, destino: Path) -> tuple[Path, Path]:
    from PIL import Image
    from . import texto as tx
    base = Image.fromarray(q).convert("RGBA")
    sem = destino.parent / "capa_sem_texto.jpg"
    base.convert("RGB").save(sem, quality=92)
    if titulo:
        mg = estilo.get("margens", {"topo": 230, "esquerda": 72, "direita": 150})
        c = estilo.get("cores", {})
        larg = 1080 - mg.get("esquerda", 72) - mg.get("direita", 150)
        bloco = tx.bloco_texto(titulo, tx.nome_fonte(estilo, "titulo"), 92, larg, cor="#FFFFFF",
                               max_linhas=3, fundo=c.get("primaria", "#1B2A4A") + "E6", minimo=56)
        x = mg.get("esquerda", 72) + (larg - bloco.width) // 2
        base.alpha_composite(bloco, (max(x, 0), mg.get("topo", 230) + 40))
    base.convert("RGB").save(destino, quality=92)
    return destino, sem


# ------------------------------------------------------------------ textos

def _titulo(plano: dict, res: dict, transc: dict) -> tuple[str, str]:
    for k in ("titulo_postagem", "gancho", "letreiro_inicial", "titulo", "pergunta"):
        v = plano.get(k)
        if isinstance(v, str) and v.strip():
            return v.strip(), f"plano.{k}"
    if (plano.get("capa") or {}).get("titulo"):
        return plano["capa"]["titulo"].strip(), "plano.capa.titulo"
    if plano.get("frase_inicial"):
        return plano["frase_inicial"].strip(), "plano.frase_inicial"
    trechos = res.get("trechos") or []
    if trechos:
        primeira = re.split(r"(?<=[.?!])\s", trechos[0]["texto"].strip())[0]
        if len(primeira.split()) <= 12:
            return primeira, "fala (1ª frase da montagem)"
    return "", "sem título (preencha titulo.txt)"


def _descricao(plano: dict, res: dict, titulo: str) -> tuple[str, str]:
    for k in ("descricao", "texto_postagem"):
        v = plano.get(k)
        if isinstance(v, str) and v.strip():
            return v.strip(), f"plano.{k}"
    fala = " ".join(t["texto"].strip() for t in res.get("trechos") or [])
    if not fala:
        return titulo, "título"
    repete = titulo and normalizar(fala).startswith(normalizar(titulo))
    return (titulo + "\n\n" if titulo and not repete else "") + fala, "fala da montagem (literal, na ordem do vídeo)"


# ------------------------------------------------------------------ pacote

def montar_pacote(video: Path, versao: str, capa_em: float | None = None, com_titulo_na_capa: bool = True) -> dict:
    from .midia import sondar
    from .util import pasta_saida
    from .estilo import estilo_para
    video = Path(video)
    pasta = pasta_saida(video)
    d, p_rend = _renderizado(pasta, versao)
    plano, res = d["plano"], d["resultado"]
    if res.get("tipo") == "imagens":
        raise ErroEditor(f"'{versao}' é carrossel (imagens): o pacote de postagem é para vídeos.")
    mp4 = _mp4_da_versao(pasta, versao, res)
    transc = ler_json(pasta / "transcricao.json") or {}
    info = sondar(mp4)
    sem_fala = res.get("modelo") == "broll"
    verificacoes, avisos = [], []

    # mesma revisão: o registro da renderização descreve este MP4
    dur_plano = float(res.get("duracao") or 0)
    tol = max(0.15, 2.0 / float(info.fps_float or 30))
    mesma = dur_plano > 0 and abs(info.duracao - dur_plano) <= tol
    verificacoes.append({"item": "registro da renderização corresponde ao MP4 (duração)", "ok": mesma,
                         "detalhe": f"MP4 {info.duracao:.3f}s × registro {dur_plano:.3f}s (tolerância {tol:.2f}s)"})
    if not mesma:
        raise ErroEditor(f"O MP4 de '{versao}' não corresponde ao registro da renderização "
                         f"({info.duracao:.2f}s × {dur_plano:.2f}s). Renderize de novo antes de empacotar.")

    destino = caminho_livre(pasta / "publicar" / versao)
    destino.mkdir(parents=True)
    copia = destino / mp4.name
    shutil.copy2(mp4, copia)
    sha_mp4 = sha256(mp4)
    verificacoes.append({"item": "cópia idêntica ao MP4 entregue", "ok": sha256(copia) == sha_mp4})

    # textos
    titulo, origem_titulo = _titulo(plano, res, transc)
    descricao, origem_desc = _descricao(plano, res, titulo)
    if sem_fala and not plano.get("texto_postagem"):
        p_post = pasta / "postagem_broll.txt"
        if p_post.exists() and p_post.read_text(encoding="utf-8").strip():
            descricao, origem_desc = p_post.read_text(encoding="utf-8").strip(), "postagem_broll.txt"
    (destino / "titulo.txt").write_text(titulo + "\n", encoding="utf-8")
    (destino / "descricao.txt").write_text(descricao + "\n", encoding="utf-8")
    if len(descricao) > DESCRICAO_MAX:
        avisos.append(f"Descrição com {len(descricao)} caracteres (Instagram/TikTok aceitam {DESCRICAO_MAX}). "
                      "Resuma sem tirar condições ou ressalvas.")
    if not titulo:
        avisos.append("Sem título no plano e a 1ª frase é longa: escreva o título em titulo.txt.")

    # legendas
    srt = None
    if sem_fala:
        verificacoes.append({"item": "versão sem fala (B-roll): SRT omitido", "ok": True})
    else:
        blocos, origem_srt, av = blocos_srt(res, transc, info.duracao)
        avisos += av
        if not blocos:
            avisos.append("Sem palavras para o SRT (a versão não tem fala transcrita?).")
        else:
            srt = destino / "legendas.srt"
            gravar_srt(blocos, srt)
            fim = blocos[-1]["fim"]
            verificacoes.append({"item": "legendas terminam dentro da duração do MP4", "ok": fim <= info.duracao + 1e-3,
                                 "detalhe": f"última legenda termina em {fim:.3f}s; MP4 {info.duracao:.3f}s"})
            texto_srt = srt.read_text(encoding="utf-8")
            verificacoes.append({"item": "SRT em UTF-8 legível", "ok": texto_srt.encode("utf-8").decode("utf-8") == texto_srt})

    # capa
    escolhida_por = "usuário" if capa_em is not None else "automática (quadro mais nítido)"
    cands = []
    img_broll = capa_broll(res) if sem_fala and capa_em is None else None
    if img_broll is not None:
        from PIL import Image, ImageOps
        estilo = estilo_para("broll", plano.get("estilo"))
        q = np.asarray(ImageOps.fit(Image.open(img_broll).convert("RGB"), (1080, 1920), Image.LANCZOS))
        capa, capa_sem = _capa_de_quadro(q, titulo if com_titulo_na_capa else None, estilo, destino / "capa.jpg")
        fonte_txt, capa_em = f"imagem de apoio {img_broll.name}", None
        escolhida_por = "automática (imagem de apoio mais nítida)"
    if img_broll is None and capa_em is None:
        cands = candidatas_capa(video, mp4, res)
        capa_em = cands[0]["t"] if cands else info.duracao / 3
    if img_broll is None:
        capa_em = float(min(max(capa_em, 0.0), max(info.duracao - 0.05, 0.0)))
        estilo = estilo_para(res.get("modelo", "fala_direta"), plano.get("estilo"))
        origem = fonte_capa(video, mp4, res)
        # quadro do MP4 (B-roll) já tem texto queimado: não sobrepõe o título
        tit_capa = titulo if com_titulo_na_capa and origem == "original" else None
        capa, capa_sem = montar_capa(video, mp4, res, capa_em, tit_capa, estilo, destino / "capa.jpg")
        fonte_txt = "gravação original (quadro sem legendas)" if origem == "original" else "MP4 da versão"
        if origem != "original" and com_titulo_na_capa and titulo:
            avisos.append("Capa tirada do próprio MP4 (já tem texto na tela): o título não foi sobreposto.")
    perto = [c for c in _cortes(res) if capa_em is not None and abs(c - capa_em) <= MARGEM_CORTE]
    if perto:
        avisos.append(f"A capa ({capa_em:.2f}s) está perto de um corte ({perto[0]:.2f}s): confira se o quadro "
                      "não pegou transição ou flash.")

    amostra = "AMOSTRA DE TESTE" in video.name.upper()
    arquivos = {}
    for f in sorted(destino.iterdir()):
        arquivos[f.name] = sha256(f)
    manifesto = {
        "versao": versao,
        "pacote": destino.name,
        "criado_em": datetime.now().isoformat(timespec="seconds"),
        "amostra_sintetica": amostra,
        "sem_fala": sem_fala,
        "revisao": {
            "mp4_entregue": str(mp4.name), "mp4_sha256": sha_mp4,
            "registro_renderizacao": p_rend.name, "registro_sha256": sha256(p_rend),
            "transcricao_sha256_render": res.get("transcricao_sha256"),
            "transcricao_sha256_atual": sha_transcricao(transc) if transc else None,
            "duracao_mp4": round(info.duracao, 3), "duracao_registro": dur_plano,
        },
        "titulo": {"texto": titulo, "origem": origem_titulo},
        "descricao": {"origem": origem_desc, "caracteres": len(descricao)},
        "legendas": None if srt is None else {"arquivo": srt.name, "origem": origem_srt, "blocos": len(blocos)},
        "capa": {"em_segundos": None if capa_em is None else round(capa_em, 2), "escolhida_por": escolhida_por,
                 "fonte": fonte_txt,
                 "em_segundos_no_original": (None if capa_em is None or fonte_capa(video, mp4, res) != "original"
                                             else tempo_original(res, capa_em)),
                 "candidatas": cands, "titulo_na_capa": bool(titulo and com_titulo_na_capa and
                                         (img_broll is not None or fonte_capa(video, mp4, res) == "original"))},
        "arquivos": arquivos,
        "verificacoes": verificacoes,
        "avisos": avisos,
        "publicacao": "feita pelo usuário (o editor não publica)",
    }
    gravar_json(destino / "manifesto.json", manifesto)
    ok = all(v["ok"] for v in verificacoes)
    return {"versao": versao, "pasta": destino, "ok": ok, "manifesto": manifesto, "avisos": avisos}


def resumo(r: dict) -> list[str]:
    m = r["manifesto"]
    linhas = [f"{'✔' if r['ok'] else '✖'} {m['versao']} → {r['pasta']}"
              + ("  [AMOSTRA SINTÉTICA]" if m["amostra_sintetica"] else "")]
    linhas.append(f"   título: {m['titulo']['texto'] or '(vazio)'}  [{m['titulo']['origem']}]")
    em = m["capa"]["em_segundos"]
    linhas.append(f"   capa: {m['capa']['fonte']}" + (f" em {fmt_tempo(em)}" if em is not None else "")
                  + f" ({m['capa']['escolhida_por']})")
    linhas.append("   legendas: " + ("sem fala — SRT omitido" if m["sem_fala"] else
                                       (f"{m['legendas']['blocos']} blocos" if m["legendas"] else "nenhuma")))
    for v in m["verificacoes"]:
        if not v["ok"]:
            linhas.append(f"   ✖ {v['item']}: {v.get('detalhe', '')}")
    for a in r["avisos"]:
        linhas.append(f"   ⚠ {a}")
    return linhas
