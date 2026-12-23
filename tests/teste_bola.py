"""Testa a versão que segue a bola sem precisar de placa de vídeo nem do detector.

  • trajetória e câmera com detecções inventadas: acha o saque, ignora luz parada, a bola fica na
    janela e a janela nunca sai do vídeo;
  • o vídeo gravado: 1080x1920, com som e sem faixa preta em nenhum quadro;
  • o servidor: roda em segundo plano, copia para o Drive, para quando chega um corte, continua
    depois, desiste após 3 falhas e não mexe em jogo antigo;
  • o hub: o lance ganha "b" só quando a versão existe.

    .venv\\Scripts\\python tests\\teste_bola.py
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import cv2
import numpy as np

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
os.environ["SUMULA_SEM_HUB"] = "1"

import cortar as corte  # noqa: E402
import formato_vertical as vertical  # noqa: E402
import hub  # noqa: E402
import seguir_bola as sb  # noqa: E402
import servidor  # noqa: E402

erros: list[str] = []


def conferir(ok: bool, texto: str) -> None:
    print(("  ok   " if ok else "  ERRO ") + texto)
    if not ok:
        erros.append(texto)


def jogada(fps: float = 30.0, dur: float = 20.0) -> dict:
    """Bola na mão do sacador (canto direito) até 9 s; de 9 a 13 s cruza a quadra três vezes; depois some.
    Sempre há uma luz laranja parada no alto, com confiança maior que a da bola."""
    n = int(fps * dur)
    d = {"fps": fps, "n": n, "L": 1920, "A": 1080, "t": list(range(n)), "b": [], "m": [], "p": []}
    for i in range(n):
        t = i / fps
        bolas = [(300.0, 90.0, 20.0, .9, 1.0)]
        if t < 9:
            bolas.append((1850 + 10 * np.sin(t), 600 + 60 * np.sin(t * 2), 24.0, .5, .9))
        elif t < 13:
            fase = (t - 9) % 2 / 2 if int((t - 9) // 2) % 2 == 0 else 1 - (t - 9) % 2 / 2
            bolas.append((1850 - 1800 * fase, 480 - 250 * np.sin(np.pi * fase), 24.0, .5, .9))
        d["b"].append(bolas)
        d["m"].append([])
        d["p"].append([(700, 500, 760, 700), (1000, 500, 1060, 700), (1200, 500, 1260, 700)])
    return d


def testar_camera() -> None:
    print("[1] trajetória e câmera")
    d = jogada()
    ts, xy = sb.trajetoria(d)
    conferir(len(ts) > 300 and not (np.abs(xy[:, 0] - 300) + np.abs(xy[:, 1] - 90) < 5).any(), "segue a bola, não a luz parada")
    saque, fim = sb.rali(d, ts, xy, 18.0)
    conferir(8 <= saque <= 9.7 and 12.5 <= fim <= 14.1, f"saque e fim do rali ({saque:.1f} a {fim:.1f} s; o certo é 9 a 13)")
    esq = sb.caminho_da_camera(d, ts, xy[:, 0], saque, fim)
    conferir(len(esq) == d["n"] and esq.min() >= 0 and esq.max() <= 1920 - 607.5, "a janela nunca sai do vídeo")
    e = np.interp(ts, np.arange(d["n"]) / d["fps"], esq)
    dentro = ((xy[:, 0] >= e) & (xy[:, 0] <= e + 607.5)).mean()
    # A bola daqui vira de lado num instante, sem desacelerar: pior que um rali de verdade (97% a 99%).
    conferir(dentro > .9, f"a bola fica na janela ({dentro:.0%})")
    conferir(abs(esq[-1] + 303.75 - 1030) < 60, "depois do ponto, volta para o grupo")
    rolando = {**d, "b": [[(100 + i * 3.0, 690.0, 24.0, .5, .9)] for i in d["t"]]}
    conferir(sb.rali(rolando, *sb.trajetoria(rolando), 18.0) is None, "bola que só rola no chão não vira clipe")
    vazio = {**d, "b": [[] for _ in d["t"]]}
    conferir(len(sb.trajetoria(vazio)[0]) == 0, "clipe sem bola não derruba o programa")


def testar_video(tmp: Path) -> None:
    print("[2] vídeo gravado")
    fonte, saida = tmp / "fonte.mp4", tmp / "Bola" / "fonte.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=white:s=1920x1080:r=30:d=4",
                    "-f", "lavfi", "-i", "sine=d=4", "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", str(fonte)], check=True)
    d = {"fps": 30.0, "n": 120, "L": 1920, "A": 1080}
    esq = np.linspace(0, 1920 - 607.5, 120)  # de uma borda à outra
    tarja = vertical.Tarja(entra=2.0, cor="#1D4ED8", lance="PONTO", nome="Teste", time="Time A", periodo="SET 1", placar="A 1 x 0 B", jogo="A x B")
    com = tmp / "Bola" / "com_legenda.mp4"
    erro = sb.renderizar(fonte, com, d, esq, 1.0, tarja, {**vertical.PADRAO, "legenda": True})
    cap = cv2.VideoCapture(str(com))
    cap.set(cv2.CAP_PROP_POS_FRAMES, 80)
    conferir(not erro and cap.read()[1].min() < 100, f"com a legenda ligada, a tarja aparece {erro}")
    erro = sb.renderizar(fonte, saida, d, esq, 1.0, tarja, vertical.PADRAO)
    conferir(not erro and saida.is_file(), f"gravou {erro}")
    info = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(saida)],
                                     capture_output=True, text=True, check=True).stdout)
    v = next(s for s in info["streams"] if s["codec_type"] == "video")
    conferir((v["width"], v["height"]) == (1080, 1920) and any(s["codec_type"] == "audio" for s in info["streams"]), "1080x1920 com som")
    conferir(abs(float(info["format"]["duration"]) - 3) < .15, "começa no ponto pedido (3 s de 4)")
    cap, menor = cv2.VideoCapture(str(saida)), 255
    while (q := cap.read())[0]:
        menor = min(menor, q[1].min())
    conferir(menor > 200, f"sem legenda e sem faixa preta nas bordas (ponto mais escuro: {menor})")
    conferir(not list(saida.parent.glob("*.parcial")), "não deixa arquivo pela metade")


FALSO = '''import sys, time, pathlib
c = pathlib.Path(sys.argv[1]); modo = (c.parent / "modo.txt").read_text()
if modo == "falha": sys.exit(1)
(c / "Bola").mkdir(exist_ok=True)
for n in ("001_a.mp4", "002_b.mp4"):
    if not (c / "Bola" / n).is_file(): (c / "Bola" / n).write_bytes(b"video " + n.encode())
    if modo == "lento": time.sleep(60)
'''


def testar_servidor(tmp: Path) -> None:
    print("[3] fila em segundo plano")
    script = tmp / "falso.py"
    script.write_text(FALSO, encoding="utf-8")
    servidor.PYTHON_BOLA, servidor.SCRIPT_BOLA = Path(sys.executable), script
    os.environ.pop("SUMULA_SEM_BOLA", None)
    drive = tmp / "drive"
    s = servidor.Servico(argparse.Namespace(dados=tmp / "dados", videos=drive, entrega=None, endereco="", intervalo=1, estavel=1))

    def jogo(id_jogo: str, modo: str, **campos) -> tuple[Path, Path]:
        pasta, cortes = s.banco.dir(id_jogo), drive / "Jogos" / id_jogo / "Cortes"
        (pasta / "clipes").mkdir(parents=True)
        cortes.mkdir(parents=True)
        (pasta / "clipes" / "clipes.json").write_text("[]", encoding="utf-8")
        (pasta / "modo.txt").write_text(modo)
        s.banco.gravar({"id": id_jogo, "confronto": id_jogo, "estado": "pronto", "entregue": str(cortes), **campos})
        return pasta, cortes

    def rodar(condicao, limite: float = 20) -> bool:
        fim = time.time() + limite
        while time.time() < fim:
            s.cuidar_da_bola()
            if condicao():
                return True
            time.sleep(.2)
        return False

    antigo, _ = jogo("antigo", "normal")
    _, cortes = jogo("novo", "normal", bola="fazer")
    conferir(rodar(lambda: s.banco.ler("novo")["bola"] == "feito"), "jogo novo fica feito")
    conferir(sorted(p.name for p in (cortes / "Bola").glob("*")) == ["001_a.mp4", "002_b.mp4"], "clipes copiados para o Drive")
    conferir(not (antigo / "clipes" / "Bola").exists() and "bola" not in s.banco.ler("antigo"), "jogo antigo não é refeito sozinho")

    lento, cortes = jogo("lento", "lento", bola="fazer")
    conferir(rodar(lambda: (cortes / "Bola" / "001_a.mp4").is_file()), "cada clipe vai para o Drive assim que sai")
    p = s.bola["p"]
    s.parar_bola()
    conferir(p.poll() is not None and s.bola is None and s.banco.ler("lento")["bola"] == "fazer", "para quando chega um corte")
    (lento / "clipes").rename(lento / "outra")  # o corte troca esta pasta: nada pode estar segurando
    (lento / "outra").rename(lento / "clipes")
    (lento / "modo.txt").write_text("normal")
    conferir(rodar(lambda: s.banco.ler("lento")["bola"] == "feito") and (cortes / "Bola" / "002_b.mp4").is_file(), "continua de onde parou")

    jogo("ruim", "falha", bola="fazer")
    conferir(rodar(lambda: s.banco.ler("ruim")["bola"] == "erro") and s.banco.ler("ruim")["bola_falhas"] == 3, "desiste depois de 3 falhas")


def testar_hub(tmp: Path) -> None:
    print("[4] documento do hub")
    time_ = lambda n: {"nome": n, "sigla": n[:3], "cor": "#1D4ED8", "jogadores": [{"id": f"j{n}", "numero": "1", "nome": "Ana"}]}
    dados = {"formato": "sumula-highlights/2", "jogo": {"id": "abc123", "modalidade": "volei", "fuso_minutos": 0, "criado_em": 0},
             "times": {"A": time_("A"), "B": time_("B")},
             "eventos": [{"id": f"e{i}", "tipo": "ponto", "t": i * 1000, "time": "A", "jogador": "jA", "valor": 1, "periodo": 1}
                         for i in (1, 2)]}
    arq = tmp / "sumula.json"
    arq.write_text(json.dumps(dados), encoding="utf-8")
    sumula = corte.Sumula.ler(arq)
    clipes = [{"evento": f"e{i}", "arquivo": f"Câmera 1/00{i}_a.mp4", "vertical": f"Câmera 1/Vertical/00{i}_a.mp4", "camera": 1} for i in (1, 2)]
    ids = {"Câmera 1/001_a.mp4": "o1", "Câmera 1/Vertical/001_a.mp4": "v1", "Câmera 1/Bola/001_a.mp4": "b1", "Câmera 1/002_a.mp4": "o2"}
    doc = hub.montar_documento(sumula, "pronto", clipes, ids)
    conferir(len(doc["sumula"]["eventos"]) == len(sumula.eventos()) and doc["sumula"]["times"] == sumula.dados["times"],
             "a súmula inteira vai junto, para os atletas")
    lances = [x for j in hub.montar_documento(sumula, "pronto", clipes, ids)["jogadores"] for x in j["lances"]]
    conferir(lances[0].get("b") == "b1" and "b" not in lances[1], "o lance ganha a versão só quando ela existe")


def main() -> None:
    corte.exigir_ffmpeg()
    testar_camera()
    with tempfile.TemporaryDirectory(prefix="bola_") as t:
        testar_video(Path(t))
        testar_servidor(Path(t))
        testar_hub(Path(t))
    print("\nTUDO CERTO" if not erros else f"\n{len(erros)} ERRO(S)")
    sys.exit(bool(erros))


if __name__ == "__main__":
    main()
