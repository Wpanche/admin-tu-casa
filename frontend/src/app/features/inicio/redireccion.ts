import { inject } from '@angular/core';
import { Router, type CanActivateFn } from '@angular/router';
import { PlataformaApi } from '../../core/api/plataforma-api';
import { SesionService } from '../../core/sesion/sesion.service';

/** Decide a dónde va el usuario al entrar según sus membresías. */
export const redireccionInicialGuard: CanActivateFn = async () => {
  const sesion = inject(SesionService);
  const router = inject(Router);
  // inject() solo funciona antes del primer await.
  const plataforma = inject(PlataformaApi);
  const perfil = await sesion.asegurar();
  // La tableta de portería abre directo en la pantalla de trabajo.
  if (perfil.membresias.length > 0 && perfil.membresias.every((m) => m.rol === 'GUARD')) {
    return router.createUrlTree(['/porteria']);
  }
  if (perfil.membresias.length > 0) return router.createUrlTree(['/inicio']);
  if (perfil.superAdmin) {
    // Mientras falte algo obligatorio, tuCasa entra a sus primeros pasos.
    const listos = await plataforma.primerosPasos().then(
      (p) => p.completos,
      () => true,
    );
    return router.createUrlTree([listos ? '/plataforma/conjuntos' : '/plataforma/primeros-pasos']);
  }
  return router.createUrlTree(['/sin-acceso']);
};
