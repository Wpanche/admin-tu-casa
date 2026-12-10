import { DatePipe } from '@angular/common';
import { Component, inject, OnInit, signal } from '@angular/core';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatCardModule } from '@angular/material/card';
import { MatExpansionModule } from '@angular/material/expansion';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { MatSnackBar } from '@angular/material/snack-bar';
import { PlataformaApi } from '../../core/api/plataforma-api';
import type { Politica } from '../../core/api/tipos';
import { SesionService } from '../../core/sesion/sesion.service';
import { mensajeDeError } from '../../shared/errores';
import { VALIDACION } from '../../shared/validacion';
import { Vacio } from '../../shared/vacio';
import { SELECTOR_FECHA } from '../../shared/selectores-fecha';

/** SUPER_ADMIN: versiones de la política de tratamiento de datos. */
@Component({
  selector: 'tc-politicas-datos',
  imports: [SELECTOR_FECHA, ReactiveFormsModule, DatePipe, MatButtonModule, MatCardModule, MatExpansionModule, MatFormFieldModule, MatInputModule, VALIDACION, Vacio],
  template: `
    <h1 class="text-2xl">Política de tratamiento de datos</h1>
    @if (!sesion.perfil()?.politicaDatosPublicada) {
      <p class="tc-error">Aún no hay una política vigente: nadie puede usar la plataforma hasta que se publique.</p>
    }
    <div class="flex max-w-3xl flex-col gap-4">
      <mat-card appearance="outlined">
        <mat-card-header><mat-card-title>Publicar nueva versión</mat-card-title></mat-card-header>
        <mat-card-content class="!pt-4">
          <form [formGroup]="formulario" (ngSubmit)="publicar()" class="flex flex-col gap-2">
            <mat-form-field>
              <mat-label>Versión</mat-label>
              <input matInput formControlName="version" />
              <mat-error tcErrorCampo></mat-error>
            </mat-form-field>
            <mat-form-field>
              <mat-label>Vigente desde (opcional, por defecto hoy)</mat-label>
              <input matInput [matDatepicker]="selectorFecha1" formControlName="vigenteDesde" />
              <mat-datepicker-toggle matIconSuffix [for]="selectorFecha1" />
              <mat-datepicker #selectorFecha1 />
              <mat-error tcErrorCampo></mat-error>
            </mat-form-field>
            <mat-form-field>
              <mat-label>Texto completo de la política</mat-label>
              <textarea matInput formControlName="texto" rows="12"></textarea>
              <mat-error tcErrorCampo></mat-error>
            </mat-form-field>
            @if (error()) {
              <p class="tc-error" role="alert">{{ error() }}</p>
            }
            <button mat-flat-button type="submit" class="self-start" [disabled]="ocupado()">Publicar</button>
          </form>
        </mat-card-content>
      </mat-card>

      <h2 class="text-lg">Versiones publicadas</h2>
      @if (politicas().length === 0) {
        <tc-vacio icono="policy">No hay versiones publicadas.</tc-vacio>
      }
      <mat-accordion>
        @for (p of politicas(); track p.id) {
          <mat-expansion-panel>
            <mat-expansion-panel-header>
              <mat-panel-title>Versión {{ p.version }}</mat-panel-title>
              <mat-panel-description>Vigente desde {{ p.vigenteDesde }} · publicada {{ p.publicadaEn | date: 'medium' }}</mat-panel-description>
            </mat-expansion-panel-header>
            <div class="text-sm whitespace-pre-wrap">{{ p.texto }}</div>
          </mat-expansion-panel>
        }
      </mat-accordion>
    </div>
  `,
})
export class PoliticasDatos implements OnInit {
  protected readonly sesion = inject(SesionService);
  private readonly api = inject(PlataformaApi);
  private readonly avisos = inject(MatSnackBar);

  protected readonly politicas = signal<Politica[]>([]);
  protected readonly ocupado = signal(false);
  protected readonly error = signal('');
  protected readonly formulario = inject(NonNullableFormBuilder).group({
    version: ['', [Validators.required, Validators.maxLength(20)]],
    vigenteDesde: [''],
    texto: ['', Validators.required],
  });

  async ngOnInit(): Promise<void> {
    await this.cargar();
  }

  private async cargar(): Promise<void> {
    try {
      this.politicas.set(await this.api.politicas());
    } catch (error) {
      this.error.set(mensajeDeError(error));
    }
  }

  protected async publicar(): Promise<void> {
    if (this.formulario.invalid) return;
    this.ocupado.set(true);
    this.error.set('');
    const { version, vigenteDesde, texto } = this.formulario.getRawValue();
    try {
      await this.api.publicarPolitica({ version: version.trim(), texto, vigenteDesde: vigenteDesde || null });
      this.formulario.reset();
      this.avisos.open('Política publicada.', 'Cerrar', { duration: 4000 });
      await Promise.all([this.cargar(), this.sesion.cargar()]);
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.ocupado.set(false);
    }
  }
}
