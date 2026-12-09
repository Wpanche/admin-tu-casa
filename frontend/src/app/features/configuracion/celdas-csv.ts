import type {
  CategoriaParqueadero,
  ModalidadParqueadero,
  TipoVehiculo,
} from '../../core/api/tipos';

/** Datos de una celda tal como se proponen al motor de configuración. */
export interface DatosCelda {
  readonly codigo: string;
  readonly zona: string;
  readonly tipoVehiculo: TipoVehiculo;
  readonly categoria: CategoriaParqueadero;
  readonly unidadPrivadaId: string | null;
  /** Celda de visitantes que la página pública ofrece a externos (no se carga por CSV). */
  readonly reservableExternos?: boolean;
}

/** Unidad de tipo PARQUEADERO que puede corresponder a una celda privada. */
export interface UnidadParqueadero {
  readonly id: string;
  readonly etiqueta: string;
}

/** Lo que hace falta saber del conjunto para validar celdas antes de proponerlas. */
export interface ContextoCeldas {
  readonly modalidad: ModalidadParqueadero;
  /** Códigos ya usados (celdas existentes, activas o retiradas, y celdas del borrador). */
  readonly codigosUsados: ReadonlySet<string>;
  readonly unidades: readonly UnidadParqueadero[];
  /** Unidades privadas que ya corresponden a otra celda activa. */
  readonly unidadesUsadas: ReadonlySet<string>;
}

export interface FilaCsvCelda {
  readonly linea: number;
  readonly codigo: string;
  readonly zona: string;
  readonly tipoVehiculo: string;
  readonly categoria: string;
  readonly unidadPrivada: string;
  readonly datos: DatosCelda | null;
  readonly errores: readonly string[];
}

export interface AnalisisCsvCeldas {
  readonly erroresGenerales: readonly string[];
  readonly filas: readonly FilaCsvCelda[];
  readonly valido: boolean;
}

export const TIPOS_VEHICULO: readonly TipoVehiculo[] = ['CARRO', 'MOTO', 'BICICLETA'];
export const CATEGORIAS: readonly CategoriaParqueadero[] = [
  'PRIVADO',
  'COMUNAL',
  'VISITANTE',
  'MOVILIDAD_REDUCIDA',
];

/** Categorías de celda que admite cada modalidad (el backend aplica la misma regla). */
export const CATEGORIAS_POR_MODALIDAD: Record<
  ModalidadParqueadero,
  readonly CategoriaParqueadero[]
> = {
  PRIVADO: ['PRIVADO', 'VISITANTE', 'MOVILIDAD_REDUCIDA'],
  COMUNAL: ['COMUNAL', 'VISITANTE', 'MOVILIDAD_REDUCIDA'],
  MIXTO: CATEGORIAS,
  SIN_PARQUEADERO: [],
};

export const NOMBRE_CATEGORIA_CELDA: Record<CategoriaParqueadero, string> = {
  PRIVADO: 'Privada',
  COMUNAL: 'Comunal',
  VISITANTE: 'Visitantes',
  MOVILIDAD_REDUCIDA: 'Movilidad reducida',
};

const CODIGO = /^[A-Z0-9][A-Z0-9-]{0,19}$/;
const MAX_ZONA = 60;
const COLUMNAS_OBLIGATORIAS = ['codigo', 'zona', 'tipo_vehiculo', 'categoria'] as const;
const COLUMNA_UNIDAD = 'unidad_privada';

/** Normaliza la etiqueta de una unidad para compararla sin importar mayúsculas ni espacios. */
export function normalizarEtiqueta(texto: string): string {
  return texto.trim().replace(/\s+/g, ' ').toUpperCase();
}

/** Código de celda normalizado (el backend lo guarda en mayúsculas). */
export function normalizarCodigo(texto: string): string {
  return texto.trim().toUpperCase();
}

/**
 * Valida una celda (manual o de una fila del CSV) contra el contexto del conjunto.
 * Devuelve los errores en español; la lista vacía significa que es válida.
 */
export function validarCelda(datos: DatosCelda, contexto: ContextoCeldas): string[] {
  const errores: string[] = [];
  if (!CODIGO.test(datos.codigo)) {
    errores.push(
      'El código admite letras, números y guiones, empieza por letra o número (máximo 20).',
    );
  } else if (contexto.codigosUsados.has(datos.codigo)) {
    errores.push(`El código ${datos.codigo} ya existe.`);
  }
  if (!datos.zona.trim()) errores.push('La zona es obligatoria.');
  else if (datos.zona.trim().length > MAX_ZONA)
    errores.push(`La zona admite máximo ${MAX_ZONA} caracteres.`);
  if (!TIPOS_VEHICULO.includes(datos.tipoVehiculo)) {
    errores.push('El tipo de vehículo debe ser CARRO, MOTO o BICICLETA.');
  }
  if (!CATEGORIAS.includes(datos.categoria)) {
    errores.push('La categoría debe ser PRIVADO, COMUNAL, VISITANTE o MOVILIDAD_REDUCIDA.');
  } else if (!CATEGORIAS_POR_MODALIDAD[contexto.modalidad].includes(datos.categoria)) {
    errores.push(
      contexto.modalidad === 'SIN_PARQUEADERO'
        ? 'Elige primero la modalidad de parqueaderos del conjunto.'
        : `La modalidad ${contexto.modalidad} no admite celdas ${datos.categoria}.`,
    );
  }
  if (datos.unidadPrivadaId !== null) {
    if (datos.categoria !== 'PRIVADO')
      errores.push('Solo una celda PRIVADO puede corresponder a una unidad privada.');
    if (!contexto.unidades.some((u) => u.id === datos.unidadPrivadaId)) {
      errores.push('La unidad privada debe ser una unidad PARQUEADERO activa.');
    } else if (contexto.unidadesUsadas.has(datos.unidadPrivadaId)) {
      errores.push('La unidad privada ya corresponde a otra celda.');
    }
  }
  return errores;
}

