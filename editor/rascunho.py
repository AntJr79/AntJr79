"""Rascunho automático de planos a partir da transcrição.

É um ponto de partida heurístico. As decisões editoriais finais são tomadas na
sessão do Claude Code (ver CLAUDE.md): ler a transcrição e os quadros, revisar os
trechos, a ordem e os textos em tela, e só então renderizar.
Todos os textos gerados aqui são recortes literais da fala (marcados "revisar").
"""
from __future__ import annotations

import re

from .catalogo import MODELOS
from .util import normalizar

RE_LISTA = re.compile(r"^(primeiro|segundo|terceiro|quarto|quinto|passo\s+(\d+|um|dois|tres|quatro|cinco)|"
                      r"em primeiro lugar|depois|por fim|por ultimo)\b")
RE_CONCL = re.compile(r"^(entao|resumindo|portanto|ou seja|em resumo|concluindo|a resposta)")
RE_COND = re.compile(r"^(e |mas |desde que|exceto|salvo|so se|porem|contudo|desde)")
RE_CTA = re.compile(r"(nos comentarios|comente|me siga|siga o perfil|siga a pagina|compartilhe|salve este|"
                    r"salve o video|link na bio)")
PALAVRAS_FRACAS = {"a", "o", "as", "os", "um", "uma", "de", "da", "do", "das", "dos", "e", "que", "para",
                   "como", "em", "no", "na", "nos", "nas", "com", "pela", "pelo", "às", "aos", "ao", "à", "se"}
RE_FILLER = re.compile(r"^(essa e uma das duvidas|hoje (eu )?vou|ola|oi |fala pessoal|bom dia|boa tarde)")


def classificar(transc: dict) -> list[dict]:
    out = []
    for f in transc["frases"]:
        n = normalizar(f["texto"])
        c = {"id": f["id"], "inicio": f["inicio"], "fim": f["fim"], "texto": f["texto"], "tipos": set()}
        if f["texto"].strip().endswith("?"):
            c["tipos"].add("pergunta")
        if RE_LISTA.search(n):
            c["tipos"].add("lista")
        if RE_CONCL.search(n):
            c["tipos"].add("conclusao")
        if RE_COND.search(n):
            c["tipos"].add("condicao")
        if RE_CTA.search(n):
            c["tipos"].add("cta")
        if RE_FILLER.search(n):
            c["tipos"].add("filler")
        if n.startswith("a resposta"):
            c["tipos"].add("resposta")
        c["anos"] = re.findall(r"\b(1[89]\d\d|20\d\d)\b", f["texto"])
        out.append(c)
    return out


def _bloco_conclusao(cls: list[dict]) -> list[str]:
    """Conclusão + condição indispensável que vem logo depois."""
    for i, c in enumerate(cls):
        if "conclusao" in c["tipos"]:
            ids = [c["id"]]
            if i + 1 < len(cls) and "condicao" in cls[i + 1]["tipos"]:
                ids.append(cls[i + 1]["id"])
            return ids
    return []


def curto(texto: str, max_pal: int = 8) -> str:
    """Primeira oração da frase sem o marcador de enumeração (literal)."""
    t = re.sub(r"^(Primeiro|Segundo|Terceiro|Quarto|Quinto|Passo\s+\w+|Em primeiro lugar|Depois|Por fim)[,:]?\s*",
               "", texto.strip(), flags=re.I)
    t = re.sub(r"^((então|entao)[,]?\s*)?(resumindo|portanto|ou seja|em resumo|a resposta( curta)? é)[,:]?\s*",
               "", t, flags=re.I)
    oracao = re.split(r"[.;:!?]", t)[0]
    palavras = oracao.split()
    if len(palavras) > max_pal:
        partes = re.split(r",", oracao)
        palavras = partes[0].split()
    if max_pal < len(palavras) <= max_pal + 3:
        pass   # cortar mudaria o sentido ("ligado" sem "às finalidades"): mantém a oração inteira
    elif len(palavras) > max_pal:
        palavras = palavras[:max_pal]
        # não termina em artigo/preposição ("ligado às")
        while len(palavras) > 2 and palavras[-1].lower().strip(",") in PALAVRAS_FRACAS:
            palavras.pop()
    r = " ".join(palavras).strip(" ,")
    return r[:1].upper() + r[1:]


def ordem(cls: list[dict], narrativa: str, alvo_s: float = 75.0) -> list[dict]:
    uteis = [c for c in cls if "filler" not in c["tipos"]]
    concl = _bloco_conclusao(cls)
    if narrativa == "resposta_primeiro" and concl:
        cabeca = [c for c in cls if c["id"] in concl]
        resto = [c for c in uteis if c["id"] not in concl]
        seq = cabeca + resto
    elif narrativa == "abertura_central":
        perg = [c for c in uteis if "pergunta" in c["tipos"]][:1]
        seq = perg + [c for c in uteis if c not in perg]
    else:
        seq = uteis
    # limita a duração (corte curto) mantendo pergunta, conclusão e condição
    total, escolhidas = 0.0, []
    for c in seq:
        d = c["fim"] - c["inicio"]
        essencial = c["tipos"] & {"pergunta", "conclusao", "condicao", "resposta"}
        if total + d > alvo_s and not essencial:
            continue
        escolhidas.append(c)
        total += d
    return escolhidas


def _agrupar(seq: list[dict], cls: list[dict]) -> list[dict]:
    """Junta frases consecutivas do original num mesmo trecho."""
    pos = {c["id"]: i for i, c in enumerate(cls)}
    trechos = []
    for c in seq:
        if trechos and pos[c["id"]] == pos[trechos[-1]["frases"][-1]] + 1:
            trechos[-1]["frases"].append(c["id"])
        else:
            trechos.append({"frases": [c["id"]]})
    return trechos


