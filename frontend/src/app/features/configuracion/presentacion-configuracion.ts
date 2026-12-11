import type { Solicitud, TipoUnidad } from '../../core/api/tipos';
import { coeficienteExacto, coeficienteLegible } from '../../shared/coeficientes';
import {
  NOMBRE_SECCION,
  NOMBRE_TIPO_UNIDAD,
  NOMBRE_TIPO_VEHICULO,
  valorLegible,
} from '../../shared/etiquetas';
import { pesos } from '../../shared/formato';
import { NOMBRE_CATEGORIA_CELDA } from './celdas-csv';

/**
 * Presenta la configuración de una solicitud para leerla, no para editarla: cada dato con su
 * valor en palabras (pesos, porcentajes, opciones) y lo que es una lista de cosas (unidades,
 * celdas, zonas, conceptos, categorías) en fichas.
 */

type Cambio = Solicitud['cambios'][number];
type Registro = Record<string, unknown>;

export interface Dato {
  readonly etiqueta: string;
  readonly valor: string;
}

export interface Pastilla {
  readonly texto: string;
  readonly clase: 'tc-ok' | 'tc-mal' | 'tc-info' | '';
}

export interface Ficha {
  readonly clave: string;
  readonly titulo: string;
  /** Icono de Material Symbols que dice qué es (vivienda, local, carro, moto…). */
  readonly icono?: string;
  /** Nombre del icono para lectores de pantalla. */
  readonly tipo?: string;
  /** Cifra principal de la ficha (el coeficiente, el presupuesto…). */
  readonly destacado?: string;
  readonly subtitulo?: string;
  readonly pastillas: readonly Pastilla[];
  readonly datos: readonly Dato[];
}

export interface GrupoFichas {
  readonly titulo: string;
  readonly resumen: readonly Dato[];
  readonly fichas: readonly Ficha[];
  /** Fichas pequeñas (unidades, celdas): caben más por fila. */
  readonly compactas: boolean;
}

export interface SeccionPresentada {
  readonly seccion: Cambio['seccion'];
  readonly nombre: string;
  readonly total: number;
  readonly datos: readonly Dato[];
  readonly grupos: readonly GrupoFichas[];
}

/** Opciones guardadas como código y su nombre para leer. */
const OPCIONES: Record<string, string> = {
  SIN_PARQUEADERO: 'Sin parqueaderos',
  PRIVADO: 'Privados (cada celda es de una unidad)',
  COMUNAL: 'Comunales (se asignan o se sortean)',
  MIXTO: 'Mixtos (privados y comunales)',
  DESDE_FIN_TIEMPO_GRATIS: 'Al terminar el tiempo gratis',
  DESDE_INGRESO: 'Desde el ingreso, si supera el tiempo gratis',
  HORA_O_FRACCION: 'Hora o fracción',
  FRACCION_MINUTOS: 'Fracciones de minutos',
  MINUTO: 'Por minuto',
  EFECTIVO: 'Efectivo',
  WOMPI: 'Wompi',
  LLAVE_BRE_B: 'Llave Bre-B',
  CARGO_A_UNIDAD: 'Cargo a la unidad',
  COMPROBANTE: 'Comprobante de consignación',
  CELULAR: 'Celular',
  NIT: 'NIT',
  CORREO: 'Correo electrónico',
  ALFANUMERICA: 'Alfanumérica',
  PRUEBAS: 'Pruebas',
  PRODUCCION: 'Producción',
  SIIGO: 'Siigo',
  WORLD_OFFICE: 'World Office',
  HELISA: 'Helisa',
  CSV_GENERICO: 'CSV genérico',
  COEFICIENTE: 'Por coeficiente de copropiedad',
  UNIDAD: 'Una unidad, un voto',
  CONFIGURACION_INICIAL: 'Configuración inicial',
  EN_OPERACION: 'En operación',
};

const TIPO_CONCEPTO: Record<string, string> = {
  ORDINARIA: 'Cuota ordinaria',
  EXTRAORDINARIA: 'Cuota extraordinaria',
  MULTA: 'Multa',
  OTRO: 'Otro',
};

