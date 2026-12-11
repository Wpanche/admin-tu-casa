import { Component, input, output } from '@angular/core';
import type { Configuracion, Solicitud } from '../../core/api/tipos';
import { type CampoEscalar, SeccionEscalares } from './seccion-escalares';

const CAMPOS: readonly CampoEscalar[] = [
  { campo: 'auditores_por_mes', tipo: 'entero', min: 1, max: 5 },
  { campo: 'dias_aceptar', tipo: 'entero', min: 1, max: 10 },
  { campo: 'dias_cierre', tipo: 'entero', min: 1, max: 60 },
  { campo: 'dias_respuesta_hallazgo', tipo: 'entero', min: 1, max: 60 },
  { campo: 'dias_respaldo_pagos', tipo: 'entero', min: 1, max: 90 },
  { campo: 'dias_ligar_debitos', tipo: 'entero', min: 1, max: 60 },
  { campo: 'horas_compromiso_sorteo', tipo: 'entero', min: 1, max: 168 },
  {
    campo: 'umbral_exoneracion',
    tipo: 'entero',
    min: 1,
    max: 1_000_000_000_000,
    anulable: true,
    pesos: true,
  },
  { campo: 'excluir_en_mora', tipo: 'booleano' },
];

/** Propietarios auditores, hallazgos y umbrales de las alertas de control. */
@Component({
  selector: 'tc-seccion-auditoria',
  imports: [SeccionEscalares],
  template: `
    <div class="flex max-w-4xl flex-col gap-2 pt-4">
      <p class="m-0 text-sm">
        Cada mes se sortean propietarios inscritos para revisar egresos, cartera y recaudo. Estas
        reglas vigilan a la administración: todo cambio lo aprueba el consejo.
      </p>
      <tc-seccion-escalares
        seccion="AUDITORIA"
        prefijo="auditoria."
        [campos]="campos"
        [configuracion]="configuracion()"
        [soloLectura]="soloLectura()"
        (propuesta)="propuesta.emit($event)"
      />
    </div>
  `,
})
export class SeccionAuditoria {
  readonly configuracion = input.required<Configuracion>();
  readonly soloLectura = input(false);
  readonly propuesta = output<Solicitud>();

  protected readonly campos = CAMPOS;
}
