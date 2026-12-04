import {
  afterNextRender,
  Component,
  computed,
  DestroyRef,
  effect,
  type ElementRef,
  inject,
  input,
  signal,
  untracked,
  viewChild,
} from '@angular/core';
import { TemaService } from '../../core/tema/tema.service';

export interface UsoHora {
  readonly hora: number;
  readonly residentes: number;
  readonly visitantes: number;
}

/** Ajustes rápidos del gráfico (en píxeles CSS y milisegundos). */
const AJUSTES = {
  alto: 240,
  margen: { izq: 40, der: 8, sup: 12, inf: 28 },
  /** Parte de cada franja horaria que ocupan las dos barras juntas. */
  anchoGrupo: 0.7,
  separacionBarras: 2,
  radio: 3,
  lineasGuia: 4,
  duracionEntrada: 600,
  /** Cada cuántas horas se rotula el eje cuando no caben todas. */
  pasoEtiquetas: 3,
} as const;

/** Colores del tema que usa el gráfico; se leen del CSS en cada dibujo (claro u oscuro). */
const TOKENS = {
  residentes: '--mat-sys-primary',
  visitantes: '--mat-sys-tertiary',
  guia: '--mat-sys-outline-variant',
  texto: '--mat-sys-on-surface-variant',
  resalte: '--mat-sys-surface-container-highest',
} as const;
type Colores = Record<keyof typeof TOKENS, string>;

/**
 * Escala con números redondos: el tope y el paso de las líneas guía cubren el máximo con
 * pasos de 1, 2, 2,5 o 5 por potencia de 10 (nunca fracciones: son ocupaciones).
 */
export function escalaRedonda(maximo: number, lineas: number): { tope: number; paso: number } {
  const crudo = Math.max(1, maximo) / Math.max(1, lineas);
  const potencia = 10 ** Math.floor(Math.log10(crudo));
  const paso = Math.max(
    1,
    [1, 2, 2.5, 5, 10].map((f) => f * potencia).find((p) => p >= crudo && Number.isInteger(p)) ??
      10 * potencia,
  );
  return { tope: Math.ceil(Math.max(1, maximo) / paso) * paso, paso };
}

/** Hora (0–23) bajo una coordenada x del área del gráfico, o null fuera de ella. */
export function horaEnPosicion(x: number, inicio: number, ancho: number): number | null {
  if (ancho <= 0 || x < inicio || x >= inicio + ancho) return null;
  return Math.min(23, Math.floor(((x - inicio) / ancho) * 24));
}

function suavizar(t: number): number {
  return 1 - (1 - t) ** 3;
}

/**
 * Uso por hora en Canvas: barras de residentes y visitantes por cada hora del día.
 * Nítido en pantallas de alta densidad, se adapta al ancho, anima la entrada (salvo con
 * movimiento reducido), sigue el tema y se recorre con el puntero o con las flechas.
 * Las cifras también están en la tabla que acompaña al gráfico.
 */
@Component({
  selector: 'tc-grafico-uso-hora',
  template: `
    <div #marco class="tc-grafico">
      <canvas
        #lienzo
        tabindex="0"
        role="img"
        [attr.aria-label]="descripcion()"
        aria-describedby="grafico-uso-ayuda"
        (pointermove)="alMoverPuntero($event)"
        (pointerleave)="activa.set(null)"
        (keydown)="alPulsarTecla($event)"
        (blur)="activa.set(null)"
      ></canvas>
      @if (detalle(); as d) {
        <div
          class="tc-grafico-detalle"
          [class.tc-a-la-izquierda]="d.aLaIzquierda"
          [style.left.px]="d.x"
          [style.top.px]="d.y"
          aria-hidden="true"
        >
          <strong>{{ d.hora }}:00 – {{ d.hora }}:59</strong>
          <span><i class="tc-muestra tc-residentes"></i>Residentes: {{ d.residentes }}</span>
          <span><i class="tc-muestra tc-visitantes"></i>Visitantes: {{ d.visitantes }}</span>
        </div>
      }
    </div>
    <p id="grafico-uso-ayuda" class="sr-only">Usa las flechas izquierda y derecha para recorrer las horas.</p>
    <p class="sr-only" role="status">{{ anuncio() }}</p>
  `,
  styles: `
    .tc-grafico {
      position: relative;
    }

    canvas {
      display: block;
      width: 100%;
      border-radius: var(--tc-radio-s);
      touch-action: pan-y;
    }

    canvas:focus-visible {
      outline: 3px solid var(--mat-sys-primary);
      outline-offset: 2px;
    }

    /* El detalle va al costado de la hora, para no tapar sus barras. */
    .tc-grafico-detalle {
      position: absolute;
      display: grid;
      gap: 0.125rem;
      padding: 0.5rem 0.75rem;
      border-radius: var(--tc-radio-s);
      background: var(--mat-sys-inverse-surface);
      color: var(--mat-sys-inverse-on-surface);
      box-shadow: var(--tc-sombra-2);
      font: var(--mat-sys-body-small);
      font-variant-numeric: tabular-nums;
      white-space: nowrap;
      pointer-events: none;
    }

    .tc-a-la-izquierda {
      transform: translateX(-100%);
    }

    .tc-muestra {
      display: inline-block;
      width: 0.625rem;
      height: 0.625rem;
      margin-inline-end: 0.375rem;
      border-radius: 2px;
      /* Borde claro: la muestra se distingue aunque su color se parezca al fondo del detalle. */
      box-shadow: 0 0 0 1px var(--mat-sys-inverse-on-surface);
    }

    .tc-residentes {
      background: var(--mat-sys-primary);
    }

    .tc-visitantes {
      background: var(--mat-sys-tertiary);
    }
  `,
})
export class GraficoUsoHora {
  readonly uso = input.required<readonly UsoHora[]>();