export const ICONO_TIPO_UNIDAD: Record<TipoUnidad, string> = {
  APARTAMENTO: 'apartment',
  CASA: 'home',
  LOCAL: 'storefront',
  PARQUEADERO: 'local_parking',
};

const ICONO_VEHICULO: Record<string, string> = {
  CARRO: 'directions_car',
  MOTO: 'two_wheeler',
  BICICLETA: 'pedal_bike',
};

const DIAS = ['', 'Lun', 'Mar', 'Mié', 'Jue', 'Vie', 'Sáb', 'Dom'];

/** Parámetros con un valor en pesos. */
const EN_PESOS = new Set([
  'egresos.tope_urgente',
  'egresos.umbral_licitacion',
  'egresos.umbral_unanimidad',
  'parqueaderos.valor_dia_externo',
  'auditoria.umbral_exoneracion',
]);

function esRegistro(valor: unknown): valor is Registro {
  return typeof valor === 'object' && valor !== null && !Array.isArray(valor);
}

function numero(valor: unknown): number | null {
  const n = typeof valor === 'number' ? valor : typeof valor === 'string' ? Number(valor) : NaN;
  return valor === '' || valor === null || !Number.isFinite(n) ? null : n;
}

function enPesos(valor: unknown): string {
  const n = numero(valor);
  return n === null ? '—' : n === 0 ? 'Sin costo' : pesos(n);
}

function opcion(valor: unknown): string {
  return typeof valor === 'string' ? (OPCIONES[valor] ?? valor) : valorLegible(valor);
}

function hora(valor: unknown): string {
  return typeof valor === 'string' && valor ? valor.slice(0, 5) : '—';
}

/** Valor de un dato suelto, según su parámetro. */
export function valorDato(c: Cambio): string {
  const v = c.nuevo;
  const p = c.parametro;
  if (v === null || v === undefined || v === '') return '—';
  if (EN_PESOS.has(p)) return enPesos(v);
  if (p.startsWith('parqueaderos.tarifa.')) {
    if (!esRegistro(v)) return valorLegible(v, p);
    if (v['activa'] === false) return 'No se cobra';
    const partes = [`${enPesos(v['valorHora'])} la hora`];
    if (numero(v['minutosGratis'])) partes.push(`${String(v['minutosGratis'])} min gratis`);
    if (numero(v['topeDiario'])) partes.push(`tope diario ${enPesos(v['topeDiario'])}`);
    return partes.join(' · ');
  }
  if (p === 'porteria.trasteo_dias' && Array.isArray(v)) {
    return v.length === 0 ? 'Ninguno' : v.map((d) => DIAS[Number(d)] ?? String(d)).join(', ');
  }
  if (p === 'zonas.tramos_devolucion' && Array.isArray(v)) {
    if (v.length === 0) return 'Sin devolución';
    return v
      .filter(esRegistro)
      .map((t) =>
        Number(t['horasMinimas']) > 0
          ? `${String(t['porcentaje'])} % si cancela con ${String(t['horasMinimas'])} h o más`
          : `${String(t['porcentaje'])} % en cualquier momento`,
      )
      .join(' · ');
  }
  if (Array.isArray(v)) return v.length === 0 ? 'Ninguno' : v.map(opcion).join(', ');
  if (typeof v === 'string' && v in OPCIONES) return OPCIONES[v];
  return valorLegible(v, p);
}

/** `unidad.<id>.coeficiente` → `<id>`. */
function idUnidad(parametro: string): string | null {
  return /^unidad\.(.+)\.(coeficiente|activa)$/.exec(parametro)?.[1] ?? null;
}

