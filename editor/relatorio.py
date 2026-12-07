"""Lista curta das versões entregues: arquivo, duração, modelo e trechos usados."""
from __future__ import annotations

from pathlib import Path

from .catalogo import MODELOS, NARRATIVAS
from .util import ler_json, fmt_tempo


def montar(pasta: Path) -> str:
    rend = sorted((pasta / "planos" / "renderizados").glob("*.json"))
    verif = ler_json(pasta / "verificacao" / "verificacao.json", {}) or {}
    linhas = [f"# Entregas — {pasta.name}", "",
              "Publicação fica com você. Arquivos para revisão:", ""]
    for r in rend:
        d = ler_json(r)
        res = d["resultado"]
        mod = MODELOS.get(res.get("modelo"), {}).get("nome", res.get("modelo"))
        var = f" ({res['variante']})" if res.get("variante") else ""
        narr = NARRATIVAS.get(res.get("narrativa") or "", {}).get("nome", "")
        if res.get("tipo") == "imagens":
            linhas.append(f"## {res['versao']} — {mod}: {len(res['arquivos'])} imagens")
            linhas.append(f"- Pasta: `{res['pasta']}`")
            linhas += _avisos(res)
            linhas.append("")
            continue
        if not res.get("arquivo"):
            linhas.append(f"## {res['versao']} — {mod}: não gerado ({res.get('status')})")
            linhas.append("")
            continue
        v = verif.get(Path(res["arquivo"]).name, {})
        estado = "✔ verificado" if v.get("ok") else ("✖ ver verificação" if v else "não verificado")
        linhas.append(f"## {Path(res['arquivo']).name} — {mod}{var} · {fmt_tempo(res.get('duracao', 0))} · {estado}")
        if narr:
            linhas.append(f"- Narrativa: {narr}; modo: {res.get('modo') or '-'}")
        linhas.append(f"- Arquivo: `{res['arquivo']}`")
        for t in res.get("trechos", []):
            txt = t["texto"]
            txt = txt if len(txt) < 110 else txt[:107] + "..."
            linhas.append(f"  {t['ordem']}. {fmt_tempo(t['inicio_original'])}–{fmt_tempo(t['fim_original'])} "
                          f"no original: “{txt}”")
        if res.get("midias"):
            linhas.append(f"- Imagens de apoio: {', '.join(res['midias'])}")
        linhas += _avisos(res)
        linhas.append("")
    return "\n".join(linhas)


def _avisos(res: dict) -> list[str]:
    """REVISAR primeiro (conferência editorial antes de publicar), depois os avisos técnicos."""
    av = res.get("avisos", [])
    rev = [a for a in av if a.startswith("REVISAR")]
    out = []
    if rev:
        out.append("- **Conferir antes de publicar** (texto em tela × fala exibida):")
        out += [f"  - {a.removeprefix('REVISAR: ')}" for a in rev]
    out += [f"- ⚠ {a}" for a in av if not a.startswith("REVISAR")]
    return out


def gravar(pasta: Path) -> Path:
    p = pasta / "relatorio.md"
    p.write_text(montar(pasta), encoding="utf-8")
    return p
