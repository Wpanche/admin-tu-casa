import { computed, signal, type Signal } from '@angular/core';

/**
 * Cómo se filtra una columna desde su encabezado:
 * - `opciones`: lista de valores con casillas (tipo, estado, torre…).
 * - `texto`: «contiene…» (nombres, correos, números de unidad).
 * - `ninguno`: solo se ordena.
 */
export type ModoFiltro = 'opciones' | 'texto' | 'ninguno';

export interface DefinicionColumna<T> {
  readonly clave: string;
  /** Nombre visible de la columna, para los filtros activos («Tipo: Local»). */
  readonly titulo: string;
  /** Valor que se muestra, se busca, se filtra y se ordena. */
  readonly valor: (fila: T) => string | number | null | undefined;
  readonly filtro?: ModoFiltro;
}

export type FiltroColumna =
  | { readonly modo: 'opciones'; readonly valores: ReadonlySet<string> }
  | { readonly modo: 'texto'; readonly texto: string };

export interface Orden {
  readonly clave: string;
  readonly direccion: 'asc' | 'desc';
}

export interface OpcionFiltro {
  readonly valor: string;
  readonly cantidad: number;
}

export interface FiltroActivo {
  readonly clave: string;
  readonly descripcion: string;
}

/** Texto en minúsculas y sin tildes, para que «gomez» encuentre «Gómez». */
export function normalizar(texto: string): string {
  return texto
    .normalize('NFD')
    .replace(/[̀-ͯ]/g, '')
    .toLowerCase()
    .trim();
}

/** Texto con el que se muestra una celda en los filtros; las celdas vacías tienen su propia opción. */
export const VACIO = '(Vacío)';

function comoTexto(valor: string | number | null | undefined): string {
  if (valor === null || valor === undefined || valor === '') return VACIO;
  return String(valor);
}

const COMPARADOR = new Intl.Collator('es', { numeric: true, sensitivity: 'base' });

function comparar(a: string | number | null | undefined, b: string | number | null | undefined): number {
  const vacioA = a === null || a === undefined || a === '';
  const vacioB = b === null || b === undefined || b === '';
  if (vacioA || vacioB) return vacioA === vacioB ? 0 : vacioA ? 1 : -1;
  if (typeof a === 'number' && typeof b === 'number') return a - b;
  return COMPARADOR.compare(String(a), String(b));
}

/**
 * Estado de búsqueda, filtros por columna y orden de una tabla. La tabla conserva su propio
 * marcado (celdas con botones, pastillas o campos) y solo recorre `filas()` en vez de su lista.
 *
 * ```ts
 * protected readonly tabla = new FiltroTabla(this.unidades, [
 *   { clave: 'tipo', titulo: 'Tipo', valor: (u) => NOMBRE_TIPO_UNIDAD[u.tipo], filtro: 'opciones' },
 * ]);
 * ```
 */
export class FiltroTabla<T> {
  readonly busqueda = signal('');
  readonly filtros = signal<Readonly<Record<string, FiltroColumna>>>({});
  readonly orden = signal<Orden | null>(null);

  private readonly porClave: ReadonlyMap<string, DefinicionColumna<T>>;

  constructor(
    private readonly origen: Signal<readonly T[]>,
    readonly columnas: readonly DefinicionColumna<T>[],
    /** Texto adicional que encuentra la búsqueda y no es una columna (p. ej. el correo). */
    private readonly textoExtra?: (fila: T) => string,
  ) {
    this.porClave = new Map(columnas.map((c) => [c.clave, c]));
  }

  readonly total = computed(() => this.origen().length);

  readonly filas = computed<readonly T[]>(() => {
    const termino = normalizar(this.busqueda());
    const filtros = Object.entries(this.filtros());
    const resultado = this.origen().filter(
      (fila) => this.coincideBusqueda(fila, termino) && filtros.every(([clave, f]) => this.cumple(fila, clave, f)),
    );
    const orden = this.orden();
    const columna = orden ? this.porClave.get(orden.clave) : undefined;
    if (!orden || !columna) return resultado;
    const signo = orden.direccion === 'asc' ? 1 : -1;
    // Las celdas vacías quedan al final en ambas direcciones.
    return [...resultado].sort((a, b) => {
      const va = columna.valor(a);
      const vb = columna.valor(b);
      const vaciaA = comoTexto(va) === VACIO;
      const vaciaB = comoTexto(vb) === VACIO;
      if (vaciaA || vaciaB) return vaciaA === vaciaB ? 0 : vaciaA ? 1 : -1;
      return signo * comparar(va, vb);
    });
  });

