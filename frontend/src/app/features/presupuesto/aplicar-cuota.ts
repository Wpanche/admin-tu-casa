import type { CambioPropuesto, Configuracion } from '../../core/api/tipos';

const CONCEPTO = 'cartera.concepto.';
const CONCEPTO_NUEVO = 'cartera.concepto.nuevo.';
const FONDO = 'cartera.porcentaje_fondo_imprevistos';

/** Nombre y clave del concepto que se crea si el conjunto aún no tiene cuota ordinaria. */
export const NOMBRE_CUOTA = 'Cuota de administración';
const CLAVE_CUOTA = 'cuota-de-administracion';

interface ValorConcepto {
  readonly nombre: string;
  readonly tipo: string;
  readonly porCoeficiente: boolean;
  readonly valorBase: number | null;
  readonly activo: boolean;
}

export type PlanCuota =
  | { readonly cambios: CambioPropuesto[]; readonly concepto: string; readonly crea: boolean }
  | { readonly error: string };

function esConcepto(valor: unknown): valor is ValorConcepto {
  return typeof valor === 'object' && valor !== null && 'porCoeficiente' in valor;
}

/**
 * Cambios de configuración que llevan la cuota del presupuesto aprobado a la facturación: el
 * valor base del concepto ordinario que se reparte por coeficiente (o uno nuevo, si no hay) y,
 * si cambió, el porcentaje del fondo de imprevistos. Si hay varios conceptos ordinarios por
 * coeficiente no se adivina cuál ajustar: se pide hacerlo en la configuración.
 */
export function planAplicarCuota(
  configuracion: Configuracion,
  cuotaMensual: number,
  porcentajeFondo: string,
): PlanCuota {
  const parametros = configuracion.secciones.find((s) => s.seccion === 'CARTERA')?.parametros ?? [];
  const ordinarios = parametros.filter(
    (p) =>
      p.parametro.startsWith(CONCEPTO) &&
      !p.parametro.startsWith(CONCEPTO_NUEVO) &&
      esConcepto(p.valor) &&
      p.valor.activo &&
      p.valor.tipo === 'ORDINARIA' &&
      p.valor.porCoeficiente,
  );
  if (ordinarios.length > 1) {
    return {
      error:
        'Hay varios conceptos de cuota ordinaria por coeficiente. Ajusta sus valores en ' +
        'Configuración › Cartera para que sumen la cuota del presupuesto.',
    };
  }
  const fondo = parametros.find((p) => p.parametro === FONDO);
  const cambiaFondo = fondo !== undefined && Number(fondo.valor) !== Number(porcentajeFondo);
  const tocados = [...ordinarios, ...(cambiaFondo && fondo ? [fondo] : [])];
  if (tocados.some((p) => p.pendiente)) {
    return {
      error:
        'Ya hay una solicitud pendiente sobre la cuota o el fondo de imprevistos. Espera a que ' +
        'el consejo la resuelva.',
    };
  }

  const cambios: CambioPropuesto[] = [];
  const [actual] = ordinarios;
  let concepto = NOMBRE_CUOTA;
  if (actual && esConcepto(actual.valor)) {
    concepto = actual.valor.nombre;
    cambios.push({
      parametro: actual.parametro,
      valor: { ...actual.valor, valorBase: cuotaMensual },
    });
  } else {
    cambios.push({
      parametro: `${CONCEPTO_NUEVO}${CLAVE_CUOTA}`,
      valor: {
        nombre: NOMBRE_CUOTA,
        tipo: 'ORDINARIA',
        porCoeficiente: true,
        valorBase: cuotaMensual,
      },
    });
  }
  if (cambiaFondo) cambios.push({ parametro: FONDO, valor: porcentajeFondo });
  return { cambios, concepto, crea: actual === undefined };
}
