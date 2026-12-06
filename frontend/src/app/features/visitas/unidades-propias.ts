import { computed, inject } from '@angular/core';
import { SesionService } from '../../core/sesion/sesion.service';

export interface UnidadPropia {
  readonly id: string;
  readonly etiqueta: string;
}

/** Unidades donde la persona es residente en el conjunto activo. */
export function unidadesPropias() {
  return unidadesResidente(false);
}

/**
 * Unidades donde la persona vive en el conjunto activo: excluye las del propietario que no
 * reside en ellas (no reserva zonas comunes ni autoriza visitas a nombre de la unidad).
 */
export function unidadesHabitadas() {
  return unidadesResidente(true);
}

function unidadesResidente(soloHabitadas: boolean) {
  const sesion = inject(SesionService);
  return computed<UnidadPropia[]>(() => {
    const vistas = new Map<string, string>();
    for (const m of sesion.membresiasActivas()) {
      if (m.rol === 'RESIDENT' && m.unidadId && (!soloHabitadas || m.resideEnUnidad)) {
        vistas.set(m.unidadId, m.unidad ?? '');
      }
    }
    return [...vistas].map(([id, etiqueta]) => ({ id, etiqueta }));
  });
}
