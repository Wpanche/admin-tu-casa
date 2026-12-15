import { Dialog } from '@angular/cdk/dialog';
import type { Provider } from '@angular/core';
import {
  MAT_FORM_FIELD_DEFAULT_OPTIONS,
  type MatFormFieldDefaultOptions,
} from '@angular/material/form-field';
import { MatDialog } from '@angular/material/dialog';
import { proveerSelectoresFecha } from './selectores-fecha';

/**
 * Proveedores de Material para todo el portal. Van en la ruta raíz perezosa (`rutas-portal.ts`)
 * y no en `app.config.ts`: importar un token de un paquete de Material desde el arranque mete
 * el módulo entero (y sus dependencias, como `@angular/forms`) en el paquete inicial.
 */
export function proveerMaterial(): Provider[] {
  return [
    proveerSelectoresFecha(),
    // Los mensajes bajo los campos crecen en vez de cortarse («Este campo es…»).
    {
      provide: MAT_FORM_FIELD_DEFAULT_OPTIONS,
      useValue: { subscriptSizing: 'dynamic' } satisfies MatFormFieldDefaultOptions,
    },
    // Un diálogo se crea con el inyector del servicio que lo abre. Si el servicio viviera en la
    // raíz, el contenido del diálogo no vería los proveedores de arriba (p. ej. el selector de
    // fechas fallaría por no hallar `DateAdapter`); por eso se crean aquí.
    Dialog,
    MatDialog,
  ];
}
