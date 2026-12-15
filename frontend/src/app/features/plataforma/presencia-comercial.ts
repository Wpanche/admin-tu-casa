import { Component, inject, OnInit, signal } from '@angular/core';
import {
  type AbstractControl,
  NonNullableFormBuilder,
  ReactiveFormsModule,
  type ValidationErrors,
  Validators,
} from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatSlideToggleModule } from '@angular/material/slide-toggle';
import { MatSnackBar } from '@angular/material/snack-bar';
import { PlataformaApi } from '../../core/api/plataforma-api';
import type { PresenciaComercial } from '../../core/api/tipos';
import { errorEnCampo, mensajeDeError } from '../../shared/errores';
import { VALIDACION } from '../../shared/validacion';
import { whatsappLegible } from '../../shared/whatsapp';
import { whatsappValido } from '../../shared/whatsapp-campo';

/** Enlace https completo, sin espacios (la API exige lo mismo). */
const URL_HTTPS = /^https:\/\/[^\s/]+\.[^\s]+$/i;

function enlaceHttps(control: AbstractControl): ValidationErrors | null {
  const valor = String(control.value ?? '').trim();
  return !valor || URL_HTTPS.test(valor)
    ? null
    : { url: 'Escribe el enlace completo, empezando por https://' };
}

/**
 * WhatsApp, enlace para agendar una demostración y cifras públicas que la página de venta
 * muestra junto al contacto de tuCasa. Solo el súper administrador; cada cambio queda en la
 * auditoría.
 */
@Component({
  selector: 'tc-presencia-comercial',
  imports: [
    ReactiveFormsModule,
    MatButtonModule,
    MatFormFieldModule,
    MatInputModule,
    MatProgressBarModule,
    MatSlideToggleModule,
    VALIDACION,
  ],
  template: `
    <h1 class="text-2xl">Página de venta</h1>
    <p class="max-w-3xl">
      Contacto comercial que ve cualquier visitante de la página de tuCasa, junto al correo y el
      teléfono de los datos de facturación. Lo que dejes vacío no aparece.
    </p>
    @if (cargando()) {
      <mat-progress-bar aria-label="Cargando" mode="indeterminate" />
    }
    @if (error()) {
      <p class="tc-error" role="alert">{{ error() }}</p>
    }
    <form [formGroup]="formulario" class="flex max-w-3xl flex-col gap-1" (ngSubmit)="guardar()">
      <mat-form-field subscriptSizing="dynamic">
        <mat-label>WhatsApp comercial</mat-label>
        <input matInput type="tel" formControlName="whatsapp" maxlength="20" autocomplete="off" />
        <mat-hint
          >Celular de 10 cifras o con indicativo, por ejemplo +57 300 123 4567. La página muestra un
          botón para escribir por WhatsApp.</mat-hint
        >
        <mat-error tcErrorCampo></mat-error>
      </mat-form-field>
      <mat-form-field subscriptSizing="dynamic">
        <mat-label>Enlace para agendar una demostración</mat-label>
        <input matInput type="url" formControlName="urlDemo" maxlength="500" autocomplete="off" />
        <mat-hint
          >Tu agenda en línea (Calendly, Google Calendar…); debe ser un enlace seguro (https). La
          página muestra el botón «Agendar una demostración».</mat-hint
        >
        <mat-error tcErrorCampo></mat-error>
      </mat-form-field>
      <mat-slide-toggle formControlName="mostrarCifrasPublicas" class="my-3">
        Mostrar cuántos conjuntos y viviendas usan tuCasa
      </mat-slide-toggle>
      <p class="tc-secundario m-0 text-sm">
        Las cifras solo aparecen cuando hay al menos 3 conjuntos activos con suscripción en prueba,
        activa o en mora; con menos, la página no las muestra aunque esté activado.
      </p>
      <div class="mt-3">
        <button mat-flat-button type="submit" [disabled]="ocupado() || !vigente()">Guardar</button>
      </div>
    </form>
  `,
})
export class PresenciaComercialPlataforma implements OnInit {
  private readonly api = inject(PlataformaApi);
  private readonly aviso = inject(MatSnackBar);
  protected readonly vigente = signal<PresenciaComercial | null>(null);
  protected readonly cargando = signal(false);
  protected readonly ocupado = signal(false);
  protected readonly error = signal<string | null>(null);
  protected readonly formulario = inject(NonNullableFormBuilder).group({
    whatsapp: ['', [Validators.maxLength(20), whatsappValido]],
    urlDemo: ['', [Validators.maxLength(500), enlaceHttps]],
    mostrarCifrasPublicas: [false],
  });

  ngOnInit(): void {
    void this.cargar();
  }

  private mostrar(p: PresenciaComercial): void {
    this.vigente.set(p);
    this.formulario.reset({
      whatsapp: whatsappLegible(p.whatsapp),
      urlDemo: p.urlDemo ?? '',
      mostrarCifrasPublicas: p.mostrarCifrasPublicas,
    });
  }

  private async cargar(): Promise<void> {
    this.cargando.set(true);
    try {
      this.mostrar(await this.api.presenciaComercial());
    } catch (e) {
      this.error.set(mensajeDeError(e));
    } finally {
      this.cargando.set(false);
    }
  }

  protected async guardar(): Promise<void> {
    if (this.formulario.invalid) return;
    const v = this.formulario.getRawValue();
    this.ocupado.set(true);
    this.error.set(null);
    try {
      this.mostrar(
        await this.api.guardarPresenciaComercial({
          whatsapp: v.whatsapp.trim() || null,
          urlDemo: v.urlDemo.trim() || null,
          mostrarCifrasPublicas: v.mostrarCifrasPublicas,
        }),
      );
      this.aviso.open('Página de venta actualizada.', 'Cerrar', { duration: 4000 });
    } catch (e) {
      const { whatsapp, urlDemo } = this.formulario.controls;
      if (!errorEnCampo(e, { WHATSAPP_INVALIDO: whatsapp, URL_DEMO_INVALIDA: urlDemo })) {
        this.error.set(mensajeDeError(e));
      }
    } finally {
      this.ocupado.set(false);
    }
  }
}
