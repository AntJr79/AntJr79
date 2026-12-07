"""Aplicativo com janelas do editor (Windows: dois cliques em "Editor de Videos.bat").

1. Escolha o vídeo (da pasta entrada ou de qualquer pasta: ele é copiado, nunca movido).
2. Transcreva e corrija palavras erradas (nomes, siglas, números) antes das legendas.
3. Marque os formatos e gere. Cada formato vira um MP4 em saida/<vídeo>/videos.
4. "Preparar postagem": por versão, MP4 + capa + título + descrição + legendas .srt em
   saida/<vídeo>/publicar/<versão>/ (a publicação continua sendo sua).
"""
from __future__ import annotations

import os
import queue
import subprocess
import sys
import threading
import traceback
from pathlib import Path

import tkinter as tk
from tkinter import ttk, filedialog, messagebox

from . import fluxo
from .catalogo import MODELOS, NARRATIVAS
from .util import ENTRADA, SAIDA, RAIZ, APOIO, listar_videos, pasta_saida, SEM_JANELA

TITULO = "Editor de Vídeos Verticais — Reels, Shorts e TikTok"

DESCRICAO = {
    "dinamico": "Gancho, legenda animada, zoom, ícones, imagens, sons",
    "fala_direta": "Você falando, com letreiro e aproximações",
    "lofi": "Simples e natural, só corte de pausas",
    "caixinha": "Pergunta em caixinha e você respondendo",
    "tela_dividida": "Seu rosto + painel com os pontos da fala",
    "duplicada": "Dois enquadramentos seus ao mesmo tempo",
    "broll": "Sem fala: imagens da pasta 'apoio' + texto",
    "audiograma": "Foto + onda de áudio + legenda",
    "linha_do_tempo": "Etapas ou datas ditas, em sequência",
    "lousa": "Palavras-chave escritas como numa lousa",
    "miniaula": "Cartões explicativos entre as falas",
    "carrossel": "Imagens estáticas numeradas (não é vídeo)",
}
VARIANTES = {
    "curto": "Curto (melhores trechos)", "integral": "Integral (toda a fala)",
    "rosto_cima": "Rosto em cima", "rosto_baixo": "Rosto embaixo",
    "aberto_cima": "Plano aberto em cima", "close_cima": "Close em cima",
    "apoio": "Imagens da pasta apoio", "cartoes": "Cartões gráficos",
    "retrato_topo": "Foto no topo", "retrato_lateral": "Foto ao lado", "video_onda": "Vídeo com onda",
    "fala_cima": "Fala em cima", "fala_baixo": "Fala embaixo", "circulo": "Rosto em círculo",
    "tela_cheia": "Tela cheia",
    "claro": "Lousa clara", "quadro_negro": "Quadro-negro", "caderno": "Caderno",
}
NARR_OPCOES = [("Padrão de cada formato", None), ("Abre com a pergunta / frase central", "abertura_central"),
               ("Resposta primeiro", "resposta_primeiro"), ("Ordem original da fala", "cronologica")]
WHISPER = [("Precisa (recomendado)", "medium"), ("Rápida (para testar)", "small")]


class SaidaFila:
    """Recebe os print() do editor (na thread de trabalho) e manda para a janela."""

    def __init__(self, fila: queue.Queue):
        self.fila = fila
        self.buf = ""

    def write(self, s: str) -> int:
        self.buf += s
        while True:
            i_n, i_r = self.buf.find("\n"), self.buf.find("\r")
            idx = min([i for i in (i_n, i_r) if i >= 0], default=-1)
            if idx < 0:
                break
            linha, sep, self.buf = self.buf[:idx], self.buf[idx], self.buf[idx + 1:]
            if linha.strip():
                tipo = "status" if (sep == "\r" or linha.strip().startswith("compondo")) else "log"
                self.fila.put((tipo, linha.rstrip()))
        return len(s)

    def flush(self):
        pass


