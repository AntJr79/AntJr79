"""Fluxo de edição usado pelo aplicativo (editor/app.py).

Mesmas etapas do CLAUDE.md, em funções simples:
  transcrever_video → aplicar_correcao (quantas vezes precisar) → gerar
A edição "automática" usa os rascunhos heurísticos (editor/rascunho.py). A edição
"com o Claude" monta o pedido em português para a sessão do Claude Code, que revisa
trechos, abertura e textos em tela antes de renderizar (ver CLAUDE.md).
"""
from __future__ import annotations

import argparse
import re
import shutil
from pathlib import Path

from .catalogo import MODELOS, NARRATIVAS
from .util import ler_json, gravar_json, pasta_saida, caminho_livre, fmt_tempo, ErroEditor, RAIZ


def transcrever_video(video: Path, modelo_whisper: str | None = None) -> dict:
    from .render import preparar
    return preparar(Path(video), modelo_whisper)


def transcricao_existente(video: Path) -> dict | None:
    return ler_json(pasta_saida(Path(video)) / "transcricao.json")


def texto_frases(transc: dict) -> str:
    return "\n".join(f"{f['id']}  [{fmt_tempo(f['inicio'])}]  {f['texto']}" for f in transc.get("frases", []))


def aplicar_correcao(video: Path, de: str, para: str) -> list[str]:
    from .transcricao import corrigir, gravar_txt
    pasta = pasta_saida(Path(video))
    t = ler_json(pasta / "transcricao.json")
    if not t:
        raise ErroEditor("Transcreva o vídeo antes de corrigir.")
    if not de.strip() or not para.strip():
        raise ErroEditor("Preencha os campos 'De' e 'Para'.")
    t, log = corrigir(t, [{"de": de.strip(), "para": para.strip()}])
    gravar_json(pasta / "transcricao.json", t)
    gravar_txt(t, pasta / "transcricao.txt")
    return log


COM_ROSTO = {"fala_direta", "lofi", "caixinha", "tela_dividida", "duplicada", "miniaula", "linha_do_tempo",
             "lousa", "audiograma"}


def gerar(video: Path, pedidos: list[dict] | None, modo: str = "montagens_diferentes",
          narrativa: str | None = None, verificar: bool = True, turbinar: bool = False,
          efeitos_sonoros: bool = True, musica: bool = False) -> dict:
    """Cria um plano por formato (rascunho), renderiza só esses e verifica os MP4."""
    from .render import preparar, renderizar
    from .rascunho import planos, sugerir_modelos, classificar
    from . import relatorio
    video = Path(video)
    prep = preparar(video)
    t = prep["transc"]
    if not pedidos:
        pedidos = sugerir_modelos(classificar(t))
        print("Formatos escolhidos pelo editor: " +
              ", ".join(MODELOS[p["modelo"]]["nome"] + (f" ({p['variante']})" if p.get("variante") else "")
                        for p in pedidos))
    criados, feitos, erros = [], [], []
    for p in planos(t, pedidos, modo, narrativa):
        if p["modelo"] in COM_ROSTO and turbinar:
            p["dinamico"] = True
        if p["modelo"] == "dinamico" or p.get("dinamico"):
            p["efeitos_sonoros"] = efeitos_sonoros
            p["musica"] = musica
        destino = caminho_livre(prep["pasta"] / "planos" / f"{p['versao']}.json")
        p["versao"] = destino.stem
        gravar_json(destino, p)
        criados.append(destino)
        try:
            r = renderizar(video, p, prep)
        except Exception as e:  # uma versão com problema não impede as outras
            erros.append((p["versao"], str(e)))
            print(f"   ✖ {p['versao']}: {e}")
            continue
        feitos.append(r)
        alvo = r.get("arquivo") or r.get("pasta") or r.get("status")
        print(f"   ✔ {p['versao']}: {alvo}")
        for a in r.get("avisos", []):
            print(f"     ⚠ {a}")
        if r.get("status") == "sem_imagens":
            print(f"     ⚠ B-roll sem imagens na pasta 'apoio': veja {prep['pasta'] / 'broll_cenas_a_gravar.txt'}")
    if verificar:
        mp4 = [Path(r["arquivo"]).stem for r in feitos if r.get("arquivo") and str(r["arquivo"]).endswith(".mp4")]
        if mp4:
            from .cli import cmd_verificar
            cmd_verificar(argparse.Namespace(video=str(video), versoes=None, exatos=mp4))
    rel = relatorio.gravar(prep["pasta"])
    return {"pasta": prep["pasta"], "planos": criados, "resultados": feitos, "erros": erros, "relatorio": rel}


# ------------------------------------------------------------------ edição com o Claude Code

def pedido_claude(video: Path, pedidos: list[dict] | None, modo: str, narrativa: str | None) -> str:
    """Pedido em português, no formato que o CLAUDE.md descreve."""
    nome = Path(video).name
    if pedidos:
        partes = []
        for p in pedidos:
            n = MODELOS[p["modelo"]]["nome"].lower()
            partes.append(n + (f" (variante {p['variante']})" if p.get("variante") else ""))
        txt = f'Edite a gravação "{nome}" em ' + ", ".join(partes) + "."
    else:
        txt = f'Edite a gravação "{nome}".'
    if modo == "mesmo_trecho" and pedidos and len(pedidos) > 1:
        txt += " Use o mesmo trecho em todas."
    if narrativa:
        txt += f" Narrativa: {NARRATIVAS[narrativa]['apelidos'][0]}."
    return txt


def claude_disponivel() -> str | None:
    return shutil.which("claude")


def comando_claude(pedido: str) -> list[str]:
    """Chamada não interativa do Claude Code na pasta do projeto (usa a assinatura do usuário)."""
    instrucao = (pedido + " Você foi chamado pelo aplicativo do editor e ninguém vai responder perguntas "
                 "durante a execução: siga o CLAUDE.md, decida com prudência, e registre no final as "
                 "palavras duvidosas da transcrição e as escolhas editoriais que o usuário deve conferir.")
    instrucao = re.sub(r'[%^&|<>"]', "", instrucao)   # seguro também para claude.cmd no Windows
    return [claude_disponivel() or "claude", "-p", instrucao, "--permission-mode", "acceptEdits",
            "--allowedTools", "Bash,Read,Edit,Write,Glob,Grep"]


def copiar_para_entrada(arquivo: Path) -> Path:
    """Copia (nunca move) um vídeo para entrada/, sem sobrescrever."""
    from .util import ENTRADA
    ENTRADA.mkdir(exist_ok=True)
    arquivo = Path(arquivo)
    if arquivo.parent.resolve() == ENTRADA.resolve():
        return arquivo
    destino = caminho_livre(ENTRADA / arquivo.name)
    shutil.copy2(arquivo, destino)
    return destino


__all__ = ["transcrever_video", "transcricao_existente", "texto_frases", "aplicar_correcao", "gerar",
           "pedido_claude", "claude_disponivel", "comando_claude", "copiar_para_entrada", "RAIZ"]
