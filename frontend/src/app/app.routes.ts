import type { Routes } from '@angular/router';

/**
 * El árbol de rutas y los proveedores de Material viven en `rutas-portal.ts`, que se carga al
 * arrancar en un chunk aparte: el paquete inicial queda solo con Angular, el router y la sesión.
 */
export const routes: Routes = [
  { path: '', loadChildren: () => import('./rutas-portal').then((m) => m.rutasPortal) },
];
