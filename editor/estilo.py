"""Identidade visual (perfil.json) e ajustes reutilizáveis por modelo (ajustes.json).

Ordem de precedência (a última vence):
  padrões do código → padrões do modelo → perfil.json → ajustes.json["geral"]
  → ajustes.json[<modelo>] → "estilo" do plano da versão.
"""
from __future__ import annotations

import copy

from .util import RAIZ, ler_json, gravar_json, ErroEditor

PERFIL = RAIZ / "perfil.json"
AJUSTES = RAIZ / "ajustes.json"

BASE = {
    "cores": {
        "primaria": "#1E3A5F", "secundaria": "#C9A227", "fundo": "#0E1726",
        "texto": "#FFFFFF", "texto_escuro": "#14181F", "destaque": "#FFD54A",
        "cartao": "#FFFFFF", "painel": "#F4F1EA",
    },
    "fontes": {
        "titulo": "Inter-Black.otf", "texto": "Inter-SemiBold.otf",
        "legenda": "Inter-Bold.otf", "manuscrita": "Caveat-Variable.ttf",
        "regular": "Inter-Regular.otf",
    },
    "marca": {"nome": "", "arroba": "", "fechamento": "Salve este vídeo e compartilhe com quem precisa."},
    "margens": {"topo": 230, "base": 420, "esquerda": 72, "direita": 150},
    "legenda": {
        "ativa": True, "tamanho": 64, "cor": "#FFFFFF", "destaque": "#FFD54A",
        "contorno": 7, "caixa": False, "cor_caixa": "#000000B0", "y": 1290,
        "max_caracteres": 24, "max_linhas": 2, "maiusculas": False, "realce_palavra": True,
        "fonte": "legenda",
    },
    "letreiro": {"tamanho": 80, "y": 300, "duracao": 3.2, "fundo": "primaria", "cor": "#FFFFFF",
                 "largura": 860},
    "ritmo": {"corte_pausas": True, "limite_pausa": 0.55, "respiro": 0.22, "zoom": 1.32,
              "transicao_zoom": 0.30, "transicao": 0.25},
    "enquadramento": {"zoom_base": 1.0},
}

PADROES_MODELO = {
    "lofi": {"legenda": {"tamanho": 46, "contorno": 0, "sombra": True, "realce_palavra": False,
                         "y": 1380, "max_caracteres": 34, "fonte": "texto"},
             "ritmo": {"limite_pausa": 0.8, "respiro": 0.3}},
    "fala_direta": {},
    "caixinha": {"cartao": {"tamanho": 66, "rotulo": "PERGUNTA EDITORIAL", "duracao_destaque": 3.2}},
    "tela_dividida": {"legenda": {"tamanho": 54, "y": None, "max_caracteres": 28},
                      "painel": {"tamanho_titulo": 68, "tamanho_item": 62, "tamanho_max_item": 74,
                                 "espaco": 34, "fundo": "painel"}},
    "duplicada": {"legenda": {"tamanho": 56, "y": None}},
    "broll": {"broll": {"duracao": 9.0, "tamanho_frase": 76, "leia_descricao": True}},
    "audiograma": {"legenda": {"tamanho": 58, "y": 1250}, "onda": {"cor": "destaque", "barras": 48,
                                                                   "estilo": "barras"}},
    "linha_do_tempo": {"legenda": {"tamanho": 52}, "linha": {"tamanho_marco": 58}},
    # a Caveat (manuscrita) tem letras menores que a Inter no mesmo corpo: 96 ≈ 62 da Inter
    "lousa": {"legenda": {"tamanho": 50}, "lousa": {"tamanho": 96, "minimo": 64, "max_palavras_item": 6}},
    "miniaula": {"cartao": {"tamanho": 84}},
    "carrossel": {"carrossel": {"largura": 1080, "altura": 1350, "tamanho_titulo": 88,
                                "tamanho_texto": 58}},
}


def mesclar(a: dict, b: dict | None) -> dict:
    r = copy.deepcopy(a)
    for k, v in (b or {}).items():
        if k.startswith("_"):
            continue
        if isinstance(v, dict) and isinstance(r.get(k), dict):
            r[k] = mesclar(r[k], v)
        else:
            r[k] = copy.deepcopy(v)
    return r


def carregar_perfil() -> dict:
    return ler_json(PERFIL, {}) or {}


def carregar_ajustes() -> dict:
    return ler_json(AJUSTES, {}) or {}


def estilo_para(modelo: str, estilo_plano: dict | None = None) -> dict:
    perfil = carregar_perfil()
    aj = carregar_ajustes()
    e = mesclar(BASE, PADROES_MODELO.get(modelo, {}))
    e = mesclar(e, {k: perfil[k] for k in ("cores", "fontes", "marca") if k in perfil})
    e["_vocabulario"] = list((perfil.get("transcricao") or {}).get("vocabulario") or [])
    e = mesclar(e, aj.get("geral"))
    e = mesclar(e, aj.get(modelo))
    e = mesclar(e, estilo_plano)
    # letras maiores sem quebrar em 3 linhas: se o tamanho da legenda subiu e o limite de
    # caracteres não foi ajustado explicitamente, reduz o limite na mesma proporção.
    padrao = mesclar(BASE, PADROES_MODELO.get(modelo, {}))["legenda"]
    leg = e["legenda"]
    explicito = any("max_caracteres" in (x or {}).get("legenda", {})
                    for x in (aj.get("geral"), aj.get(modelo), estilo_plano))
    if not explicito and leg.get("tamanho") and leg["tamanho"] > padrao["tamanho"]:
        leg["max_caracteres"] = max(14, int(padrao["max_caracteres"] * padrao["tamanho"] / leg["tamanho"]))
    return e


def cor(estilo: dict, valor: str) -> str:
    """Aceita '#RRGGBB[AA]' ou o nome de uma cor do perfil."""
    if isinstance(valor, str) and not valor.startswith("#"):
        return estilo["cores"].get(valor, "#FFFFFF")
    return valor


def _converter(v: str):
    lv = v.lower()
    if lv in ("true", "sim", "verdadeiro"):
        return True
    if lv in ("false", "nao", "não", "falso"):
        return False
    if lv in ("null", "nenhum"):
        return None
    try:
        return int(v)
    except ValueError:
        try:
            return float(v)
        except ValueError:
            return v


def salvar_ajuste(modelo: str, atribuicoes: list[str]) -> dict:
    """Ex.: salvar_ajuste('tela_dividida', ['legenda.tamanho=72', 'painel.tamanho_item=60'])."""
    aj = carregar_ajustes()
    alvo = aj.setdefault(modelo, {})
    for a in atribuicoes:
        if "=" not in a:
            raise ErroEditor(f"Ajuste inválido '{a}'. Use chave.subchave=valor")
        chave, valor = a.split("=", 1)
        partes = chave.strip().split(".")
        d = alvo
        for p in partes[:-1]:
            d = d.setdefault(p, {})
        d[partes[-1]] = _converter(valor.strip())
    gravar_json(AJUSTES, aj)
    return aj
