import { inject } from '@angular/core';
import { Router, type CanActivateFn, type UrlTree } from '@angular/router';
import { ErrorApi, type Rol } from '../api/tipos';
import { AutenticacionService } from '../auth/autenticacion.service';
import { CLIENTE_IDENTIDAD } from '../auth/identidad';
import { SesionService } from '../sesion/sesion.service';
import { ComercioService } from '../sesion/comercio.service';
import { VigilanciaService } from '../sesion/vigilancia.service';
import { cumpleRegla, type ReglaAcceso } from '../../layout/navegacion';

/** Exige sesión de Cognito y un usuario registrado en tuCasa. */
export const sesionGuard: CanActivateFn = async (_ruta, estado): Promise<boolean | UrlTree> => {
  const router = inject(Router);
  const sesion = inject(SesionService);
  if (!(await inject(AutenticacionService).haySesion())) {
    sesion.limpiar();
    return router.createUrlTree(['/auth/login'], { queryParams: { retorno: estado.url } });
  }
  try {
    await sesion.asegurar();
    return true;
  } catch (error) {
    if (error instanceof ErrorApi && error.estado === 403)
      return router.createUrlTree(['/sin-acceso']);
    throw error;
  }
};

/** Solo para las pantallas de ingreso: con sesión activa no tiene sentido mostrarlas. */
export const invitadoGuard: CanActivateFn = async () => {
  const inicio = inject(Router).createUrlTree(['/']);
  return (await inject(AutenticacionService).haySesion()) ? inicio : true;
};

/** ADMIN y SUPER_ADMIN deben tener la verificación en dos pasos activa. */
export const mfaGuard: CanActivateFn = async () => {
  // inject() solo funciona antes del primer await: después ya no hay contexto de inyección.
  const identidad = inject(CLIENTE_IDENTIDAD);
  const router = inject(Router);
  const perfil = await inject(SesionService).asegurar();
  if (!perfil.mfaRequerido) return true;
  return (await identidad.totpActivo()) ? true : router.createUrlTree(['/auth/configurar-mfa']);
};

/** Exige haber aceptado la política de tratamiento de datos vigente. */
export const consentimientoGuard: CanActivateFn = async () => {
  const router = inject(Router);
  const perfil = await inject(SesionService).asegurar();
  if (perfil.politicaDatosAceptada) return true;
  // Sin política publicada, el SUPER_ADMIN ve sus primeros pasos: publicarla es el primero.
  if (!perfil.politicaDatosPublicada && perfil.superAdmin) {
    return router.createUrlTree(['/plataforma/primeros-pasos']);
  }
  return router.createUrlTree(['/habeas-data']);
};

export const superAdminGuard: CanActivateFn = async () => {
  const inicio = inject(Router).createUrlTree(['/']);
  return (await inject(SesionService).asegurar()).superAdmin ? true : inicio;
};

/** La vigilancia antifraude encendida en el conjunto activo y alguien que revisa señales. */
export const vigilanciaGuard: CanActivateFn = async () => {
  const vigilancia = inject(VigilanciaService);
  const inicio = inject(Router).createUrlTree(['/']);
  await inject(SesionService).asegurar();
  return (await vigilancia.consultar()) ? true : inicio;
};

/**
 * La parte del comercio vecinal de la ruta (`data.comercio`: `tiendas` o `emprendimientos`)
 * existe para quien entra al conjunto activo; si no, vuelve al inicio sin mostrar nada.
 */
export const comercioGuard: CanActivateFn = async (ruta) => {
  const comercio = inject(ComercioService);
  const inicio = inject(Router).createUrlTree(['/']);
  await inject(SesionService).asegurar();
  const parte = ruta.data['comercio'] as 'tiendas' | 'emprendimientos';
  return (await comercio.consultar())[parte] ? true : inicio;
};

/**
 * Exige alguno de los roles en el conjunto activo (`data.roles` de la ruta), con las mismas
 * banderas del menú (`propietarios`, `soloPropietarios`, `soloHabitantes`, `soloConFinanzas`,
 * `apoderados`, `excluir`): lo que el menú no muestra tampoco se abre escribiendo la URL.
 */
export const rolGuard: CanActivateFn = async (ruta) => {
  const sesion = inject(SesionService);
  const inicio = inject(Router).createUrlTree(['/']);
  await sesion.asegurar();
  const regla: ReglaAcceso = {
    roles: (ruta.data['roles'] ?? []) as Rol[],
    propietarios: ruta.data['propietarios'] === true,
    soloPropietarios: ruta.data['soloPropietarios'] === true,
    soloHabitantes: ruta.data['soloHabitantes'] === true,
    soloConFinanzas: ruta.data['soloConFinanzas'] === true,
    apoderados: ruta.data['apoderados'] === true,
    excluir: (ruta.data['excluir'] ?? []) as Rol[],
  };
  // Sin roles en la ruta no entra nadie (a diferencia del menú, donde vacío es «todos»).
  if (regla.roles.length === 0) return inicio;
  const perfil = {
    roles: sesion.roles(),
    propietario: sesion.esPropietario(),
    habita: sesion.habitaUnidad(),
    veFinanzas: sesion.veFinanzas(),
    apoderado: sesion.tienePoderAsamblea(),
  };
  return cumpleRegla(regla, perfil) ? true : inicio;
};

/**
 * El detalle de una unidad (`:unidadId`) es para la administración, los órganos de control (en
 * solo lectura) y quien tiene una membresía en ella: el guarda ve solo el listado (el API le
 * responde 403) y el residente de otra unidad recibe 404.
 */
export const unidadGuard: CanActivateFn = async (ruta) => {
  const sesion = inject(SesionService);
  const inicio = inject(Router).createUrlTree(['/unidades']);
  await sesion.asegurar();
  const unidadId = ruta.paramMap.get('unidadId');
  return unidadId && sesion.puedeVerUnidad(unidadId) ? true : inicio;
};