function fichasUnidades(cambios: Cambio[], tipos: ReadonlyMap<string, TipoUnidad>): GrupoFichas {
  const unidades = new Map<string, { nombre: string; coeficiente: unknown; activa: unknown }>();
  for (const c of cambios) {
    const id = idUnidad(c.parametro);
    if (!id) continue;
    const u = unidades.get(id) ?? { nombre: '', coeficiente: null, activa: true };
    if (c.parametro.endsWith('.coeficiente')) {
      u.coeficiente = c.nuevo;
      u.nombre = c.etiqueta.replace(/^Coeficiente de /, '');
    } else {
      u.activa = c.nuevo;
      u.nombre ||= c.etiqueta.replace(/ activa$/, '');
    }
    unidades.set(id, u);
  }
  const lista = [...unidades].sort(([, a], [, b]) =>
    a.nombre.localeCompare(b.nombre, 'es', { numeric: true }),
  );
  const activas = lista.filter(([, u]) => u.activa !== false);
  const suma = activas.reduce((t, [, u]) => t + (numero(u.coeficiente) ?? 0), 0);
  return {
    titulo: 'Unidades',
    compactas: true,
    resumen: [
      { etiqueta: 'Unidades', valor: String(lista.length) },
      { etiqueta: 'Activas', valor: String(activas.length) },
      ...resumenPorTipo(lista.map(([id]) => tipos.get(id))),
      { etiqueta: 'Suma de coeficientes', valor: coeficienteExacto(suma.toFixed(4)) },
    ],
    fichas: lista.map(([id, u]) => ({
      clave: id,
      titulo: u.nombre,
      icono: tipos.has(id) ? ICONO_TIPO_UNIDAD[tipos.get(id)!] : undefined,
      tipo: tipos.has(id) ? NOMBRE_TIPO_UNIDAD[tipos.get(id)!] : undefined,
      destacado: u.coeficiente === null ? '—' : coeficienteLegible(String(u.coeficiente)),
      pastillas: u.activa === false ? [{ texto: 'Inactiva', clase: 'tc-mal' }] : [],
      datos: [],
    })),
  };
}

/** «Apartamentos: 40», «Locales: 2»… solo si se conoce el tipo de cada unidad. */
function resumenPorTipo(tipos: (TipoUnidad | undefined)[]): Dato[] {
  if (tipos.some((t) => t === undefined)) return [];
  const PLURAL: Record<TipoUnidad, string> = {
    APARTAMENTO: 'Apartamentos',
    CASA: 'Casas',
    LOCAL: 'Locales',
    PARQUEADERO: 'Parqueaderos',
  };
  const conteo = new Map<TipoUnidad, number>();
  for (const t of tipos as TipoUnidad[]) conteo.set(t, (conteo.get(t) ?? 0) + 1);
  return [...conteo].map(([t, n]) => ({ etiqueta: PLURAL[t], valor: String(n) }));
}

function fichasCeldas(cambios: Cambio[], unidades: Map<string, string>): GrupoFichas {
  const celdas = cambios.filter((c) => esRegistro(c.nuevo)).map((c) => c.nuevo as Registro);
  const porTipo = new Map<string, number>();
  for (const c of celdas) {
    const tipo =
      NOMBRE_TIPO_VEHICULO[c['tipoVehiculo'] as keyof typeof NOMBRE_TIPO_VEHICULO] ??
      String(c['tipoVehiculo']);
    porTipo.set(tipo, (porTipo.get(tipo) ?? 0) + 1);
  }
  return {
    titulo: 'Celdas',
    compactas: true,
    resumen: [
      { etiqueta: 'Celdas', valor: String(celdas.length) },
      ...[...porTipo].map(([tipo, n]) => ({ etiqueta: tipo, valor: String(n) })),
    ],
    fichas: celdas
      .sort((a, b) =>
        String(a['codigo']).localeCompare(String(b['codigo']), 'es', { numeric: true }),
      )
      .map((c) => {
        const tipo =
          NOMBRE_TIPO_VEHICULO[c['tipoVehiculo'] as keyof typeof NOMBRE_TIPO_VEHICULO] ??
          String(c['tipoVehiculo']);
        const categoria =
          (NOMBRE_CATEGORIA_CELDA as Record<string, string>)[String(c['categoria'])] ??
          String(c['categoria']);
        const unidad = c['unidadPrivadaId'] ? unidades.get(String(c['unidadPrivadaId'])) : null;
        const pastillas: Pastilla[] = [];
        if (c['activo'] === false) pastillas.push({ texto: 'Inactiva', clase: 'tc-mal' });
        if (c['reservableExternos'] === true)
          pastillas.push({ texto: 'Externos', clase: 'tc-info' });
        return {
          clave: String(c['codigo']),
          titulo: String(c['codigo']),
          icono: ICONO_VEHICULO[String(c['tipoVehiculo'])] ?? 'local_parking',
          tipo,
          subtitulo: [tipo, categoria, c['zona'] ? String(c['zona']) : null, unidad]
            .filter(Boolean)
            .join(' · '),
          pastillas,
          datos: [],
        };
      }),
  };
}

