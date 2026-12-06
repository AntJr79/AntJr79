"""Teste de aceite com a AMOSTRA DE TESTE (útil para conferir a instalação no Windows).

Roda o fluxo completo na amostra sintética identificada: transcreve (modelo 'small'),
aplica as correções de reconhecimento conhecidas, copia os planos de referência
(amostras/planos_teste), renderiza e verifica todos os MP4.

Uso:  .venv\\Scripts\\python ferramentas\\autoteste.py [--versoes 01,02,03]
"""
from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from editor.cli import main as cli  # noqa: E402
from editor.util import ler_json, pasta_saida  # noqa: E402

AMOSTRA = RAIZ / "amostras" / "AMOSTRA DE TESTE – Igreja paga IPTU (voz sintética).mp4"
if not AMOSTRA.exists():   # o descompactador pode ter trocado acentos/travessão no nome
    _cands = sorted((RAIZ / "amostras").glob("*.mp4"))
    if _cands:
        AMOSTRA = _cands[0]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--versoes", default="01_,02_,03_")
    args = ap.parse_args()
    if not AMOSTRA.exists():
        raise SystemExit(f"Amostra não encontrada em {RAIZ / 'amostras'} (nenhum .mp4).")
    v = str(AMOSTRA)
    cli(["preparar", "-v", v, "--modelo-whisper", "small"])
    pasta = pasta_saida(AMOSTRA)
    corr = RAIZ / "amostras" / "correcoes_amostra.json"
    t = ler_json(pasta / "transcricao.json")
    if corr.exists() and not t.get("correcoes"):
        cli(["corrigir", "-v", v, "--arquivo", str(corr)])
    (pasta / "planos").mkdir(exist_ok=True)
    for p in sorted((RAIZ / "amostras" / "planos_teste").glob("*.json")):
        destino = pasta / "planos" / p.name
        if not destino.exists():
            shutil.copy2(p, destino)
    cli(["renderizar", "-v", v, "--versoes", args.versoes])
    cli(["verificar", "-v", v, "--versoes", args.versoes])


if __name__ == "__main__":
    main()