/** Separa un CSV en filas y campos (coma o punto y coma, comillas dobles opcionales). */
export function leerCsv(contenido: string): string[][] {
  const texto = contenido.replace(/^\uFEFF/, '');
  const primera = texto.split(/\r?\n/, 1)[0] ?? '';
  const separador =
    (primera.match(/;/g)?.length ?? 0) > (primera.match(/,/g)?.length ?? 0) ? ';' : ',';
  const filas: string[][] = [];
  let fila: string[] = [];
  let campo = '';
  let entreComillas = false;
  for (let i = 0; i < texto.length; i++) {
    const c = texto[i];
    if (entreComillas) {
      if (c === '"' && texto[i + 1] === '"') {
        campo += '"';
        i++;
      } else if (c === '"') {
        entreComillas = false;
      } else {
        campo += c;
      }
    } else if (c === '"') {
      entreComillas = true;
    } else if (c === separador) {
      fila.push(campo);
      campo = '';
    } else if (c === '\n' || c === '\r') {
      if (c === '\r' && texto[i + 1] === '\n') i++;
      fila.push(campo);
      filas.push(fila);
      fila = [];
      campo = '';
    } else {
      campo += c;
    }
  }
  if (campo !== '' || fila.length > 0) {
    fila.push(campo);
    filas.push(fila);
  }
  return filas;
}

function aEnum(texto: string): string {
  return texto.trim().toUpperCase().replace(/\s+/g, '_');
}

/** Analiza un CSV de celdas; ver {@link analizarFilasCeldas}. */
export function analizarCsvCeldas(contenido: string, contexto: ContextoCeldas): AnalisisCsvCeldas {
  return analizarFilasCeldas(leerCsv(contenido), contexto);
}

/**
 * Analiza las filas de una hoja de celdas (`codigo,zona,tipo_vehiculo,categoria[,unidad_privada]`),
 * leídas de la plantilla de Excel o de un CSV. `unidad_privada` es la etiqueta de una unidad
 * PARQUEADERO (p. ej. «P 12»). Cada fila se valida contra el conjunto y contra las filas
 * anteriores del mismo archivo.
 */
export function analizarFilasCeldas(
  hoja: readonly (readonly string[])[],
  contexto: ContextoCeldas,
): AnalisisCsvCeldas {
  const filas = hoja
    .map((campos, i) => ({ linea: i + 1, campos: campos.map((c) => c.trim()) }))
    .filter((f) => f.campos.some((c) => c !== ''));
  const encabezado = filas.shift();
  if (!encabezado)
    return { erroresGenerales: ['El archivo está vacío.'], filas: [], valido: false };

  const columnas = encabezado.campos.map((c) => c.toLowerCase());
  const faltantes = COLUMNAS_OBLIGATORIAS.filter((c) => !columnas.includes(c));
  if (faltantes.length > 0) {
    return {
      erroresGenerales: [`Faltan columnas en el encabezado: ${faltantes.join(', ')}.`],
      filas: [],
      valido: false,
    };
  }
  if (filas.length === 0)
    return { erroresGenerales: ['El archivo no tiene celdas.'], filas: [], valido: false };

  const indice = (nombre: string): number => columnas.indexOf(nombre);
  const valor = (campos: string[], nombre: string): string => {
    const i = indice(nombre);
    return i >= 0 ? (campos[i] ?? '') : '';
  };
  const porEtiqueta = new Map(contexto.unidades.map((u) => [normalizarEtiqueta(u.etiqueta), u.id]));
  const codigosUsados = new Set(contexto.codigosUsados);
  const unidadesUsadas = new Set(contexto.unidadesUsadas);

  const resultado: FilaCsvCelda[] = filas.map(({ linea, campos }) => {
    const codigo = normalizarCodigo(valor(campos, 'codigo'));
    const zona = valor(campos, 'zona');
    const tipoVehiculo = valor(campos, 'tipo_vehiculo');
    const categoria = valor(campos, 'categoria');
    const unidadPrivada = valor(campos, COLUMNA_UNIDAD);
    const errores: string[] = [];
    let unidadPrivadaId: string | null = null;
    if (unidadPrivada) {
      unidadPrivadaId = porEtiqueta.get(normalizarEtiqueta(unidadPrivada)) ?? null;
      if (unidadPrivadaId === null)
        errores.push(`No hay una unidad PARQUEADERO activa «${unidadPrivada}».`);
    }
    const datos: DatosCelda = {
      codigo,
      zona: zona.trim(),
      tipoVehiculo: aEnum(tipoVehiculo) as TipoVehiculo,
      categoria: aEnum(categoria) as CategoriaParqueadero,
      unidadPrivadaId,
    };
    errores.push(...validarCelda(datos, { ...contexto, codigosUsados, unidadesUsadas }));
    codigosUsados.add(codigo);
    if (unidadPrivadaId) unidadesUsadas.add(unidadPrivadaId);
    return {
      linea,
      codigo,
      zona,
      tipoVehiculo,
      categoria,
      unidadPrivada,
      datos: errores.length === 0 ? datos : null,
      errores,
    };
  });
  return {
    erroresGenerales: [],
    filas: resultado,
    valido: resultado.every((f) => f.errores.length === 0),
  };
}
