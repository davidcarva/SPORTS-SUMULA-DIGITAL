import { useSyncExternalStore } from "react";

/** Liga/desliga as animações (lance em quadra, abertura e transições). Fica salvo no aparelho. */
const CHAVE = "sumula-digital:animacoes";
const ouvintes = new Set<() => void>();

export function animacoesLigadas(): boolean {
  try {
    return localStorage.getItem(CHAVE) !== "off";
  } catch {
    return true;
  }
}

export function alternarAnimacoes(): boolean {
  const ligar = !animacoesLigadas();
  try {
    localStorage.setItem(CHAVE, ligar ? "on" : "off");
  } catch {
    /* sem armazenamento: vale só nesta sessão */
  }
  for (const f of ouvintes) f();
  return ligar;
}

export function useAnimacoes(): boolean {
  return useSyncExternalStore(
    (f) => {
      ouvintes.add(f);
      return () => ouvintes.delete(f);
    },
    animacoesLigadas,
  );
}
