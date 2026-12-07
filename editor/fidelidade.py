"""Fidelidade dos textos em tela à fala que REALMENTE aparece no vídeo (item 01).

Cada texto editorial (letreiro, gancho, item de painel, cartão, capa, página de carrossel...)
é conferido contra o trecho que o sustenta na montagem — não contra a gravação inteira:

- números: valor + unidade + referente ("30 dias" ≠ "30%" ≠ "art. 30"); grafias equivalentes
  são normalizadas ("trinta dias" = "30 dias", "R$ 500" = "500 reais", "13.709" = "13709");
- negativas: omitir uma negativa da fala, ou acrescentar uma que a fala não tem, é ERRO quando
  o texto repete o mesmo predicado ("não paga" → "Paga"); sem predicado em comum, vai para REVISAR;
- ressalvas: uma conclusão cuja condição está na mesma frase ou até duas frases depois
  ("desde que", "exceto", "salvo"...) — ou vinculada no plano por "condicoes" — exige que a
  condição esteja no corte. Condição forte fora do corte = ERRO; ressalva fraca ("mas...") = REVISAR;
- etiquetas de interface ("1/3", numeração de lista, "apresentacao": true) não são afirmações.

Resultado: lista de mensagens "ERRO: ...", "REVISAR: ..." e "AVISO: ...". Cada mensagem cita a
frase da fala (ID, tempo e texto) para conferência.
"""
from __future__ import annotations

import re

from .util import normalizar, fmt_tempo

# ------------------------------------------------------------------ números por extenso (pt-BR)

UNIDADES_NUM = {
    "zero": 0, "um": 1, "uma": 1, "dois": 2, "duas": 2, "tres": 3, "quatro": 4, "cinco": 5, "seis": 6,
    "sete": 7, "oito": 8, "nove": 9, "dez": 10, "onze": 11, "doze": 12, "treze": 13, "quatorze": 14,
    "catorze": 14, "quinze": 15, "dezesseis": 16, "dezessete": 17, "dezoito": 18, "dezenove": 19,
    "vinte": 20, "trinta": 30, "quarenta": 40, "cinquenta": 50, "sessenta": 60, "setenta": 70,
    "oitenta": 80, "noventa": 90, "cem": 100, "cento": 100, "duzentos": 200, "duzentas": 200,
    "trezentos": 300, "trezentas": 300, "quatrocentos": 400, "quatrocentas": 400, "quinhentos": 500,
    "quinhentas": 500, "seiscentos": 600, "seiscentas": 600, "setecentos": 700, "setecentas": 700,
    "oitocentos": 800, "oitocentas": 800, "novecentos": 900, "novecentas": 900,
}
MULTIPLICADORES = {"mil": 1000, "milhao": 1_000_000, "milhoes": 1_000_000, "bilhao": 10**9, "bilhoes": 10**9}
ORDINAIS = {"primeiro": 1, "primeira": 1, "segundo": 2, "segunda": 2, "terceiro": 3, "terceira": 3,
            "quarto": 4, "quarta": 4, "quinto": 5, "quinta": 5}

# unidades depois do número
UNIDADE_DEPOIS = {
    "dia": "dia", "dias": "dia", "mes": "mes", "meses": "mes", "ano": "ano", "anos": "ano",
    "hora": "hora", "horas": "hora", "semana": "semana", "semanas": "semana",
    "%": "%", "porcento": "%", "reais": "R$", "real": "R$", "salario": "salario", "salarios": "salario",
    "parcela": "parcela", "parcelas": "parcela", "vezes": "vezes",
}
# referentes antes do número
UNIDADE_ANTES = {
    "art": "art", "artigo": "art", "arts": "art", "artigos": "art", "paragrafo": "paragrafo", "§": "paragrafo",
    "inciso": "inciso", "lei": "lei", "emenda": "emenda", "ec": "emenda", "sumula": "sumula",
    "r$": "R$", "tema": "tema", "decreto": "decreto", "resolucao": "resolucao",
}
PULAR_ENTRE = {"constitucional", "complementar", "federal", "n", "no", "nº", "numero", "de"}