  /** Hay búsqueda o algún filtro (el orden no cuenta: no oculta filas). */
  readonly filtrando = computed(() => this.busqueda().trim() !== '' || Object.keys(this.filtros()).length > 0);

  readonly activos = computed<FiltroActivo[]>(() =>
    Object.entries(this.filtros()).map(([clave, f]) => {
      const titulo = this.porClave.get(clave)?.titulo ?? clave;
      const detalle = f.modo === 'texto' ? `contiene «${f.texto}»` : [...f.valores].join(', ');
      return { clave, descripcion: `${titulo}: ${detalle}` };
    }),
  );

  columna(clave: string): DefinicionColumna<T> | undefined {
    return this.porClave.get(clave);
  }

  /**
   * Valores posibles de una columna con cuántas filas tienen cada uno, contando las filas que
   * dejan pasar la búsqueda y los demás filtros (como en Excel).
   */
  opciones(clave: string): OpcionFiltro[] {
    const columna = this.porClave.get(clave);
    if (!columna) return [];
    const termino = normalizar(this.busqueda());
    const otros = Object.entries(this.filtros()).filter(([c]) => c !== clave);
    const cuentas = new Map<string, { crudo: string | number | null | undefined; cantidad: number }>();
    for (const fila of this.origen()) {
      if (!this.coincideBusqueda(fila, termino) || !otros.every(([c, f]) => this.cumple(fila, c, f))) continue;
      const crudo = columna.valor(fila);
      const texto = comoTexto(crudo);
      const actual = cuentas.get(texto);
      cuentas.set(texto, { crudo, cantidad: (actual?.cantidad ?? 0) + 1 });
    }
    // Los valores marcados se siguen ofreciendo aunque otro filtro los deje sin filas.
    const filtro = this.filtros()[clave];
    if (filtro?.modo === 'opciones') {
      for (const v of filtro.valores) if (!cuentas.has(v)) cuentas.set(v, { crudo: v, cantidad: 0 });
    }
    return [...cuentas.entries()]
      .sort(([, a], [, b]) => comparar(a.crudo, b.crudo))
      .map(([valor, { cantidad }]) => ({ valor, cantidad }));
  }

  filtroDe(clave: string): FiltroColumna | undefined {
    return this.filtros()[clave];
  }

  /** Deja pasar solo esos valores; un conjunto vacío quita el filtro de la columna. */
  filtrarOpciones(clave: string, valores: Iterable<string>): void {
    const conjunto = new Set(valores);
    this.poner(clave, conjunto.size > 0 ? { modo: 'opciones', valores: conjunto } : null);
  }

  filtrarTexto(clave: string, texto: string): void {
    this.poner(clave, texto.trim() ? { modo: 'texto', texto: texto.trim() } : null);
  }

  quitarFiltro(clave: string): void {
    this.poner(clave, null);
  }

  limpiar(): void {
    this.busqueda.set('');
    this.filtros.set({});
  }

  /** Clic en el encabezado: ascendente, descendente y sin orden. */
  alternarOrden(clave: string): void {
    const actual = this.orden();
    if (actual?.clave !== clave) this.orden.set({ clave, direccion: 'asc' });
    else if (actual.direccion === 'asc') this.orden.set({ clave, direccion: 'desc' });
    else this.orden.set(null);
  }

  private poner(clave: string, filtro: FiltroColumna | null): void {
    this.filtros.update((actuales) => {
      const resto = { ...actuales };
      delete resto[clave];
      return filtro ? { ...resto, [clave]: filtro } : resto;
    });
  }

  private coincideBusqueda(fila: T, termino: string): boolean {
    if (!termino) return true;
    const partes = this.columnas.map((c) => comoTexto(c.valor(fila)));
    if (this.textoExtra) partes.push(this.textoExtra(fila));
    const texto = normalizar(partes.join(' '));
    return termino.split(/\s+/).every((palabra) => texto.includes(palabra));
  }

  private cumple(fila: T, clave: string, filtro: FiltroColumna): boolean {
    const columna = this.porClave.get(clave);
    if (!columna) return true;
    const texto = comoTexto(columna.valor(fila));
    return filtro.modo === 'opciones'
      ? filtro.valores.has(texto)
      : normalizar(texto).includes(normalizar(filtro.texto));
  }
}
