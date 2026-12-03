import { DatePipe, Location } from '@angular/common';
import {
  Component,
  computed,
  DestroyRef,
  effect,
  ElementRef,
  inject,
  input,
  signal,
  untracked,
  viewChild,
} from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatIconModule } from '@angular/material/icon';
import { LlamadasApi } from '../../core/api/llamadas-api';
import type { ConexionLlamada, Llamada as LlamadaApi } from '../../core/api/tipos';
import { LlamadaEnCursoService } from '../../core/llamadas/llamada-en-curso.service';
import { type ConexionAudio, SalaAudio, SalaAudioChime } from '../../core/llamadas/sala-audio';
import { SesionService } from '../../core/sesion/sesion.service';
import { mensajeDeError } from '../../shared/errores';
import { NOMBRE_ESTADO_LLAMADA } from '../../shared/etiquetas';

/** Cada cuánto se consulta el estado de la llamada (contestada, rechazada, colgada). */
const CONSULTA_MS = 2000;

/** Llamada de audio entre portería y una unidad. */
@Component({
  selector: 'tc-llamada',
  imports: [DatePipe, MatButtonModule, MatIconModule],
  providers: [{ provide: SalaAudio, useClass: SalaAudioChime }],
  template: `
    <section class="mx-auto flex max-w-md flex-col items-center gap-4 pt-8 text-center">
      <mat-icon class="!h-16 !w-16 !text-[64px]" aria-hidden="true">{{ icono() }}</mat-icon>
      <h1 class="m-0 text-2xl">{{ titulo() }}</h1>
      @if (llamada(); as l) {
        <p class="m-0" aria-live="polite">
          {{ estados[l.estado] }}
          @if (l.contestadaEn && conectado()) {
            · desde las {{ l.contestadaEn | date: 'HH:mm' }}
          }
        </p>
      }
      @if (error()) {
        <p class="tc-error" role="alert">{{ error() }}</p>
      }
      <audio #salida autoplay></audio>
      <div class="flex flex-wrap justify-center gap-3">
        @if (puedeContestar()) {
          <button mat-flat-button type="button" [disabled]="ocupado()" (click)="contestar()">
            <mat-icon>call</mat-icon> Contestar
          </button>
          <button mat-button type="button" [disabled]="ocupado()" (click)="rechazar()">Rechazar</button>
        }
        @if (activa()) {
          <button mat-stroked-button type="button" [disabled]="!conectado()" (click)="alternarSilencio()">
            <mat-icon>{{ silenciado() ? 'mic_off' : 'mic' }}</mat-icon> {{ silenciado() ? 'Activar micrófono' : 'Silenciar' }}
          </button>
          <button mat-flat-button type="button" class="tc-boton-peligro" [disabled]="ocupado()" (click)="colgar()">
            <mat-icon>call_end</mat-icon> Colgar
          </button>
        }
        @if (terminada()) {
          <button mat-button type="button" (click)="volver()">Volver</button>
        }
      </div>
      <p class="m-0 text-sm opacity-70">El audio no se graba y nadie ve el número de nadie.</p>
    </section>
  `,
})
export class Llamada {
  readonly llamadaId = input.required<string>();
  /** `contestar` cuando el residente tocó la acción de la notificación. */
  readonly accion = input<string>();

  private readonly api = inject(LlamadasApi);
  private readonly enCurso = inject(LlamadaEnCursoService);
  private readonly sala = inject(SalaAudio);
  private readonly sesion = inject(SesionService);
  private readonly ubicacion = inject(Location);
  private readonly salida = viewChild.required<ElementRef<HTMLAudioElement>>('salida');

  protected readonly estados = NOMBRE_ESTADO_LLAMADA;
  protected readonly llamada = signal<LlamadaApi | null>(null);
  protected readonly conectado = signal(false);
  protected readonly silenciado = signal(false);
  protected readonly ocupado = signal(false);
  protected readonly error = signal('');
  private audio: ConexionAudio | null = null;
  private consulta: ReturnType<typeof setInterval> | null = null;
  private limiteTimbre: ReturnType<typeof setTimeout> | null = null;

  private readonly esGuarda = computed(() => this.sesion.tieneRol('GUARD'));
  protected readonly activa = computed(() => {
    const estado = this.llamada()?.estado;
    return estado === 'CONTESTADA' || (estado === 'TIMBRANDO' && this.esGuarda());
  });
  protected readonly puedeContestar = computed(() => this.llamada()?.estado === 'TIMBRANDO' && !this.esGuarda());
  protected readonly terminada = computed(() => {
    const estado = this.llamada()?.estado;
    return estado !== undefined && estado !== 'TIMBRANDO' && estado !== 'CONTESTADA';
  });
  protected readonly titulo = computed(() => {
    const l = this.llamada();
    if (!l) return 'Llamada';
    return this.esGuarda() ? `Llamando a ${l.unidadEtiqueta}` : 'Portería';
  });
  protected readonly icono = computed(() => {
    const estado = this.llamada()?.estado;
    if (estado === 'TIMBRANDO') return 'ring_volume';
    if (estado === 'CONTESTADA') return 'call';
    return 'call_end';
  });

