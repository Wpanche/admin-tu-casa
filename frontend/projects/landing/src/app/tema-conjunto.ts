import { DOCUMENT } from '@angular/common';
import { inject } from '@angular/core';

/**
 * Enlaces de host para que una página del conjunto tome su color principal: la clase global
 * `tc-tema-conjunto` recalcula los tonos de Material a partir de `--tc-semilla`. Sin color, la
 * página conserva el verde de tuCasa.
 */
export const HOST_TEMA_CONJUNTO = {
  '[class.tc-tema-conjunto]': '!!vitrina()?.colorPrincipal',
  '[style.--tc-semilla]': 'vitrina()?.colorPrincipal ?? null',
};

/** Pinta la barra del navegador del celular con el color del conjunto. */
export function colorDelNavegador(): (color: string | null | undefined) => void {
  const documento = inject(DOCUMENT);
  return (color) => {
    if (!color) return;
    documento
      .querySelectorAll<HTMLMetaElement>('meta[name="theme-color"]')
      .forEach((m) => (m.content = color));
  };
}