NEGACOES = {"nao", "nunca", "jamais", "nenhum", "nenhuma", "nem"}
# conectivos que limitam a conclusão ("desde" sozinho é temporal; "caso"/"se" só no início da oração)
CONDICAO_FORTE = ["desde que", "contanto que", "a menos que", "exceto", "salvo", "somente se",
                  "apenas se", "so se", "com excecao", "sem que", "nao ser que"]
CONDICAO_INICIO = ("se ", "caso ")
CONDICAO_FRACA_INICIO = ("mas ", "porem ", "contudo ", "entretanto ", "todavia ", "so que ")
CHAMADA_PUBLICO = {"duvida", "duvidas", "comentarios", "comente", "comenta", "siga", "segue", "compartilhe",
                   "inscreva", "curta", "salve", "manda", "mande", "link", "perfil"}
ANUNCIO_CONDICAO = {"condicao", "condicoes", "requisito", "requisitos", "excecao", "excecoes", "ressalva"}
# predicados de conclusão (verbos/adjetivos); substantivos como "imunidade" são rótulos, não conclusões
NORMATIVOS = {"paga", "pagar", "pagam", "pode", "podem", "deve", "devem", "precisa", "precisam", "isento",
              "isenta", "isentos", "imune", "imunes", "obrigado", "obrigada", "obrigatorio", "cabe",
              "incide", "incidem", "cobra", "cobrar", "cobrado", "vale", "valem", "alcanca", "alcancam",
              "garante", "proibido", "permitido", "tem", "tera", "perde", "perdem"}
VAZIAS = {"a", "o", "as", "os", "de", "da", "do", "das", "dos", "e", "que", "um", "uma", "em", "no", "na",
          "nos", "nas", "para", "por", "com", "se", "isso", "esse", "essa", "ao", "aos", "pela", "pelo",
          "como", "mais", "mas", "ou", "ja", "ele", "ela", "eles", "elas", "seu", "sua", "lhe", "tambem"}


def _tokens(txt: str) -> list[str]:
    t = txt.lower()
    t = re.sub(r"por\s+cento", " % ", t)
    t = t.replace("r$", " r$ ").replace("§", " § ").replace("%", " % ")
    from .util import sem_acentos
    t = sem_acentos(t)
    return re.findall(r"r\$|§|%|\d+(?:[.,]\d+)*|[a-z]+", t)


def _valor_digitos(tok: str) -> str:
    if re.fullmatch(r"\d{1,3}(\.\d{3})+", tok):      # 13.709 → 13709
        return tok.replace(".", "")
    return tok.replace(",", ".").rstrip("0").rstrip(".") if re.fullmatch(r"\d+,\d+", tok) else tok


def _ler_extenso(toks: list[str], i: int) -> tuple[int | None, int]:
    """Lê 'dois mil e vinte e dois' a partir de toks[i]; devolve (valor, próximo índice)."""
    total, parcial, j, achou = 0, 0, i, False
    while j < len(toks):
        w = toks[j]
        if w in UNIDADES_NUM:
            parcial += UNIDADES_NUM[w]
            achou = True
        elif w in MULTIPLICADORES and (achou or w == "mil"):
            parcial = max(parcial, 1) * MULTIPLICADORES[w]
            total += parcial
            parcial = 0
            achou = True
        elif w == "e" and achou and j + 1 < len(toks) and (toks[j + 1] in UNIDADES_NUM or toks[j + 1] in MULTIPLICADORES):
            pass
        else:
            break
        j += 1
    if not achou:
        return None, i
    return total + parcial, j