  private readonly tema = inject(TemaService);
  private readonly marco = viewChild.required<ElementRef<HTMLDivElement>>('marco');
  private readonly lienzo = viewChild.required<ElementRef<HTMLCanvasElement>>('lienzo');

  private readonly ancho = signal(0);
  private readonly progreso = signal(1);
  protected readonly activa = signal<number | null>(null);
  private animacion = 0;

  private readonly maximo = computed(() =>
    Math.max(0, ...this.uso().flatMap((u) => [u.residentes, u.visitantes])),
  );

  protected readonly descripcion = computed(() => {
    const uso = this.uso();
    const pico = (campo: 'residentes' | 'visitantes'): string => {
      const mayor = uso.reduce((a, b) => (b[campo] > a[campo] ? b : a), uso[0]);
      return !mayor || mayor[campo] === 0
        ? 'sin uso'
        : `pico a las ${mayor.hora}:00 con ${mayor[campo]}`;
    };
    return `Uso por hora, barras de 0 a 23 horas. Residentes: ${pico('residentes')}. Visitantes: ${pico('visitantes')}.`;
  });

  protected readonly detalle = computed(() => {
    const hora = this.activa();
    const u = hora === null ? undefined : this.uso().find((x) => x.hora === hora);
    if (hora === null || !u) return null;
    const { izq, der, sup } = AJUSTES.margen;
    const franja = (this.ancho() - izq - der) / 24;
    // En la mitad izquierda del día el detalle va a la derecha de la hora, y al revés.
    const aLaIzquierda = hora >= 12;
    const x = izq + franja * (aLaIzquierda ? hora : hora + 1) + (aLaIzquierda ? -8 : 8);
    return { ...u, x, y: sup, aLaIzquierda };
  });

  protected readonly anuncio = computed(() => {
    const d = this.detalle();
    return d ? `${d.hora}:00: ${d.residentes} residentes y ${d.visitantes} visitantes.` : '';
  });

  constructor() {
    const destruir = inject(DestroyRef);

    afterNextRender(() => {
      const observador = new ResizeObserver(([e]) => this.ancho.set(e.contentRect.width));
      observador.observe(this.marco().nativeElement);
      destruir.onDestroy(() => observador.disconnect());
    });
    destruir.onDestroy(() => cancelAnimationFrame(this.animacion));

    // Datos nuevos: las barras crecen desde la base.
    effect(() => {
      this.uso();
      untracked(() => this.animarEntrada());
    });

    // Se vuelve a dibujar con cada cambio de tamaño, avance, hora activa o tema.
    effect(() => {
      // El tema no entra en el dibujo, pero al cambiar cambian los colores que se leen del CSS.
      this.tema.oscuro();
      this.dibujar(this.ancho(), this.progreso(), this.activa());
    });
  }

  protected alMoverPuntero(evento: PointerEvent): void {
    const { izq, der } = AJUSTES.margen;
    this.activa.set(horaEnPosicion(evento.offsetX, izq, this.ancho() - izq - der));
  }

  protected alPulsarTecla(evento: KeyboardEvent): void {
    const actual = this.activa();
    const destino: Record<string, number> = {
      ArrowRight: actual === null ? 0 : Math.min(23, actual + 1),
      ArrowLeft: actual === null ? 23 : Math.max(0, actual - 1),
      Home: 0,
      End: 23,
    };
    if (!(evento.key in destino)) return;
    evento.preventDefault();
    this.activa.set(destino[evento.key]);
  }

