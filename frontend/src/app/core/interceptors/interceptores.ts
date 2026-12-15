import { HttpErrorResponse, type HttpInterceptorFn } from '@angular/common/http';
import { inject } from '@angular/core';
import { Router } from '@angular/router';
import { catchError, from, switchMap, throwError } from 'rxjs';
import { ErrorApi } from '../api/tipos';
import { AutenticacionService } from '../auth/autenticacion.service';
import { CONFIGURACION } from '../config/configuracion';
import { SesionService } from '../sesion/sesion.service';

function esDeLaApi(url: string, apiUrl: string): boolean {
  return url === apiUrl || url.startsWith(`${apiUrl}/`);
}

/** Agrega el access token de Cognito a las peticiones del API de tuCasa. */
export const tokenInterceptor: HttpInterceptorFn = (req, next) => {
  const { apiUrl } = inject(CONFIGURACION);
  if (!esDeLaApi(req.url, apiUrl)) return next(req);
  const auth = inject(AutenticacionService);
  return from(auth.tokenAcceso()).pipe(
    switchMap((token) =>
      next(token ? req.clone({ setHeaders: { Authorization: `Bearer ${token}` } }) : req),
    ),
  );
};

/** Indica al backend el conjunto activo (el backend valida la membresía). */
export const conjuntoInterceptor: HttpInterceptorFn = (req, next) => {
  const { apiUrl } = inject(CONFIGURACION);
  const conjuntoId = inject(SesionService).conjuntoActivoId();
  if (!esDeLaApi(req.url, apiUrl) || !conjuntoId || req.headers.has('X-Conjunto-Id')) {
    return next(req);
  }
  return next(req.clone({ setHeaders: { 'X-Conjunto-Id': conjuntoId } }));
};

/** Nombre de los campos de la API en los mensajes de validación (con su artículo). */
const NOMBRE_CAMPO: Readonly<Record<string, string>> = {
  referencia: 'la referencia',
  nombreVisitante: 'el nombre',
  nombrePersona: 'el nombre',
  nombreCompleto: 'el nombre',
  documentoVisitante: 'el documento',
  documento: 'el documento',
  placaVehiculo: 'la placa',
  placa: 'la placa',
  telefonoVisitante: 'el teléfono',
  telefonoContacto: 'el teléfono',
  email: 'el correo',
  descripcion: 'la descripción',
  observaciones: 'las observaciones',
  remitente: 'el remitente',
  monto: 'el valor',
  valor: 'el valor',
  fecha: 'la fecha',
  fechaPago: 'la fecha del pago',
};

interface ErrorPydantic {
  readonly type?: string;
  readonly loc?: readonly (string | number)[];
  readonly ctx?: { readonly max_length?: number; readonly min_length?: number };
}

/**
 * Mensaje de un 422 de validación de FastAPI (`detail: [{type, loc, ctx}]`): dice qué campo y qué
 * corregir, en lugar de un «Revisa los datos ingresados» que no ayuda.
 */
export function mensajeValidacionApi(cuerpo: unknown): string {
  const generico = 'Revisa los datos ingresados.';
  if (typeof cuerpo !== 'object' || cuerpo === null || !('detail' in cuerpo)) return generico;
  const detalle = (cuerpo as { detail: unknown }).detail;
  const primero = Array.isArray(detalle) ? (detalle[0] as ErrorPydantic | undefined) : undefined;
  const clave = primero?.loc?.at(-1);
  const campo = typeof clave === 'string' ? NOMBRE_CAMPO[clave] : undefined;
  if (!primero || !campo) return generico;
  const Campo = campo.charAt(0).toUpperCase() + campo.slice(1);
  switch (primero.type) {
    case 'string_too_long':
      return `${Campo} admite máximo ${primero.ctx?.max_length} caracteres.`;
    case 'string_too_short':
      return `${Campo} debe tener al menos ${primero.ctx?.min_length} caracteres.`;
    case 'missing':
      return `Falta ${campo}.`;
    default:
      return `Revisa ${campo}.`;
  }
}

function aErrorApi(error: HttpErrorResponse): ErrorApi {
  const cuerpo: unknown = error.error;
  if (typeof cuerpo === 'object' && cuerpo !== null && 'codigo' in cuerpo && 'mensaje' in cuerpo) {
    return new ErrorApi(error.status, String(cuerpo.codigo), String(cuerpo.mensaje));
  }
  if (error.status === 0) {
    return new ErrorApi(0, 'SIN_CONEXION', 'No hay conexión con el servidor.');
  }
  if (error.status === 422) {
    return new ErrorApi(422, 'DATOS_INVALIDOS', mensajeValidacionApi(cuerpo));
  }
  return new ErrorApi(error.status, 'ERROR_INESPERADO', 'Ocurrió un error inesperado.');
}

/** Convierte las respuestas de error en `ErrorApi` y redirige en los casos globales. */
export const erroresInterceptor: HttpInterceptorFn = (req, next) => {
  const { apiUrl } = inject(CONFIGURACION);
  if (!esDeLaApi(req.url, apiUrl)) return next(req);
  const router = inject(Router);
  const sesion = inject(SesionService);
  return next(req).pipe(
    catchError((respuesta: unknown) => {
      if (!(respuesta instanceof HttpErrorResponse)) return throwError(() => respuesta);
      const error = aErrorApi(respuesta);
      if (error.estado === 401) {
        sesion.limpiar();
        void router.navigate(['/auth/login']);
      } else if (error.codigo === 'HABEAS_DATA_REQUERIDO') {
        void router.navigate(['/habeas-data']);
      } else if (error.codigo === 'MFA_REQUERIDO') {
        void router.navigate(['/auth/configurar-mfa']);
      }
      return throwError(() => error);
    }),
  );
};
