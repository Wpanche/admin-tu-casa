import { Component, inject, signal } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatDialogModule, MatDialogRef } from '@angular/material/dialog';
import { BarcodeFormat } from '@zxing/library';
import { ZXingScannerModule } from '@zxing/ngx-scanner';

/** Lee un código QR con la cámara de la tableta y devuelve su contenido. */
@Component({
  selector: 'tc-dialogo-escaner',
  imports: [MatDialogModule, MatButtonModule, ZXingScannerModule],
  template: `
    <h2 mat-dialog-title>Escanear código QR</h2>
    <mat-dialog-content>
      @if (sinCamara()) {
        <p class="tc-error" role="alert">
          No hay cámara disponible o no se concedió el permiso. Usa el lector físico o escribe el código corto.
        </p>
      } @else {
        <zxing-scanner
          class="block w-full max-w-md"
          [formats]="formatos"
          [tryHarder]="true"
          (scanSuccess)="leido($event)"
          (camerasNotFound)="sinCamara.set(true)"
          (permissionResponse)="sinCamara.set(!$event)"
        />
        <p class="text-sm">Acerca el código QR del visitante a la cámara.</p>
      }
    </mat-dialog-content>
    <mat-dialog-actions>
      <button mat-button type="button" mat-dialog-close>Cancelar</button>
    </mat-dialog-actions>
  `,
})
export class DialogoEscaner {
  private readonly ref = inject<MatDialogRef<DialogoEscaner, string>>(MatDialogRef);
  protected readonly formatos = [BarcodeFormat.QR_CODE];
  protected readonly sinCamara = signal(false);
  private cerrado = false;

  protected leido(valor: string): void {
    if (this.cerrado) return;
    this.cerrado = true;
    this.ref.close(valor);
  }
}