  private animarEntrada(): void {
    cancelAnimationFrame(this.animacion);
    const reducido = globalThis.matchMedia?.('(prefers-reduced-motion: reduce)').matches ?? false;
    if (reducido) {
      this.progreso.set(1);
      return;
    }
    const inicio = performance.now();
    const paso = (ahora: number): void => {
      const t = Math.min(1, (ahora - inicio) / AJUSTES.duracionEntrada);
      this.progreso.set(suavizar(t));
      if (t < 1) this.animacion = requestAnimationFrame(paso);
    };
    this.progreso.set(0);
    this.animacion = requestAnimationFrame(paso);
  }

  /** Lee los colores ya resueltos (los tokens usan `light-dark()`) con un elemento de prueba. */
  private colores(): Colores {
    const prueba = document.createElement('span');
    prueba.style.display = 'none';
    this.marco().nativeElement.append(prueba);
    const leidos = Object.fromEntries(
      Object.entries(TOKENS).map(([clave, token]) => {
        prueba.style.color = `var(${token})`;
        return [clave, getComputedStyle(prueba).color];
      }),
    ) as Colores;
    prueba.remove();
    return leidos;
  }

  private dibujar(ancho: number, progreso: number, activa: number | null): void {
    const lienzo = this.lienzo().nativeElement;
    const ctx = lienzo.getContext('2d');
    if (!ctx || ancho <= 0) return;

    // Alta densidad: el búfer va en píxeles físicos y se dibuja en píxeles CSS.
    const dpr = globalThis.devicePixelRatio || 1;
    const { alto, margen } = AJUSTES;
    lienzo.width = Math.round(ancho * dpr);
    lienzo.height = Math.round(alto * dpr);
    lienzo.style.height = `${alto}px`;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, ancho, alto);

    const c = this.colores();
    const fuente = getComputedStyle(lienzo).fontFamily;
    const areaAncho = ancho - margen.izq - margen.der;
    const areaAlto = alto - margen.sup - margen.inf;
    const base = margen.sup + areaAlto;
    const franja = areaAncho / 24;
    const { tope, paso } = escalaRedonda(this.maximo(), AJUSTES.lineasGuia);
    const yDe = (valor: number): number => base - (valor / tope) * areaAlto;

    // Hora activa: una banda detrás de sus barras.
    if (activa !== null) {
      ctx.fillStyle = c.resalte;
      ctx.beginPath();
      ctx.roundRect(margen.izq + franja * activa, margen.sup, franja, areaAlto, AJUSTES.radio);
      ctx.fill();
    }

    // Líneas guía y su escala.
    ctx.font = `11px ${fuente}`;
    ctx.textAlign = 'right';
    ctx.textBaseline = 'middle';
    ctx.lineWidth = 1;
    for (let valor = 0; valor <= tope; valor += paso) {
      const y = Math.round(yDe(valor)) + 0.5;
      ctx.strokeStyle = c.guia;
      ctx.beginPath();
      ctx.moveTo(margen.izq, y);
      ctx.lineTo(ancho - margen.der, y);
      ctx.stroke();
      ctx.fillStyle = c.texto;
      ctx.fillText(String(valor), margen.izq - 8, y);
    }

    // Barras: residentes y visitantes lado a lado, con la esquina superior redondeada.
    const grupo = franja * AJUSTES.anchoGrupo;
    const barra = Math.max(1, (grupo - AJUSTES.separacionBarras) / 2);
    const radio = Math.min(AJUSTES.radio, barra / 2);
    for (const u of this.uso()) {
      const x0 = margen.izq + franja * u.hora + (franja - grupo) / 2;
      const series: [number, string, number][] = [
        [u.residentes, c.residentes, x0],
        [u.visitantes, c.visitantes, x0 + barra + AJUSTES.separacionBarras],
      ];
      for (const [valor, color, x] of series) {
        const h = (base - yDe(valor)) * progreso;
        if (h <= 0) continue;
        ctx.fillStyle = color;
        ctx.globalAlpha = activa === null || activa === u.hora ? 1 : 0.55;
        ctx.beginPath();
        ctx.roundRect(x, base - h, barra, h, [radio, radio, 0, 0]);
        ctx.fill();
      }
    }
    ctx.globalAlpha = 1;

    // Eje de horas: todas si caben, si no cada pocas horas.
    const cada = franja >= 28 ? 1 : AJUSTES.pasoEtiquetas;
    ctx.textAlign = 'center';
    ctx.textBaseline = 'alphabetic';
    for (let hora = 0; hora < 24; hora += cada) {
      ctx.fillStyle = c.texto;
      ctx.fillText(`${hora}h`, margen.izq + franja * (hora + 0.5), alto - 8);
    }
  }
}
