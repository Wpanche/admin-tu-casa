import type { Routes } from '@angular/router';
import {
  comercioGuard,
  consentimientoGuard,
  invitadoGuard,
  mfaGuard,
  rolGuard,
  sesionGuard,
  superAdminGuard,
  unidadGuard,
  vigilanciaGuard,
} from './core/guards/guards';
import { redireccionInicialGuard } from './features/inicio/redireccion';
import { proveerMaterial } from './shared/proveedores-material';

const rutas: Routes = [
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
    path: 'comprobante/:token',
    loadComponent: () => import('./features/parqueaderos/comprobante').then((m) => m.ComprobantePublico),
    title: 'Comprobante · tuCasa',
  },
  {
    path: 'radicar/:token',
    loadComponent: () => import('./features/radicacion/radicar-proveedor').then((m) => m.RadicarProveedor),
    title: 'Radicar facturas · tuCasa',
  },
  {
    path: 'reserva-externa/:token',
    loadComponent: () =>
      import('./features/reservas-externas/reserva-externa').then((m) => m.ReservaExternaPagina),
    title: 'Tu reserva · tuCasa',
  },
  {
    path: 'licitacion/:token',
    loadComponent: () => import('./features/licitaciones/proponer').then((m) => m.Proponer),
    title: 'Propuesta de licitación · tuCasa',
  },
  {
    path: 'verificar/:codigo',
    loadComponent: () => import('./features/cartera/verificar-certificado').then((m) => m.VerificarCertificado),
    title: 'Verificar certificado · tuCasa',
  },
  {
    path: 'sin-acceso',
    loadComponent: () => import('./features/acceso/sin-acceso').then((m) => m.SinAcceso),
    title: 'Sin acceso · tuCasa',
  },
  {
    // Quien ya no tiene acceso a ningún conjunto sigue siendo titular de sus datos.
    path: 'sin-acceso/mis-datos',
    canActivate: [sesionGuard],
    loadComponent: () => import('./features/acceso/mis-datos-sin-acceso').then((m) => m.MisDatosSinAcceso),
    title: 'Mis datos · tuCasa',
  },
  {
    path: '',
    canActivate: [sesionGuard, mfaGuard],
    loadComponent: () => import('./layout/shell').then((m) => m.Shell),
    children: [
      // Los primeros pasos y la publicación de la política no exigen haberla aceptado: aún
      // puede no existir.
      {
        path: 'plataforma/primeros-pasos',
        canActivate: [superAdminGuard],
        loadComponent: () => import('./features/plataforma/primeros-pasos').then((m) => m.PrimerosPasos),
        title: 'Primeros pasos · tuCasa',
      },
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
          { path: 'unidades/:unidadId', canActivate: [unidadGuard], loadComponent: () => import('./features/unidades/unidad-detalle').then((m) => m.UnidadDetalle), title: 'Unidad · tuCasa' },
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
            // El auditor consulta la configuración (y las solicitudes al consejo) sin votar.
            path: 'configuracion',
            canActivate: [rolGuard],
            data: { roles: ['AUDITOR'], excluir: ['ADMIN', 'CONSEJO'], soloLectura: true, auditoria: true },
            loadComponent: () => import('./features/configuracion/configuracion').then((m) => m.Configuracion),
            title: 'Configuración · tuCasa',
          },
          {
            path: 'consejo-administracion',
            canActivate: [rolGuard],
            data: { roles: ['ADMIN', 'CONSEJO'] },
            loadComponent: () =>
              import('./features/consejo/consejo-administracion').then((m) => m.ConsejoAdministracion),
            title: 'Miembros del consejo · tuCasa',
          },
          {
            path: 'consejo',
            canActivate: [rolGuard],
            data: { roles: ['CONSEJO'], soloLectura: true },
            loadComponent: () => import('./features/configuracion/configuracion').then((m) => m.Configuracion),
            title: 'Aprobaciones del consejo · tuCasa',
          },
          { path: 'cuenta/perfil', loadComponent: () => import('./features/cuenta/perfil').then((m) => m.PerfilCuenta), title: 'Mi perfil · tuCasa' },
          { path: 'cuenta/notificaciones', loadComponent: () => import('./features/cuenta/notificaciones').then((m) => m.Notificaciones), title: 'Notificaciones · tuCasa' },
          { path: 'cuenta/mis-datos', loadComponent: () => import('./features/cuenta/mis-datos').then((m) => m.MisDatosCuenta), title: 'Mis datos · tuCasa' },
          {
            path: 'solicitudes-titular',
            canActivate: [rolGuard],
            data: { roles: ['ADMIN'] },
            loadComponent: () =>
              import('./features/derechos-titular/solicitudes-titular').then((m) => m.SolicitudesTitular),
            title: 'Solicitudes de datos personales · tuCasa',
          },
          {
            path: 'solicitudes-titular/:solicitudId',
            canActivate: [rolGuard],
            data: { roles: ['ADMIN'] },
            loadComponent: () =>
              import('./features/derechos-titular/solicitud-titular-detalle').then((m) => m.SolicitudTitularDetalle),
            title: 'Solicitud de datos personales · tuCasa',
          },
          {
            path: 'visitas',
            canActivate: [rolGuard],
            data: { roles: ['RESIDENT'], soloHabitantes: true },
            loadComponent: () => import('./features/visitas/visitas').then((m) => m.Visitas),
            title: 'Mis visitas · tuCasa',
          },
          {
            path: 'visitas/:visitaId',
            canActivate: [rolGuard],
            data: { roles: ['RESIDENT'], soloHabitantes: true },
            loadComponent: () => import('./features/visitas/visita-detalle').then((m) => m.VisitaDetalle),
            title: 'Visita · tuCasa',
          },
          {
            path: 'porteria',
            canActivate: [rolGuard],
            data: { roles: ['GUARD'] },
            loadComponent: () => import('./features/porteria/porteria').then((m) => m.Porteria),
            title: 'Portería · tuCasa',
          },
          {
            path: 'porteria/minuta',
            canActivate: [rolGuard],
            data: { roles: ['GUARD', 'ADMIN'] },
            loadComponent: () => import('./features/porteria/minuta').then((m) => m.Minuta),
            title: 'Minuta · tuCasa',
          },
          {
            path: 'correspondencia',
            canActivate: [rolGuard],
            data: { roles: ['GUARD', 'ADMIN', 'RESIDENT'], soloHabitantes: true },
            loadComponent: () => import('./features/correspondencia/correspondencia').then((m) => m.Correspondencia),
            title: 'Correspondencia · tuCasa',
          },
          {
            path: 'trasteos',
            canActivate: [rolGuard],
            data: { roles: ['GUARD', 'ADMIN', 'RESIDENT'], soloHabitantes: true },
            loadComponent: () => import('./features/trasteos/trasteos').then((m) => m.Trasteos),
            title: 'Trasteos · tuCasa',
          },
          {
            path: 'llamadas/:llamadaId',
            canActivate: [rolGuard],
            data: { roles: ['GUARD', 'RESIDENT'] },
            loadComponent: () => import('./features/llamadas/llamada').then((m) => m.Llamada),
            title: 'Llamada · tuCasa',
          },
          {
            path: 'parqueaderos/mapa',
            canActivate: [rolGuard],
            data: { roles: ['GUARD', 'ADMIN'] },
            loadComponent: () => import('./features/parqueaderos/mapa-parqueaderos').then((m) => m.MapaParqueaderos),
            title: 'Parqueaderos · tuCasa',
          },
          {
            path: 'caja',
            canActivate: [rolGuard],
            data: { roles: ['GUARD', 'ADMIN'] },
            loadComponent: () => import('./features/parqueaderos/caja').then((m) => m.Caja),
            title: 'Caja · tuCasa',
          },
          {
            path: 'parqueadero',
            canActivate: [rolGuard],
            data: { roles: ['RESIDENT'], soloHabitantes: true },
            loadComponent: () => import('./features/parqueaderos/mi-parqueadero').then((m) => m.MiParqueadero),
            title: 'Mi parqueadero · tuCasa',
          },
          {
            path: 'cartera',
            canActivate: [rolGuard],
            data: { roles: ['RESIDENT'], soloConFinanzas: true },
            loadComponent: () => import('./features/cartera/mi-cartera').then((m) => m.MiCartera),
            title: 'Mi estado de cuenta · tuCasa',
          },
          {
            path: 'mis-pagos',
            canActivate: [rolGuard],
            data: { roles: ['RESIDENT'] },
            loadComponent: () => import('./features/pagos/mis-pagos').then((m) => m.MisPagos),
            title: 'Mis pagos · tuCasa',
          },
          {
            path: 'cartera/pagos/:pagoId',
            canActivate: [rolGuard],
            data: { roles: ['RESIDENT'] },
            loadComponent: () => import('./features/cartera/pago-cuota').then((m) => m.PagoCuotaRetorno),
            title: 'Pago de la administración · tuCasa',
          },
          {
            path: 'admin/cartera',
            canActivate: [rolGuard],
            data: { roles: ['ADMIN', 'CONSEJO', 'AUDITOR', 'REVISOR_FISCAL'] },
            loadComponent: () => import('./features/cartera/admin-cartera').then((m) => m.AdminCartera),
            title: 'Cartera · tuCasa',
          },
          {
            path: 'admin/parqueaderos',
            canActivate: [rolGuard],
            data: { roles: ['ADMIN', 'CONSEJO', 'AUDITOR', 'REVISOR_FISCAL'] },
            loadComponent: () => import('./features/parqueaderos/administracion-parqueaderos').then((m) => m.AdministracionParqueaderos),
            title: 'Gestión de parqueaderos · tuCasa',
          },
          {
            path: 'zonas-comunes',
            loadComponent: () => import('./features/reservas/reservas').then((m) => m.Reservas),
            title: 'Zonas comunes · tuCasa',
          },
          {
            path: 'comunicados',
            loadComponent: () => import('./features/comunicados/comunicados').then((m) => m.Comunicados),
            title: 'Comunicados · tuCasa',
          },
          {
            path: 'pqrs',
            canActivate: [rolGuard],
            data: { roles: ['ADMIN', 'CONSEJO', 'AUDITOR', 'REVISOR_FISCAL', 'RESIDENT'] },
            loadComponent: () => import('./features/pqrs/pqrs').then((m) => m.PqrsListado),
            title: 'PQRS · tuCasa',
          },
          {
            path: 'pqrs/:pqrsId',
            canActivate: [rolGuard],
            data: { roles: ['ADMIN', 'CONSEJO', 'RESIDENT'] },
            loadComponent: () => import('./features/pqrs/pqrs-detalle').then((m) => m.PqrsDetalle),
            title: 'PQRS · tuCasa',
          },
          {
            path: 'convivencia',
            canActivate: [rolGuard],
            data: { roles: ['ADMIN', 'CONSEJO', 'RESIDENT'] },
            loadComponent: () => import('./features/convivencia/convivencia').then((m) => m.Convivencia),
            title: 'Convivencia · tuCasa',
          },
          {
            path: 'convivencia/:procesoId',
            canActivate: [rolGuard],
            data: { roles: ['ADMIN', 'CONSEJO', 'RESIDENT'] },
            loadComponent: () => import('./features/convivencia/expediente').then((m) => m.Expediente),
            title: 'Proceso de convivencia · tuCasa',
          },
          {
            path: 'mantenimientos',
            canActivate: [rolGuard],
            data: { roles: ['ADMIN', 'CONSEJO', 'AUDITOR', 'REVISOR_FISCAL'] },
            loadComponent: () => import('./features/mantenimientos/mantenimientos').then((m) => m.Mantenimientos),
            title: 'Mantenimientos y contratos · tuCasa',
          },
          {
            path: 'pagina-publica',
            canActivate: [rolGuard],
            data: { roles: ['ADMIN', 'CONSEJO', 'AUDITOR', 'REVISOR_FISCAL'] },
            loadComponent: () => import('./features/vitrina/vitrina').then((m) => m.PaginaVitrina),
            title: 'Página pública · tuCasa',
          },
          {
            path: 'egresos',
            canActivate: [rolGuard],
            data: { roles: ['ADMIN', 'CONSEJO', 'AUDITOR', 'REVISOR_FISCAL'] },
            loadComponent: () => import('./features/egresos/egresos').then((m) => m.Egresos),
            title: 'Egresos · tuCasa',
          },
          {
            path: 'egresos/:egresoId',
            canActivate: [rolGuard],
            data: { roles: ['ADMIN', 'CONSEJO', 'AUDITOR', 'REVISOR_FISCAL'] },
            loadComponent: () => import('./features/egresos/egreso-detalle').then((m) => m.EgresoDetalle),
            title: 'Egreso · tuCasa',
          },
          {
            path: 'reservas-externas',
            canActivate: [rolGuard],
            data: { roles: ['ADMIN', 'GUARD'] },
            loadComponent: () =>
              import('./features/reservas-externas/reservas-externas').then((m) => m.ReservasExternas),
            title: 'Reservas de externos · tuCasa',
          },
          {
            path: 'mis-anuncios',
            canActivate: [rolGuard],
            data: { roles: ['RESIDENT'] },
            loadComponent: () => import('./features/anuncios/mis-anuncios').then((m) => m.MisAnuncios),
            title: 'Arrendar o vender · tuCasa',
          },
          {
            path: 'licitaciones',
            canActivate: [rolGuard],
            data: { roles: ['ADMIN', 'CONSEJO', 'AUDITOR', 'REVISOR_FISCAL'] },
            loadComponent: () => import('./features/licitaciones/licitaciones').then((m) => m.Licitaciones),
            title: 'Licitaciones · tuCasa',
          },
          {
            path: 'licitaciones/:licitacionId',
            canActivate: [rolGuard],
            data: { roles: ['ADMIN', 'CONSEJO', 'AUDITOR', 'REVISOR_FISCAL'] },
            loadComponent: () =>
              import('./features/licitaciones/licitacion-detalle').then((m) => m.LicitacionDetalle),
            title: 'Licitación · tuCasa',
          },
          {
            path: 'radicacion',
            canActivate: [rolGuard],
            data: { roles: ['ADMIN', 'CONSEJO', 'AUDITOR', 'REVISOR_FISCAL'] },
            loadComponent: () => import('./features/radicacion/radicacion').then((m) => m.Radicacion),
            title: 'Facturas y cuentas de cobro · tuCasa',
          },
          {
            path: 'asambleas',
            canActivate: [rolGuard],
            data: { roles: ['ADMIN', 'CONSEJO', 'AUDITOR', 'REVISOR_FISCAL'], propietarios: true, apoderados: true },
            loadComponent: () => import('./features/asambleas/asambleas').then((m) => m.Asambleas),
            title: 'Asambleas · tuCasa',
          },
          {
            path: 'asambleas/:asambleaId',
            canActivate: [rolGuard],
            data: { roles: ['ADMIN', 'CONSEJO', 'AUDITOR', 'REVISOR_FISCAL'], propietarios: true, apoderados: true },
            loadComponent: () =>
              import('./features/asambleas/asamblea-detalle').then((m) => m.AsambleaDetalle),
            title: 'Asamblea · tuCasa',
          },
          {
            path: 'domicilios',
            canActivate: [rolGuard],
            data: { roles: ['RESIDENT'], soloHabitantes: true },
            loadComponent: () => import('./features/domicilios/domicilios').then((m) => m.Domicilios),
            title: 'Mis domicilios · tuCasa',
          },
          {
            path: 'comercio/tiendas',
            canActivate: [rolGuard, comercioGuard],
            data: { roles: ['RESIDENT'], comercio: 'tiendas' },
            loadComponent: () => import('./features/comercio/tiendas-cerca').then((m) => m.TiendasCerca),
            title: 'Tiendas cerca · tuCasa',
          },
          {
            path: 'comercio/emprendimientos',
            canActivate: [rolGuard, comercioGuard],
            data: { roles: ['RESIDENT', 'ADMIN', 'CONSEJO'], comercio: 'emprendimientos' },
            loadComponent: () =>
              import('./features/comercio/emprendimientos').then((m) => m.Emprendimientos),
            title: 'Emprendimientos · tuCasa',
          },
          {
            path: 'presupuesto',
            canActivate: [rolGuard],
            // Los arrendatarios y familiares no ven los informes (el API les responde 403).
            data: { roles: ['ADMIN', 'CONSEJO', 'AUDITOR', 'REVISOR_FISCAL'], propietarios: true },
            loadComponent: () => import('./features/presupuesto/presupuesto').then((m) => m.Presupuesto),
            title: 'Presupuesto · tuCasa',
          },
          {
            path: 'control',
            canActivate: [rolGuard],
            // Los arrendatarios y familiares no ven los informes (el API les responde 403).
            data: { roles: ['ADMIN', 'CONSEJO', 'AUDITOR', 'REVISOR_FISCAL'], propietarios: true },
            loadComponent: () => import('./features/control/control').then((m) => m.Control),
            title: 'Control y auditoría · tuCasa',
          },
          {
            path: 'control/senales',
            canActivate: [rolGuard, vigilanciaGuard],
            data: { roles: ['CONSEJO', 'AUDITOR', 'REVISOR_FISCAL'], excluir: ['ADMIN'] },
            loadComponent: () => import('./features/control/senales').then((m) => m.Senales),
            title: 'Señales de riesgo · tuCasa',
          },
          {
            path: 'control/hallazgos/:hallazgoId',
            canActivate: [rolGuard],
            data: { roles: ['ADMIN', 'CONSEJO', 'AUDITOR', 'REVISOR_FISCAL', 'RESIDENT'] },
            loadComponent: () => import('./features/control/hallazgo-detalle').then((m) => m.HallazgoDetalle),
            title: 'Hallazgo · tuCasa',
          },
          {
            path: 'transparencia',
            canActivate: [rolGuard],
            // Los arrendatarios y familiares no ven los informes (el API les responde 403).
            data: { roles: ['ADMIN', 'CONSEJO', 'AUDITOR', 'REVISOR_FISCAL'], propietarios: true },
            loadComponent: () => import('./features/transparencia/transparencia').then((m) => m.Transparencia),
            title: 'Informes de transparencia · tuCasa',
          },
          {
            path: 'contabilidad',
            canActivate: [rolGuard],
            data: { roles: ['ADMIN', 'REVISOR_FISCAL', 'AUDITOR'] },
            loadComponent: () => import('./features/contabilidad/contabilidad').then((m) => m.Contabilidad),
            title: 'Contabilidad · tuCasa',
          },
          { path: 'cuenta/seguridad', loadComponent: () => import('./features/cuenta/seguridad').then((m) => m.Seguridad), title: 'Seguridad · tuCasa' },
          {
            path: 'admin/usuarios',
            canActivate: [rolGuard],
            data: { roles: ['ADMIN'] },
            loadComponent: () => import('./features/admin/usuarios').then((m) => m.Usuarios),
            title: 'Usuarios · tuCasa',
          },
          {
            path: 'admin/seguridad',
            canActivate: [rolGuard],
            data: { roles: ['ADMIN'], soloGuardas: true },
            loadComponent: () => import('./features/admin/usuarios').then((m) => m.Usuarios),
            title: 'Personal de seguridad · tuCasa',
          },
          {
            path: 'suscripcion',
            canActivate: [rolGuard],
            data: { roles: ['ADMIN', 'CONSEJO', 'AUDITOR', 'REVISOR_FISCAL'] },
            loadComponent: () => import('./features/suscripcion/suscripcion').then((m) => m.SuscripcionDelConjunto),
            title: 'Suscripción · tuCasa',
          },
          {
            path: 'plataforma/tarifas',
            canActivate: [superAdminGuard],
            loadComponent: () => import('./features/plataforma/tarifas').then((m) => m.Tarifas),
            title: 'Tarifa y facturación · tuCasa',
          },
          {
            path: 'plataforma/pagina-venta',
            canActivate: [superAdminGuard],
            loadComponent: () =>
              import('./features/plataforma/presencia-comercial').then((m) => m.PresenciaComercialPlataforma),
            title: 'Página de venta · tuCasa',
          },
          {
            path: 'plataforma/suscripciones',
            canActivate: [superAdminGuard],
            loadComponent: () => import('./features/plataforma/suscripciones').then((m) => m.Suscripciones),
            title: 'Suscripciones · tuCasa',
          },
          {
            path: 'plataforma/tasas-referencia',
            canActivate: [superAdminGuard],
            loadComponent: () => import('./features/plataforma/tasas-referencia').then((m) => m.TasasReferencia),
            title: 'Tasas de referencia · tuCasa',
          },
          {
            path: 'plataforma/retencion',
            canActivate: [superAdminGuard],
            loadComponent: () => import('./features/plataforma/retencion').then((m) => m.RetencionDatos),
            title: 'Retención de datos · tuCasa',
          },
          {
            path: 'plataforma/ia',
            canActivate: [superAdminGuard],
            loadComponent: () => import('./features/plataforma/revision-ia').then((m) => m.RevisionIA),
            title: 'Revisión con IA · tuCasa',
          },
          {
            path: 'plataforma/comercio',
            canActivate: [superAdminGuard],
            loadComponent: () => import('./features/plataforma/comercio').then((m) => m.ComercioPlataforma),
            title: 'Comercio vecinal · tuCasa',
          },
          {
            path: 'plataforma/domicilios',
            canActivate: [superAdminGuard],
            loadComponent: () =>
              import('./features/plataforma/domicilios').then((m) => m.DomiciliosPlataforma),
            title: 'Apps de domicilios · tuCasa',
          },
          {
            path: 'plataforma/cambios-consejo',
            canActivate: [superAdminGuard],
            loadComponent: () => import('./features/plataforma/cambios-consejo').then((m) => m.CambiosConsejo),
            title: 'Cambios de consejo · tuCasa',
          },
          {
            path: 'plataforma/solicitudes-titular',
            canActivate: [superAdminGuard],
            data: { ambito: 'plataforma' },
            loadComponent: () =>
              import('./features/derechos-titular/solicitudes-titular').then((m) => m.SolicitudesTitular),
            title: 'Solicitudes de datos personales · tuCasa',
          },
          {
            path: 'plataforma/solicitudes-titular/:solicitudId',
            canActivate: [superAdminGuard],
            data: { ambito: 'plataforma' },
            loadComponent: () =>
              import('./features/derechos-titular/solicitud-titular-detalle').then((m) => m.SolicitudTitularDetalle),
            title: 'Solicitud de datos personales · tuCasa',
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

/**
 * Todas las rutas del portal cuelgan de esta raíz, que se carga perezosa desde `app.routes.ts`.
 * Así los proveedores de Material (y con ellos sus módulos) no entran al paquete inicial.
 */
export const rutasPortal: Routes = [{ path: '', providers: proveerMaterial(), children: rutas }];
