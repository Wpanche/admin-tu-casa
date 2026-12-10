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

const COEFICIENTE = new Intl.NumberFormat('es-CO', {
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});

const COEFICIENTE_EXACTO = new Intl.NumberFormat('es-CO', {
  minimumFractionDigits: 2,
  maximumFractionDigits: 4,
});

function aNumero(valor: string | number): number {
  return typeof valor === 'number' ? valor : Number(valor.trim().replace(',', '.'));
}

/**
 * Coeficiente para leer en pantalla: es un porcentaje del total del conjunto, así que se
 * muestra con su signo, coma decimal y dos decimales ("2,50 %"). Si el texto no es un número
 * (una fila con error en una importación), se devuelve tal cual.
 */
export function coeficienteLegible(valor: string | number): string {
  const numero = aNumero(valor);
  return valor === '' || !Number.isFinite(numero)
    ? String(valor)
    : `${COEFICIENTE.format(numero)} %`;
}

/**
 * El coeficiente completo (hasta 4 decimales, como lo da el reglamento), para donde dos
 * decimales esconderían una diferencia: la suma que debe dar exactamente 100 % y el valor
 * exacto que se muestra al pasar el cursor.
 */
export function coeficienteExacto(valor: string | number): string {
  const numero = aNumero(valor);
  return valor === '' || !Number.isFinite(numero)
    ? String(valor)
    : `${COEFICIENTE_EXACTO.format(numero)} %`;
}