function fichasConceptos(cambios: Cambio[]): GrupoFichas {
  return {
    titulo: 'Conceptos de cobro',
    compactas: false,
    resumen: [],
    fichas: cambios
      .filter((c) => esRegistro(c.nuevo))
      .map((c) => {
        const v = c.nuevo as Registro;
        return {
          clave: c.parametro,
          titulo: String(v['nombre'] ?? c.etiqueta),
          destacado: `${enPesos(v['valorBase'])} al mes`,
          subtitulo: TIPO_CONCEPTO[String(v['tipo'])] ?? String(v['tipo']),
          pastillas: v['activo'] === false ? [{ texto: 'Inactivo', clase: 'tc-mal' }] : [],
          datos: [
            {
              etiqueta: 'Cómo se cobra',
              valor: v['porCoeficiente']
                ? 'Repartido por coeficiente entre las unidades'
                : 'El mismo valor a cada unidad',
            },
          ],
        };
      }),
  };
}

function fichasZonas(cambios: Cambio[]): GrupoFichas {
  return {
    titulo: 'Zonas',
    compactas: false,
    resumen: [],
    fichas: cambios
      .filter((c) => esRegistro(c.nuevo))
      .map((c) => {
        const v = c.nuevo as Registro;
        const pastillas: Pastilla[] = [];
        if (v['activa'] === false) pastillas.push({ texto: 'Inactiva', clase: 'tc-mal' });
        if (v['esencial'] === true) pastillas.push({ texto: 'Esencial', clase: 'tc-info' });
        const datos: Dato[] = [
          {
            etiqueta: 'Horario',
            valor: `${hora(v['horarioApertura'])} a ${hora(v['horarioCierre'])}${
              hora(v['horarioCierre']) <= hora(v['horarioApertura']) ? ' del día siguiente' : ''
            }`,
          },
          { etiqueta: 'Máximo por reserva', valor: `${String(v['maxHoras'] ?? '—')} h` },
          { etiqueta: 'Capacidad', valor: `${String(v['capacidad'] ?? '—')} personas` },
          { etiqueta: 'Alquiler', valor: enPesos(v['valorAlquiler']) },
          {
            etiqueta: 'Se reserva',
            valor: `hasta ${String(v['anticipacionDias'] ?? '—')} ${v['anticipacionDias'] === 1 ? 'día' : 'días'} antes`,
          },
          {
            etiqueta: 'Aprobación',
            valor: v['requiereAprobacion'] ? 'La aprueba la administración' : 'Automática',
          },
          {
            etiqueta: 'Unidades en mora',
            valor: v['bloquearSiEnMora'] ? 'No pueden reservar' : 'Pueden reservar',
          },
          {
            etiqueta: 'Externos',
            valor: v['alquilerExternos'] ? `Sí, por ${enPesos(v['valorExternos'])}` : 'No',
          },
        ];
        if (v['descripcion'])
          datos.push({ etiqueta: 'Reglamento', valor: String(v['descripcion']) });
        return {
          clave: c.parametro,
          titulo: String(v['nombre'] ?? c.etiqueta),
          pastillas,
          datos,
        };
      }),
  };
}

function fichasCategorias(cambios: Cambio[]): GrupoFichas {
  const categorias = cambios.filter((c) => esRegistro(c.nuevo)).map((c) => c.nuevo as Registro);
  const anios = new Set<string>();
  for (const c of categorias)
    if (esRegistro(c['presupuestos'])) Object.keys(c['presupuestos']).forEach((a) => anios.add(a));
  const anio = [...anios].sort().at(-1);
  const presupuesto = (c: Registro): number =>
    (anio && esRegistro(c['presupuestos']) ? numero(c['presupuestos'][anio]) : null) ?? 0;
  const total = categorias.reduce((t, c) => t + presupuesto(c), 0);
  return {
    titulo: 'Categorías de gasto',
    compactas: true,
    resumen: anio
      ? [
          { etiqueta: 'Categorías', valor: String(categorias.length) },
          { etiqueta: `Presupuesto ${anio}`, valor: pesos(total) },
        ]
      : [{ etiqueta: 'Categorías', valor: String(categorias.length) }],
    fichas: categorias
      .sort((a, b) => presupuesto(b) - presupuesto(a))
      .map((c) => ({
        clave: String(c['nombre']),
        titulo: String(c['nombre']),
        destacado: anio ? enPesos(presupuesto(c)) : undefined,
        subtitulo: anio ? `Presupuesto ${anio}` : undefined,
        pastillas: c['activa'] === false ? [{ texto: 'Inactiva', clase: 'tc-mal' }] : [],
        datos: [],
      })),
  };
}

