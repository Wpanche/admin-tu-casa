import type { Acceso, CeldaMapa, EstadoCelda, EstadoPago, MetodoPago } from '../../core/api/tipos';

/** Orden de los estados en la leyenda del mapa. */
export const ESTADOS_CELDA: readonly EstadoCelda[] = [
  'LIBRE',
  'OCUPADA_VISITANTE',
  'PRESTADA',
  'TIEMPO_EXCEDIDO',
  'OCUPADA_RESIDENTE',
  'RESIDENTE_EN_CAMINO',
  'RESERVADA',
  'FUERA_DE_SERVICIO',
];

export const NOMBRE_ESTADO_CELDA: Record<EstadoCelda, string> = {
  LIBRE: 'Libre',
  OCUPADA_VISITANTE: 'Visitante',
  PRESTADA: 'Visitante en celda prestada',
  TIEMPO_EXCEDIDO: 'Tiempo excedido',
  OCUPADA_RESIDENTE: 'Residente',
  RESIDENTE_EN_CAMINO: 'Residente en camino',
  RESERVADA: 'Reservada',
  FUERA_DE_SERVICIO: 'Fuera de servicio',
};

/** Ícono por estado: el color nunca es la única pista. */
export const ICONO_ESTADO_CELDA: Record<EstadoCelda, string> = {
  LIBRE: 'check_circle',
  OCUPADA_VISITANTE: 'person',
  PRESTADA: 'handshake',
  TIEMPO_EXCEDIDO: 'timer_off',
  OCUPADA_RESIDENTE: 'home',
  RESIDENTE_EN_CAMINO: 'directions_car',
  RESERVADA: 'lock',
  FUERA_DE_SERVICIO: 'block',
};

/** Tono base de cada estado; el fondo se mezcla con la superficie del tema (claro u oscuro). */
export const COLOR_ESTADO_CELDA: Record<EstadoCelda, string> = {
  LIBRE: '#2e7d32',
  OCUPADA_VISITANTE: '#1565c0',
  PRESTADA: '#00838f',
  TIEMPO_EXCEDIDO: '#c62828',
  OCUPADA_RESIDENTE: '#6a1b9a',
  RESIDENTE_EN_CAMINO: '#b85300',
  RESERVADA: '#757575',
  FUERA_DE_SERVICIO: '#424242',
};

export const NOMBRE_METODO_PAGO: Record<MetodoPago, string> = {
  EFECTIVO: 'Efectivo',
  WOMPI_NEQUI: 'Nequi',
  WOMPI_OTRO: 'Pago en línea',
  LLAVE_BRE_B: 'Llave Bre-B',
};

export const NOMBRE_ESTADO_PAGO: Record<EstadoPago, string> = {
  PENDIENTE: 'Pendiente',
  APROBADO: 'Aprobado',
  POR_CONCILIAR: 'Por conciliar',
  RECHAZADO: 'Rechazado',
  ANULADO: 'Anulado',
};

export { pesos } from '../../shared/formato';

/** Minutos completos entre `desde` (ISO) y el instante `ahora` (ms), nunca negativos. */
export function minutosDesde(desde: string, ahora: number): number {
  return Math.max(0, Math.floor((ahora - Date.parse(desde)) / 60_000));
}

/** `25 min`, `1 h 05 min`. */
export function duracion(minutos: number): string {
  if (minutos < 60) return `${minutos} min`;
  const horas = Math.floor(minutos / 60);
  return `${horas} h ${String(minutos % 60).padStart(2, '0')} min`;
}

/** Placa en el formato que guarda el backend: mayúsculas sin espacios ni guiones. */
export function normalizarPlaca(placa: string): string {
  return placa.replace(/[\s-]/g, '').toUpperCase();
}

const comparador = new Intl.Collator('es', { numeric: true, sensitivity: 'base' });

export interface ZonaMapa {
  readonly zona: string;
  readonly celdas: CeldaMapa[];
}

