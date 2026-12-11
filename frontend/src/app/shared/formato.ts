/**
 * Formatos de cifras compartidos por toda la app, para que un mismo valor se lea igual en
 * cartera, parqueaderos, contabilidad o reservas.
 */

/** Pesos colombianos sin decimales: `6000` → `$6.000`, `-2500` → `-$2.500`. */
export function pesos(valor: number): string {
  const entero = Math.round(Math.abs(valor));
  const conPuntos = String(entero).replace(/\B(?=(\d{3})+(?!\d))/g, '.');
  return `${valor < 0 && entero > 0 ? '-' : ''}$${conPuntos}`;
}

/** Porcentaje con coma decimal: `12.5` → `12,5 %`. `decimales` fija los dígitos máximos. */
export function porcentaje(valor: number, decimales = 1): string {
  const factor = 10 ** decimales;
  const redondeado = Math.round(valor * factor) / factor;
  return `${String(redondeado).replace('.', ',')} %`;
}

/**
 * Porcentaje que llega del servidor como texto o número, para mostrar con máximo dos decimales
 * y su signo: `'2.2500'` → `2,25 %`. En la base de datos se guarda con todos sus decimales.
 */
export function porcentajeTexto(valor: string | number): string {
  const numero = typeof valor === 'number' ? valor : Number(valor.replace(',', '.'));
  return Number.isFinite(numero) ? porcentaje(numero, 2) : String(valor);
}

const MESES = [
  'enero',
  'febrero',
  'marzo',
  'abril',
  'mayo',
  'junio',
  'julio',
  'agosto',
  'septiembre',
  'octubre',
  'noviembre',
  'diciembre',
];

/** Periodo `YYYY-MM` legible: `2026-03` → `marzo de 2026`. Devuelve el texto si no es válido. */
export function periodo(valor: string): string {
  const coincide = /^(\d{4})-(\d{2})$/.exec(valor);
  const mes = coincide ? Number(coincide[2]) : 0;
  if (!coincide || mes < 1 || mes > 12) return valor;
  return `${MESES[mes - 1]} de ${coincide[1]}`;
}

/** Cantidad con el sustantivo concordado: `contar(1, 'póliza vencida', 'pólizas vencidas')`. */
export function contar(cantidad: number, singular: string, plural: string): string {
  return `${cantidad} ${cantidad === 1 ? singular : plural}`;
}
