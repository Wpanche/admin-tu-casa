import { Component, computed, inject } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import {
  MAT_DIALOG_DATA,
  MatDialog,
  MatDialogModule,
  MatDialogRef,
} from '@angular/material/dialog';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { firstValueFrom } from 'rxjs';
import type { Paso } from '../../core/api/tipos';
import { ListaPasos } from '../../shared/primeros-pasos/lista-pasos';
import { TEXTOS_CONJUNTO_ADMIN } from '../../shared/primeros-pasos/textos';

export interface DatosPrimerosPasos {
  readonly pasos: Paso[];
}

/** Pasos obligatorios completos, de 0 a 100. */
export function avancePasos(pasos: readonly Paso[]): number {
  const obligatorios = pasos.filter((p) => p.obligatorio);
  if (obligatorios.length === 0) return 100;
  return (obligatorios.filter((p) => p.estado === 'HECHO').length * 100) / obligatorios.length;
}

/** «2 de 6»: pasos obligatorios completos sobre el total de obligatorios. */
export function conteoPasos(pasos: readonly Paso[]): string {
  const obligatorios = pasos.filter((p) => p.obligatorio);
  return `${obligatorios.filter((p) => p.estado === 'HECHO').length} de ${obligatorios.length}`;
}

/**
 * Primeros pasos de la configuración inicial en un diálogo, para que la pantalla muestre los
 * formularios desde el principio. Al elegir «Ir a…» se cierra y devuelve la clave del paso.
 */
@Component({
  selector: 'tc-dialogo-primeros-pasos',
  imports: [ListaPasos, MatButtonModule, MatDialogModule, MatProgressBarModule],
  template: `
    <h2 mat-dialog-title>Primeros pasos</h2>
    <mat-dialog-content>
      <mat-progress-bar
        class="mb-4"
        mode="determinate"
        [value]="avance()"
        aria-label="Avance de los primeros pasos"
      />
      <tc-lista-pasos
        [pasos]="datos.pasos"
        [textos]="textos"
        quienPuede="ADMINISTRADOR"
        [resumirHechos]="true"
        (ir)="ref.close($event)"
      />
    </mat-dialog-content>
    <mat-dialog-actions align="end">
      <button mat-button type="button" mat-dialog-close>Cerrar</button>
    </mat-dialog-actions>
  `,
})
export class DialogoPrimerosPasos {
  protected readonly datos = inject<DatosPrimerosPasos>(MAT_DIALOG_DATA);
  protected readonly ref = inject<MatDialogRef<DialogoPrimerosPasos, string>>(MatDialogRef);
  protected readonly textos = TEXTOS_CONJUNTO_ADMIN;
  protected readonly avance = computed(() => avancePasos(this.datos.pasos));
}

/** Abre los primeros pasos y devuelve la clave del paso elegido, o `null` si se cierra. */
export async function abrirPrimerosPasos(
  dialogo: MatDialog,
  pasos: Paso[],
): Promise<string | null> {
  const ref = dialogo.open<DialogoPrimerosPasos, DatosPrimerosPasos, string>(DialogoPrimerosPasos, {
    data: { pasos },
    width: '48rem',
    maxWidth: 'calc(100vw - 2rem)',
    autoFocus: 'dialog',
  });
  return (await firstValueFrom(ref.afterClosed())) ?? null;
}
