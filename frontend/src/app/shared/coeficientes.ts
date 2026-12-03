/**
 * Coeficientes de copropiedad en diezmilésimas (enteros) para sumar sin errores de
 * redondeo. 100 % = 1 000 000.
 */
export const CIEN_POR_CIENTO = 1_000_000;

/** Convierte "12,3456" o "12.3456" en diezmilésimas; `null` si no es válido. */
export function aDiezmilesimas(texto: string): number | null {
  const limpio = texto.trim().replace(',', '.');
  if (!/^\d{1,3}(\.\d{1,4})?$/.test(limpio)) return null;
  const valor = Math.round(Number(limpio) * 10_000);
  return valor > 0 && valor <= CIEN_POR_CIENTO ? valor : null;
}

export function formatearCoeficiente(diezmilesimas: number): string {
  return (diezmilesimas / 10_000).toFixed(4);
}