/** Parámetros que se muestran en fichas y no como datos sueltos. */
const EN_FICHAS: readonly [RegExp, string][] = [
  [/^unidad\..+\.(coeficiente|activa)$/, 'unidades'],
  [/^parqueaderos\.celda\./, 'celdas'],
  [/^cartera\.concepto\./, 'conceptos'],
  [/^zonas\.zona\./, 'zonas'],
  [/^egresos\.categoria\./, 'categorias'],
];

function tipoFicha(parametro: string): string | null {
  return EN_FICHAS.find(([patron]) => patron.test(parametro))?.[1] ?? null;
}

export function presentarConfiguracion(
  cambios: readonly Cambio[],
  tiposUnidad: ReadonlyMap<string, TipoUnidad> = new Map(),
): SeccionPresentada[] {
  // Nombre de cada unidad, para mostrar a qué unidad pertenece una celda privada.
  const unidades = new Map<string, string>();
  for (const c of cambios) {
    const id = idUnidad(c.parametro);
    if (id && c.parametro.endsWith('.coeficiente'))
      unidades.set(id, c.etiqueta.replace(/^Coeficiente de /, ''));
  }
  const secciones = new Map<Cambio['seccion'], Cambio[]>();
  for (const c of cambios) secciones.set(c.seccion, [...(secciones.get(c.seccion) ?? []), c]);

  return [...secciones].map(([seccion, lista]) => {
    const porFicha = new Map<string, Cambio[]>();
    const sueltos: Cambio[] = [];
    for (const c of lista) {
      const tipo = tipoFicha(c.parametro);
      if (tipo) porFicha.set(tipo, [...(porFicha.get(tipo) ?? []), c]);
      else sueltos.push(c);
    }
    const grupos: GrupoFichas[] = [];
    for (const [tipo, items] of porFicha) {
      if (tipo === 'unidades') grupos.push(fichasUnidades(items, tiposUnidad));
      if (tipo === 'celdas') grupos.push(fichasCeldas(items, unidades));
      if (tipo === 'conceptos') grupos.push(fichasConceptos(items));
      if (tipo === 'zonas') grupos.push(fichasZonas(items));
      if (tipo === 'categorias') grupos.push(fichasCategorias(items));
    }
    return {
      seccion,
      nombre: NOMBRE_SECCION[seccion],
      total: lista.length,
      datos: sueltos.map((c) => ({ etiqueta: c.etiqueta, valor: valorDato(c) })),
      grupos,
    };
  });
}

/** Si una sección presentada contiene el texto buscado (ya normalizado). */
export function contieneTexto(
  s: SeccionPresentada,
  texto: string,
  normalizar: (t: string) => string,
): SeccionPresentada | null {
  if (!texto) return s;
  if (normalizar(s.nombre).includes(texto)) return s;
  const coincide = (...valores: (string | undefined)[]) =>
    valores.some((v) => v !== undefined && normalizar(v).includes(texto));
  const datos = s.datos.filter((d) => coincide(d.etiqueta, d.valor));
  const grupos = s.grupos
    .map((g) => ({
      ...g,
      fichas: g.fichas.filter(
        (f) =>
          coincide(f.titulo, f.subtitulo, f.destacado) ||
          f.datos.some((d) => coincide(d.etiqueta, d.valor)),
      ),
    }))
    .filter((g) => g.fichas.length > 0);
  return datos.length > 0 || grupos.length > 0 ? { ...s, datos, grupos } : null;
}
