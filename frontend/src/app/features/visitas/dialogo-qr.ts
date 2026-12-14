import { DatePipe } from '@angular/common';
import { Component, ElementRef, inject, viewChild } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MAT_DIALOG_DATA, MatDialogModule } from '@angular/material/dialog';
import { MatIconModule } from '@angular/material/icon';
import { MatSnackBar } from '@angular/material/snack-bar';
import { QRCodeComponent } from 'angularx-qrcode';
import type { Visita } from '../../core/api/tipos';
import { SesionService } from '../../core/sesion/sesion.service';

const FORMATO = new Intl.DateTimeFormat('es-CO', { dateStyle: 'medium', timeStyle: 'short' });

/** Mensaje para el visitante con el código corto y las condiciones de ingreso. */
export function mensajeParaVisitante(visita: Visita, conjunto: string): string {
  const desde = FORMATO.format(new Date(visita.fechaInicio));
  const hasta = FORMATO.format(new Date(visita.fechaFin));
  return (
    `Hola ${visita.nombreVisitante ?? ''}. Autoricé tu ingreso a ${conjunto} (${visita.unidadEtiqueta}) ` +
    `desde ${desde} hasta ${hasta}. En portería muestra el código QR o di el código ${visita.codigoCorto} ` +
    'y presenta tu documento de identidad.'
  );
}

/** Código QR y código corto de una visita, con opciones para compartirlos con el visitante. */
@Component({
  selector: 'tc-dialogo-qr',
  imports: [DatePipe, MatDialogModule, MatButtonModule, MatIconModule, QRCodeComponent],
  template: `
    <h2 mat-dialog-title>Autorización de {{ visita.nombreVisitante }}</h2>
    <mat-dialog-content class="flex flex-col items-center gap-2">
      <div #qr>
        <qrcode
          role="img"
          aria-label="Código QR de la visita"
          [qrdata]="visita.codigoQr ?? ''"
          [width]="240"
          [margin]="2"
          errorCorrectionLevel="M"
          elementType="canvas"
          ariaLabel="Código QR de la visita"
        />
      </div>
      <p class="m-0 text-sm">Código corto</p>
      <p class="m-0 font-mono text-3xl tracking-widest" aria-live="polite">{{ visita.codigoCorto }}</p>
      <p class="m-0 text-center text-sm">
        {{ visita.unidadEtiqueta }} · válido del {{ visita.fechaInicio | date: 'dd/MM/yyyy HH:mm' }}
        al {{ visita.fechaFin | date: 'dd/MM/yyyy HH:mm' }}
      </p>
      <p class="m-0 text-center text-sm">El visitante debe presentar su documento de identidad en portería.</p>
    </mat-dialog-content>
    <mat-dialog-actions>
      <button mat-button type="button" mat-dialog-close>Cerrar</button>
      <a mat-button [href]="enlaceWhatsapp()" target="_blank" rel="noopener">
        <mat-icon>chat</mat-icon> WhatsApp
      </a>
      <button mat-flat-button type="button" (click)="compartir()"><mat-icon>share</mat-icon> Compartir</button>
    </mat-dialog-actions>
  `,
})
export class DialogoQr {
  protected readonly visita = inject<Visita>(MAT_DIALOG_DATA);
  private readonly sesion = inject(SesionService);
  private readonly avisos = inject(MatSnackBar);
  private readonly contenedor = viewChild.required<ElementRef<HTMLElement>>('qr');

  private mensaje(): string {
    return mensajeParaVisitante(this.visita, this.sesion.conjuntoActivo()?.nombre ?? '');
  }

  /** Abre WhatsApp con el mensaje; si el visitante tiene teléfono, directo a su chat. */
  protected enlaceWhatsapp(): string {
    const telefono = (this.visita.telefonoVisitante ?? '').replace(/\D/g, '');
    const destino = telefono ? (telefono.length === 10 ? `57${telefono}` : telefono) : '';
    return `https://wa.me/${destino}?text=${encodeURIComponent(this.mensaje())}`;
  }

  private async imagenQr(): Promise<File | null> {
    const lienzo = this.contenedor().nativeElement.querySelector('canvas');
    if (!lienzo) return null;
    const blob = await new Promise<Blob | null>((listo) => lienzo.toBlob(listo, 'image/png'));
    return blob ? new File([blob], `visita-${this.visita.codigoCorto}.png`, { type: 'image/png' }) : null;
  }

  /** Comparte el QR como imagen junto con el mensaje (hoja de compartir del sistema). */
  protected async compartir(): Promise<void> {
    const texto = this.mensaje();
    try {
      const imagen = await this.imagenQr();
      const conImagen = imagen ? { files: [imagen], text: texto } : null;
      if (conImagen && navigator.canShare?.(conImagen)) {
        await navigator.share(conImagen);
      } else if (typeof navigator.share === 'function') {
        await navigator.share({ text: texto });
      } else {
        await navigator.clipboard.writeText(texto);
        this.avisos.open('Mensaje copiado. Pégalo en el chat con tu visitante.', 'Cerrar', { duration: 5000 });
      }
    } catch (error) {
      if (error instanceof DOMException && error.name === 'AbortError') return;
      this.avisos.open('No se pudo compartir. Usa el botón de WhatsApp.', 'Cerrar', { duration: 5000 });
    }
  }
}
