"""Catálogo de modelos e narrativas, selecionáveis pelo nome em português.

Um modelo só aparece como disponível se existir código que gere sua saída.
"""
from __future__ import annotations

import re

from .util import normalizar, ErroEditor

MODELOS = {
    "fala_direta": {
        "nome": "Fala direta", "familia": "Fala direta e lo-fi", "saida": "mp4",
        "apelidos": ["fala direta", "talking head"],
        "descricao": "Abre com a ideia central, plano médio, aproximação do rosto nos pontos de ênfase e letreiro inicial curto.",
        "variantes": [], "narrativa_padrao": "abertura_central",
    },
    "dinamico": {
        "nome": "Dinâmico (estilo viral)", "familia": "Fala direta e lo-fi", "saida": "mp4",
        "apelidos": ["dinamico", "dinâmico", "estilo viral", "viral", "turbinado", "com efeitos"],
        "descricao": "Gancho na abertura, legenda grande palavra a palavra com destaques, zoom ritmado a cada corte, números e ícones animados, imagens da pasta apoio em tela dividida/cheia, barra de progresso e efeitos sonoros.",
        "variantes": [], "narrativa_padrao": "abertura_central",
    },
    "lofi": {
        "nome": "Lo-fi", "familia": "Fala direta e lo-fi", "saida": "mp4",
        "apelidos": ["lo-fi", "lofi", "lo fi", "low fi"],
        "descricao": "Mesmo enquadramento, voz original e legendas discretas. Corte de pausas ajustável; versão curta ou integral.",
        "variantes": ["curto", "integral"], "narrativa_padrao": "cronologica",
    },
    "caixinha": {
        "nome": "Caixinha de pergunta", "familia": "Caixinha de pergunta", "saida": "mp4",
        "apelidos": ["caixinha de pergunta", "caixinha", "caixa de pergunta", "caixinha de perguntas"],
        "descricao": "Cartão com uma pergunta curta que a fala responde (pergunta editorial, sem simular mensagem de seguidor).",
        "variantes": [], "narrativa_padrao": "abertura_central",
    },
    "tela_dividida": {
        "nome": "Tela dividida", "familia": "Tela dividida e duplicada", "saida": "mp4",
        "apelidos": ["tela dividida", "dividida", "split", "split screen"],
        "descricao": "Rosto num painel e, no outro, checklist, texto, comparação, pergunta ou gráfico revelado item a item.",
        "variantes": ["rosto_cima", "rosto_baixo"], "narrativa_padrao": "cronologica",
    },
    "duplicada": {
        "nome": "Tela duplicada", "familia": "Tela dividida e duplicada", "saida": "mp4",
        "apelidos": ["duplicada", "tela duplicada", "dois recortes"],
        "descricao": "O mesmo instante em dois recortes sincronizados (aberto e close), com uma única faixa de voz.",
        "variantes": ["aberto_cima", "close_cima"], "narrativa_padrao": "cronologica",
    },
    "broll": {
        "nome": "B-roll sem fala", "familia": "B-roll sem fala", "saida": "mp4",
        "apelidos": ["b-roll", "broll", "b roll", "sem fala", "b-roll sem fala"],
        "descricao": "Imagens de apoio (pasta apoio) com frase inicial na tela e 'Leia a descrição'; gera o texto da postagem.",
        "variantes": ["apoio", "cartoes"], "narrativa_padrao": None,
    },
    "audiograma": {
        "nome": "Audiograma", "familia": "Audiograma", "saida": "mp4",
        "apelidos": ["audiograma", "audio grama"],
        "descricao": "Voz original com onda que acompanha o áudio; disposição variável de retrato, título, legenda e onda.",
        "variantes": ["retrato_topo", "retrato_lateral", "video_onda"], "narrativa_padrao": "abertura_central",
    },
    "linha_do_tempo": {
        "nome": "Linha do tempo", "familia": "Linha do tempo", "saida": "mp4",
        "apelidos": ["linha do tempo", "timeline"],
        "descricao": "Marcos aparecem quando são mencionados; datas só se ditas. Fala em cima, embaixo, em círculo ou linha em tela cheia.",
        "variantes": ["fala_cima", "fala_baixo", "circulo", "tela_cheia"], "narrativa_padrao": "cronologica",
    },
    "lousa": {
        "nome": "Lousa", "familia": "Lousa", "saida": "mp4",
        "apelidos": ["lousa", "quadro negro", "quadro-negro", "caderno", "fundo claro"],
        "descricao": "Palavras, caixas e setas reveladas com a explicação. Fundo claro, quadro-negro com rosto em círculo ou caderno em tela dividida.",
        "variantes": ["claro", "quadro_negro", "caderno"], "narrativa_padrao": "cronologica",
    },
    "miniaula": {
        "nome": "Miniaula visual", "familia": "Miniaula visual", "saida": "mp4",
        "apelidos": ["miniaula", "miniaula visual", "mini aula"],
        "descricao": "Explicação em etapas alternando sua imagem com cartões curtos, sempre com a mesma voz.",
        "variantes": [], "narrativa_padrao": "cronologica",
    },
    "carrossel": {
        "nome": "Carrossel", "familia": "Carrossel", "saida": "imagens",
        "apelidos": ["carrossel", "carousel"],
        "descricao": "Sequência numerada de imagens (capa, uma ideia por página, fechamento) com trechos da transcrição. Saída estática.",
        "variantes": [], "narrativa_padrao": "cronologica",
    },
}

