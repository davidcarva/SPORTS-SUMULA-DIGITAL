#!/usr/bin/env python3
"""Versão vertical (9:16) de cada clipe em que a câmera acompanha a bola.

    .venv-bola\\Scripts\\python seguir_bola.py <pasta dos clipes> --sumula sumula.json

Trabalha em cima dos clipes que o cortar.py já fez: para "Câmera 1/006_x.mp4" gera
"Câmera 1/Bola/006_x.mp4". Clipe que já tem a versão pronta é pulado, então dá para interromper e
continuar depois. O servidor.py roda isto sozinho, em segundo plano, quando os cortes terminam.

1. Acha a bola quadro a quadro, de dois jeitos: o detector YOLO e, com a câmera parada, uma mancha
   laranja/amarela que se move contra o fundo (pega a bola borrada do saque, que o YOLO perde).
2. Escolhe a sequência de detecções que se move como uma bola só; luz e bola parada ficam de fora.
3. Uma janela 9:16 da altura toda do vídeo desliza atrás dela, suave e sem nunca passar da borda.
4. No vôlei, o clipe começa pouco antes do saque; depois do ponto, a câmera volta para o grupo.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import cv2
import numpy as np

import cortar as corte
import formato_vertical as vertical

RAIZ = Path(__file__).resolve().parent
MODELO = RAIZ / ".venv-bola" / "yolo11x.pt"  # baixado sozinho na primeira vez
PESSOA, BOLA = 0, 32        # classes do COCO
ALTURA_MINIMA = 600         # vídeo menor que isso (reenviado por WhatsApp) fica borrado na vertical
MINIMO_DETECCOES = 12       # menos que isso, não dá para dizer que achou a bola
ANTES_DO_SAQUE = 2.5        # s de folga antes de a bola entrar em jogo
SUMIDA_NO_RALI = 6.0        # s que a bola pode ficar baixa ou sem ser vista sem que o rali tenha acabado
ATE_CAIR = 1.0              # s entre a bola passar por cima das cabeças pela última vez e o ponto
TARJA_Y = 360               # a tarja vai no alto: embaixo cobriria os jogadores


# ---------------------------------------------------------------- detecção

class Detector:
    def __init__(self):
        import torch
        from ultralytics import YOLO
        from ultralytics.utils import LOGGER

        if not torch.cuda.is_available():
            corte.falhar("a versão que segue a bola precisa de uma placa NVIDIA neste PC.")
        LOGGER.setLevel("ERROR")
        self.yolo = YOLO(str(MODELO))
        self.fila = ThreadPoolExecutor(4)

    def ler(self, video: Path) -> dict:
        """Bola e pessoas em ~30 quadros por segundo, em pixels de um vídeo de 1080 de altura."""
        cap = cv2.VideoCapture(str(video))
        fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
        passo = 2 if fps > 40 else 1
        fundo = self._fundo(video)
        d = {"fps": fps, "t": [], "b": [], "p": [], "n": 0, "L": 0, "A": 0}
        lote: list[np.ndarray] = []
        manchas = []

        def rodar():
            for r in self.yolo.predict(lote, imgsz=1920, conf=0.05, classes=[PESSOA, BOLA], half=True, device=0, verbose=False):
                k = 1080 / r.orig_shape[0]
                bolas, pessoas = [], []
                for caixa, conf, classe in zip((r.boxes.xyxy * k).tolist(), r.boxes.conf.tolist(), r.boxes.cls.tolist()):
                    x1, y1, x2, y2 = caixa
                    if int(classe) == PESSOA:
                        if conf > .3:
                            pessoas.append(caixa)
                    else:
                        bolas.append(((x1 + x2) / 2, (y1 + y2) / 2, max(x2 - x1, y2 - y1), conf, r.orig_img, k))
                d["b"].append([(x, y, t, c, laranja(img, x / k, y / k, t / k)) for x, y, t, c, img, k in bolas])
                d["p"].append(pessoas)
            lote.clear()

        i = 0
        while cap.grab():
            if i % passo == 0:
                ok, q = cap.retrieve()
                if not ok:
                    break
                d["A"], d["L"] = q.shape[:2]
                d["t"].append(i)
                lote.append(q)
                manchas.append(self.fila.submit(manchas_laranja, q, fundo) if fundo is not None else None)
                if len(lote) == 8:
                    rodar()
            i += 1
        if lote:
            rodar()
        d["n"] = i
        d["m"] = [m.result() if m else [] for m in manchas]
        return d

    @staticmethod
    def _fundo(video: Path) -> np.ndarray | None:
        """A cena sem o que se move, ou None se a câmera não estava parada (na mão, girando)."""
        cap = cv2.VideoCapture(str(video))
        n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        amostras = []
        for i in range(n):
            if not cap.grab():
                break
            if i % max(1, n // 25) == 0:
                amostras.append(cap.retrieve()[1])
        if len(amostras) < 8:
            return None
        fundo = np.median(np.stack(amostras), axis=0).astype(np.uint8)
        mudou = [float((cv2.absdiff(a, fundo).max(axis=2) > 38).mean()) for a in amostras]
        return None if np.median(mudou) > .2 else fundo


def duracao(video: Path) -> float:
    cap = cv2.VideoCapture(str(video))
    return cap.get(cv2.CAP_PROP_FRAME_COUNT) / (cap.get(cv2.CAP_PROP_FPS) or 30.0)


def laranja(img: np.ndarray, x: float, y: float, tam: float) -> float:
    """Quanto da caixa é da cor de uma bola de vôlei ou de basquete."""
    r = max(2, int(tam / 2))
    p = img[max(0, int(y) - r):int(y) + r + 1, max(0, int(x) - r):int(x) + r + 1]
    if not p.size:
        return 0.0
    return float((cv2.inRange(cv2.cvtColor(p, cv2.COLOR_BGR2HSV), (6, 91, 91), (34, 255, 255)) > 0).mean())


def manchas_laranja(q: np.ndarray, fundo: np.ndarray) -> list[tuple]:
    k = 1080 / q.shape[0]
    m = (cv2.inRange(cv2.cvtColor(q, cv2.COLOR_BGR2HSV), (11, 105, 95), (33, 255, 255))
         & cv2.inRange(cv2.absdiff(q, fundo).max(axis=2), 38, 255))
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8), iterations=2)
    n, _, est, centros = cv2.connectedComponentsWithStats(m)
    achadas = []
    for i in range(1, n):
        _, _, w, h, area = est[i]
        lado = max(w, h) * k
        if 45 <= area * k * k <= 1500 and lado <= 62 and area / (w * h) > .42 and max(w, h) / min(w, h) < 3.2:
            achadas.append((centros[i][0] * k, centros[i][1] * k, lado, .4, 1.0))
    return achadas


# ---------------------------------------------------------------- trajetória

def trajetoria(d: dict) -> tuple[np.ndarray, np.ndarray]:
    """(tempos em s, posições x,y) da bola: a sequência de detecções mais convincente do clipe."""
    n = len(d["t"])
    celula = lambda b: (int(b[0] // 14), int(b[1] // 14))
    vistas = Counter(c for i in range(n) for c in {celula(b) for b in [*d["b"][i], *d["m"][i]]})

    def parada(b) -> bool:  # luz, placa, bola encostada na grade: sempre no mesmo lugar
        x, y = celula(b)
        return sum(vistas[(x + i, y + j)] for i in (-1, 0, 1) for j in (-1, 0, 1)) > .2 * n

    def em_pessoa(b, pessoas) -> bool:  # pele, camisa e tênis também são laranja
        return any(p[0] - 12 < b[0] < p[2] + 12 and p[1] - 4 < b[1] < p[3] + 12 for p in pessoas)

    cand = []
    for i in range(n):
        t = d["t"][i] / d["fps"] * 60  # em 1/60 s
        cand += [(t, *b) for b in d["b"][i] if b[2] < 70 and (b[3] > .25 or b[4] > .3) and not parada(b)]
        cand += [(t, *b) for b in d["m"][i] if not parada(b) and not em_pessoa(b, d["p"][i])]
    vazio = np.zeros(0), np.zeros((0, 2))
    if not cand:
        return vazio
    a = np.array(cand)
    valor = np.minimum(a[:, 4], .6) + .5 * a[:, 5]
    total, antes = valor.copy(), np.full(len(a), -1)
    for k in range(1, len(a)):
        j = np.arange(np.searchsorted(a[:, 0], a[k, 0] - 90), np.searchsorted(a[:, 0], a[k, 0]))
        if not len(j):
            continue
        dt = a[k, 0] - a[j, 0]
        dist = np.hypot(a[k, 1] - a[j, 1], a[k, 2] - a[j, 2])
        nota = total[j] - .02 * (dt - 1) - .004 * dist
        nota[dist / dt > 45] = -1e9  # mais rápido que qualquer saque: é outra coisa
        m = int(np.argmax(nota))
        if nota[m] > 0:
            total[k] += nota[m]
            antes[k] = j[m]
    k, seq = int(np.argmax(total)), []
    while k >= 0:
        seq.append(k)
        k = antes[k]
    seq = np.array(seq[::-1])
    # Trecho curto e isolado, ou que não sai do lugar, não é a bola em jogo.
    fica = []
    for g in np.split(seq, np.flatnonzero(np.diff(a[seq, 0]) > 20) + 1):
        if len(g) >= 4 and np.ptp(a[g, 1:3], axis=0).max() > 25:
            fica += list(g)
    return (a[fica, 0] / 60, a[fica, 1:3]) if fica else vazio


def rali(d: dict, ts: np.ndarray, xy: np.ndarray, toque: float) -> tuple[float, float] | None:
    """Vôlei: (saque, fim) do último período, antes de o mesário anotar, em que a bola voa por cima das
    cabeças. Antes dele ela está na mão de quem vai sacar; depois, no chão ou voltando para o saque.
    None se ela nunca voou: só foi vista rolando ou na mão de alguém, e segui-la mostraria outra coisa."""
    pessoas = np.array([p for ps in d["p"] for p in ps])
    if not len(pessoas):
        return None
    altura = np.median(pessoas[:, 3] - pessoas[:, 1])
    alto = ts[(xy[:, 1] < np.median(pessoas[:, 1]) - .5 * altura) & (ts <= toque)]
    # Uma detecção solta não vale: tem de haver outras duas em volta.
    alto = np.array([a for a in alto if (np.abs(alto - a) < .5).sum() >= 3])
    if not len(alto):
        return None
    pausas = np.flatnonzero(np.diff(alto) > SUMIDA_NO_RALI)
    saque = alto[pausas[-1] + 1] if len(pausas) else alto[0]
    return float(saque), float(min(toque, alto[-1] + ATE_CAIR))


# ---------------------------------------------------------------- câmera

def suave(x: np.ndarray, sigma: float) -> np.ndarray:
    r = max(1, int(3 * sigma))
    g = np.exp(-.5 * (np.arange(-r, r + 1) / sigma) ** 2)
    return np.convolve(np.pad(x, r, mode="edge"), g / g.sum(), "valid")


def caminho_da_camera(d: dict, ts: np.ndarray, xs: np.ndarray, saque: float, solta: float) -> np.ndarray:
    """O x (em pixels do vídeo) da borda esquerda da janela em cada quadro, sempre dentro do vídeo."""
    fps, k = d["fps"], d["A"] / 1080
    largura = d["L"] / k
    janela = 1080 * vertical.LARGURA / vertical.ALTURA
    t = np.arange(d["n"]) / fps
    usa = ts <= max(solta, ts[0])
    ts, xs = ts[usa], xs[usa]
    bola = np.interp(t, ts, xs)
    longe = np.abs(t[:, None] - ts[None]).min(axis=1)  # s até a detecção mais próxima
    peso = np.clip(longe - .7, 0, 1)                   # bola sumida: volta aos poucos para o grupo
    peso[t < saque] = 0                                # antes do saque, espera junto de quem vai sacar
    grupo = np.array([np.median([(p[0] + p[2]) / 2 for p in ps]) if ps else largura / 2 for ps in d["p"]])
    grupo = suave(np.interp(t, np.array(d["t"]) / fps, grupo), fps)
    alvo = np.clip(bola * (1 - peso) + grupo * peso, janela / 2, largura - janela / 2)
    c = suave(alvo, fps * .55)
    for _ in range(30):  # puxa só onde a bola escaparia da janela
        falta = alvo - c
        fora = np.sign(falta) * np.maximum(np.abs(falta) - janela * .36, 0)
        if np.abs(fora).max() < 1:
            break
        c = c + suave(fora, fps * .3) * 1.4
    c = np.clip(suave(c, fps * .15), janela / 2, largura - janela / 2)
    return np.clip((c - janela / 2) * k, 0, d["L"] - janela * k)


def renderizar(video: Path, saida: Path, d: dict, esq: np.ndarray, comeca: float, tarja: vertical.Tarja, cfg: dict) -> str:
    """Grava o vertical a partir de `comeca` (s). Devolve o erro, ou "" se deu certo."""
    saida.parent.mkdir(parents=True, exist_ok=True)
    z, q0 = vertical.ALTURA / d["A"], int(round(comeca * d["fps"]))
    cap = cv2.VideoCapture(str(video))
    with tempfile.TemporaryDirectory(prefix="bola_") as tmp:
        filtro = "null"
        if cfg["legenda"]:
            ass = vertical.montar_ass(tarja, d["n"] / d["fps"] - comeca, cfg["fonte"], TARJA_Y)
            Path(tmp, "tarja.ass").write_text(ass, encoding="utf-8-sig")
            filtro = vertical._filtro_texto()
        with open(Path(tmp, "erro.txt"), "w+b") as erro:
            p = subprocess.Popen(
                ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24",
                 "-s", f"{vertical.LARGURA}x{vertical.ALTURA}", "-r", f"{d['fps']:.6f}", "-i", "-",
                 "-ss", f"{q0 / d['fps']:.3f}", "-i", str(video.resolve()),
                 "-filter_complex", f"[0:v]{filtro}[v]", "-map", "[v]", "-map", "1:a:0?",
                 "-c:v", "libx264", "-preset", str(cfg["preset"]), "-crf", str(cfg["crf"]), "-pix_fmt", "yuv420p",
                 "-c:a", "aac", "-b:a", "160k", "-shortest", "-movflags", "+faststart", "-f", "mp4", "pronto.mp4"],
                stdin=subprocess.PIPE, stderr=erro, cwd=tmp, **vertical._sem_janela())
            try:
                for i in range(d["n"]):
                    if not cap.grab():
                        break
                    if i < q0:
                        continue
                    # Recorte com fração de pixel: a câmera lenta não treme.
                    m = np.float32([[z, 0, -esq[i] * z], [0, z, 0]])
                    quadro = cv2.warpAffine(cap.retrieve()[1], m, (vertical.LARGURA, vertical.ALTURA),
                                            flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
                    p.stdin.write(quadro.tobytes())
                p.stdin.close()
            except OSError:
                pass  # o ffmpeg caiu: o motivo está no erro
            codigo = p.wait()
            erro.seek(0)
            texto = erro.read().decode("utf-8", "replace").strip()
        if codigo:
            return texto[-300:] or "o ffmpeg falhou"
        # Só aparece na pasta inteiro: o servidor copia para o Drive o que achar com .mp4.
        parcial = saida.with_suffix(".parcial")
        shutil.copyfile(Path(tmp, "pronto.mp4"), parcial)
        os.replace(parcial, saida)
    return ""


# ---------------------------------------------------------------- principal

def fazer(det: Detector, video: Path, saida: Path, tarja: vertical.Tarja, volei: bool, cfg: dict) -> str:
    """Um clipe. Devolve uma frase com o que fez (começa com "ok" se gravou)."""
    largura, altura = vertical.tamanho_video(video)
    if min(largura, altura) < ALTURA_MINIMA:
        return f"pulei: vídeo pequeno ({largura}x{altura}), ficaria borrado"
    d = det.ler(video)
    if d["L"] * 16 <= d["A"] * 9 * 1.15:
        return "pulei: o vídeo já é vertical"
    ts, xy = trajetoria(d)
    if (ts <= tarja.entra).sum() < MINIMO_DETECCOES:
        return "pulei: não achei a bola neste clipe"
    dur = d["n"] / d["fps"]
    jogada = rali(d, ts, xy, tarja.entra) if volei else (0.0, min(dur, tarja.entra + 1))
    if not jogada:
        return "pulei: não vi a bola em jogo neste clipe"
    saque, fim = jogada
    # Só o vôlei tem um saque que diz onde a jogada começa; nos outros o clipe fica inteiro.
    comeca = max(0.0, saque - ANTES_DO_SAQUE)
    comeca = 0.0 if comeca < 1.5 else min(comeca, max(0.0, tarja.entra - 4))
    esq = caminho_da_camera(d, ts, xy[:, 0], saque, fim)
    tarja.entra -= comeca
    erro = renderizar(video, saida, d, esq, comeca, tarja, cfg)
    if erro:
        return f"falhou: {erro}"
    jogando = ts <= fim
    k = d["A"] / 1080
    e = np.interp(ts[jogando], np.arange(d["n"]) / d["fps"], esq) / k
    dentro = ((xy[jogando, 0] >= e) & (xy[jogando, 0] <= e + 607.5)).mean()
    return f"ok, {dur - comeca:.0f} s, jogada de {saque:.1f} a {fim:.1f} s, bola na janela em {dentro:.0%}"


def main() -> None:
    ap = argparse.ArgumentParser(description="Gera a versão vertical que segue a bola para os clipes de um jogo.")
    ap.add_argument("clipes", type=Path, help="pasta com o clipes.json do cortar.py")
    ap.add_argument("--sumula", type=Path, required=True)
    ap.add_argument("--so", nargs="*", help="só os clipes cujo nome começa assim (ex.: 006 018)")
    a = ap.parse_args()
    for fluxo in (sys.stdout, sys.stderr):
        fluxo.reconfigure(encoding="utf-8", errors="replace")
    corte.exigir_ffmpeg()
    sumula = corte.Sumula.ler(a.sumula)
    volei = sumula.dados["jogo"].get("modalidade") == "volei"
    eventos = {e["id"]: e for e in sumula.eventos(corte.TIPOS_COM_CLIPE)}
    placares, cfg = sumula.placares(), vertical.ler_config()
    lista = json.loads((a.clipes / "clipes.json").read_text(encoding="utf-8"))
    fazer_estes = [c for c in lista if c["evento"] in eventos and (a.clipes / c["arquivo"]).is_file()
                   and not (a.clipes / corte.caminho_bola(c["arquivo"])).is_file()
                   and (not a.so or Path(c["arquivo"]).name.startswith(tuple(a.so)))]
    if not fazer_estes:
        print("Nada a fazer: todos os clipes já têm a versão que segue a bola.")
        return
    det, falhas = Detector(), 0
    for i, c in enumerate(fazer_estes, 1):
        t0 = time.time()
        try:
            entra = c.get("entra")
            if entra is None:  # clipe cortado antes desta versão: era 18 s + 5 s, e antes disso 12 s + 3 s
                dur = duracao(a.clipes / c["arquivo"])
                entra = max(1.0, dur - (5 if dur > 18 else 3))
            tarja = sumula.tarja(eventos[c["evento"]], float(entra), placares)
            r = fazer(det, a.clipes / c["arquivo"], a.clipes / corte.caminho_bola(c["arquivo"]), tarja, volei, cfg)
        except (cv2.error, ValueError, OSError, RuntimeError) as falha:  # um clipe ruim não para os outros
            r = f"falhou: {str(falha).splitlines()[0][:300] if str(falha) else type(falha).__name__}"
        falhas += r.startswith("falhou")
        print(f"[{i}/{len(fazer_estes)}] {c['arquivo']}: {r} ({time.time() - t0:.0f} s)", flush=True)
    if falhas == len(fazer_estes):  # nenhum saiu: o problema é do programa ou do PC, não dos clipes
        sys.exit(1)


if __name__ == "__main__":
    main()
