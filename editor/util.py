"""Utilitários gerais: caminhos do projeto, FFmpeg, JSON, nomes de arquivo.

Tudo usa pathlib e listas de argumentos (sem shell), para funcionar no Windows
com nomes que contenham espaços e acentos.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import unicodedata
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
ENTRADA = RAIZ / "entrada"
SAIDA = RAIZ / "saida"
APOIO = RAIZ / "apoio"
FONTES = RAIZ / "fontes"
FERRAMENTAS = RAIZ / "ferramentas"

EXT_VIDEO = {".mp4", ".mov", ".m4v", ".mkv", ".avi", ".webm", ".3gp", ".mts"}
EXT_IMAGEM = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}

LARGURA, ALTURA = 1080, 1920
# No Windows, impede que cada ffmpeg abra uma janela de console quando o editor roda pelo aplicativo.
SEM_JANELA = 0x08000000 if os.name == "nt" else 0


def configurar_console() -> None:
    """Garante saída UTF-8 no console do Windows."""
    for fluxo in (sys.stdout, sys.stderr):
        try:
            fluxo.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


class ErroEditor(RuntimeError):
    """Erro com mensagem destinada ao usuário."""


def _procurar_exe(nome: str) -> str:
    exe = nome + (".exe" if os.name == "nt" else "")
    candidatos = [
        FERRAMENTAS / "ffmpeg" / "bin" / exe,
        FERRAMENTAS / exe,
    ]
    for c in candidatos:
        if c.is_file():
            return str(c)
    achado = shutil.which(nome)
    if achado:
        return achado
    raise ErroEditor(
        f"{nome} não encontrado. No Windows rode instalar.bat (usa winget para instalar "
        f"o FFmpeg) ou coloque {exe} em ferramentas\\ffmpeg\\bin."
    )


_CACHE_EXE: dict[str, str] = {}


def exe(nome: str) -> str:
    if nome not in _CACHE_EXE:
        _CACHE_EXE[nome] = _procurar_exe(nome)
    return _CACHE_EXE[nome]


def rodar(args: list, *, capturar: bool = True, entrada: bytes | None = None,
          cwd: Path | None = None, checar: bool = True) -> subprocess.CompletedProcess:
    args = [str(a) for a in args]
    proc = subprocess.run(
        args,
        input=entrada,
        stdout=subprocess.PIPE if capturar else None,
        stderr=subprocess.PIPE if capturar else None,
        cwd=str(cwd) if cwd else None,
        creationflags=SEM_JANELA,
    )
    if checar and proc.returncode != 0:
        err = (proc.stderr or b"").decode("utf-8", "replace")[-3000:]
        raise ErroEditor(f"Falha ao executar {Path(args[0]).name}:\n{err}")
    return proc


def ffmpeg_args(*args) -> list:
    return [exe("ffmpeg"), "-hide_banner", "-loglevel", "error", "-y", *args]


def ler_json(caminho: Path, padrao=None):
    caminho = Path(caminho)
    if not caminho.exists():
        return padrao
    with open(caminho, "r", encoding="utf-8") as f:
        return json.load(f)


def gravar_json(caminho: Path, dados) -> None:
    caminho = Path(caminho)
    caminho.parent.mkdir(parents=True, exist_ok=True)
    tmp = caminho.with_suffix(caminho.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(dados, f, ensure_ascii=False, indent=2)
    os.replace(tmp, caminho)


def sem_acentos(txt: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", txt) if unicodedata.category(c) != "Mn")


def normalizar(txt: str) -> str:
    """Minúsculas, sem acentos e sem pontuação: para comparar nomes e palavras."""
    t = sem_acentos(txt).lower()
    t = re.sub(r"[^a-z0-9%]+", " ", t)
    return t.strip()


def nome_pasta_seguro(nome: str) -> str:
    """Mantém acentos e espaços, remove só o que o Windows proíbe."""
    nome = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "-", nome).strip().rstrip(".")
    return nome or "video"


def caminho_livre(caminho: Path) -> Path:
    """Nunca sobrescreve uma entrega: devolve nome_v2, nome_v3..."""
    caminho = Path(caminho)
    if not caminho.exists():
        return caminho
    i = 2
    while True:
        c = caminho.with_name(f"{caminho.stem}_v{i}{caminho.suffix}")
        if not c.exists():
            return c
        i += 1


def fmt_tempo(seg: float) -> str:
    seg = max(0.0, float(seg))
    m, s = divmod(seg, 60)
    return f"{int(m):02d}:{s:05.2f}"


def listar_videos(pasta: Path = ENTRADA) -> list[Path]:
    if not pasta.exists():
        return []
    return sorted(p for p in pasta.iterdir() if p.is_file() and p.suffix.lower() in EXT_VIDEO)


def identificar_video(nome: str | None = None) -> Path:
    """Escolhe o original em entrada/. Com vários e sem nome, pede escolha."""
    if nome and Path(nome).is_file():
        return Path(nome).resolve()
    videos = listar_videos()
    if not videos:
        raise ErroEditor("A pasta entrada está vazia. Coloque a gravação vertical lá.")
    if nome:
        alvo = normalizar(Path(nome).stem if Path(nome).suffix else nome)
        exatos = [v for v in videos if normalizar(v.stem) == alvo]
        if exatos:
            return exatos[0]
        parciais = [v for v in videos if alvo and alvo in normalizar(v.stem)]
        if len(parciais) == 1:
            return parciais[0]
        if not parciais:
            raise ErroEditor(f"Nenhum vídeo em entrada corresponde a '{nome}'. Disponíveis:\n"
                             + "\n".join(f"  - {v.name}" for v in videos))
        videos = parciais
    if len(videos) > 1:
        raise ErroEditor("Há mais de um original em entrada. Diga qual editar:\n"
                         + "\n".join(f"  - {v.name}" for v in videos))
    return videos[0]


def pasta_saida(video: Path) -> Path:
    p = SAIDA / nome_pasta_seguro(Path(video).stem)
    p.mkdir(parents=True, exist_ok=True)
    return p