def abrir(caminho: Path) -> None:
    caminho = Path(caminho)
    if os.name == "nt":
        os.startfile(str(caminho))  # type: ignore[attr-defined]
    else:
        subprocess.Popen(["xdg-open", str(caminho)])


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(TITULO)
        self.geometry("1280x860")
        self.minsize(1100, 760)
        self.fila: queue.Queue = queue.Queue()
        self.ocupado = False
        self.ultima_pasta: Path | None = None
        self._estilo()
        self._montar()
        self.atualizar_videos()
        self.after(100, self._ler_fila)

    # ------------------------------------------------------------ aparência
    def _estilo(self):
        st = ttk.Style(self)
        if "vista" in st.theme_names():
            st.theme_use("vista")
        elif "clam" in st.theme_names():
            st.theme_use("clam")
        base = ("Segoe UI", 10) if os.name == "nt" else ("DejaVu Sans", 10)
        self.option_add("*Font", base)
        st.configure("Titulo.TLabel", font=(base[0], 13, "bold"))
        st.configure("Passo.TLabelframe.Label", font=(base[0], 11, "bold"))
        st.configure("Desc.TLabel", foreground="#666666")
        st.configure("Grande.TButton", font=(base[0], 11, "bold"), padding=(14, 8))

    def _montar(self):
        topo = ttk.Frame(self, padding=(12, 10, 12, 4))
        topo.pack(fill="x")
        ttk.Label(topo, text=TITULO, style="Titulo.TLabel").pack(side="left")
        ttk.Label(topo, text="Edição local · a publicação fica com você", style="Desc.TLabel").pack(side="right")

        corpo = ttk.Frame(self, padding=(12, 4))
        corpo.pack(fill="both", expand=True)
        corpo.columnconfigure(0, weight=5)
        corpo.columnconfigure(1, weight=4)
        corpo.rowconfigure(1, weight=1)

        # 1) vídeo
        p1 = ttk.LabelFrame(corpo, text="1. Vídeo gravado", style="Passo.TLabelframe", padding=8)
        p1.grid(row=0, column=0, sticky="nsew", padx=(0, 8), pady=(0, 8))
        p1.columnconfigure(0, weight=1)
        self.var_video = tk.StringVar()
        self.cb_video = ttk.Combobox(p1, textvariable=self.var_video, state="readonly")
        self.cb_video.grid(row=0, column=0, sticky="ew")
        self.cb_video.bind("<<ComboboxSelected>>", lambda e: self.mostrar_transcricao())
        ttk.Button(p1, text="Procurar vídeo…", command=self.procurar).grid(row=0, column=1, padx=(6, 0))
        ttk.Button(p1, text="Pasta apoio (imagens)", command=lambda: abrir(APOIO)).grid(row=0, column=2, padx=(6, 0))
        linha = ttk.Frame(p1)
        linha.grid(row=1, column=0, columnspan=3, sticky="ew", pady=(8, 0))
        ttk.Label(linha, text="Transcrição:").pack(side="left")
        self.var_whisper = tk.StringVar(value=WHISPER[0][0])
        ttk.Combobox(linha, textvariable=self.var_whisper, values=[w[0] for w in WHISPER], state="readonly",
                     width=22).pack(side="left", padx=6)
        self.bt_transcrever = ttk.Button(linha, text="Transcrever", command=self.transcrever)
        self.bt_transcrever.pack(side="left")

        # 2) transcrição + correção
        p2 = ttk.LabelFrame(corpo, text="2. Confira a transcrição (as legendas saem dela)",
                            style="Passo.TLabelframe", padding=8)
        p2.grid(row=1, column=0, sticky="nsew", padx=(0, 8))
        p2.columnconfigure(0, weight=1)
        p2.rowconfigure(0, weight=1)
        self.txt_transc = tk.Text(p2, wrap="word", height=12, relief="flat", background="#fafafa",
                                  padx=8, pady=6)
        self.txt_transc.grid(row=0, column=0, sticky="nsew")
        sb = ttk.Scrollbar(p2, command=self.txt_transc.yview)
        sb.grid(row=0, column=1, sticky="ns")
        self.txt_transc.configure(yscrollcommand=sb.set, state="disabled")
        corr = ttk.Frame(p2)
        corr.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(8, 0))
        ttk.Label(corr, text="Corrigir: trocar").pack(side="left")
        self.var_de = tk.StringVar()
        ttk.Entry(corr, textvariable=self.var_de, width=22).pack(side="left", padx=4)
        ttk.Label(corr, text="por").pack(side="left")
        self.var_para = tk.StringVar()
        ttk.Entry(corr, textvariable=self.var_para, width=22).pack(side="left", padx=4)
        ttk.Button(corr, text="Aplicar correção", command=self.corrigir).pack(side="left", padx=4)
        ttk.Label(p2, text="Ex.: trocar \"e tu\" por \"IPTU\". Os tempos da fala são mantidos.",
                  style="Desc.TLabel").grid(row=2, column=0, sticky="w", pady=(4, 0))

        # 3) formatos
        p3 = ttk.LabelFrame(corpo, text="3. Formatos (um MP4 por formato)", style="Passo.TLabelframe", padding=8)
        p3.grid(row=0, column=1, rowspan=2, sticky="nsew")
        p3.columnconfigure(1, weight=1)
        self.var_auto = tk.BooleanVar(value=False)
        ttk.Checkbutton(p3, text="Deixar o editor escolher (até 4 formatos)", variable=self.var_auto,
                        command=self._auto_mudou).grid(row=0, column=0, columnspan=3, sticky="w", pady=(0, 6))
        self.sel: dict[str, tuple[tk.BooleanVar, tk.StringVar | None, list]] = {}
        r = 1
        for chave, m in MODELOS.items():
            v = tk.BooleanVar(value=chave in ("dinamico", "tela_dividida"))
            ck = ttk.Checkbutton(p3, text=m["nome"], variable=v)
            ck.grid(row=r, column=0, sticky="w")
            widgets = [ck]
            var_var = None
            if m.get("variantes"):
                var_var = tk.StringVar(value=VARIANTES.get(m["variantes"][0], m["variantes"][0]))
                cb = ttk.Combobox(p3, textvariable=var_var, state="readonly", width=24,
                                  values=[VARIANTES.get(x, x) for x in m["variantes"]])
                cb.grid(row=r, column=2, sticky="e", padx=(6, 0))
                widgets.append(cb)
            ttk.Label(p3, text=DESCRICAO.get(chave, ""), style="Desc.TLabel").grid(row=r, column=1, sticky="w",
                                                                                  padx=(8, 0))
            self.sel[chave] = (v, var_var, widgets)
            r += 1
        ttk.Separator(p3).grid(row=r, column=0, columnspan=3, sticky="ew", pady=8)
        r += 1
        ttk.Label(p3, text="Ordem da explicação:").grid(row=r, column=0, sticky="w")
        self.var_narr = tk.StringVar(value=NARR_OPCOES[0][0])
        ttk.Combobox(p3, textvariable=self.var_narr, values=[n[0] for n in NARR_OPCOES], state="readonly",
                     width=34).grid(row=r, column=1, columnspan=2, sticky="w", padx=(8, 0))
        r += 1
        self.var_turbo = tk.BooleanVar(value=False)
        ttk.Checkbutton(p3, text="Turbinar os outros formatos (zoom ritmado, barra, flash, realce)",
                        variable=self.var_turbo).grid(row=r, column=0, columnspan=3, sticky="w", pady=(6, 0))
        r += 1
        linha_som = ttk.Frame(p3)
        linha_som.grid(row=r, column=0, columnspan=3, sticky="w")
        self.var_sons = tk.BooleanVar(value=True)
        ttk.Checkbutton(linha_som, text="Efeitos sonoros", variable=self.var_sons).pack(side="left")
        self.var_musica = tk.BooleanVar(value=False)
        ttk.Checkbutton(linha_som, text="Música de fundo (arquivo trilha.mp3 na pasta apoio)",
                        variable=self.var_musica).pack(side="left", padx=(12, 0))
        r += 1
        self.var_mesmo = tk.BooleanVar(value=False)
        ttk.Checkbutton(p3, text="Usar o mesmo trecho em todos (muda só a apresentação)",
                        variable=self.var_mesmo).grid(row=r, column=0, columnspan=3, sticky="w", pady=(6, 0))
        r += 1
        ttk.Label(p3, text="Quem decide os trechos e os textos em tela:").grid(row=r, column=0, columnspan=3,
                                                                              sticky="w", pady=(10, 2))
        r += 1
        self.var_revisao = tk.StringVar(value="auto")
        ttk.Radiobutton(p3, text="Automático (rápido; confira os letreiros antes de publicar)",
                        variable=self.var_revisao, value="auto").grid(row=r, column=0, columnspan=3, sticky="w")
        r += 1
        ttk.Radiobutton(p3, text="Claude Code (revisa abertura, ressalvas e textos — mais fiel)",
                        variable=self.var_revisao, value="claude").grid(row=r, column=0, columnspan=3, sticky="w")
        r += 1
        bts = ttk.Frame(p3)
        bts.grid(row=r, column=0, columnspan=3, sticky="ew", pady=(14, 0))
        self.bt_gerar = ttk.Button(bts, text="Gerar vídeos", style="Grande.TButton", command=self.gerar)
        self.bt_gerar.pack(side="left")
        self.bt_pasta = ttk.Button(bts, text="Abrir vídeos prontos", command=self.abrir_videos)
        self.bt_pasta.pack(side="left", padx=8)
        ttk.Button(bts, text="Preparar postagem", command=self.preparar_postagem).pack(side="left")
        ttk.Button(bts, text="Relatório", command=self.abrir_relatorio).pack(side="left", padx=8)

        # andamento
        baixo = ttk.LabelFrame(self, text="Andamento", padding=8)
        baixo.pack(fill="both", padx=12, pady=(8, 12))
        self.var_status = tk.StringVar(value="Pronto.")
        st = ttk.Frame(baixo)
        st.pack(fill="x")
        self.barra = ttk.Progressbar(st, mode="indeterminate", length=220)
        self.barra.pack(side="right")
        ttk.Label(st, textvariable=self.var_status).pack(side="left")
        self.txt_log = tk.Text(baixo, height=9, wrap="word", relief="flat", background="#1e1e1e",
                               foreground="#e6e6e6", insertbackground="#e6e6e6", padx=8, pady=6)
        self.txt_log.pack(fill="both", expand=True, pady=(6, 0))
        self.txt_log.tag_configure("ok", foreground="#7fd67f")
        self.txt_log.tag_configure("erro", foreground="#ff8080")
        self.txt_log.tag_configure("aviso", foreground="#ffd27f")
        self.txt_log.configure(state="disabled")

    # ------------------------------------------------------------ utilidades
    def log(self, texto: str):
        tag = "ok" if "✔" in texto else "erro" if ("✖" in texto or "Erro" in texto) else \
            "aviso" if "⚠" in texto else None
        self.txt_log.configure(state="normal")
        self.txt_log.insert("end", texto + "\n", tag)
        self.txt_log.see("end")
        self.txt_log.configure(state="disabled")

    def _ler_fila(self):
        try:
            while True:
                tipo, val = self.fila.get_nowait()
                if tipo == "log":
                    self.log(val)
                elif tipo == "status":
                    self.var_status.set(val.strip())
                elif tipo == "fim":
                    self._fim(*val)
                elif tipo == "chamar":
                    val()
        except queue.Empty:
            pass
        self.after(100, self._ler_fila)

    def _auto_mudou(self):
        estado = "disabled" if self.var_auto.get() else "normal"
        for v, vv, widgets in self.sel.values():
            for w in widgets:
                w.configure(state=estado if not isinstance(w, ttk.Combobox) else
                            ("disabled" if estado == "disabled" else "readonly"))

    def video(self) -> Path | None:
        nome = self.var_video.get()
        if not nome:
            messagebox.showinfo(TITULO, "Escolha um vídeo (ou clique em 'Procurar vídeo…').")
            return None
        return ENTRADA / nome

    def atualizar_videos(self, selecionar: str | None = None):
        nomes = [p.name for p in listar_videos()]
        self.cb_video["values"] = nomes
        if selecionar:
            self.var_video.set(selecionar)
        elif nomes and not self.var_video.get():
            self.var_video.set(nomes[0])
        self.mostrar_transcricao()

    def mostrar_transcricao(self):
        nome = self.var_video.get()
        texto = "Escolha um vídeo." if not nome else \
            "Ainda não transcrito. Clique em 'Transcrever' (ou direto em 'Gerar vídeos')."
        if nome:
            t = fluxo.transcricao_existente(ENTRADA / nome)
            if t:
                texto = fluxo.texto_frases(t)
                self.ultima_pasta = pasta_saida(ENTRADA / nome)
        self.txt_transc.configure(state="normal")
        self.txt_transc.delete("1.0", "end")
        self.txt_transc.insert("1.0", texto)
        self.txt_transc.configure(state="disabled")

    def escolhas(self) -> list[dict] | None:
        if self.var_auto.get():
            return None
        out = []
        for chave, (v, vv, _) in self.sel.items():
            if v.get():
                var = None
                if vv is not None:
                    inv = {VARIANTES.get(x, x): x for x in MODELOS[chave]["variantes"]}
                    var = inv.get(vv.get())
                out.append({"modelo": chave, "variante": var})
        return out

    def narrativa(self):
        return dict(NARR_OPCOES)[self.var_narr.get()]

    def modelo_whisper(self):
        return dict(WHISPER)[self.var_whisper.get()]

    # ------------------------------------------------------------ trabalho em segundo plano
    def rodar(self, titulo: str, fn, ao_terminar=None):
        if self.ocupado:
            messagebox.showinfo(TITULO, "Aguarde a tarefa atual terminar.")
            return
        self.ocupado = True
        self.bt_gerar.configure(state="disabled")
        self.bt_transcrever.configure(state="disabled")
        self.barra.start(12)
        self.var_status.set(titulo + "…")
        self.log(f"── {titulo} ──")

        def alvo():
            antigo = sys.stdout, sys.stderr
            sys.stdout = sys.stderr = SaidaFila(self.fila)
            erro, res = None, None
            try:
                res = fn()
            except Exception as e:
                erro = e
                traceback.print_exc(file=_ArquivoErros())
            finally:
                sys.stdout, sys.stderr = antigo
            self.fila.put(("fim", (titulo, res, erro, ao_terminar)))

        threading.Thread(target=alvo, daemon=True).start()

    def _fim(self, titulo, res, erro, ao_terminar):
        self.ocupado = False
        self.bt_gerar.configure(state="normal")
        self.bt_transcrever.configure(state="normal")
        self.barra.stop()
        if erro:
            self.var_status.set(f"{titulo}: erro.")
            self.log(f"✖ Erro: {erro}")
            messagebox.showerror(TITULO, f"{titulo} não terminou:\n\n{erro}")
            return
        self.var_status.set(f"{titulo}: concluído.")
        if ao_terminar:
            ao_terminar(res)

    # ------------------------------------------------------------ ações
    def procurar(self):
        arq = filedialog.askopenfilename(title="Escolha o vídeo gravado",
                                         filetypes=[("Vídeos", "*.mp4 *.mov *.m4v *.mkv *.avi *.webm"),
                                                    ("Todos", "*.*")])
        if not arq:
            return
        self.rodar("Copiando o vídeo para a pasta entrada (o original fica onde está)",
                   lambda: fluxo.copiar_para_entrada(Path(arq)),
                   lambda destino: self.atualizar_videos(Path(destino).name))

    def transcrever(self):
        v = self.video()
        if not v:
            return
        mw = self.modelo_whisper()
        self.rodar("Transcrevendo (na primeira vez baixa o modelo; pode levar alguns minutos)",
                   lambda: fluxo.transcrever_video(v, mw), lambda r: self.mostrar_transcricao())

    def corrigir(self):
        v = self.video()
        if not v:
            return
        de, para = self.var_de.get(), self.var_para.get()
        try:
            linhas = fluxo.aplicar_correcao(v, de, para)
        except Exception as e:
            messagebox.showerror(TITULO, str(e))
            return
        for l in linhas:
            self.log(("✔ " if not l.endswith(" 0 ocorrência(s)") else "⚠ ") + l)
        if all(l.endswith(" 0 ocorrência(s)") for l in linhas):
            messagebox.showinfo(TITULO, f"Não encontrei \"{de}\" na transcrição.")
        self.var_de.set("")
        self.var_para.set("")
        self.mostrar_transcricao()

    def gerar(self):
        v = self.video()
        if not v:
            return
        pedidos = self.escolhas()
        if pedidos is not None and not pedidos:
            messagebox.showinfo(TITULO, "Marque ao menos um formato (ou 'Deixar o editor escolher').")
            return
        modo = "mesmo_trecho" if (self.var_mesmo.get() and pedidos and len(pedidos) > 1) else "montagens_diferentes"
        narr = self.narrativa()
        if self.var_revisao.get() == "claude":
            return self.gerar_com_claude(v, pedidos, modo, narr)
        mw = self.modelo_whisper()
        turbo, sons, musica = self.var_turbo.get(), self.var_sons.get(), self.var_musica.get()

        def tarefa():
            if not fluxo.transcricao_existente(v):
                fluxo.transcrever_video(v, mw)
                self.fila.put(("chamar", self.mostrar_transcricao))
            return fluxo.gerar(v, pedidos, modo, narr, turbinar=turbo, efeitos_sonoros=sons, musica=musica)

        self.rodar("Gerando os vídeos", tarefa, self._gerou)

    def _gerou(self, r):
        self.ultima_pasta = r["pasta"]
        ok = [x for x in r["resultados"] if x.get("arquivo") or x.get("pasta")]
        self.log(f"✔ {len(ok)} versão(ões) pronta(s) em {Path(r['pasta']) / 'videos'}")
        if r["erros"]:
            self.log("✖ Não geradas: " + "; ".join(f"{a}: {b}" for a, b in r["erros"]))
        msg = f"{len(ok)} versão(ões) pronta(s)."
        if r["erros"]:
            msg += f"\n{len(r['erros'])} não gerada(s) — veja o andamento."
        msg += ("\n\nModo automático: confira os letreiros e a ordem dos trechos antes de publicar."
                "\nAbrir a pasta dos vídeos agora?")
        if messagebox.askyesno(TITULO, msg):
            self.abrir_videos()

    def gerar_com_claude(self, v, pedidos, modo, narr):
        pedido = fluxo.pedido_claude(v, pedidos, modo, narr)
        if self.var_turbo.get():
            pedido += " Turbine os demais formatos (dinamico: true)."
        if not self.var_sons.get():
            pedido += " Sem efeitos sonoros."
        if self.var_musica.get():
            pedido += " Com música de fundo da pasta apoio."
        if not fluxo.claude_disponivel():
            self.clipboard_clear()
            self.clipboard_append(pedido)
            messagebox.showinfo(
                TITULO, "Pedido copiado para a área de transferência:\n\n" + pedido +
                "\n\nAbra o Claude Code (aplicativo Claude → Code) na pasta do editor:\n" + str(RAIZ) +
                "\ne cole o pedido (Ctrl+V). Ele revisa trechos e textos e gera os vídeos.")
            self.log("Pedido para o Claude Code (copiado): " + pedido)
            return
        if not messagebox.askyesno(TITULO, "O Claude Code vai editar com revisão editorial:\n\n" + pedido +
                                   "\n\nIsso usa a sua assinatura do Claude e pode levar vários minutos. Continuar?"):
            return

        def tarefa():
            cmd = fluxo.comando_claude(pedido)
            proc = subprocess.Popen(cmd, cwd=str(RAIZ), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                    stdin=subprocess.DEVNULL, creationflags=SEM_JANELA,
                                    text=True, encoding="utf-8", errors="replace")
            for linha in proc.stdout:
                print(linha.rstrip())
            if proc.wait() != 0:
                raise RuntimeError(f"O Claude Code terminou com código {proc.returncode}.")
            return pasta_saida(v)

        self.rodar("Claude Code editando", tarefa, self._claude_terminou)

    def _claude_terminou(self, pasta):
        self.ultima_pasta = pasta
        self.mostrar_transcricao()
        if messagebox.askyesno(TITULO, "O Claude Code terminou. Abrir a pasta dos vídeos?"):
            self.abrir_videos()

    def abrir_videos(self):
        v = self.var_video.get()
        pasta = self.ultima_pasta or (pasta_saida(ENTRADA / v) if v else SAIDA)
        alvo = Path(pasta) / "videos"
        abrir(alvo if alvo.exists() else Path(pasta))

    def preparar_postagem(self):
        v = self.video()
        if not v:
            return
        from . import publicar
        pasta = pasta_saida(v)
        versoes = publicar.versoes_de_video(pasta)
        if not versoes:
            messagebox.showinfo(TITULO, "Ainda não há vídeos prontos deste original. Gere os vídeos primeiro.")
            return
        JanelaPostagem(self, v, pasta, versoes)

    def abrir_relatorio(self):
        v = self.var_video.get()
        if not v:
            return
        rel = pasta_saida(ENTRADA / v) / "relatorio.md"
        if rel.exists():
            abrir(rel)
        else:
            messagebox.showinfo(TITULO, "Ainda não há relatório para este vídeo.")


