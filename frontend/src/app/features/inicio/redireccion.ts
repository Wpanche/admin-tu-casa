import { inject } from '@angular/core';
import { Router, type CanActivateFn } from '@angular/router';
import { SesionService } from '../../core/sesion/sesion.service';

/** Decide a dónde va el usuario al entrar según sus membresías. */
export const redireccionInicialGuard: CanActivateFn = async () => {
  const sesion = inject(SesionService);
  const router = inject(Router);
  const perfil = await sesion.asegurar();
  // La tableta de portería abre directo en la pantalla de trabajo.
  if (perfil.membresias.length > 0 && perfil.membresias.every((m) => m.rol === 'GUARD')) {
    return router.createUrlTree(['/porteria']);
  }
  if (perfil.membresias.length > 0) return router.createUrlTree(['/inicio']);
  if (perfil.superAdmin) return router.createUrlTree(['/plataforma/conjuntos']);
  return router.createUrlTree(['/sin-acceso']);
};
