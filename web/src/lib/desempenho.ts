import { ativos, periodoAtual } from "./estatisticas";
import type { JogoHub } from "./hub";
import { REGRAS, type Modalidade } from "./regras";
import { type Evento, FORMATO, type Jogo, type TimeId } from "./tipos";

/**
 * Como o jogador foi ao longo da partida: quanto fez em cada quarto (tempo, set) e em que momento.
 * Serve ao app do mesário (com a súmula inteira) e ao hub (com o resumo que o PC publica).
 */
export interface LanceNoJogo {
  id: string;
  t: number;
  p: number;
  time: TimeId;
  jogador: string | null;
  tipo: "ponto" | "lance" | "falta";
  valor: number;
}

export interface PeriodoDoJogador {
  p: number;
  pontos: number;
  /** Quanto dos pontos dele saiu neste período, de 0 a 100. */
  fatia: number;
  /** Quantas vezes fez cada valor: { 3: 2, 2: 1 }. */
  por: Record<number, number>;
  lances: number;
  faltas: number;
}

export interface Desempenho {
  pontos: number;
  periodos: PeriodoDoJogador[];
  /** Período(s) em que mais pontuou; mais de um quando empata. Vazio sem pontos. */
  melhores: number[];
  /** Os pontos dele, em ordem, com o placar logo depois (no vôlei, o do set). */
  momentos: (LanceNoJogo & { placar: Record<TimeId, number> })[];
}

export function desempenho(lances: LanceNoJogo[], jogador: string, modalidade: Modalidade, totalPeriodos: number): Desempenho {
  const total = Math.max(totalPeriodos, ...lances.map((l) => l.p), 1);
  const periodos: PeriodoDoJogador[] = Array.from({ length: total }, (_, i) => ({ p: i + 1, pontos: 0, fatia: 0, por: {}, lances: 0, faltas: 0 }));
  const momentos: Desempenho["momentos"] = [];
  const placar = { A: 0, B: 0 };
  let periodo = 0;
  for (const l of [...lances].sort((a, b) => a.t - b.t)) {
    if (REGRAS[modalidade].porSets && l.p !== periodo) placar.A = placar.B = 0;
    periodo = l.p;
    if (l.tipo === "ponto") placar[l.time] += l.valor;
    if (l.jogador !== jogador) continue;
    const linha = periodos[l.p - 1];
    if (l.tipo === "falta") linha.faltas++;
    else if (l.tipo === "lance") linha.lances++;
    else {
      linha.pontos += l.valor;
      linha.por[l.valor] = (linha.por[l.valor] ?? 0) + 1;
      momentos.push({ ...l, placar: { ...placar } });
    }
  }
  const pontos = periodos.reduce((a, x) => a + x.pontos, 0);
  for (const x of periodos) x.fatia = pontos ? Math.round((x.pontos / pontos) * 100) : 0;
  const max = Math.max(...periodos.map((x) => x.pontos));
  return { pontos, periodos, melhores: max ? periodos.filter((x) => x.pontos === max).map((x) => x.p) : [], momentos };
}

/** No vôlei só aparecem os sets jogados; nos outros, os períodos do regulamento também contam zerados. */
const minimo = (m: Modalidade, jogados: number) => (REGRAS[m].porSets ? jogados : Math.max(REGRAS[m].periodos, jogados));

export function desempenhoNaSumula(jogo: Jogo, jogador: string): Desempenho {
  const lances = ativos(jogo)
    .filter((e) => e.time && (e.tipo === "ponto" || e.tipo === "lance" || e.tipo === "falta"))
    .map((e) => ({ id: e.id, t: e.t, p: e.periodo, time: e.time as TimeId, jogador: e.jogador, tipo: e.tipo as LanceNoJogo["tipo"], valor: e.valor }));
  return desempenho(lances, jogador, jogo.jogo.modalidade, minimo(jogo.jogo.modalidade, periodoAtual(jogo)));
}

/** O jogo do hub no formato da súmula, para os mesmos gráficos do app. Só leitura: nada disto é gravado. */
export function jogoDoHub(h: JogoHub): Jogo {
  if (h.sumula) return h.sumula;
  const evento = (e: Partial<Evento> & Pick<Evento, "id" | "tipo" | "t">): Evento => ({
    t_confirmado: e.t, time: null, jogador: null, valor: 0, periodo: 1, removido: false, ...e,
  });
  const eventos = h.jogadores.flatMap((j) =>
    j.lances.map((l) =>
      evento({ id: l.id, tipo: l.valor ? "ponto" : "lance", t: l.t, time: j.time, jogador: j.id.startsWith("sem-") ? null : j.id, valor: l.valor, periodo: l.p }),
    ),
  );
  const ultimo = Math.max(1, ...eventos.map((e) => e.periodo));
  for (let p = 1; p < ultimo; p++) {
    const depois = eventos.filter((e) => e.periodo <= p).map((e) => e.t);
    eventos.push(evento({ id: `periodo-${p}`, tipo: "periodo", t: Math.max(h.inicio, ...depois) + 1, periodo: p }));
  }
  eventos.push(evento({ id: "inicio", tipo: "inicio", t: h.inicio }));
  const time = (t: TimeId) => ({
    ...h.times[t],
    jogadores: h.jogadores.filter((j) => j.time === t && !j.id.startsWith("sem-")).map(({ id, numero, nome }) => ({ id, numero, nome })),
  });
  return {
    formato: FORMATO,
    jogo: { id: h.id, nome: h.nome, modalidade: h.modalidade, criado_em: h.inicio, fuso_minutos: h.fuso, app: "hub", encerrado_em: h.fim },
    times: { A: time("A"), B: time("B") },
    eventos,
  };
}

export function desempenhoNoHub(jogo: JogoHub, jogador: string): Desempenho {
  if (jogo.sumula && !jogador.startsWith("sem-")) return desempenhoNaSumula(jogo.sumula, jogador);
  const lances = jogo.jogadores.flatMap((j) =>
    j.lances.map((l) => ({ id: l.id, t: l.t, p: l.p, time: j.time, jogador: j.id, tipo: (l.valor ? "ponto" : "lance") as LanceNoJogo["tipo"], valor: l.valor })),
  );
  return desempenho(lances, jogador, jogo.modalidade, minimo(jogo.modalidade, 1));
}