class JanelaPostagem(tk.Toplevel):
    """Escolhe as versões e a capa; cria saida/<vídeo>/publicar/<versão>/ para cada uma."""

    def __init__(self, app: "App", video: Path, pasta: Path, versoes: list[str]):
        super().__init__(app)
        self.app, self.video, self.pasta, self.versoes = app, video, pasta, versoes
        self.title("Preparar postagem")
        self.transient(app)
        self.cands: list[dict] = []
        self.fotos: list = []
        f = ttk.Frame(self, padding=12)
        f.pack(fill="both", expand=True)
        ttk.Label(f, text="Versões (Ctrl+clique para várias):").grid(row=0, column=0, sticky="w")
        self.lista = tk.Listbox(f, selectmode="extended", height=min(10, len(versoes)), width=42,
                                exportselection=False)
        for x in versoes:
            self.lista.insert("end", x)
        self.lista.grid(row=1, column=0, sticky="nsew", rowspan=4)
        self.lista.selection_set("end")
        self.lista.bind("<<ListboxSelect>>", lambda e: self._limpar_capas())

        lado = ttk.LabelFrame(f, text="Capa", padding=8)
        lado.grid(row=0, column=1, rowspan=5, sticky="nsew", padx=(12, 0))
        self.var_capa = tk.StringVar(value="auto")
        ttk.Radiobutton(lado, text="Automática (quadro mais nítido)", variable=self.var_capa,
                        value="auto").pack(anchor="w")
        ttk.Button(lado, text="Sugerir capas (1 versão)", command=self.sugerir).pack(anchor="w", pady=4)
        self.grade = ttk.Frame(lado)
        self.grade.pack(anchor="w")
        outro = ttk.Frame(lado)
        outro.pack(anchor="w", pady=(6, 0))
        ttk.Radiobutton(outro, text="Outro instante (segundos):", variable=self.var_capa,
                        value="manual").pack(side="left")
        self.var_seg = tk.StringVar()
        ttk.Entry(outro, textvariable=self.var_seg, width=7).pack(side="left", padx=4)
        self.var_titulo = tk.BooleanVar(value=True)
        ttk.Checkbutton(lado, text="Título sobre a capa", variable=self.var_titulo).pack(anchor="w", pady=(6, 0))

        bts = ttk.Frame(f)
        bts.grid(row=5, column=0, columnspan=2, sticky="ew", pady=(12, 0))
        ttk.Button(bts, text="Criar pacote(s)", style="Grande.TButton", command=self.criar).pack(side="left")
        ttk.Button(bts, text="Abrir pasta publicar", command=self.abrir_pasta).pack(side="left", padx=8)
        ttk.Label(f, text="Título e descrição vêm dos textos do plano (já conferidos com a fala) ou da própria "
                          "fala.\nConfira antes de publicar. B-roll (sem fala) sai sem legendas .srt.",
                  foreground="#555").grid(row=6, column=0, columnspan=2, sticky="w", pady=(8, 0))

    def selecionadas(self) -> list[str]:
        return [self.versoes[i] for i in self.lista.curselection()]

    def _limpar_capas(self):
        for w in self.grade.winfo_children():
            w.destroy()
        self.cands, self.fotos = [], []
        if self.var_capa.get().startswith("c"):
            self.var_capa.set("auto")

    def sugerir(self):
        sel = self.selecionadas()
        if len(sel) != 1:
            messagebox.showinfo(TITULO, "Selecione uma única versão para escolher a capa.", parent=self)
            return
        from . import publicar
        versao, video, pasta = sel[0], self.video, self.pasta

        def tarefa():
            d, _ = publicar._renderizado(pasta, versao)
            mp4 = publicar._mp4_da_versao(pasta, versao, d["resultado"])
            cands = publicar.candidatas_capa(video, mp4, d["resultado"])
            minis = publicar.miniaturas(video, mp4, d["resultado"], cands, pasta / ".tmp" / "capas" / versao, 120)
            return cands, minis

        self.app.rodar(f"Procurando quadros nítidos para a capa de {versao}", tarefa, self._mostrar)

    def _mostrar(self, r):
        from PIL import Image, ImageTk
        self._limpar_capas()
        self.cands, minis = r
        for i, (c, m) in enumerate(zip(self.cands, minis)):
            foto = ImageTk.PhotoImage(Image.open(m))
            self.fotos.append(foto)
            ttk.Radiobutton(self.grade, image=foto, text=f"{c['t']:.1f}s", compound="top",
                            variable=self.var_capa, value=f"c{i}").grid(row=i // 3, column=i % 3, padx=3, pady=3)
        if self.cands:
            self.var_capa.set("c0")

    def criar(self):
        sel = self.selecionadas()
        if not sel:
            messagebox.showinfo(TITULO, "Selecione ao menos uma versão.", parent=self)
            return
        escolha, capa_em = self.var_capa.get(), None
        if escolha == "manual":
            try:
                capa_em = float(self.var_seg.get().replace(",", "."))
            except ValueError:
                messagebox.showerror(TITULO, "Digite o instante da capa em segundos (ex.: 12,5).", parent=self)
                return
        elif escolha.startswith("c") and self.cands:
            capa_em = self.cands[int(escolha[1:])]["t"]
        if capa_em is not None and len(sel) > 1:
            messagebox.showinfo(TITULO, "A capa escolhida vale para uma versão. Selecione só uma, "
                                        "ou use a capa automática.", parent=self)
            return
        from . import publicar
        video, titulo = self.video, self.var_titulo.get()

        def tarefa():
            feitos = []
            for versao in sel:
                try:
                    r = publicar.montar_pacote(video, versao, capa_em=capa_em, com_titulo_na_capa=titulo)
                except Exception as e:
                    print(f"✖ {versao}: {e}")
                    continue
                for linha in publicar.resumo(r):
                    print(linha)
                feitos.append(r)
            return feitos

        def fim(feitos):
            if feitos and messagebox.askyesno(TITULO, f"{len(feitos)} pacote(s) pronto(s). Abrir a pasta?",
                                              parent=self):
                abrir(Path(feitos[-1]["pasta"]))

        self.app.rodar("Preparando pacote(s) de postagem", tarefa, fim)

    def abrir_pasta(self):
        alvo = self.pasta / "publicar"
        abrir(alvo if alvo.exists() else self.pasta)


class _ArquivoErros:
    """Guarda detalhes técnicos de erros (o aplicativo roda sem console)."""

    def write(self, s):
        try:
            SAIDA.mkdir(exist_ok=True)
            with open(SAIDA / "erros_aplicativo.log", "a", encoding="utf-8") as f:
                f.write(s)
        except Exception:
            pass

    def flush(self):
        pass


def main():
    if os.name == "nt":
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass
    ENTRADA.mkdir(exist_ok=True)
    try:
        App().mainloop()
    except Exception:
        traceback.print_exc(file=_ArquivoErros())
        raise


if __name__ == "__main__":
    main()
