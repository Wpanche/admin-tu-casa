import { DOCUMENT } from '@angular/common';
import { computed, effect, Injectable, inject, signal } from '@angular/core';

/** Cómo se elige entre claro y oscuro: lo que diga el sistema o una elección fija. */
export type PreferenciaTema = 'sistema' | 'claro' | 'oscuro';

export const PREFERENCIAS_TEMA: readonly PreferenciaTema[] = ['sistema', 'claro', 'oscuro'];

const CLAVE = 'tc-tema';
const CONSULTA_OSCURO = '(prefers-color-scheme: dark)';

export function esPreferenciaTema(valor: unknown): valor is PreferenciaTema {
  return PREFERENCIAS_TEMA.includes(valor as PreferenciaTema);
}

/**
 * Tema claro u oscuro del portal. La elección se guarda solo en este navegador (es una
 * comodidad del dispositivo, no un dato de la cuenta) y se aplica con `data-tema` en `<html>`,
 * que fija `color-scheme`; los tokens de Material usan `light-dark()` y cambian solos.
 */
@Injectable({ providedIn: 'root' })
export class TemaService {
  private readonly documento = inject(DOCUMENT);
  private readonly ventana = this.documento.defaultView;
  private readonly consulta = this.ventana?.matchMedia?.(CONSULTA_OSCURO) ?? null;
  private readonly sistemaOscuro = signal(this.consulta?.matches ?? false);

  readonly preferencia = signal<PreferenciaTema>(this.leer());
  /** Si la pantalla se ve oscura ahora, sea por elección o por el sistema. */
  readonly oscuro = computed(() => {
    const p = this.preferencia();
    return p === 'oscuro' || (p === 'sistema' && this.sistemaOscuro());
  });

  constructor() {
    this.consulta?.addEventListener('change', (e) => this.sistemaOscuro.set(e.matches));
    // Se aplica ya, antes del primer pintado del portal, para no mostrar el otro tema un instante.
    this.aplicar(this.preferencia(), this.oscuro());
    effect(() => this.aplicar(this.preferencia(), this.oscuro()));
  }

  elegir(preferencia: PreferenciaTema): void {
    this.preferencia.set(preferencia);
    try {
      if (preferencia === 'sistema') this.ventana?.localStorage.removeItem(CLAVE);
      else this.ventana?.localStorage.setItem(CLAVE, preferencia);
    } catch {
      // Sin almacenamiento (navegación privada): la elección dura lo que la pestaña.
    }
  }

  private leer(): PreferenciaTema {
    try {
      const guardada = this.ventana?.localStorage.getItem(CLAVE);
      return esPreferenciaTema(guardada) ? guardada : 'sistema';
    } catch {
      return 'sistema';
    }
  }

  private aplicar(preferencia: PreferenciaTema, oscuro: boolean): void {
    const raiz = this.documento.documentElement;
    if (preferencia === 'sistema') delete raiz.dataset['tema'];
    else raiz.dataset['tema'] = preferencia;
    // El color de la barra del navegador sigue la elección: con una elección fija, ambas
    // etiquetas toman el color de ese esquema (los dos colores vienen de index.html).
    const etiquetas = Array.from(
      this.documento.querySelectorAll<HTMLMetaElement>('meta[name="theme-color"][media]'),
    );
    for (const meta of etiquetas) {
      meta.dataset['original'] ??= meta.content;
    }
    const delEsquema = (esOscuro: boolean) =>
      etiquetas.find((m) => m.media.includes('dark') === esOscuro)?.dataset['original'];
    for (const meta of etiquetas) {
      meta.content =
        (preferencia === 'sistema' ? meta.dataset['original'] : delEsquema(oscuro)) ?? meta.content;
    }
  }
}
