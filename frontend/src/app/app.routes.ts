import type { Routes } from '@angular/router';
import {
  consentimientoGuard,
  invitadoGuard,
  mfaGuard,
  rolGuard,
  sesionGuard,
  superAdminGuard,
} from './core/guards/guards';
import { redireccionInicialGuard } from './features/inicio/redireccion';

export const routes: Routes = [
  {
    path: 'auth',
    children: [
      { path: 'login', canActivate: [invitadoGuard], loadComponent: () => import('./features/auth/login').then((m) => m.Login), title: 'Ingresar · tuCasa' },
      { path: 'nueva-contrasena', loadComponent: () => import('./features/auth/nueva-contrasena').then((m) => m.NuevaContrasena), title: 'Nueva contraseña · tuCasa' },
      { path: 'configurar-mfa', loadComponent: () => import('./features/auth/configurar-mfa').then((m) => m.ConfigurarMfa), title: 'Verificación en dos pasos · tuCasa' },
      { path: 'verificar-mfa', loadComponent: () => import('./features/auth/verificar-mfa').then((m) => m.VerificarMfa), title: 'Verificación en dos pasos · tuCasa' },
      { path: 'recuperar', loadComponent: () => import('./features/auth/recuperar').then((m) => m.Recuperar), title: 'Recuperar contraseña · tuCasa' },
      { path: 'recuperar/confirmar', loadComponent: () => import('./features/auth/recuperar-confirmar').then((m) => m.RecuperarConfirmar), title: 'Nueva contraseña · tuCasa' },
      { path: 'invitacion-vencida', loadComponent: () => import('./features/auth/invitacion-vencida').then((m) => m.InvitacionVencida), title: 'Invitación vencida · tuCasa' },
      { path: 'salir', loadComponent: () => import('./features/auth/salir').then((m) => m.Salir), title: 'Cerrando sesión · tuCasa' },
      { path: '', pathMatch: 'full', redirectTo: 'login' },
    ],
  },
  {
    path: 'habeas-data',
    canActivate: [sesionGuard, mfaGuard],
    loadComponent: () => import('./features/acceso/habeas-data').then((m) => m.HabeasData),
    title: 'Tratamiento de datos · tuCasa',
  },
  {
    path: 'sin-acceso',
    loadComponent: () => import('./features/acceso/sin-acceso').then((m) => m.SinAcceso),
    title: 'Sin acceso · tuCasa',
  },
  {
    path: '',
    canActivate: [sesionGuard, mfaGuard],
    loadComponent: () => import('./layout/shell').then((m) => m.Shell),
    children: [
      // Publicar la política de datos no exige haberla aceptado (aún puede no existir).
      {
        path: 'plataforma/politicas-datos',
        canActivate: [superAdminGuard],
        loadComponent: () => import('./features/plataforma/politicas-datos').then((m) => m.PoliticasDatos),
        title: 'Política de datos · tuCasa',
      },
      {
        path: '',
        canActivateChild: [consentimientoGuard],
        children: [
          { path: '', pathMatch: 'full', canActivate: [redireccionInicialGuard], children: [] },
          { path: 'inicio', loadComponent: () => import('./features/inicio/inicio').then((m) => m.Inicio), title: 'Inicio · tuCasa' },
          { path: 'unidades', loadComponent: () => import('./features/unidades/unidades').then((m) => m.Unidades), title: 'Unidades · tuCasa' },
          { path: 'unidades/:unidadId', loadComponent: () => import('./features/unidades/unidad-detalle').then((m) => m.UnidadDetalle), title: 'Unidad · tuCasa' },
          {
            path: 'documentos',
            canActivate: [rolGuard],
            data: { roles: ['ADMIN', 'CONSEJO', 'REVISOR_FISCAL', 'AUDITOR', 'RESIDENT'] },
            loadComponent: () => import('./features/documentos/documentos').then((m) => m.Documentos),
            title: 'Documentos · tuCasa',
          },
          {
            path: 'vehiculos-mascotas',
            canActivate: [rolGuard],
            data: { roles: ['ADMIN', 'GUARD'] },
            loadComponent: () => import('./features/registros/vehiculos-mascotas').then((m) => m.VehiculosMascotas),
            title: 'Vehículos y mascotas · tuCasa',
          },
          {
            path: 'admin/configuracion',
            canActivate: [rolGuard],
            data: { roles: ['ADMIN'] },
            loadComponent: () => import('./features/configuracion/configuracion').then((m) => m.Configuracion),
            title: 'Configuración · tuCasa',
          },
          {
            path: 'consejo',
            canActivate: [rolGuard],
            data: { roles: ['CONSEJO'], soloLectura: true },
            loadComponent: () => import('./features/configuracion/configuracion').then((m) => m.Configuracion),
            title: 'Consejo · tuCasa',
          },
          { path: 'cuenta/perfil', loadComponent: () => import('./features/cuenta/perfil').then((m) => m.PerfilCuenta), title: 'Mi perfil · tuCasa' },
          { path: 'cuenta/seguridad', loadComponent: () => import('./features/cuenta/seguridad').then((m) => m.Seguridad), title: 'Seguridad · tuCasa' },
          {
            path: 'admin/usuarios',
            canActivate: [rolGuard],
            data: { roles: ['ADMIN'] },
            loadComponent: () => import('./features/admin/usuarios').then((m) => m.Usuarios),
            title: 'Usuarios · tuCasa',
          },
          {
            path: 'plataforma/conjuntos',
            canActivate: [superAdminGuard],
            loadComponent: () => import('./features/plataforma/conjuntos').then((m) => m.Conjuntos),
            title: 'Conjuntos · tuCasa',
          },
          {
            path: 'plataforma/conjuntos/:conjuntoId',
            canActivate: [superAdminGuard],
            loadComponent: () => import('./features/plataforma/conjunto-detalle').then((m) => m.ConjuntoDetalle),
            title: 'Conjunto · tuCasa',
          },
        ],
      },
    ],
  },
  { path: '**', redirectTo: '' },
];
