const dos = (n: number): string => String(n).padStart(2, '0');

/** Valor para `<input type="datetime-local">` en la hora local del dispositivo. */
export function aFechaHoraLocal(fecha: Date): string {
  return (
    `${fecha.getFullYear()}-${dos(fecha.getMonth() + 1)}-${dos(fecha.getDate())}` +
    `T${dos(fecha.getHours())}:${dos(fecha.getMinutes())}`
  );
}

/** Convierte el valor de `datetime-local` a ISO 8601 con zona (lo que exige el API). */
export function desdeFechaHoraLocal(valor: string): string {
  return new Date(valor).toISOString();
}

/** Fecha local `YYYY-MM-DD` (para `<input type="date">` y filtros por día). */
export function aFechaLocal(fecha: Date): string {
  return `${fecha.getFullYear()}-${dos(fecha.getMonth() + 1)}-${dos(fecha.getDate())}`;
}

/** Inicio y fin del día local `YYYY-MM-DD`, en ISO 8601, para filtrar por rango. */
export function rangoDelDia(dia: string): { desde: string; hasta: string } {
  const inicio = new Date(`${dia}T00:00:00`);
  const fin = new Date(inicio.getTime() + 86_400_000);
  return { desde: inicio.toISOString(), hasta: fin.toISOString() };
}
