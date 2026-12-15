/**
 * Color del conjunto como acento del portal. Del color que la administración eligió para su
 * página pública se toma el tono (y un croma limitado) y se fija la luminosidad, igual que la
 * clase `tc-tema-conjunto` de la página pública; luego se comprueba el contraste WCAG AA contra
 * las superficies reales del portal y, si no alcanza, se oscurece (claro) o aclara (oscuro)
 * hasta cumplir. Si ni así cumple, no se aplica y el portal conserva el verde de tuCasa.
 */

/** Contraste mínimo para texto normal (WCAG 2.2, criterio 1.4.3, nivel AA). */
export const CONTRASTE_AA = 4.5;

/** Superficies del portal sobre las que se escribe con el color primario (styles.scss). */
const SUPERFICIES_CLARAS = ['#ffffff', '#fbf9f4', '#ece8de'] as const;
const SUPERFICIES_OSCURAS = ['#131714', '#1b211d', '#29312b'] as const;

interface Oklch {
  readonly l: number;
  readonly c: number;
  readonly h: number;
}

type Rgb = readonly [number, number, number];

/** Los tokens de Material que cambian, para un esquema (claro u oscuro). */
export interface AcentoEsquema {
  readonly primary: string;
  readonly onPrimary: string;
  readonly primaryContainer: string;
  readonly onPrimaryContainer: string;
}

export interface AcentoPortal {
  readonly claro: AcentoEsquema;
  readonly oscuro: AcentoEsquema;
}

