import { Component, computed, inject } from '@angular/core';
import { MatTabsModule } from '@angular/material/tabs';
import { SesionService } from '../../core/sesion/sesion.service';
import { CarteraBandeja } from './cartera-bandeja';
import { CarteraCertificados } from './cartera-certificados';
import { CarteraCuentas } from './cartera-cuentas';
import { CarteraDocumentos } from './cartera-documentos';
import { CarteraExtractos } from './cartera-extractos';
import { CarteraFondo } from './cartera-fondo';
import { CarteraIndicadores } from './cartera-indicadores';
import { CarteraLlavesParqueadero } from './cartera-llaves-parqueadero';

/**
 * Cartera del conjunto. La administración factura, aprueba pagos, importa extractos y emite
 * certificados; el consejo, la auditoría y la revisoría fiscal consultan en solo lectura.
 */
@Component({
  selector: 'tc-admin-cartera',
  imports: [
    MatTabsModule,
    CarteraIndicadores,
    CarteraBandeja,
    CarteraLlavesParqueadero,
    CarteraCuentas,
    CarteraExtractos,
    CarteraFondo,
    CarteraCertificados,
    CarteraDocumentos,
  ],
  template: `
    <h1 class="text-2xl">Cartera</h1>
    @if (!esAdmin()) {
      <p class="tc-aviso max-w-3xl">
        Consulta en solo lectura. Los pagos y la facturación los gestiona la administración.
      </p>
    }
    <mat-tab-group mat-stretch-tabs="false">
      <mat-tab label="Indicadores">
        <ng-template matTabContent><tc-cartera-indicadores /></ng-template>
      </mat-tab>
      <mat-tab label="Pagos por revisar">
        <ng-template matTabContent><tc-cartera-bandeja [esAdmin]="esAdmin()" /></ng-template>
      </mat-tab>
      @if (esAdmin()) {
        <mat-tab label="Llave Bre-B parqueadero">
          <ng-template matTabContent
            ><tc-cartera-llaves-parqueadero [esAdmin]="esAdmin()"
          /></ng-template>
        </mat-tab>
      }
      <mat-tab label="Cuentas de cobro">
        <ng-template matTabContent><tc-cartera-cuentas [esAdmin]="esAdmin()" /></ng-template>
      </mat-tab>
      <mat-tab label="Extractos">
        <ng-template matTabContent><tc-cartera-extractos [esAdmin]="esAdmin()" /></ng-template>
      </mat-tab>
      <mat-tab label="Fondo de imprevistos">
        <ng-template matTabContent><tc-cartera-fondo [esAdmin]="esAdmin()" /></ng-template>
      </mat-tab>
      <mat-tab label="Certificados">
        <ng-template matTabContent><tc-cartera-certificados [esAdmin]="esAdmin()" /></ng-template>
      </mat-tab>
      <mat-tab label="Documentos">
        <ng-template matTabContent><tc-cartera-documentos [esAdmin]="esAdmin()" /></ng-template>
      </mat-tab>
    </mat-tab-group>
  `,
})
export class AdminCartera {
  private readonly sesion = inject(SesionService);
  protected readonly esAdmin = computed(() => this.sesion.roles().has('ADMIN'));
}