NARRATIVAS = {
    "abertura_central": {"nome": "Fala direta (abre com a pergunta ou frase central)",
                         "apelidos": ["abertura central", "frase central", "gancho"]},
    "resposta_primeiro": {"nome": "Resposta primeiro (conclusão dita, depois dúvida e explicação)",
                          "apelidos": ["resposta primeiro", "conclusao primeiro", "resposta antes"]},
    "cronologica": {"nome": "Ordem original da fala", "apelidos": ["ordem original", "cronologica", "na ordem"]},
}

APELIDO_VARIANTE = {
    "quadro negro": ("lousa", "quadro_negro"), "quadro-negro": ("lousa", "quadro_negro"),
    "caderno": ("lousa", "caderno"), "fundo claro": ("lousa", "claro"),
    "rosto embaixo": ("tela_dividida", "rosto_baixo"), "rosto em baixo": ("tela_dividida", "rosto_baixo"),
    "integral": ("lofi", "integral"),
}


def disponiveis() -> dict:
    from .modelos import RENDERIZADORES
    from . import broll, carrossel  # noqa: F401  (existência do código)
    extra = {"broll": hasattr(broll, "renderizar_broll"), "carrossel": hasattr(carrossel, "exportar")}
    return {k: v for k, v in MODELOS.items() if k in RENDERIZADORES or extra.get(k)}


def listar() -> str:
    disp = disponiveis()
    linhas = ["Modelos disponíveis (peça pelo nome em português):", ""]
    familia = None
    for k, m in MODELOS.items():
        if m["familia"] != familia:
            familia = m["familia"]
            linhas.append(f"■ {familia}")
        estado = "disponível" if k in disp else "indisponível (sem código)"
        var = f"  variantes: {', '.join(m['variantes'])}" if m["variantes"] else ""
        linhas.append(f"  • {m['nome']} [{k}] — {estado}. {m['descricao']}{var}")
    linhas += ["", "Narrativas (combine com qualquer modelo de vídeo, ex.: 'resposta primeiro com tela dividida'):"]
    for k, n in NARRATIVAS.items():
        linhas.append(f"  • {n['nome']} [{k}]")
    linhas += ["", "Modos: 'mesmo trecho' (mesma fala, duração e cortes em todas) ou 'montagens diferentes'."]
    return "\n".join(linhas)


def interpretar(pedido: str) -> dict:
    """Lê um pedido em português e devolve modelos, narrativa e modo.

    Ex.: 'lo-fi, caixinha de pergunta e tela dividida. Use o mesmo trecho nas três.'
    """
    n = " " + normalizar(pedido.replace("-", " ")) + " "
    achados = []
    usados = []
    pares = []
    for ap, (mod, var) in APELIDO_VARIANTE.items():
        pares.append((normalizar(ap.replace("-", " ")), mod, var))
    for k, m in MODELOS.items():
        for ap in m["apelidos"]:
            pares.append((normalizar(ap.replace("-", " ")), k, None))
    pares.sort(key=lambda p: -len(p[0]))
    for ap, mod, var in pares:
        for mt in re.finditer(r"(?<= )" + re.escape(ap) + r"(?= )", n):
            a, b = mt.span()
            if any(a < u1 and b > u0 for u0, u1 in usados):
                continue
            usados.append((a, b))
            achados.append((a, mod, var))
    narrativa = None
    for k, nv in NARRATIVAS.items():
        if any(" " + normalizar(ap) + " " in n for ap in nv["apelidos"]):
            narrativa = k
    modelos = []
    for _, mod, var in sorted(achados):
        item = {"modelo": mod, "variante": var}
        if item not in modelos:
            modelos.append(item)
    # "lousa no quadro negro" = uma lousa (variante quadro_negro), não duas
    com_var = {m["modelo"] for m in modelos if m["variante"]}
    modelos = [m for m in modelos if m["variante"] or m["modelo"] not in com_var]
    if narrativa == "resposta_primeiro" and not modelos:
        modelos = [{"modelo": "fala_direta", "variante": None}]
    modo = "mesmo_trecho" if re.search(r"mesm[oa] (trecho|fala|corte)", n) else "montagens_diferentes"
    return {"modelos": modelos, "narrativa": narrativa, "modo": modo,
            "carrossel": any(m["modelo"] == "carrossel" for m in modelos)}


def validar_modelo(nome: str) -> str:
    if nome in MODELOS:
        return nome
    r = interpretar(nome)
    if not r["modelos"]:
        raise ErroEditor(f"Modelo '{nome}' não encontrado. Use 'listar formatos'.")
    return r["modelos"][0]["modelo"]