def sugerir_modelos(cls: list[dict]) -> list[dict]:
    lista = [c for c in cls if "lista" in c["tipos"]]
    anos = sum(len(c["anos"]) for c in cls)
    sug = [{"modelo": "dinamico", "variante": None, "narrativa": "abertura_central"}]
    if len(lista) >= 2:
        sug.append({"modelo": "tela_dividida", "variante": "rosto_cima", "narrativa": "cronologica"})
    if _bloco_conclusao(cls):
        sug.append({"modelo": "fala_direta", "variante": None, "narrativa": "resposta_primeiro"})
    if anos >= 2:
        sug.append({"modelo": "linha_do_tempo", "variante": "fala_cima", "narrativa": "cronologica"})
    elif len(lista) >= 2:
        sug.append({"modelo": "miniaula", "variante": None, "narrativa": "cronologica"})
    if any("pergunta" in c["tipos"] for c in cls):
        sug.append({"modelo": "caixinha", "variante": None, "narrativa": "abertura_central"})
    return sug[:4]


def planos(transc: dict, pedidos: list[dict], modo: str, narrativa_global: str | None) -> list[dict]:
    cls = classificar(transc)
    perg = next((c for c in cls if "pergunta" in c["tipos"]), None)
    lista = [c for c in cls if "lista" in c["tipos"]]
    concl = _bloco_conclusao(cls)
    base_trechos = None
    if modo == "mesmo_trecho":
        base_trechos = _agrupar(ordem(cls, narrativa_global or "abertura_central"), cls)
    saida = []
    contagem: dict[str, int] = {}
    for k, ped in enumerate(pedidos, 1):
        mod = ped["modelo"]
        narr = narrativa_global or ped.get("narrativa") or MODELOS[mod]["narrativa_padrao"] or "cronologica"
        contagem[mod] = contagem.get(mod, 0) + 1
        sufixo = (ped.get("variante") or "") + ("_resposta_primeiro" if narr == "resposta_primeiro" else "")
        nome = f"{k:02d}_{mod}" + (f"_{sufixo}" if sufixo else "")
        p = {"versao": nome.strip("_"), "modelo": mod, "variante": ped.get("variante"), "narrativa": narr,
             "modo": modo, "origem": "rascunho automático — revisar", "elementos": []}
        if mod not in ("broll", "carrossel"):
            p["trechos"] = base_trechos or _agrupar(ordem(cls, narr), cls)
        titulo = perg["texto"] if perg else (cls[0]["texto"] if cls else "")
        if mod in ("fala_direta", "duplicada"):
            if perg and len(perg["texto"].split()) <= 7:
                p["letreiro_inicial"] = perg["texto"]
            for c in [c for c in cls if c["id"] in concl][:2]:
                p["elementos"].append({"tipo": "zoom", "frase": c["id"], "ate_frase": c["id"]})
        elif mod == "dinamico":
            if perg and len(perg["texto"].split()) <= 8:
                p["gancho"] = perg["texto"]
            for c in [c for c in cls if c["id"] in concl][:2]:
                p["elementos"].append({"tipo": "zoom", "frase": c["id"], "ate_frase": c["id"]})
            p["efeitos_sonoros"] = True
        elif mod == "caixinha":
            p["pergunta"] = perg["texto"] if perg else "Qual é o ponto central deste vídeo?"
            p["origem_pergunta"] = "fala" if perg else "editorial"
            p["revisar"] = [] if perg else ["pergunta"]
        elif mod == "tela_dividida":
            p["painel"] = {"tipo": "checklist", "titulo": curto(titulo, 7) if perg else ""}
            for c in lista:
                p["elementos"].append({"tipo": "item", "frase": c["id"], "texto": curto(c["texto"]), "revisar": True})
        elif mod in ("miniaula",):
            for c in lista:
                p["elementos"].append({"tipo": "etapa", "frase": c["id"], "texto": curto(c["texto"]),
                                       "duracao": 2.2, "revisar": True})
        elif mod == "lousa":
            p["titulo"] = curto(titulo, 6) if perg else None
            for i, c in enumerate(lista):
                p["elementos"].append({"tipo": "lousa_palavra", "frase": c["id"], "texto": curto(c["texto"], 6),
                                       "seta": i > 0, "revisar": True})
            for cid in concl[:1]:
                c = next(x for x in cls if x["id"] == cid)
                p["elementos"].append({"tipo": "lousa_caixa", "frase": cid, "texto": curto(c["texto"], 6),
                                       "revisar": True})
        elif mod == "linha_do_tempo":
            marcos = [c for c in cls if c["anos"]] or lista
            for c in marcos:
                el = {"tipo": "marco", "frase": c["id"], "texto": curto(c["texto"], 6), "revisar": True}
                if c["anos"]:
                    el["data"] = c["anos"][0]
                    el["palavra"] = c["anos"][0]
                p["elementos"].append(el)
        elif mod == "audiograma":
            p["titulo"] = perg["texto"] if perg else curto(titulo, 7)
        elif mod == "carrossel":
            p["capa"] = {"titulo": titulo, "subtitulo": None}
            p["paginas"] = [{"frase": c["id"], "citacao": True} for c in (lista or cls[:5])]
            if concl:
                p["paginas"].append({"titulo": "Resumo", "frase": concl[0], "citacao": True})
        elif mod == "broll":
            p["frase_inicial"] = titulo
            p["texto_postagem"] = " ".join(c["texto"] for c in cls if "filler" not in c["tipos"])
        saida.append(p)
    return saida
