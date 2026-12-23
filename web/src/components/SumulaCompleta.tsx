import { descrever, nomePeriodo } from "@/lib/estatisticas";
import { regras } from "@/lib/regras";
import { infoPadrao } from "@/lib/store";
import { hora } from "@/lib/tempo";
import type { Evento, Jogo } from "@/lib/tipos";
import { Cartao, TituloSecao } from "./arena";
import { QuadrosDaSumula, Story } from "./TelaSumula";

/** A súmula inteira para os atletas, no hub: tudo o que o mesário vê, sem nenhum botão que mude algo. */
export function SumulaCompleta({ jogo, onAviso }: { jogo: Jogo; onAviso: (t: string) => void }) {
  const info = infoPadrao(jogo);
  const dados = [
    ["Campeonato", info.campeonato],
    ["Local", info.local],
    ["Data", info.data.split("-").reverse().join("/")],
    ["Horário", info.horario],
    ["Árbitros", info.arbitros],
    ["Anotador", info.anotador],
  ].filter(([, v]) => v);
  return (
    <div className="flex flex-col gap-6 pt-2">
      <QuadrosDaSumula jogo={jogo} onAviso={onAviso} />
      <section>
        <TituloSecao>Lance a lance</TituloSecao>
        <LanceALance jogo={jogo} />
      </section>
      <section>
        <TituloSecao>Dados da partida</TituloSecao>
        <Cartao miolo="px-3 py-1">
          <dl>
            {dados.map(([rotulo, valor]) => (
              <div key={rotulo} className="flex justify-between gap-4 border-t border-border/70 py-2 text-sm first:border-t-0">
                <dt className="text-muted-foreground">{rotulo}</dt>
                <dd className="min-w-0 text-right break-words">{valor}</dd>
              </div>
            ))}
          </dl>
        </Cartao>
      </section>
      <section>
        <TituloSecao>Story do jogo</TituloSecao>
        <Story jogo={jogo} onAviso={onAviso} />
      </section>
    </div>
  );
}

function LanceALance({ jogo }: { jogo: Jogo }) {
  const evs = jogo.eventos.filter((e) => !e.removido && e.tipo !== "sync").sort((a, b) => a.t - b.t);
  // Placar logo depois de cada ponto; no vôlei, o do set.
  const depois = new Map<string, string>();
  let placar = { A: 0, B: 0 };
  let periodo = 0;
  for (const e of evs) {
    if (e.tipo !== "ponto" || !e.time) continue;
    if (regras(jogo).porSets && e.periodo !== periodo) placar = { A: 0, B: 0 };
    periodo = e.periodo;
    placar[e.time] += e.valor;
    depois.set(e.id, `${placar.A} x ${placar.B}`);
  }
  const grupos = new Map<number, Evento[]>();
  for (const e of evs) grupos.set(e.periodo, [...(grupos.get(e.periodo) ?? []), e]);
  return (
    <div className="flex flex-col gap-4">
      {[...grupos.entries()].map(([per, lista]) => (
        <div key={per}>
          <h3 className="mb-1.5 font-display text-sm text-muted-foreground">{nomePeriodo(jogo, per)}</h3>
          <ol className="flex flex-col gap-1">
            {lista.map((e) => {
              const time = e.time ? jogo.times[e.time] : null;
              const p = depois.get(e.id);
              return (
                <li
                  key={e.id}
                  className="flex items-center gap-2.5 bg-card py-1.5 pr-3 pl-3 text-sm"
                  style={{ boxShadow: `inset 3px 0 0 ${time?.cor ?? "var(--muted-foreground)"}` }}
                >
                  <span className="shrink-0 font-mono text-xs text-muted-foreground tabular-nums">{hora(e.t)}</span>
                  <span className="min-w-0 flex-1 break-words">
                    {time && (
                      <b className="mr-1.5 font-display" style={{ color: time.cor }}>
                        {time.sigla}
                      </b>
                    )}
                    {descrever(jogo, e)}
                  </span>
                  {p && (
                    <span className="shrink-0 font-display text-base tabular-nums">
                      {p}
                    </span>
                  )}
                </li>
              );
            })}
          </ol>
        </div>
      ))}
    </div>
  );
}
