#!/usr/bin/env python3
"""Testa o Painel de Cortes com um programa de mentira: liga, para (com os filhos), retoma e mostra.

    .venv\\Scripts\\python tests\\teste_painel.py
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
import tkinter as tk
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import painel  # noqa: E402

PORTA = 8791
FALSO = '''import http.server, os, subprocess, sys, pathlib
f = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])
pathlib.Path(sys.argv[1]).write_text(f"{f.pid} {os.environ.get('SUMULA_SEM_CORTE')} {os.environ.get('SUMULA_SEM_BOLA')}")
print("Vigiando a pasta", flush=True)
http.server.HTTPServer(("127.0.0.1", int(sys.argv[2])), http.server.BaseHTTPRequestHandler).serve_forever()
'''
erros = 0


def conferir(ok: bool, texto: str) -> None:
    global erros
    erros += not ok
    print(f"  {'ok  ' if ok else 'ERRO'} {texto}")


def esperar(cond, s: float = 10) -> bool:
    fim = time.time() + s
    while time.time() < fim:
        if cond():
            return True
        time.sleep(.1)
    return False


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="painel_", ignore_cleanup_errors=True) as t:
        tmp = Path(t)
        for i, (estado, extra) in enumerate((("cortando", {"feitos": 3, "total": 54}), ("pronto", {"clipes": 26, "bola": "fazer"}),
                                             ("erro", {"mensagem": "sem QR"}), ("aguardando_video", {}))):
            p = tmp / "jogos" / f"j{i}"
            p.mkdir(parents=True)
            (p / "sumula.json").write_text("{}")
            (p / "estado.json").write_text(json.dumps({"id": f"j{i}", "confronto": f"Jogo {i}", "estado": estado, **extra}), encoding="utf-8")
        falso, marca = tmp / "falso.py", tmp / "marca.txt"
        falso.write_text(FALSO)
        cmd = [sys.executable, str(falso), str(marca), str(PORTA)]
        c = painel.Controle(tmp, PORTA, cmd)
        conferir(c.estado() == "parado", "começa parado, sem ligar nada sozinho")
        raiz = tk.Tk()
        j = painel.Janela(raiz, c)
        j.cortar.set(False)
        j.alternar()
        conferir(esperar(lambda: painel.porta_ocupada(PORTA) and marca.is_file()) and c.estado() == "ligado", "o botão liga")
        filho, sem_corte, sem_bola = marca.read_text().split()
        conferir(sem_corte == "1" and sem_bola == "1", "com Cortar desmarcado, não corta nem faz a que segue a bola")
        j.desenhar()
        raiz.update()
        conferir(j.botao["text"] == "Parar" and "Vigiando" in j.lbl_detalhe["text"], "mostra o que o programa está fazendo")
        conferir("3 de 54" in " ".join(b["text"] for _, b in j.linhas), "mostra o andamento do corte")

        outro = painel.Controle(tmp, PORTA, cmd)
        conferir(outro.estado() == "ligado", "painel aberto de novo reconhece o programa que ficou rodando")
        outro.parar()
        conferir(esperar(lambda: not painel.porta_ocupada(PORTA)), "e consegue parar")
        conferir(not painel.Controle._e_python(int(filho)), "parar encerra também o corte em andamento")
        conferir(c.opcoes()["cortar"] is False, "lembra das opções")

        alheio = subprocess.Popen(cmd)
        esperar(lambda: painel.porta_ocupada(PORTA))
        novo = painel.Controle(tmp, PORTA, cmd)
        conferir(novo.estado() == "fora", "programa aberto pelo terminal aparece como de outra janela")
        subprocess.run(["taskkill", "/PID", str(alheio.pid), "/T", "/F"], capture_output=True)
        raiz.destroy()
    print("\nTUDO CERTO" if not erros else f"\n{erros} ERRO(S)")
    sys.exit(bool(erros))


if __name__ == "__main__":
    main()
