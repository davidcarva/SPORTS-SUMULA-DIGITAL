"""Janela para ligar e parar o programa de cortes, sem terminal.

Abra com dois cliques em "Painel de Cortes.cmd". A janela liga o servidor.py escondido e mostra o que
ele está fazendo, lendo os arquivos em servidor_dados/. Parar encerra também o corte em andamento;
ao ligar de novo, o jogo interrompido recomeça e o que já estava pronto não é refeito.
"""
from __future__ import annotations

import argparse
import json
import os
import socket
import subprocess
import sys
import tkinter as tk
import webbrowser
from pathlib import Path
from tkinter import messagebox

RAIZ = Path(__file__).resolve().parent
PYTHON = RAIZ / ".venv" / "Scripts" / "python.exe"
HUB = "https://sumula-digital-4b570.web.app/hub"
PORTA = 8000
FUNDO, CARTAO, TINTA, APAGADO = "#0b0b0b", "#171717", "#f4f1ea", "#9a968e"
VERDE, VERMELHO, AMARELO = "#39e75f", "#ff3b5c", "#ffd400"
SEM_JANELA = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def ler_json(p: Path) -> dict:
    try:
        d = json.loads(p.read_text(encoding="utf-8-sig"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def porta_ocupada(porta: int) -> bool:
    with socket.socket() as s:
        s.settimeout(.3)
        return s.connect_ex(("127.0.0.1", porta)) == 0


def situacao(e: dict, clipes: Path, ligado: bool) -> tuple[str, str]:
    """(texto, cor) do que está acontecendo com um jogo."""
    estado = e.get("estado")
    if estado == "cortando":
        n = f"{e.get('feitos', 0)} de {e.get('total') or '?'} lances"
        return (f"Cortando: {n}", AMARELO) if ligado else (f"Corte interrompido em {n}", APAGADO)
    if estado == "aguardando_video":
        return "Esperando o vídeo", APAGADO
    if estado == "erro":
        return f"Não deu para cortar: {e.get('mensagem') or 'veja o registro'}", VERMELHO
    texto = f"{e.get('clipes', 0)} vídeos prontos"
    if e.get("bola") == "fazer":
        prontos = sum(1 for _ in clipes.rglob("Bola/*.mp4"))
        texto += f" · segue a bola: {prontos} prontos, falta terminar"
    faltam = (e.get("hub") or {}).get("faltam") or 0
    if faltam:
        texto += f" · {faltam} ainda subindo para o Drive"
    return texto, VERDE


class Controle:
    """O processo do programa de cortes: liga, para e sabe se está rodando (mesmo aberto por outra janela)."""

    def __init__(self, dados: Path, porta: int = PORTA, comando: list[str] | None = None):
        self.dados, self.porta = dados, porta
        self.comando = comando or [str(PYTHON), str(RAIZ / "servidor.py"), "--drive"]
        self.guardado = dados / "painel.json"
        self.registro = dados / "painel.log"
        self.p: subprocess.Popen | None = None
        # O painel fechou à força e o programa ficou rodando: este aqui assume o controle dele.
        pid = ler_json(self.guardado).get("pid")
        self.herdado: int | None = pid if pid and porta_ocupada(porta) and self._e_python(pid) else None

    @staticmethod
    def _e_python(pid: int) -> bool:
        r = subprocess.run(["tasklist", "/FI", f"PID eq {int(pid)}", "/FO", "CSV", "/NH"], capture_output=True, text=True,
                           errors="replace", creationflags=SEM_JANELA)
        return "python" in r.stdout.lower()

    def opcoes(self) -> dict:
        return {"cortar": True, "bola": True, **ler_json(self.guardado)}

    def guardar(self, **campos) -> None:
        self.dados.mkdir(parents=True, exist_ok=True)
        self.guardado.write_text(json.dumps({**self.opcoes(), **campos}), encoding="utf-8")

    def estado(self) -> str:
        """"ligado" (por este painel), "fora" (por outra janela) ou "parado"."""
        if self.p and self.p.poll() is None:
            return "ligado"
        if self.herdado and porta_ocupada(self.porta):
            return "ligado"
        return "fora" if porta_ocupada(self.porta) else "parado"

    def ligar(self, cortar: bool, bola: bool) -> None:
        if self.estado() != "parado":
            return
        self.guardar(cortar=cortar, bola=bola)
        env = {**os.environ, "PYTHONUTF8": "1", "PYTHONUNBUFFERED": "1"}
        for nome, vale in (("SUMULA_SEM_CORTE", cortar), ("SUMULA_SEM_BOLA", cortar and bola)):
            env.pop(nome, None)
            if not vale:
                env[nome] = "1"
        with open(self.registro, "w", encoding="utf-8") as saida:
            self.p = subprocess.Popen(self.comando, cwd=RAIZ, env=env, stdout=saida, stderr=subprocess.STDOUT,
                                      stdin=subprocess.DEVNULL, creationflags=SEM_JANELA)
        self.herdado = None
        self.guardar(pid=self.p.pid)

    def parar(self) -> None:
        pid = self.p.pid if self.p and self.p.poll() is None else self.herdado
        if pid:  # /T leva junto o corte, o ffmpeg e a versão que segue a bola
            subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, creationflags=SEM_JANELA)
            if self.p:
                self.p.wait(timeout=15)
        self.p = self.herdado = None
        self.guardar(pid=None)

    def ultima_linha(self) -> str:
        try:
            linhas = [x.strip() for x in self.registro.read_text(encoding="utf-8", errors="replace").splitlines() if x.strip()]
        except OSError:
            return ""
        linhas = [x for x in linhas if not x.startswith("Ctrl+C")]
        return linhas[-1] if linhas else ""

    def jogos(self) -> list[tuple[dict, Path]]:
        pastas = [p for p in (self.dados / "jogos").glob("*") if (p / "estado.json").is_file()]
        pastas.sort(key=lambda p: (p / "sumula.json").stat().st_mtime if (p / "sumula.json").is_file() else 0, reverse=True)
        return [(e, p / "clipes") for p in pastas if (e := ler_json(p / "estado.json"))]


class Janela:
    def __init__(self, raiz: tk.Tk, c: Controle):
        self.raiz, self.c = raiz, c
        raiz.title("Painel de Cortes")
        raiz.configure(bg=FUNDO, padx=22, pady=18)
        raiz.minsize(520, 560)
        icone = RAIZ / "web" / "public" / "pwa-192.png"
        if icone.is_file():
            self.icone = tk.PhotoImage(file=str(icone))
            raiz.iconphoto(True, self.icone)
        titulo, texto = "Bahnschrift SemiBold Condensed", "Segoe UI"

        self.lbl_estado = tk.Label(raiz, bg=FUNDO, fg=TINTA, font=(titulo, 26), anchor="w")
        self.lbl_estado.pack(fill="x")
        self.lbl_detalhe = tk.Label(raiz, bg=FUNDO, fg=APAGADO, font=(texto, 10), anchor="w", justify="left", wraplength=470)
        self.lbl_detalhe.pack(fill="x", pady=(2, 12))

        self.botao = tk.Button(raiz, font=(titulo, 20), relief="flat", bd=0, pady=10, cursor="hand2", command=self.alternar)
        self.botao.pack(fill="x")

        o = c.opcoes()
        self.cortar, self.bola = tk.BooleanVar(value=o["cortar"]), tk.BooleanVar(value=o["bola"])
        self.caixas = []
        for var, rotulo, ajuda in (
            (self.cortar, "Cortar os vídeos novos", "Lê o vídeo inteiro pelo Google Drive: usa bastante internet."),
            (self.bola, "Fazer também a versão que segue a bola", "Demora uns 2 minutos por lance e sobe mais vídeos."),
        ):
            caixa = tk.Checkbutton(raiz, text=rotulo, variable=var, command=self.desenhar, bg=FUNDO, fg=TINTA, selectcolor=CARTAO,
                                   activebackground=FUNDO, activeforeground=TINTA, disabledforeground=APAGADO, font=(texto, 11), anchor="w", bd=0)
            caixa.pack(fill="x", pady=(12, 0))
            tk.Label(raiz, text=ajuda, bg=FUNDO, fg=APAGADO, font=(texto, 9), anchor="w").pack(fill="x", padx=(26, 0))
            self.caixas.append(caixa)
        self.lbl_leve = tk.Label(raiz, bg=FUNDO, fg=AMARELO, font=(texto, 9), anchor="w", justify="left", wraplength=470)
        self.lbl_leve.pack(fill="x", pady=(8, 0))

        tk.Label(raiz, text="Jogos", bg=FUNDO, fg=TINTA, font=(titulo, 16), anchor="w").pack(fill="x", pady=(14, 4))
        self.lista = tk.Frame(raiz, bg=FUNDO)
        self.lista.pack(fill="both", expand=True)
        self.linhas: list[tuple[tk.Label, tk.Label]] = []
        for _ in range(5):
            f = tk.Frame(self.lista, bg=CARTAO, padx=12, pady=6)
            a = tk.Label(f, bg=CARTAO, fg=TINTA, font=(texto, 11, "bold"), anchor="w")
            b = tk.Label(f, bg=CARTAO, font=(texto, 9), anchor="w", justify="left", wraplength=440)
            a.pack(fill="x")
            b.pack(fill="x")
            self.linhas.append((a, b))

        pe = tk.Frame(raiz, bg=FUNDO)
        pe.pack(fill="x", pady=(12, 0))
        for rotulo, acao in (("Abrir o hub", lambda: webbrowser.open(HUB)), ("Ver o registro", self.abrir_registro)):
            tk.Button(pe, text=rotulo, command=acao, bg=CARTAO, fg=TINTA, activebackground="#262626", activeforeground=TINTA,
                      relief="flat", bd=0, padx=14, pady=6, font=(texto, 10), cursor="hand2").pack(side="left", padx=(0, 8))
        raiz.protocol("WM_DELETE_WINDOW", self.fechar)
        self.atualizar()

    def abrir_registro(self) -> None:
        if self.c.registro.is_file():
            os.startfile(self.c.registro)
        else:
            messagebox.showinfo("Painel de Cortes", "Ainda não há registro: ligue o programa primeiro.")

    def alternar(self) -> None:
        if self.c.estado() == "ligado":
            self.c.parar()
        else:
            self.c.ligar(self.cortar.get(), self.bola.get())
        self.desenhar()

    def fechar(self) -> None:
        if self.c.estado() == "ligado":
            if not messagebox.askyesno("Painel de Cortes", "Fechar esta janela para o programa de cortes. Fechar mesmo assim?"):
                return
            self.c.parar()
        self.raiz.destroy()

    def atualizar(self) -> None:
        self.desenhar()
        self.raiz.after(2000, self.atualizar)

    def desenhar(self) -> None:
        est = self.c.estado()
        ligado = est == "ligado"
        nome, cor = {"ligado": ("Ligado", VERDE), "parado": ("Parado", TINTA), "fora": ("Ligado em outra janela", AMARELO)}[est]
        self.lbl_estado.config(text=nome, fg=cor)
        if est == "parado" and self.c.p is not None:  # caiu sozinho: o motivo está na última linha
            detalhe = f"O programa fechou sozinho. {self.c.ultima_linha()}"
        else:
            detalhe = {"ligado": self.c.ultima_linha() or "Abrindo…", "parado": "Nada está sendo cortado nem baixado por este programa.",
                       "fora": "Pare por lá para poder controlar por aqui."}[est]
        self.lbl_detalhe.config(text=detalhe)
        self.botao.config(text="Parar" if ligado else "Ligar", bg=VERMELHO if ligado else VERDE, activebackground=VERMELHO if ligado else VERDE,
                          fg="#111111", activeforeground="#111111", state="disabled" if est == "fora" else "normal")
        self.caixas[0].config(state="normal" if est == "parado" else "disabled")
        self.caixas[1].config(state="normal" if est == "parado" and self.cortar.get() else "disabled")
        self.lbl_leve.config(text="" if self.cortar.get() else "Só atualiza o hub com o que já está pronto. Quase não usa internet.")
        jogos = self.c.jogos()
        for i, (a, b) in enumerate(self.linhas):
            if i < len(jogos):
                e, clipes = jogos[i]
                txt, cor = situacao(e, clipes, est != "parado")
                a.config(text=e.get("confronto") or e.get("id", ""))
                b.config(text=txt, fg=cor)
                a.master.pack(fill="x", pady=(0, 6))
            else:
                a.master.pack_forget()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--dados", type=Path, default=RAIZ / "servidor_dados")
    a = ap.parse_args()
    if sys.platform == "win32":
        import ctypes

        ctypes.windll.shcore.SetProcessDpiAwareness(1)
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("sumula.painel")
    raiz = tk.Tk()
    Janela(raiz, Controle(a.dados))
    raiz.mainloop()


if __name__ == "__main__":
    main()