/** «#1565c0» o «#16c» → canales sRGB de 0 a 1; `null` si no es un color hexadecimal. */
export function leerHex(hex: string): Rgb | null {
  const texto = hex.trim().replace(/^#/, '');
  if (!/^([0-9a-f]{3}|[0-9a-f]{6})$/i.test(texto)) return null;
  const largo = texto.length === 3 ? [...texto].map((c) => c + c).join('') : texto;
  return [0, 2, 4].map((i) => parseInt(largo.slice(i, i + 2), 16) / 255) as unknown as Rgb;
}

function aHex(rgb: Rgb): string {
  return (
    '#' +
    rgb
      .map((c) =>
        Math.round(Math.min(1, Math.max(0, c)) * 255)
          .toString(16)
          .padStart(2, '0'),
      )
      .join('')
  );
}

function lineal(c: number): number {
  return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
}

function gamma(c: number): number {
  return c <= 0.0031308 ? c * 12.92 : 1.055 * c ** (1 / 2.4) - 0.055;
}

/** Luminancia relativa (WCAG) de un color sRGB. */
function luminancia(rgb: Rgb): number {
  const [r, g, b] = rgb.map(lineal);
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

/** Razón de contraste WCAG entre dos colores hexadecimales (de 1 a 21). */
export function contraste(a: string, b: string): number {
  const la = luminancia(leerHex(a) ?? [0, 0, 0]);
  const lb = luminancia(leerHex(b) ?? [0, 0, 0]);
  return (Math.max(la, lb) + 0.05) / (Math.min(la, lb) + 0.05);
}

function aOklch(rgb: Rgb): Oklch {
  const [r, g, b] = rgb.map(lineal);
  const l = Math.cbrt(0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b);
  const m = Math.cbrt(0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b);
  const s = Math.cbrt(0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b);
  const L = 0.2104542553 * l + 0.793617785 * m - 0.0040720468 * s;
  const A = 1.9779984951 * l - 2.428592205 * m + 0.4505937099 * s;
  const B = 0.0259040371 * l + 0.7827717662 * m - 0.808675766 * s;
  return { l: L, c: Math.hypot(A, B), h: Math.atan2(B, A) };
}

/** OKLCH → sRGB lineal sin recortar (puede salirse de 0..1 si el color no cabe en sRGB). */
function oklchALineal({ l, c, h }: Oklch): Rgb {
  const A = c * Math.cos(h);
  const B = c * Math.sin(h);
  const l3 = (l + 0.3963377774 * A + 0.2158037573 * B) ** 3;
  const m3 = (l - 0.1055613458 * A - 0.0638541728 * B) ** 3;
  const s3 = (l - 0.0894841775 * A - 1.291485548 * B) ** 3;
  return [
    4.0767416621 * l3 - 3.3077115913 * m3 + 0.2309699292 * s3,
    -1.2684380046 * l3 + 2.6097574011 * m3 - 0.3413193965 * s3,
    -0.0041960863 * l3 - 0.7034186147 * m3 + 1.707614701 * s3,
  ];
}

/** Color con la luminosidad dada; baja el croma hasta que quepa en sRGB (conserva el tono). */
function tono(base: Oklch, l: number, cromaMax: number): string {
  let c = Math.min(base.c, cromaMax);
  for (;;) {
    const rgb = oklchALineal({ l, c, h: base.h });
    if (rgb.every((v) => v >= -1e-4 && v <= 1 + 1e-4) || c <= 0)
      return aHex(rgb.map(gamma) as unknown as Rgb);
    c = Math.max(0, c - 0.005);
  }
}

/**
 * Busca, desde la luminosidad sugerida y en pasos de `paso`, el primer tono que contraste AA con
 * todos los fondos. `null` si llega al límite sin cumplir.
 */
function conContraste(
  base: Oklch,
  desde: number,
  hasta: number,
  cromaMax: number,
  fondos: readonly string[],
): string | null {
  const paso = desde > hasta ? -0.02 : 0.02;
  for (let l = desde; paso < 0 ? l >= hasta : l <= hasta; l += paso) {
    const color = tono(base, l, cromaMax);
    if (fondos.every((f) => contraste(color, f) >= CONTRASTE_AA)) return color;
  }
  return null;
}

/**
 * Tokens de acento del portal a partir del color del conjunto, o `null` si el color no es válido
 * o no se logra un contraste AA (entonces el portal se queda con su verde).
 */
export function acentoPortal(color: string | null | undefined): AcentoPortal | null {
  const rgb = color ? leerHex(color) : null;
  if (!rgb) return null;
  const base = aOklch(rgb);

  // Claro: primario oscuro (texto y botones sobre superficies claras, con texto blanco encima).
  const primaryClaro = conContraste(base, 0.46, 0.3, 0.17, SUPERFICIES_CLARAS);
  const contenedorClaro = tono(base, 0.92, 0.06);
  const sobreContenedorClaro = conContraste(base, 0.3, 0.16, 0.1, [contenedorClaro]);
  // Oscuro: primario claro sobre superficies oscuras, con texto muy oscuro encima.
  const primaryOscuro = conContraste(base, 0.82, 0.94, 0.1, SUPERFICIES_OSCURAS);
  const contenedorOscuro = tono(base, 0.36, 0.08);
  const sobreContenedorOscuro = conContraste(base, 0.92, 0.98, 0.05, [contenedorOscuro]);
  if (!primaryClaro || !sobreContenedorClaro || !primaryOscuro || !sobreContenedorOscuro) {
    return null;
  }
  const sobrePrimarioOscuro = conContraste(base, 0.24, 0.1, 0.06, [primaryOscuro]);
  if (!sobrePrimarioOscuro || contraste(primaryClaro, '#ffffff') < CONTRASTE_AA) return null;
  return {
    claro: {
      primary: primaryClaro,
      onPrimary: '#ffffff',
      primaryContainer: contenedorClaro,
      onPrimaryContainer: sobreContenedorClaro,
    },
    oscuro: {
      primary: primaryOscuro,
      onPrimary: sobrePrimarioOscuro,
      primaryContainer: contenedorOscuro,
      onPrimaryContainer: sobreContenedorOscuro,
    },
  };
}

/** Propiedades CSS (`--mat-sys-*`) que aplican el acento en claro y oscuro con `light-dark()`. */
export function variablesAcento(acento: AcentoPortal): Record<string, string> {
  const par = (clave: keyof AcentoEsquema): string =>
    `light-dark(${acento.claro[clave]}, ${acento.oscuro[clave]})`;
  return {
    '--mat-sys-primary': par('primary'),
    '--mat-sys-on-primary': par('onPrimary'),
    '--mat-sys-primary-container': par('primaryContainer'),
    '--mat-sys-on-primary-container': par('onPrimaryContainer'),
  };
}
