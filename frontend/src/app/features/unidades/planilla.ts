import { esCorreoValido } from '../../shared/validacion';

/** Columnas editables de la planilla de propietarios, en el orden en que se pegan desde Excel. */
export const COLUMNAS_PLANILLA = ['nombre', 'correo', 'reside'] as const;
export type ColumnaPlanilla = (typeof COLUMNAS_PLANILLA)[number];

export interface FilaPlanilla {
  readonly nombre: string;
  readonly correo: string;
  readonly reside: boolean;
}

/** Texto copiado de una hoja de cálculo (celdas separadas por tabulador, filas por salto de línea). */
export function filasPegadas(texto: string): string[][] {
  const filas = texto.replace(/\r\n?/g, '\n').split('\n');
  while (filas.length > 0 && filas[filas.length - 1].trim() === '') filas.pop();
  return filas.map((fila) => fila.split('\t').map((celda) => celda.trim()));
}

/** Si el texto pegado trae varias celdas (y no es un valor suelto para una sola casilla). */
export function esPegadoDeVariasCeldas(texto: string): boolean {
  return /[\t\n]/.test(texto.replace(/\r?\n$/, ''));
}

/** Interpreta la columna «Reside»: sí/no, x, 1/0, verdadero/falso. `null` si no se entiende. */
export function leerReside(valor: string): boolean | null {
  const v = valor
    .trim()
    .toLowerCase()
    .normalize('NFD')
    .replace(/[̀-ͯ]/g, '');
  if (['si', 's', 'x', '1', 'true', 'verdadero', 'reside'].includes(v)) return true;
  if (['no', 'n', '0', 'false', 'falso', ''].includes(v)) return false;
  return null;
}

/** Fila sin nada escrito: se ignora al registrar. */
export function filaVacia(fila: FilaPlanilla): boolean {
  return !fila.nombre.trim() && !fila.correo.trim();
}

/** Qué le falta a una fila con datos para poder invitar al propietario; vacío si está lista. */
export function problemasDeFila(fila: FilaPlanilla): string[] {
  if (filaVacia(fila)) return [];
  const problemas: string[] = [];
  if (!fila.nombre.trim()) problemas.push('Falta el nombre');
  if (!fila.correo.trim()) problemas.push('Falta el correo');
  else if (!esCorreoValido(fila.correo)) problemas.push('El correo no es válido');
  return problemas;
}
