import { describe, expect, it } from 'vitest';
import { acentoPortal, CONTRASTE_AA, contraste, leerHex, variablesAcento } from './color-portal';

const CLARAS = ['#ffffff', '#fbf9f4', '#ece8de'];
const OSCURAS = ['#131714', '#1b211d', '#29312b'];

describe('contraste WCAG', () => {
  it('calcula la razón entre dos colores', () => {
    expect(contraste('#000000', '#ffffff')).toBeCloseTo(21, 5);
    expect(contraste('#ffffff', '#ffffff')).toBeCloseTo(1, 5);
    // El verde de tuCasa sobre blanco (valor conocido ≈ 7,9:1).
    expect(contraste('#1b5e3c', '#ffffff')).toBeGreaterThan(7.5);
  });

  it('lee colores hexadecimales cortos y largos', () => {
    expect(leerHex('#fff')).toEqual([1, 1, 1]);
    expect(leerHex('1565C0')).not.toBeNull();
    expect(leerHex('azul')).toBeNull();
    expect(leerHex('#12345')).toBeNull();
  });
});

describe('acento del portal con el color del conjunto', () => {
  // Colores sugeridos, extremos y colores problemáticos para el contraste (amarillo, cian claro).
  const colores = ['#1565c0', '#c62828', '#455a64', '#ffeb3b', '#00e5ff', '#ffffff', '#000000'];

  it.each(colores)('%s cumple AA en claro y en oscuro', (color) => {
    const acento = acentoPortal(color);
    expect(acento).not.toBeNull();
    const { claro, oscuro } = acento!;
    for (const fondo of CLARAS) {
      expect(contraste(claro.primary, fondo)).toBeGreaterThanOrEqual(CONTRASTE_AA);
    }
    for (const fondo of OSCURAS) {
      expect(contraste(oscuro.primary, fondo)).toBeGreaterThanOrEqual(CONTRASTE_AA);
    }
    expect(contraste(claro.onPrimary, claro.primary)).toBeGreaterThanOrEqual(CONTRASTE_AA);
    expect(contraste(oscuro.onPrimary, oscuro.primary)).toBeGreaterThanOrEqual(CONTRASTE_AA);
    expect(contraste(claro.onPrimaryContainer, claro.primaryContainer)).toBeGreaterThanOrEqual(
      CONTRASTE_AA,
    );
    expect(contraste(oscuro.onPrimaryContainer, oscuro.primaryContainer)).toBeGreaterThanOrEqual(
      CONTRASTE_AA,
    );
  });

  it('un amarillo vivo se oscurece en claro en lugar de usarse tal cual', () => {
    const acento = acentoPortal('#ffeb3b')!;
    expect(acento.claro.primary).not.toBe('#ffeb3b');
    expect(contraste('#ffeb3b', '#ffffff')).toBeLessThan(CONTRASTE_AA);
  });

  it('conserva el tono: el azul sigue siendo azul', () => {
    const [r, g, b] = leerHex(acentoPortal('#1565c0')!.claro.primary)!;
    expect(b).toBeGreaterThan(r);
    expect(b).toBeGreaterThan(g);
  });

  it('sin color o con un color inválido no se aplica', () => {
    expect(acentoPortal(null)).toBeNull();
    expect(acentoPortal('')).toBeNull();
    expect(acentoPortal('rojo')).toBeNull();
  });

  it('arma las variables de Material con light-dark()', () => {
    const variables = variablesAcento(acentoPortal('#1565c0')!);
    expect(Object.keys(variables)).toEqual([
      '--mat-sys-primary',
      '--mat-sys-on-primary',
      '--mat-sys-primary-container',
      '--mat-sys-on-primary-container',
    ]);
    expect(variables['--mat-sys-primary']).toMatch(/^light-dark\(#[0-9a-f]{6}, #[0-9a-f]{6}\)$/);
  });
});