/** Celdas agrupadas por zona, en orden natural de zona y de código (P2 antes que P10). */
export function agruparPorZona(celdas: readonly CeldaMapa[]): ZonaMapa[] {
  const zonas = new Map<string, CeldaMapa[]>();
  for (const c of celdas) {
    const lista = zonas.get(c.celda.zona) ?? [];
    lista.push(c);
    zonas.set(c.celda.zona, lista);
  }
  return [...zonas]
    .sort(([a], [b]) => comparador.compare(a, b))
    .map(([zona, lista]) => ({
      zona,
      celdas: lista.sort((a, b) => comparador.compare(a.celda.codigo, b.celda.codigo)),
    }));
}

/** Un residente avisó que llega y un visitante está en su celda: hay que reubicarlo. */
export function debeReubicar(c: CeldaMapa): boolean {
  return (
    c.aviso?.estado === 'ACTIVO' && c.ocupacion?.tipo === 'VISITANTE' && c.ocupacion.fin === null
  );
}

export function tieneAvisoActivo(c: CeldaMapa): boolean {
  return c.aviso?.estado === 'ACTIVO';
}

/** Ingresos de visitantes que siguen adentro y todavía no tienen celda. */
export function visitantesSinCelda(
  accesos: readonly Acceso[],
  celdas: readonly CeldaMapa[],
): Acceso[] {
  const conCelda = new Set(
    celdas.map((c) => c.ocupacion?.registroAccesoId).filter((id): id is string => !!id),
  );
  return accesos.filter(
    (a) => a.tipo === 'VISITANTE' && a.horaSalida === null && !conCelda.has(a.id),
  );
}

/** Hay valores acumulándose: el mapa se refresca para mostrar lo que liquida el servidor. */
export function hayCobrosEnCurso(celdas: readonly CeldaMapa[]): boolean {
  return celdas.some((c) => c.enCurso !== null);
}

/** Cuenta de celdas por estado, para la leyenda. */
export function contarPorEstado(celdas: readonly CeldaMapa[]): Record<EstadoCelda, number> {
  const cuenta = Object.fromEntries(ESTADOS_CELDA.map((e) => [e, 0])) as Record<
    EstadoCelda,
    number
  >;
  for (const c of celdas) cuenta[c.estado] += 1;
  return cuenta;
}

/** Enlace público del comprobante que el visitante abre al escanear el QR. */
export function urlComprobante(origen: string, token: string): string {
  return `${origen.replace(/\/$/, '')}/comprobante/${encodeURIComponent(token)}`;
}

/** Hora local `HH:mm` de un instante ISO. */
export function hora(iso: string): string {
  const fecha = new Date(iso);
  return `${String(fecha.getHours()).padStart(2, '0')}:${String(fecha.getMinutes()).padStart(2, '0')}`;
}

const MAX_CAMBIOS_ANUNCIADOS = 3;

/**
 * Resume para el lector de pantalla qué celdas cambiaron de estado entre dos lecturas del mapa
 * (p. ej. «V-02: Ocupada por visitante (ABC123).»). Vacío si nada cambió.
 */
export function resumirCambios(
  anteriores: readonly CeldaMapa[],
  nuevas: readonly CeldaMapa[],
): string {
  const previo = new Map(anteriores.map((c) => [c.celda.id, c.estado]));
  const cambios = nuevas
    .filter((c) => previo.has(c.celda.id) && previo.get(c.celda.id) !== c.estado)
    .map((c) => {
      const placa = c.ocupacion?.placa ? ` (${c.ocupacion.placa})` : '';
      return `${c.celda.codigo}: ${NOMBRE_ESTADO_CELDA[c.estado]}${placa}`;
    });
  if (cambios.length === 0) return '';
  const visibles = cambios.slice(0, MAX_CAMBIOS_ANUNCIADOS).join('. ');
  const resto = cambios.length - MAX_CAMBIOS_ANUNCIADOS;
  return resto > 0 ? `${visibles}. Y ${resto} cambios más.` : `${visibles}.`;
}
