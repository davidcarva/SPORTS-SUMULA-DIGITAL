import type { ReactNode } from "react";
import type { Desempenho, PeriodoDoJogador } from "@/lib/desempenho";
import { textoSobre } from "@/lib/cor";
import { rotuloPontos } from "@/lib/hub";
import { REGRAS, type Modalidade } from "@/lib/regras";
import { horaCurta } from "@/lib/tempo";
import { corQuarto, type Time } from "@/lib/tipos";

const juntar = (l: string[]) => (l.length < 2 ? (l[0] ?? "") : `${l.slice(0, -1).join(", ")} e ${l.at(-1)}`);

/** Em que quarto (tempo, set) o jogador fez os pontos dele, e em que momento do jogo saiu cada um. */
export function DesempenhoJogador({
  dados,
  modalidade,
  times,
}: {
  dados: Desempenho;
  modalidade: Modalidade;
  times: Record<"A" | "B", Pick<Time, "sigla">>;
}) {
  const r = REGRAS[modalidade];
  const { periodos, pontos, melhores, momentos } = dados;
  const max = Math.max(...periodos.map((x) => x.pontos), 1);
  const soma = (f: (x: PeriodoDoJogador) => number) => periodos.reduce((a, x) => a + f(x), 0);
  const todas: { rotulo: string; valor: (x: PeriodoDoJogador) => number }[] = [
    ...(r.valores.length > 1 ? [...r.valores].reverse().map((v) => ({ rotulo: `+${v}`, valor: (x: PeriodoDoJogador) => x.por[v] ?? 0 })) : []),
    { rotulo: "Lances", valor: (x) => x.lances },
    { rotulo: "Faltas", valor: (x) => x.faltas },
  ];
  const linhas = todas.filter((l) => soma(l.valor) > 0);
  const colunas = { gridTemplateColumns: `3.25rem repeat(${periodos.length}, minmax(0, 1fr))` };
  const melhor = periodos[(melhores[0] ?? 1) - 1];

  return (
    <div className="flex flex-col gap-4">
      <p className="text-sm text-muted-foreground">
        {!pontos ? (
          `Não fez ${r.pontos === "cestas" ? "pontos" : r.pontos} neste jogo.`
        ) : melhores.length > 1 ? (
          <>
            Mais pontuou no <b className="text-foreground">{juntar(melhores.map((p) => r.nomePeriodo(p, false)))}</b>, com {rotuloPontos(modalidade, melhor.pontos)} em cada.
          </>
        ) : (
          <>
            Melhor momento: <b className="text-foreground">{r.nomePeriodo(melhor.p, false)}</b>, com {rotuloPontos(modalidade, melhor.pontos)} ({melhor.fatia}% do total).
          </>
        )}
      </p>

      <div className="flex flex-col gap-1.5 tabular-nums">
        <div className="grid items-end gap-1.5" style={colunas}>
          <span className="pb-0.5 font-display-reta text-[10px] text-muted-foreground">{modalidade === "futsal" ? "Gols" : "Pontos"}</span>
          {periodos.map((x) => (
            <span key={x.p} className="flex h-28 flex-col items-center justify-end">
              <span className={`font-display text-2xl leading-none ${x.pontos ? "" : "text-muted-foreground"}`}>{x.pontos}</span>
              <span className="mb-1 h-3.5 font-mono text-[10px] text-muted-foreground">{x.pontos ? `${x.fatia}%` : ""}</span>
              <span className="w-full" style={{ height: Math.max(3, (x.pontos / max) * 60), background: x.pontos ? corQuarto(x.p) : "var(--border)" }} />
            </span>
          ))}
        </div>
        <Linha colunas={colunas} rotulo="">
          {periodos.map((x) => (
            <span key={x.p} className="text-center font-display-reta text-[11px]">
              {r.nomePeriodo(x.p, true)}
            </span>
          ))}
        </Linha>
        {linhas.map((l) => (
          <Linha key={l.rotulo} colunas={colunas} rotulo={l.rotulo} borda>
            {periodos.map((x) => (
              <span key={x.p} className={`text-center font-display text-base ${l.valor(x) ? "" : "text-muted-foreground/50"}`}>
                {l.valor(x) || "–"}
              </span>
            ))}
          </Linha>
        ))}
      </div>

      {momentos.length > 0 && (
        <div>
          <p className="mb-1 font-display-reta text-[10px] text-muted-foreground">Quando saiu cada {modalidade === "volei" ? "ponto" : r.ponto} · placar na hora</p>
          <ol>
            {momentos.map((m) => {
              const cor = corQuarto(m.p);
              return (
                <li key={m.id} className="flex items-center gap-3 border-t border-border/70 py-1.5 text-sm tabular-nums">
                  <span className="chanfro chanfro-sm w-10 shrink-0 py-0.5 text-center font-display-reta text-[11px]" style={{ background: cor, color: textoSobre(cor) }}>
                    {r.nomePeriodo(m.p, true)}
                  </span>
                  <span className="font-mono text-xs text-muted-foreground">{horaCurta(m.t)}</span>
                  <span className="font-display text-base">{r.rotuloValor(m.valor)}</span>
                  <span className="ml-auto truncate font-display text-base">
                    {times.A.sigla} {m.placar.A} x {m.placar.B} {times.B.sigla}
                  </span>
                </li>
              );
            })}
          </ol>
        </div>
      )}
    </div>
  );
}

function Linha({ colunas, rotulo, borda, children }: { colunas: React.CSSProperties; rotulo: string; borda?: boolean; children: ReactNode }) {
  return (
    <div className={`grid items-center gap-1.5 ${borda ? "border-t border-border/70 pt-1" : ""}`} style={colunas}>
      <span className="font-display-reta text-[10px] text-muted-foreground">{rotulo}</span>
      {children}
    </div>
  );
}
