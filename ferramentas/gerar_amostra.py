"""Gera uma AMOSTRA DE TESTE identificada (não é gravação real) para validar o editor
quando a pasta entrada está vazia.

- Voz sintética em pt-BR (espeak-ng) lendo um roteiro de um único assunto, com
  pausas de tamanhos variados (para testar o corte de pausas).
- Imagem: apresentador desenhado, boca que acompanha o áudio, faixa "AMOSTRA DE TESTE"
  e um código de barras com o número do quadro original (permite conferir, na saída,
  qual quadro do original aparece em cada instante → sincronia e cortes).
- Gravado deitado (1920×1080) com metadado de rotação de celular, como fazem
  muitos telefones: o editor precisa exibir em pé (1080×1920).

Uso: python ferramentas/gerar_amostra.py [destino.mp4]
Requer espeak-ng no PATH.
"""
from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
from editor.util import exe  # noqa: E402

FPS = 30
TAXA = 48000
W, H = 1080, 1920
BITS = 14            # código do quadro: 14 bits (até 16383 quadros ≈ 9 min)
CEL = 44             # tamanho de cada célula do código
X_COD, Y_COD = (W - BITS * CEL) // 2, 1500

# (frase, pausa depois em segundos)
ROTEIRO = [
    ("Igreja paga IPTU?", 0.5),
    ("Essa é uma das dúvidas que mais recebo.", 1.4),
    ("A resposta curta é: o templo próprio não paga IPTU, por causa da imunidade tributária.", 0.4),
    ("A Constituição de 1988 garante essa imunidade aos templos de qualquer culto.", 0.9),
    ("Mas atenção: existem condições.", 1.6),
    ("Primeiro: a imunidade vale para impostos, como IPTU, ITBI e IPVA.", 0.35),
    ("Ela não alcança taxas, como a taxa de lixo, nem as contribuições.", 1.0),
    ("Segundo: o imóvel precisa estar ligado às finalidades da igreja.", 0.9),
    ("Terceiro: desde a Emenda Constitucional 116, de 2022, o imóvel alugado pela igreja também não paga IPTU, "
     "mesmo quando a igreja é só inquilina.", 2.2),
    ("Na prática, siga três passos.", 0.6),
    ("Passo um: reúna o estatuto, a ata e o contrato de locação.", 0.7),
    ("Passo dois: faça o pedido de reconhecimento da imunidade na prefeitura.", 0.7),
    ("Passo três: guarde o protocolo e acompanhe a resposta.", 1.3),
    ("Então, resumindo: o templo não paga IPTU, desde que o imóvel sirva às finalidades da igreja.", 0.4),
    ("E, na maioria das prefeituras, é preciso pedir o reconhecimento.", 0.8),
    ("Se ficou alguma dúvida, deixe nos comentários.", 1.0),
]


def sintetizar(frase: str, destino: Path) -> np.ndarray:
    subprocess.run(["espeak-ng", "-v", "pt-br", "-s", "158", "-p", "42", "-w", str(destino), frase], check=True)
    with wave.open(str(destino)) as w:
        taxa = w.getframerate()
        dados = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768
    # reamostra para 48 kHz (interpolação linear basta para a amostra)
    t_novo = np.arange(int(len(dados) * TAXA / taxa)) / TAXA
    return np.interp(t_novo, np.arange(len(dados)) / taxa, dados).astype(np.float32)


