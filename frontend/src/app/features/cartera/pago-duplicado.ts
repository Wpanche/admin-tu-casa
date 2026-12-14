import type { MatDialog } from '@angular/material/dialog';
import { ErrorApi } from '../../core/api/tipos';
import { confirmar } from '../../shared/dialogo-confirmacion';

/**
 * Registra un pago y, si el servidor avisa que parece repetido (409
 * `PAGO_POSIBLEMENTE_DUPLICADO`: misma unidad, valor y referencia o día), muestra su mensaje y
 * pide confirmar antes de reenviarlo con `confirmarDuplicado`. Un pago aprobado no se puede
 * anular, así que un doble clic no debe convertirse en dos pagos. Devuelve `null` si quien
 * registra decide no enviarlo.
 */
export async function registrarConfirmandoDuplicado<T>(
  dialogo: MatDialog,
  registrar: (confirmarDuplicado: boolean) => Promise<T>,
): Promise<T | null> {
  try {
    return await registrar(false);
  } catch (e) {
    if (!(e instanceof ErrorApi) || e.codigo !== 'PAGO_POSIBLEMENTE_DUPLICADO') throw e;
    const esOtro = await confirmar(dialogo, {
      titulo: '¿Es un pago diferente?',
      mensaje: e.message,
      accion: 'Sí, registrarlo',
    });
    return esOtro ? registrar(true) : null;
  }
}