def afirmacoes_numericas(txt: str) -> list[tuple[str, str | None]]:
    """[(valor, unidade|None)] de um texto. Ex.: 'Prazo de trinta dias' → [('30', 'dia')]."""
    toks = _tokens(txt)
    out = []
    i = 0
    while i < len(toks):
        w = toks[i]
        val, prox = None, i + 1
        if re.fullmatch(r"\d+(?:[.,]\d+)*", w):
            val = _valor_digitos(w)
        elif w in UNIDADES_NUM or w == "mil":
            v, prox = _ler_extenso(toks, i)
            # "um"/"uma" soltos são artigo: só contam como número se seguidos de unidade
            if v is not None and not (w in ("um", "uma") and prox == i + 1 and
                                      (prox >= len(toks) or toks[prox] not in UNIDADE_DEPOIS)):
                val = str(v)
        if val is None:
            i += 1
            continue
        unidade = None
        if prox < len(toks) and toks[prox] in UNIDADE_DEPOIS:
            unidade = UNIDADE_DEPOIS[toks[prox]]
        else:
            k = i - 1
            while k >= 0 and toks[k] in PULAR_ENTRE and i - k <= 3:
                k -= 1
            if k >= 0 and toks[k] in UNIDADE_ANTES:
                unidade = UNIDADE_ANTES[toks[k]]
        out.append((val, unidade))
        i = prox
    return out


def numeros_suporte(txt: str) -> list[tuple[str, str | None]]:
    """Afirmações numéricas da fala, incluindo ordinais ('terceiro' → 3) sem unidade."""
    r = afirmacoes_numericas(txt)
    r += [(str(ORDINAIS[w]), None) for w in _tokens(txt) if w in ORDINAIS]
    return r


# ------------------------------------------------------------------ apresentação

RE_ETIQUETA = re.compile(r"^\s*(\d+\s*(/|de)\s*\d+|p[aá]g(ina)?\.?\s*\d+)\s*$", re.I)
RE_NUMERACAO = re.compile(r"^\s*(\d+[.)\-–:]|[①-⑳])\s+")


def texto_afirmativo(txt: str) -> str:
    """Remove etiquetas de interface: '1/3', 'pág. 2', numeração de lista '1) '."""
    if RE_ETIQUETA.match(txt):
        return ""
    return RE_NUMERACAO.sub("", txt)


# ------------------------------------------------------------------ suporte na montagem

def frases_exibidas(transc: dict, pecas: list | None) -> set[str]:
    """IDs das frases que aparecem no vídeo (≥ 50% das palavras dentro dos pedaços usados)."""
    if pecas is None:
        return {f["id"] for f in transc["frases"]}
    from .transcricao import todas_palavras
    pal = todas_palavras(transc)
    ids = set()
    for f in transc["frases"]:
        dentro = [p for p in pal if f["inicio"] - 0.01 <= p["inicio"] and p["fim"] <= f["fim"] + 0.01]
        if not dentro:
            continue
        usadas = sum(any(pc.orig_ini <= (p["inicio"] + p["fim"]) / 2 < pc.orig_fim for pc in pecas) for p in dentro)
        if usadas / len(dentro) >= 0.5:
            ids.add(f["id"])
    return ids


def _ids(spec) -> list[str]:
    if not spec:
        return []
    if isinstance(spec, str):
        spec = [spec]
    out = []
    for s in spec:
        m = re.fullmatch(r"F(\d+)\s*-\s*F(\d+)", str(s).strip())
        if m:
            out += [f"F{n:02d}" for n in range(int(m.group(1)), int(m.group(2)) + 1)]
        else:
            out.append(str(s).strip())
    return out


def _cita(f: dict) -> str:
    return f"{f['id']} [{fmt_tempo(f['inicio'])}] «{f['texto']}»"


def _conteudo(txt: str) -> list[str]:
    return [w for w in normalizar(txt).split() if w not in VAZIAS and len(w) > 1]


def _predicados_negados(txt: str) -> set[str]:
    """Palavras logo após uma negação ('não paga IPTU' → {'paga', 'iptu'})."""
    toks = normalizar(txt).split()
    out = set()
    for i, w in enumerate(toks):
        if w in NEGACOES:
            seg = [x for x in toks[i + 1:i + 5] if x not in VAZIAS and x not in NEGACOES][:2]
            out.update(seg)
    return out


