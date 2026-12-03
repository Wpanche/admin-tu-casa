import { DatePipe } from '@angular/common';
import { Component, inject } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MAT_DIALOG_DATA, MatDialog, MatDialogModule } from '@angular/material/dialog';
import { firstValueFrom } from 'rxjs';
import type { Cobro } from '../../core/api/tipos';
import { NOMBRE_TIPO_VEHICULO } from '../../shared/etiquetas';
import { formatearMinutos, formatearPesos } from './residente-formato';

/** Confirma el valor liquidado antes de ir al checkout de Wompi. Devuelve `true` si acepta. */
@Component({
  selector: 'tc-residente-dialogo-pago',
  imports: [DatePipe, MatDialogModule, MatButtonModule],
  template: `
    <h2 mat-dialog-title>Pagar el parqueadero de tu visita</h2>
    <mat-dialog-content class="flex flex-col gap-2">
      <p class="m-0 text-3xl font-medium" aria-label="Valor a pagar">{{ valor }}</p>
      <dl class="m-0 grid grid-cols-[auto_1fr] gap-x-4 gap-y-1">
        <dt>Celda</dt>
        <dd class="m-0">{{ cobro.parqueaderoCodigo }}</dd>
        <dt>Vehículo</dt>
        <dd class="m-0">{{ cobro.placa ?? 'Sin placa' }} · {{ tipos[cobro.tipoVehiculo] }}</dd>
        <dt>Desde</dt>
        <dd class="m-0">{{ cobro.entrada | date: 'dd/MM HH:mm' }}</dd>
        <dt>Liquidado a las</dt>
        <dd class="m-0">{{ cobro.salida | date: 'dd/MM HH:mm' }}</dd>
        <dt>Tiempo cobrado</dt>
        <dd class="m-0">{{ minutosCobrados }}</dd>
      </dl>
      <p class="tc-aviso m-0">
        El valor queda fijo en este momento: si tu visitante sigue en el conjunto después de pagar, no se le cobra
        el tiempo adicional. Pagas en la página segura de Wompi y vuelves al comprobante.
      </p>
    </mat-dialog-content>
    <mat-dialog-actions align="end">
      <button mat-button type="button" [mat-dialog-close]="false">Cancelar</button>
      <button mat-flat-button type="button" [mat-dialog-close]="true">Ir a pagar {{ valor }}</button>
    </mat-dialog-actions>
  `,
})
export class ResidenteDialogoPago {
  protected readonly cobro = inject<Cobro>(MAT_DIALOG_DATA);
  protected readonly tipos = NOMBRE_TIPO_VEHICULO;
  protected readonly valor = formatearPesos(this.cobro.valorFinal);
  protected readonly minutosCobrados = formatearMinutos(this.cobro.minutosCobrados);
}

export async function confirmarPago(dialogo: MatDialog, cobro: Cobro): Promise<boolean> {
  const ref = dialogo.open<ResidenteDialogoPago, Cobro, boolean>(ResidenteDialogoPago, { data: cobro, width: '32rem' });
  return (await firstValueFrom(ref.afterClosed())) === true;
}
