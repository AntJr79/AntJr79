"""Plano de montagem: resolve trechos, corta pausas, monta a linha do tempo
(original → saída), remapeia palavras e letreiros e valida fidelidade.

Tempos "no original" ficam no plano; os tempos na saída são recalculados a cada
renderização (depois de cada corte) e gravados em plano_renderizado.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from fractions import Fraction

from .transcricao import todas_palavras
from .util import ErroEditor, normalizar

# negativas, exceções e condições: se a frase falada tem, o texto em tela derivado dela também deve ter
NEGATIVAS = {"nao", "nunca", "nem", "jamais", "nenhum", "nenhuma", "sem", "exceto", "salvo",
             "menos", "somente", "apenas", "so", "desde", "caso", "condicao", "condicoes", "se"}


@dataclass
class Peca:
    orig_ini: float
    orig_fim: float
    saida_ini: float
    saida_fim: float
    frame_ini: int       # quadro inicial no original (na cadência de saída)
    n_frames: int
    trecho: int


# ----------------------------------------------------------------- trechos

def _ids_frases(spec) -> list[str]:
    if isinstance(spec, str):
        spec = [spec]
    ids = []
    for s in spec:
        m = re.fullmatch(r"F(\d+)\s*-\s*F?(\d+)", s.strip())
        if m:
            a, b = int(m.group(1)), int(m.group(2))
            ids += [f"F{i:02d}" for i in range(a, b + 1)]
        else:
            ids.append(s.strip())
    return ids


def resolver_trechos(plano: dict, transc: dict, duracao: float) -> list[dict]:
    """Devolve a lista de trechos na ordem final, com inicio/fim no original."""
    frases = {f["id"]: f for f in transc["frases"]}
    pal = todas_palavras(transc)
    trechos = plano.get("trechos") or []
    if not trechos or plano.get("variante") == "integral":
        if not pal:
            raise ErroEditor("A transcrição não tem palavras.")
        trechos = [{"inicio": pal[0]["inicio"], "fim": pal[-1]["fim"], "papel": "integral"}]
    saida = []
    for i, t in enumerate(trechos):
        t = dict(t)
        if "frases" in t:
            ids = _ids_frases(t["frases"])
            falt = [x for x in ids if x not in frases]
            if falt:
                raise ErroEditor(f"Trecho {i + 1}: frases inexistentes {falt}")
            t["inicio"] = min(frases[x]["inicio"] for x in ids)
            t["fim"] = max(frases[x]["fim"] for x in ids)
        if "inicio" not in t or "fim" not in t:
            raise ErroEditor(f"Trecho {i + 1} precisa de 'frases' ou de 'inicio' e 'fim'.")
        ini, fim = float(t["inicio"]), float(t["fim"])
        if not (0 <= ini < fim <= duracao + 0.05):
            raise ErroEditor(f"Trecho {i + 1} fora da gravação: {ini}–{fim} (duração {duracao:.2f}s)")
        # ajusta às bordas das palavras para não cortar no meio de uma palavra
        dentro = [p for p in pal if p["fim"] > ini + 0.02 and p["inicio"] < fim - 0.02]
        if dentro:
            ini = min(ini, dentro[0]["inicio"]) if dentro[0]["inicio"] - ini < 0.3 else ini
            fim = max(fim, dentro[-1]["fim"])
        t["inicio"], t["fim"] = round(ini, 3), round(min(fim, duracao), 3)
        t["indice"] = i
        saida.append(t)
    return saida


def _subdividir_por_pausas(t: dict, pal: list[dict], ritmo: dict, duracao: float) -> list[tuple]:
    ini, fim = t["inicio"], t["fim"]
    ws = [p for p in pal if p["inicio"] >= ini - 0.05 and p["fim"] <= fim + 0.05]
    pad_ini, pad_fim = 0.10, 0.20
    if not ws:
        return [(ini, fim)]
    anteriores = [p["fim"] for p in pal if p["fim"] <= ws[0]["inicio"] and p is not ws[0]]
    seguintes = [p["inicio"] for p in pal if p["inicio"] >= ws[-1]["fim"] and p is not ws[-1]]
    lim_a = (max(anteriores) + 0.03) if anteriores else 0.0
    lim_b = (min(seguintes) - 0.03) if seguintes else duracao
    a = max(lim_a, min(ini, ws[0]["inicio"] - pad_ini), 0.0)
    b_final = min(duracao, lim_b, max(fim, ws[-1]["fim"] + pad_fim))
    b_final = max(b_final, ws[-1]["fim"])
    if not ritmo.get("corte_pausas", True):
        return [(a, b_final)]
    limite, respiro = float(ritmo.get("limite_pausa", 0.55)), float(ritmo.get("respiro", 0.22))
    partes = []
    for p, q in zip(ws, ws[1:]):
        gap = q["inicio"] - p["fim"]
        if gap > limite:
            # mantém um respiro natural: parte depois da palavra, parte antes da seguinte
            partes.append((a, p["fim"] + respiro * 0.6))
            a = q["inicio"] - respiro * 0.4
    partes.append((a, b_final))
    return partes


def montar_linha_tempo(plano: dict, transc: dict, duracao: float, fps: str,
                       ritmo: dict) -> tuple[list[Peca], list[dict]]:
    fr = Fraction(fps)
    pal = todas_palavras(transc)
    trechos = resolver_trechos(plano, transc, duracao)
    total_frames_orig = int(duracao * fr)
    pecas: list[Peca] = []
    frames_saida = 0
    for t in trechos:
        for (a, b) in _subdividir_por_pausas(t, pal, ritmo, duracao):
            f0 = int(round(a * fr))
            f1 = min(int(round(b * fr)), total_frames_orig)
            n = f1 - f0
            if n < 2:
                continue
            s0 = float(Fraction(frames_saida) / fr)
            s1 = float(Fraction(frames_saida + n) / fr)
            pecas.append(Peca(float(Fraction(f0) / fr), float(Fraction(f1) / fr), s0, s1, f0, n,
                              t["indice"]))
            frames_saida += n
    if not pecas:
        raise ErroEditor("O plano não gerou nenhum trecho utilizável.")
    return pecas, trechos


def duracao_saida(pecas: list[Peca]) -> float:
    return pecas[-1].saida_fim if pecas else 0.0


def mapear(pecas: list[Peca], t: float, trecho: int | None = None) -> float | None:
    """Tempo no original → tempo na saída. Num trecho de pausa removida, vai para
    o próximo instante mantido. Fora da montagem devolve None."""
    cand = [p for p in pecas if trecho is None or p.trecho == trecho]
    for p in cand:
        if p.orig_ini - 1e-6 <= t <= p.orig_fim + 1e-6:
            return p.saida_ini + (t - p.orig_ini)
    # pausa cortada dentro de um trecho: próximo pedaço do mesmo trecho
    for i, p in enumerate(cand):
        if p.orig_ini > t:
            ant = cand[i - 1] if i else None
            if ant and ant.trecho == p.trecho and ant.orig_fim < t:
                return p.saida_ini
            break
    return None


def palavras_saida(pecas: list[Peca], transc: dict) -> list[dict]:
    """Palavras com tempos recalculados após os cortes (base das legendas)."""
    pal = todas_palavras(transc)
    fim_trecho: dict[int, float] = {}
    for pc in pecas:
        fim_trecho[pc.trecho] = pc.saida_fim   # pedaços do mesmo trecho são consecutivos
    saida = []
    for pc in pecas:
        for p in pal:
            meio = (p["inicio"] + p["fim"]) / 2
            if pc.orig_ini <= meio < pc.orig_fim:
                ini = pc.saida_ini + max(0.0, p["inicio"] - pc.orig_ini)
                fim = pc.saida_ini + min(pc.orig_fim, p["fim"]) - pc.orig_ini
                saida.append({"w": p["w"], "inicio": round(ini, 3), "fim": round(max(fim, ini + 0.05), 3),
                              "orig": p["inicio"], "trecho": pc.trecho,
                              "fim_trecho": round(fim_trecho[pc.trecho], 3),
                              "fim_peca": round(pc.saida_fim, 3)})
    return saida


# ----------------------------------------------------------------- elementos

def _achar_palavra(transc: dict, palavra: str, depois: float = 0.0) -> float | None:
    alvo = normalizar(palavra).split()
    if not alvo:
        return None
    pal = todas_palavras(transc)
    norm = [normalizar(p["w"]) for p in pal]
    for i in range(len(pal)):
        if pal[i]["inicio"] < depois:
            continue
        if norm[i:i + len(alvo)] == alvo:
            return pal[i]["inicio"]
    return None


def tempo_elemento(el: dict, pecas: list[Peca], transc: dict, dur_saida: float) -> tuple[float, float] | None:
    """Resolve quando um elemento (letreiro, item, zoom...) aparece e some, na saída."""
    frases = {f["id"]: f for f in transc["frases"]}
    trecho = el.get("trecho")
    t0 = None
    if "saida_inicio" in el:
        t0 = float(el["saida_inicio"])
    else:
        orig = None
        if "em" in el:
            orig = float(el["em"])
        elif "frase" in el:
            orig = frases[el["frase"]]["inicio"]
        if "palavra" in el:
            achado = _achar_palavra(transc, el["palavra"], orig if orig is not None else float(el.get("depois", 0)))
            if achado is not None:
                orig = achado
        if orig is None:
            return None
        t0 = mapear(pecas, orig, trecho)
        if t0 is None:
            return None
    if "saida_fim" in el:
        t1 = float(el["saida_fim"])
    elif el.get("ate_fim"):
        t1 = dur_saida
    elif "ate" in el or "ate_frase" in el:
        orig1 = float(el["ate"]) if "ate" in el else frases[el["ate_frase"]]["fim"]
        t1 = mapear(pecas, orig1, trecho)
        if t1 is None:
            t1 = t0 + float(el.get("duracao", 2.5))
    else:
        t1 = t0 + float(el.get("duracao", 2.5))
    t0 = max(0.0, min(t0, dur_saida))
    t1 = max(t0 + 0.2, min(t1, dur_saida))
    return round(t0, 3), round(t1, 3)


# ----------------------------------------------------------------- legendas

def blocos_legenda(palavras: list[dict], max_car: int, max_linhas: int,
                   ocultar: list[tuple] | None = None) -> list[dict]:
    blocos, atual = [], []

    def fechar():
        if atual:
            blocos.append(list(atual))
            atual.clear()

    limite = max_car * max_linhas
    for i, p in enumerate(palavras):
        if atual:
            texto = " ".join(x["w"] for x in atual + [p])
            gap = p["inicio"] - atual[-1]["fim"]
            if len(texto) > limite or gap > 0.45 or p.get("trecho") != atual[-1].get("trecho"):
                fechar()
        atual.append(p)
        if re.search(r"[.!?…]$", p["w"]) or (re.search(r"[,;:]$", p["w"]) and len(atual) >= 3):
            fechar()
    fechar()
    saida = []
    for i, b in enumerate(blocos):
        ini = b[0]["inicio"]
        fim = b[-1]["fim"] + 0.35
        if i + 1 < len(blocos):
            fim = min(fim, blocos[i + 1][0]["inicio"])
        if "fim_peca" in b[-1]:
            fim = min(fim, b[-1]["fim_peca"])     # nem atravessa um corte de pausa
        if "fim_trecho" in b[-1]:
            fim = min(fim, b[-1]["fim_trecho"])   # a legenda não atravessa o corte para outro trecho
        saida.append({"inicio": round(ini, 3), "fim": round(max(fim, ini + 0.3), 3),
                      "palavras": [{"w": x["w"], "inicio": x["inicio"], "fim": x["fim"]} for x in b]})
    if ocultar:
        saida = [s for s in saida if not any(a <= (s["inicio"] + s["fim"]) / 2 <= b for a, b in ocultar)]
    return saida


# ----------------------------------------------------------------- validação

def _numeros(txt: str) -> set[str]:
    return set(re.findall(r"\d+(?:[.,]\d+)?", txt))


NUM_EXTENSO = {"um": "1", "uma": "1", "dois": "2", "duas": "2", "tres": "3", "quatro": "4", "cinco": "5",
               "seis": "6", "sete": "7", "oito": "8", "nove": "9", "dez": "10", "cem": "100",
               "mil": "1000", "primeiro": "1", "segundo": "2", "terceiro": "3", "quarto": "4"}


def validar(plano: dict, transc: dict, pecas: list[Peca], estilo: dict) -> list[str]:
    """Verifica fidelidade dos textos em tela à fala efetivamente usada."""
    avisos = []
    pal_usadas = palavras_saida(pecas, transc)
    falado_usado = " ".join(p["w"] for p in pal_usadas)
    falado_todo = " ".join(p["w"] for p in todas_palavras(transc))
    norm_usado = set(normalizar(falado_usado).split())
    nums_falados = _numeros(falado_todo) | {NUM_EXTENSO[w] for w in normalizar(falado_todo).split()
                                             if w in NUM_EXTENSO}
    max_pal = int(estilo.get("lousa", {}).get("max_palavras_item", 8))
    textos = []
    for el in plano.get("elementos", []):
        for k in ("texto", "titulo", "pergunta", "rotulo_data"):
            if el.get(k):
                textos.append((el.get("tipo", "?"), el[k], el))
    for nome in ("letreiro_inicial", "pergunta", "titulo", "gancho"):
        if isinstance(plano.get(nome), str):
            textos.append((nome, plano[nome], {}))
    for tipo, txt, el in textos:
        for n in _numeros(txt) - nums_falados:
            avisos.append(f"ERRO: número '{n}' em {tipo} ('{txt}') não aparece na fala.")
        palavras = [w for w in normalizar(txt).split() if len(w) > 3]
        if palavras and tipo not in ("pergunta", "cartao_pergunta", "fechamento", "capa"):
            cobertura = sum(w in norm_usado for w in palavras) / len(palavras)
            if cobertura < 0.4 and not el.get("editorial"):
                avisos.append(f"AVISO: {tipo} '{txt}' tem pouca correspondência com a fala usada "
                              f"({cobertura:.0%}). Confirme a fidelidade ou marque \"editorial\": true.")
        if tipo.startswith("lousa") and len(txt.split()) > max_pal:
            avisos.append(f"AVISO: item de lousa com {len(txt.split())} palavras (máx. {max_pal}): '{txt}'.")
        if el.get("frase"):
            fr = next((f for f in transc["frases"] if f["id"] == el["frase"]), None)
            if fr:
                neg_fala = NEGATIVAS & set(normalizar(fr["texto"]).split())
                # considera todos os textos em tela derivados da mesma frase
                irmaos = " ".join(x.get("texto", "") for x in plano.get("elementos", [])
                                  if x.get("frase") == el["frase"])
                neg_txt = NEGATIVAS & set(normalizar(irmaos).split())
                if neg_fala and not neg_txt and tipo not in ("zoom",):
                    avisos.append(f"AVISO: a frase {el['frase']} tem negativa/exceção "
                                  f"({', '.join(sorted(neg_fala))}) que não aparece em '{txt}'. Confira se o texto "
                                  "em tela não perdeu uma negativa, exceção ou condição.")
    # cortes no meio de frases
    for t in resolver_trechos(plano, transc, transc.get("duracao_audio", 1e9)):
        for p in todas_palavras(transc):
            if p["inicio"] < t["inicio"] < p["fim"] - 0.03 or p["inicio"] + 0.03 < t["fim"] < p["fim"]:
                avisos.append(f"AVISO: trecho {t['indice'] + 1} corta a palavra '{p['w']}'.")
    return avisos