def _tem_condicao_forte(txt: str) -> str | None:
    n = " " + normalizar(txt) + " "
    for c in CONDICAO_FORTE:
        if f" {c} " in n:
            return c
    for oracao in re.split(r"[,;:]", txt):     # "se"/"caso" no início de alguma oração
        o = normalizar(oracao) + " "
        for c in CONDICAO_INICIO:
            if o.startswith(c):
                return c.strip()
    return None


def _abre_com_condicao(txt: str) -> bool:
    n = normalizar(txt) + " "
    return n.startswith(tuple(c + " " for c in CONDICAO_FORTE) + CONDICAO_INICIO)


def _condicao_fraca(txt: str) -> bool:
    return (normalizar(txt) + " ").startswith(CONDICAO_FRACA_INICIO)


def _e_afirmacao_normativa(txt: str) -> bool:
    toks = set(normalizar(txt).split())
    return bool(toks & NEGACOES or toks & NORMATIVOS)


# ------------------------------------------------------------------ textos do plano

def textos_do_plano(plano: dict) -> list[dict]:
    """Todos os textos editoriais do plano, com o vínculo à fala quando houver."""
    out = []

    def add(tipo, txt, el=None, frases=None):
        if isinstance(txt, str) and txt.strip():
            el = el or {}
            fr = _ids(frases if frases is not None else (el.get("suporte") or el.get("frases") or el.get("frase")))
            out.append({"tipo": tipo, "texto": txt, "el": el, "frases": fr,
                        "condicoes": _ids(el.get("condicoes"))})

    for el in plano.get("elementos", []):
        if el.get("apresentacao"):
            continue
        for k in ("texto", "titulo", "pergunta", "rotulo_data", "rotulo"):
            add(el.get("tipo", "?"), el.get(k), el)
    for nome in ("letreiro_inicial", "pergunta", "titulo", "gancho", "frase_inicial"):
        add(nome, plano.get(nome), {"condicoes": plano.get("condicoes_" + nome)})
    painel = plano.get("painel") or {}
    add("painel", painel.get("titulo"), painel)
    capa = plano.get("capa") or {}
    add("capa", capa.get("titulo"), capa)
    add("capa", capa.get("subtitulo"), capa)
    for i, pg in enumerate(plano.get("paginas") or []):
        fr = pg.get("frases") or pg.get("frase")
        add(f"pagina {i + 1}", pg.get("titulo"), pg, fr)
        add(f"pagina {i + 1}", pg.get("texto"), pg, fr)
    # texto da postagem/descrição: publicado junto com o vídeo, conferido frase a frase
    for nome in ("texto_postagem", "descricao", "titulo_postagem"):
        v = plano.get(nome)
        if isinstance(v, str):
            for k, sent in enumerate(re.split(r"(?<=[.!?:;])\s+|\n+", v)):
                sent = re.sub(r"^\s*(\d+[.)]|[-•])\s*", "", sent).strip()
                if len(sent.split()) >= 2:
                    add(nome, sent, {"editorial": True})
    for i, t in enumerate(plano.get("frases_tela") or []):
        add(f"frase_tela {i + 1}", t if isinstance(t, str) else t.get("texto"), {} if isinstance(t, str) else t)
    return out


# ------------------------------------------------------------------ validação