  constructor() {
    effect(() => {
      const id = this.llamadaId();
      const accion = this.accion();
      untracked(() => void this.iniciar(id, accion));
    });
    inject(DestroyRef).onDestroy(() => {
      this.detenerConsulta();
      // Salir de la pantalla en plena llamada la termina para ambos.
      if (this.activa()) void this.api.colgar(this.llamadaId()).catch(() => undefined);
      void this.cerrarTodo();
    });
  }

  private async iniciar(id: string, accion: string | undefined): Promise<void> {
    this.detenerConsulta();
    await this.cerrarTodo();
    this.error.set('');
    const propia = this.enCurso.tomar(id);
    try {
      if (propia) {
        // Portería creó la llamada: entra a la sala y espera a que contesten.
        this.llamada.set(propia.llamada);
        await this.unirse(propia);
        this.limiteTimbre = setTimeout(() => void this.sinRespuesta(), propia.timbreSegundos * 1000);
      } else {
        this.llamada.set(await this.api.obtener(id));
        if (accion === 'contestar' && this.puedeContestar()) await this.contestar();
      }
    } catch (error) {
      this.error.set(mensajeDeError(error));
    }
    this.consulta = setInterval(() => void this.actualizar(), CONSULTA_MS);
  }

  private async unirse(conexion: ConexionLlamada): Promise<void> {
    try {
      this.audio = await this.sala.conectar(conexion, this.salida().nativeElement, (motivo) => {
        this.conectado.set(false);
        if (motivo === 'ERROR') this.error.set('Se perdió la conexión de audio.');
        void this.actualizar();
      });
      this.conectado.set(true);
    } catch (error) {
      this.error.set(
        error instanceof Error && error.message.includes('micrófono')
          ? error.message
          : 'No se pudo usar el micrófono. Revisa el permiso del navegador.',
      );
      throw error;
    }
  }

  private async actualizar(): Promise<void> {
    const actual = this.llamada();
    if (!actual) return;
    try {
      const llamada = await this.api.obtener(actual.id);
      this.llamada.set(llamada);
      if (llamada.estado !== 'TIMBRANDO' && this.limiteTimbre !== null) {
        clearTimeout(this.limiteTimbre);
        this.limiteTimbre = null;
      }
      if (this.terminada()) {
        this.detenerConsulta();
        await this.cerrarTodo();
      }
    } catch {
      // Reintenta en la próxima consulta.
    }
  }

  private async sinRespuesta(): Promise<void> {
    if (this.llamada()?.estado === 'TIMBRANDO') await this.colgar();
  }

  protected async contestar(): Promise<void> {
    await this.ejecutar(async () => {
      const conexion = await this.api.contestar(this.llamadaId());
      this.llamada.set(conexion.llamada);
      await this.unirse(conexion);
    });
  }

  protected async rechazar(): Promise<void> {
    await this.ejecutar(async () => {
      this.llamada.set(await this.api.rechazar(this.llamadaId()));
      this.detenerConsulta();
    });
  }

  protected async colgar(): Promise<void> {
    await this.ejecutar(async () => {
      this.llamada.set(await this.api.colgar(this.llamadaId()));
      this.detenerConsulta();
      await this.cerrarTodo();
    });
  }

  protected alternarSilencio(): void {
    this.silenciado.update((s) => !s);
    this.audio?.silenciar(this.silenciado());
  }

  protected volver(): void {
    this.ubicacion.back();
  }

  private async ejecutar(accion: () => Promise<void>): Promise<void> {
    this.ocupado.set(true);
    this.error.set('');
    try {
      await accion();
    } catch (error) {
      if (!this.error()) this.error.set(mensajeDeError(error));
    } finally {
      this.ocupado.set(false);
    }
  }

  private detenerConsulta(): void {
    if (this.consulta !== null) clearInterval(this.consulta);
    this.consulta = null;
  }

  private async cerrarTodo(): Promise<void> {
    if (this.limiteTimbre !== null) clearTimeout(this.limiteTimbre);
    this.limiteTimbre = null;
    const audio = this.audio;
    this.audio = null;
    this.conectado.set(false);
    if (audio) await audio.salir().catch(() => undefined);
  }
}
