import { computed, inject } from '@angular/core';
import { SesionService } from '../../core/sesion/sesion.service';

export interface UnidadPropia {
  readonly id: string;
  readonly etiqueta: string;
}

/**
 * Unidades donde la persona es residente en el conjunto activo. Con `soloHabitadas`, solo las
 * que habita: el propietario que no vive en la unidad no recibe domicilios ni atiende un
 * emprendimiento desde ella.
 */
export function unidadesPropias(soloHabitadas = false) {
  const sesion = inject(SesionService);
  return computed<UnidadPropia[]>(() => {
    const vistas = new Map<string, string>();
    for (const m of sesion.membresiasActivas()) {
      if (m.rol !== 'RESIDENT' || !m.unidadId) continue;
      if (soloHabitadas && !m.resideEnUnidad) continue;
      vistas.set(m.unidadId, m.unidad ?? '');
    }
    return [...vistas].map(([id, etiqueta]) => ({ id, etiqueta }));
  });
}