def validar_fidelidade(plano: dict, transc: dict, pecas: list | None) -> list[str]:
    msgs: list[str] = []
    frases = transc["frases"]
    por_id = {f["id"]: f for f in frases}
    ordem = {f["id"]: i for i, f in enumerate(frases)}
    exib = frases_exibidas(transc, pecas)
    falado_exibido = [f for f in frases if f["id"] in exib]

    for item in textos_do_plano(plano):
        tipo, el = item["tipo"], item["el"]
        txt = texto_afirmativo(item["texto"])
        if not txt.strip():
            continue
        vinculadas = [por_id[i] for i in item["frases"] if i in por_id]
        suporte = [f for f in vinculadas if f["id"] in exib] if vinculadas else falado_exibido
        if vinculadas and not suporte:
            continue   # o elemento não aparece (frase fora do corte); o render já avisa
        txt_sup = " ".join(f["texto"] for f in suporte)
        rot = f"{tipo} «{item['texto']}»"

        # 1) números: valor + unidade + referente, contra o trecho exibido que sustenta o texto
        sup_nums = numeros_suporte(txt_sup)
        for val, uni in afirmacoes_numericas(txt):
            mesmos = [u for v, u in sup_nums if v == val]
            desc = f"{val}{' ' + uni if uni else ''}"
            if not mesmos:
                fora = [f for f in frases if any(v == val for v, _ in numeros_suporte(f["texto"]))]
                if fora:
                    onde = "; ".join(_cita(f) for f in fora[:2])
                    escopo = "na frase vinculada" if vinculadas else "no trecho exibido"
                    msgs.append(f"ERRO: {rot}: '{desc}' não consta {escopo}; só aparece em {onde}, "
                                "que não sustenta este texto no corte.")
                else:
                    msgs.append(f"ERRO: {rot}: o número '{desc}' não foi dito na gravação.")
            elif uni and uni not in mesmos:
                if any(u is not None for u in mesmos):
                    falas = ", ".join(sorted({f"{val} {u}" for u in mesmos if u}))
                    msgs.append(f"ERRO: {rot}: '{desc}' diverge da fala ({falas}). Unidade/referente diferente.")
                else:
                    ex = next((f for f in suporte if any(v == val for v, _ in numeros_suporte(f["texto"]))), None)
                    msgs.append(f"REVISAR: {rot}: a fala diz '{val}' sem a unidade '{uni}'"
                                + (f" — {_cita(ex)}" if ex else "") + ".")

        # 2) negativas (contra as frases vinculadas; sem vínculo, contra as frases exibidas mais parecidas)
        neg_txt = set(normalizar(txt).split()) & NEGACOES
        cont_txt = set(_conteudo(txt))
        if not vinculadas and cont_txt and not item["texto"].strip().endswith("?"):
            notas = [(len(cont_txt & set(_conteudo(f["texto"]))) / len(cont_txt), f) for f in falado_exibido]
            topo = max((n for n, _ in notas), default=0)
            # a(s) mais parecida(s) — empate mantém até 2 (ex.: resumo de duas frases)
            vinculadas = [f for n, f in notas if topo >= 0.5 and n >= topo - 1e-9][:2]
            suporte = vinculadas or suporte
        base_neg = vinculadas and suporte or []
        for f in base_neg:
            neg_f = set(normalizar(f["texto"]).split()) & NEGACOES
            pred = _predicados_negados(f["texto"])
            irmaos = " ".join(x.get("texto", "") for x in plano.get("elementos", [])
                              if x.get("frase") == f["id"] and x is not el)
            neg_irmaos = set(normalizar(irmaos).split()) & NEGACOES
            if neg_f and not neg_txt:
                if pred & cont_txt:
                    msgs.append(f"ERRO: {rot} omite a negativa da fala ({', '.join(sorted(neg_f))} "
                                f"{'/'.join(sorted(pred & cont_txt))}) — {_cita(f)}.")
                elif not neg_irmaos and tipo not in ("zoom", "icone", "imagem", "numero") \
                        and _e_afirmacao_normativa(txt):
                    msgs.append(f"REVISAR: {rot}: a frase tem negativa ({', '.join(sorted(neg_f))}) que não "
                                f"aparece no texto — {_cita(f)}.")
            if neg_txt and not neg_f and not f["texto"].rstrip().endswith("?"):
                pred_t = _predicados_negados(txt)
                if pred_t & set(_conteudo(f["texto"])):
                    msgs.append(f"ERRO: {rot} acrescenta uma negativa que a fala não tem — {_cita(f)}.")
                else:
                    msgs.append(f"REVISAR: {rot} tem negativa que não está na frase vinculada — {_cita(f)}.")

        # 3) ressalvas: condição na mesma frase, até 2 frases depois, ou vinculada no plano
        if vinculadas and _e_afirmacao_normativa(txt):
            for f in vinculadas:
                cands = []
                i = ordem[f["id"]]
                # condição antes da conclusão: frase anterior que abre com condição ("Se…", "Desde que…")
                # ou que termina em vírgula/dois-pontos (a conclusão é continuação dela)
                if i > 0:
                    ant = frases[i - 1]
                    n_ant = normalizar(ant["texto"])
                    abre = _tem_condicao_forte(ant["texto"]) and (n_ant + " ").startswith(
                        tuple(c + " " for c in CONDICAO_FORTE) + CONDICAO_INICIO)
                    if abre or ant["texto"].rstrip().endswith((",", ":", ";")) and _tem_condicao_forte(ant["texto"]):
                        cands.append((ant, "forte"))
                base = set(_conteudo(f["texto"])) | cont_txt
                for k, g in enumerate(frases[i + 1:i + 3]):
                    cont_g = set(_conteudo(g["texto"]))
                    # a 2ª frase seguinte só conta se tratar do mesmo assunto ("Se ficou dúvida…" não)
                    relacionada = k == 0 or bool(cont_g & base)
                    meta = bool(cont_g & CHAMADA_PUBLICO)
                    if _tem_condicao_forte(g["texto"]) and relacionada and not meta:
                        cands.append((g, "forte"))
                    elif cont_g & ANUNCIO_CONDICAO and not meta:
                        # "existem condições": as condições vêm nas frases seguintes
                        j = ordem[g["id"]]
                        prox = frases[j + 1:j + 5]
                        enum = [x for x in prox if normalizar(x["texto"]).split()[:1] and
                                normalizar(x["texto"]).split()[0] in ORDINAIS]
                        lista = enum or prox[:2]
                        presentes = [x for x in lista if x["id"] in exib]
                        if not presentes and g["id"] not in exib:
                            cands.append((g, "anuncio"))
                        elif presentes and len(presentes) < len(lista):
                            falta = [x for x in lista if x["id"] not in exib]
                            msgs.append(f"REVISAR: {rot}: a fala anuncia condições em {g['id']} e o corte mostra só "
                                        f"parte delas; ficaram de fora: " + "; ".join(_cita(x) for x in falta)
                                        + ". Confirme que nenhuma delas limita este texto.")
                    elif _condicao_fraca(g["texto"]) and relacionada and not meta:
                        cands.append((g, "fraca"))
                for cid in item["condicoes"]:
                    if cid in por_id:
                        cands.append((por_id[cid], "vinculada"))
                vistos = set()
                for g, forca in cands:
                    if g["id"] in vistos:
                        continue
                    vistos.add(g["id"])
                    if g["id"] not in exib:
                        if forca == "anuncio":
                            msgs.append(f"ERRO: {rot}: depois de {f['id']} a fala anuncia condições — {_cita(g)} — "
                                        "e nem o anúncio nem as condições seguintes estão no corte.")
                        elif forca in ("forte", "vinculada"):
                            msgs.append(f"ERRO: {rot}: a conclusão de {f['id']} tem ressalva em {_cita(g)}, "
                                        "que não está no corte. Inclua essa frase ou retire o texto.")
                        else:
                            msgs.append(f"REVISAR: {rot}: depois de {f['id']} vem uma ressalva fora do corte — "
                                        f"{_cita(g)}.")
                    elif forca != "fraca" and not _tem_condicao_forte(txt) and not neg_txt:
                        msgs.append(f"REVISAR: {rot} resume uma conclusão cuja condição está em {_cita(g)}; "
                                    "a condição é falada no vídeo, confira se o texto não a contradiz.")
    return list(dict.fromkeys(msgs))
