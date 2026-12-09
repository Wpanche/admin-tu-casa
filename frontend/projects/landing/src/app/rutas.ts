import type { Routes } from '@angular/router';

export const RUTAS: Routes = [
  { path: '', loadComponent: () => import('./landing').then((m) => m.Landing) },
  {
    path: 'c/:direccion',
    loadComponent: () => import('./pagina-conjunto').then((m) => m.PaginaConjunto),
  },
  {
    path: 'c/:direccion/proveedores',
    loadComponent: () => import('./registro-proveedor').then((m) => m.RegistroProveedorPagina),
  },
  {
    path: 'c/:direccion/reservas',
    loadComponent: () => import('./reserva-externa').then((m) => m.ReservaExternaPagina),
  },
  { path: '**', redirectTo: '' },
];
