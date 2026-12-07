import { Component, input, output } from '@angular/core';
import type { Configuracion, Solicitud } from '../../core/api/tipos';
import { NOMBRE_SISTEMA } from '../asambleas/etiquetas-asambleas';
import { type CampoEscalar, SeccionEscalares } from './seccion-escalares';

// Los mismos rangos que valida el servidor (migración 0033).
const CAMPOS: readonly CampoEscalar[] = [
  {
    campo: 'sistema_votacion',
    tipo: 'opcion',
    opciones: Object.entries(NOMBRE_SISTEMA),
  },
  { campo: 'max_poderes', tipo: 'entero', min: 1, max: 100, anulable: true },
  { campo: 'minutos_tolerancia_quorum', tipo: 'entero', min: 0, max: 120 },
  { campo: 'anios_retencion_poderes', tipo: 'entero', min: 1, max: 20 },
];

/** Reglamento de propiedad horizontal: lo que fija para las asambleas de copropietarios. */
@Component({
  selector: 'tc-seccion-reglamento',
  imports: [SeccionEscalares],
  template: `
    <div class="flex max-w-4xl flex-col gap-2 pt-4">
      <p class="m-0 text-sm">
        Cada asamblea guarda al convocarse los valores vigentes del reglamento: un cambio solo
        aplica a las asambleas que se convoquen después (la segunda convocatoria copia los de la
        primera). El sistema de votación y el límite de poderes por apoderado se pueden ajustar para
        una asamblea. La espera antes de declarar una asamblea sin quórum corre desde la hora
        convocada. Las copias escaneadas de los poderes en papel se borran al cumplirse los años de
        retención, contados desde la fecha de la asamblea; se conserva la constancia de que la
        unidad votó por poder.
      </p>
      <tc-seccion-escalares
        seccion="REGLAMENTO"
        prefijo="reglamento."
        [campos]="campos"
        [configuracion]="configuracion()"
        [soloLectura]="soloLectura()"
        (propuesta)="propuesta.emit($event)"
      />
    </div>
  `,
})
export class SeccionReglamento {
  readonly configuracion = input.required<Configuracion>();
  readonly soloLectura = input(false);
  readonly propuesta = output<Solicitud>();

  protected readonly campos = CAMPOS;
}
