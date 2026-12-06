import type { OrigenResidencia, PeriodoResidencia } from '../../core/api/tipos';

/** Por qué empezó un periodo del historial de residencia. */
export const NOMBRE_ORIGEN_RESIDENCIA: Record<OrigenResidencia, string> = {
  REGISTRO: 'Registro del ocupante',
  ADMIN: 'Cambio de la administración',
  ARRIENDO: 'Arriendo de la unidad',
  HOGAR: 'Siguió al titular de su hogar',
};

/** Motivo que se muestra en el historial: el escrito por la administración o el origen. */
export function motivoDePeriodo(periodo: Pick<PeriodoResidencia, 'origen' | 'motivo'>): string {
  return periodo.motivo?.trim() || NOMBRE_ORIGEN_RESIDENCIA[periodo.origen];
}

/** Rango de la fecha efectiva de «Cambiar residencia»: desde el periodo vigente hasta hoy. */
export function rangoFechaEfectiva(
  hoy: string,
  periodoVigente: Pick<PeriodoResidencia, 'desde'> | undefined,
): { min: string | null; max: string } {
  return { min: periodoVigente?.desde ?? null, max: hoy };
}