def desenhar_quadro(i: int, abertura: float, fonte_g, fonte_p) -> Image.Image:
    img = Image.new("RGB", (W, H))
    arr = np.zeros((H, W, 3), np.uint8)
    g = np.linspace(0, 1, H)[:, None]
    arr[..., 0] = (58 + 40 * g).astype(np.uint8)
    arr[..., 1] = (70 + 30 * g).astype(np.uint8)
    arr[..., 2] = (92 + 10 * g).astype(np.uint8)
    img = Image.fromarray(arr)
    d = ImageDraw.Draw(img)
    # estante ao fundo (textura para conferir nitidez)
    for k in range(0, W, 60):
        d.rectangle([k, 300, k + 40, 560], fill=(120 + (k * 7) % 80, 80, 60))
    balanco = int(8 * np.sin(i / FPS * 1.3))
    cx, cy = W // 2 + balanco, 720
    # ombros e camisa
    d.rounded_rectangle([cx - 380, cy + 330, cx + 380, H + 100], radius=180, fill=(32, 52, 92))
    d.polygon([(cx - 70, cy + 330), (cx + 70, cy + 330), (cx, cy + 470)], fill=(235, 235, 235))
    # rosto
    d.ellipse([cx - 210, cy - 270, cx + 210, cy + 270], fill=(224, 182, 150))
    d.pieslice([cx - 215, cy - 290, cx + 215, cy + 60], 180, 360, fill=(60, 42, 30))
    piscar = (i % 110) < 4
    for ox in (-85, 85):
        if piscar:
            d.line([cx + ox - 30, cy - 20, cx + ox + 30, cy - 20], fill=(30, 30, 30), width=8)
        else:
            d.ellipse([cx + ox - 30, cy - 45, cx + ox + 30, cy + 5], fill="white")
            d.ellipse([cx + ox - 13, cy - 33, cx + ox + 13, cy - 7], fill=(40, 30, 20))
    d.line([cx, cy + 10, cx - 15, cy + 80, cx + 10, cy + 85], fill=(170, 120, 100), width=6)
    ab = int(10 + abertura * 80)
    d.ellipse([cx - 80, cy + 130 - ab // 3, cx + 80, cy + 130 + ab], fill=(120, 40, 40))
    # identificação da amostra
    d.rectangle([0, 0, W, 120], fill=(200, 30, 30))
    d.text((W // 2, 60), "AMOSTRA DE TESTE — voz sintética", font=fonte_g, fill="white", anchor="mm")
    seg = i / FPS
    d.text((40, 1440), f"ORIGINAL  {int(seg // 60):02d}:{seg % 60:05.2f}  quadro {i}", font=fonte_p,
           fill="white", anchor="ls")
    # código do quadro (preto/branco, com moldura)
    d.rectangle([X_COD - 12, Y_COD - 12, X_COD + BITS * CEL + 12, Y_COD + CEL + 12], fill=(255, 0, 255))
    for b in range(BITS):
        bit = (i >> (BITS - 1 - b)) & 1
        d.rectangle([X_COD + b * CEL, Y_COD, X_COD + (b + 1) * CEL - 1, Y_COD + CEL - 1],
                    fill=(255, 255, 255) if bit else (0, 0, 0))
    return img


def main(destino: Path) -> Path:
    if not shutil.which("espeak-ng"):
        raise SystemExit("espeak-ng não encontrado.")
    destino.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        partes = [np.zeros(int(0.6 * TAXA), np.float32)]
        for k, (frase, pausa) in enumerate(ROTEIRO):
            partes.append(sintetizar(frase, tmp / f"f{k}.wav"))
            partes.append(np.zeros(int(pausa * TAXA), np.float32))
        audio = np.concatenate(partes)
        audio = audio / max(1e-6, np.abs(audio).max()) * 0.5
        dur = len(audio) / TAXA
        n = int(dur * FPS)
        wav = tmp / "voz.wav"
        with wave.open(str(wav), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(TAXA)
            w.writeframes((audio * 32767).astype(np.int16).tobytes())
        rms = np.array([np.sqrt(np.mean(audio[int(i / FPS * TAXA): int((i + 1) / FPS * TAXA)] ** 2) + 1e-9)
                        for i in range(n)])
        rms = np.clip(rms / (np.percentile(rms, 95) + 1e-9), 0, 1)
        fg = ImageFont.truetype(str(RAIZ / "fontes" / "Inter-Bold.otf"), 54)
        fp = ImageFont.truetype(str(RAIZ / "fontes" / "Inter-Bold.otf"), 40)
        # grava deitado (como o sensor do celular) + metadado de rotação
        proc = subprocess.Popen([exe("ffmpeg"), "-hide_banner", "-loglevel", "error", "-y",
                                 "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{H}x{W}", "-r", str(FPS),
                                 "-i", "-", "-i", str(wav),
                                 "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p",
                                 "-c:a", "aac", "-b:a", "160k", "-ar", str(TAXA), "-shortest",
                                 str(tmp / "deitado.mp4")], stdin=subprocess.PIPE)
        for i in range(n):
            q = np.asarray(desenhar_quadro(i, float(rms[i]), fg, fp))
            proc.stdin.write(np.ascontiguousarray(np.rot90(q, k=-1)).tobytes())  # gira 90° horário
        proc.stdin.close()
        proc.wait()
        # metadado: exibir girando 90° anti-horário (como telefone em pé)
        subprocess.run([exe("ffmpeg"), "-hide_banner", "-loglevel", "error", "-y", "-display_rotation", "90",
                        "-i", str(tmp / "deitado.mp4"), "-c", "copy", str(destino)], check=True)
    print(f"Amostra gerada: {destino} ({dur:.1f}s)")
    return destino


if __name__ == "__main__":
    alvo = Path(sys.argv[1]) if len(sys.argv) > 1 else \
        RAIZ / "amostras" / "AMOSTRA DE TESTE – Igreja paga IPTU (voz sintética).mp4"
    main(alvo)
