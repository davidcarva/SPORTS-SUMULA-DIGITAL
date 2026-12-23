import { describe, expect, it } from "vitest";
import { desempenho, jogoDoHub, type LanceNoJogo } from "./desempenho";
import { fluxo, periodoAtual, porPeriodo, sets } from "./estatisticas";
import type { JogoHub } from "./hub";

let n = 0;
const l = (p: number, jogador: string, valor: number, extra: Partial<LanceNoJogo> = {}): LanceNoJogo => {
  n++;
  return { id: `l${n}`, t: n, p, time: jogador[0] as "A" | "B", jogador, tipo: "ponto", valor, ...extra };
};

describe("desempenho do jogador por período", () => {
  it("divide os pontos por quarto, com a fatia, os valores e o placar na hora", () => {
    const d = desempenho([l(1, "A7", 2), l(1, "B5", 3), l(3, "A7", 3), l(3, "A7", 3), l(3, "A7", 0, { tipo: "falta" }), l(4, "A9", 2)], "A7", "basquete", 4);
    expect(d.pontos).toBe(8);
    expect(d.periodos.map((x) => x.pontos)).toEqual([2, 0, 6, 0]);
    expect(d.periodos.map((x) => x.fatia)).toEqual([25, 0, 75, 0]);
    expect(d.periodos[2].por).toEqual({ 3: 2 });
    expect(d.periodos[2].faltas).toBe(1);
    expect(d.melhores).toEqual([3]);
    expect(d.momentos.map((m) => m.placar)).toEqual([{ A: 2, B: 0 }, { A: 5, B: 3 }, { A: 8, B: 3 }]);
  });
  it("no vôlei o placar recomeça a cada set, e o empate entre sets mostra os dois", () => {
    const d = desempenho([l(1, "A1", 1), l(1, "B1", 1), l(2, "B1", 1), l(2, "A1", 1)], "A1", "volei", 2);
    expect(d.melhores).toEqual([1, 2]);
    expect(d.momentos.map((m) => m.placar)).toEqual([{ A: 1, B: 0 }, { A: 1, B: 1 }]);
  });
  it("ordena pelo horário e abre coluna para a prorrogação", () => {
    const a = l(1, "A1", 2);
    const d = desempenho([l(5, "A1", 3), a], "A1", "basquete", 4);
    expect(d.periodos).toHaveLength(5);
    expect(d.momentos[0].id).toBe(a.id);
  });
  it("sem pontos não tem melhor período", () => {
    const d = desempenho([l(2, "A1", 0, { tipo: "lance" })], "A1", "futsal", 2);
    expect(d.melhores).toEqual([]);
    expect(d.periodos.map((x) => x.lances)).toEqual([0, 1]);
  });
});

describe("jogo do hub nos gráficos", () => {
  const lance = (id: string, t: number, p: number) => ({ id, t, p, oque: "Ponto", valor: 1, periodo: "", hora: "", v: null, o: null });
  const h = {
    id: "x", nome: "x", modalidade: "volei", inicio: 100, fim: 900, fuso: 0,
    times: { A: { nome: "A", sigla: "A", cor: "#000000" }, B: { nome: "B", sigla: "B", cor: "#ffffff" } },
    jogadores: [
      { id: "A1", time: "A", numero: "1", nome: "Ana", pontos: 2, lances: [lance("a", 200, 1), lance("b", 300, 1)] },
      { id: "sem-B", time: "B", numero: "", nome: "Erros do adversário", pontos: 2, lances: [lance("c", 250, 1), lance("d", 500, 2)] },
    ],
  } as unknown as JogoHub;
  it("dá os mesmos pontos por set, sets ganhos e placar final", () => {
    const j = jogoDoHub(h);
    expect(periodoAtual(j)).toBe(2);
    expect(porPeriodo(j).map((l) => [l.A, l.B])).toEqual([[2, 1], [0, 1]]);
    expect(sets(j)).toEqual({ A: 1, B: 1 });
    expect(fluxo(j).at(-1)).toMatchObject({ A: 2, B: 2 });
  });
});
