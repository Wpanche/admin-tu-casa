/**
 * Tiempo que falta para un vencimiento, para un cronómetro: `6 d 23 h 05 min 12 s`.
 * Con `corto`, solo las dos unidades mayores (`6 d 23 h`, `4 h 05 min`, `3 min 10 s`).
 */
export function tiempoRestante(milisegundos: number, corto = false): string {
  if (milisegundos <= 0) return 'Vencido';
  const total = Math.floor(milisegundos / 1000);
  const partes: [number, string][] = [
    [Math.floor(total / 86400), 'd'],
    [Math.floor((total % 86400) / 3600), 'h'],
    [Math.floor((total % 3600) / 60), 'min'],
    [total % 60, 's'],
  ];
  const desde = partes.findIndex(([n]) => n > 0);
  const visibles = partes.slice(desde, corto ? desde + 2 : undefined);
  return visibles.map(([n, u], i) => `${i === 0 ? n : String(n).padStart(2, '0')} ${u}`).join(' ');
}
