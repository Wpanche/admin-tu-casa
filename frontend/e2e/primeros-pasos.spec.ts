import { expect, test } from '@playwright/test';
import type { Paso, Perfil } from '../src/app/core/api/tipos';
import { configuracionConvivencia } from './soporte/datos';
import { CONJUNTO_ID, Escenario, perfil } from './soporte/escenario';

function paso(clave: string, estado: Paso['estado'], cambios: Partial<Paso> = {}): Paso {
  return {
    clave,
    estado,
    obligatorio: true,
    responsable: 'TUCASA',
    hechos: null,
    total: null,
    ...cambios,
  };
}

function superAdmin(cambios: Partial<Perfil> = {}): Perfil {
  return { ...perfil('Plataforma', []), superAdmin: true, ...cambios };
}

const TABLERO = {
  pqrsAbiertas: 0,
  pqrsHorasPromedioRespuesta: null,
  accesosHoy: 0,
  reservasPendientes: 0,
  procesosConvivenciaActivos: 0,
  polizasVencidas: 0,
  polizasPorVencer: 0,
  contratosPorVencer: 0,
  mantenimientosVencidos: 0,
};

const PASOS_PLATAFORMA_INICIALES: Paso[] = [
  paso('POLITICA_PUBLICADA', 'PENDIENTE'),
  paso('POLITICA_ACEPTADA', 'PENDIENTE'),
  paso('TARIFA_BASE', 'PENDIENTE'),
  paso('DATOS_FACTURACION', 'PENDIENTE'),
  paso('TASA_REFERENCIA', 'PENDIENTE', { obligatorio: false }),
  paso('PRIMER_CONJUNTO', 'PENDIENTE'),
  paso('ADMINISTRADORES', 'PENDIENTE', { hechos: 0, total: 0 }),
];

test('tuCasa recién instalado entra a sus primeros pasos y empieza por la política', async ({
  page,
}) => {
  const e = new Escenario(
    page,
    superAdmin({ politicaDatosPublicada: false, politicaDatosAceptada: false }),
  );
  e.en('GET', '/plataforma/primeros-pasos', () => ({
    completos: false,
    pasos: PASOS_PLATAFORMA_INICIALES,
  }));
  e.en('GET', '/plataforma/politicas-datos', () => []);
  await e.iniciar('/');

  await expect(page).toHaveURL(/\/plataforma\/primeros-pasos$/);
  await expect(page.getByRole('heading', { level: 1, name: 'Primeros pasos' })).toBeVisible();
  await expect(page.getByText('0 de 6 pasos obligatorios completos')).toBeVisible();
  await expect(
    page.getByRole('heading', { name: /Registrar la tasa de referencia/ }),
  ).toBeVisible();
  await expect(page.getByText('Opcional')).toBeVisible();

  await page.getByRole('link', { name: 'Publicar política' }).click();
  await expect(page).toHaveURL(/\/plataforma\/politicas-datos$/);
});

test('con los pasos obligatorios completos tuCasa entra directo a conjuntos', async ({ page }) => {
  const pasos = PASOS_PLATAFORMA_INICIALES.map(
    (p) => ({ ...p, estado: p.obligatorio ? 'HECHO' : p.estado }) as Paso,
  );
  const e = new Escenario(page, superAdmin());
  e.en('GET', '/plataforma/primeros-pasos', () => ({ completos: true, pasos }));
  e.en('GET', '/plataforma/conjuntos', () => []);
  await e.iniciar('/');
  await expect(page).toHaveURL(/\/plataforma\/conjuntos$/);

  await page.goto('/plataforma/primeros-pasos');
  await expect(page.getByText('La plataforma está lista.')).toBeVisible();
  await expect(page.getByText('6 de 6 pasos obligatorios completos')).toBeVisible();
  // Un paso hecho ya no ofrece su botón.
  await expect(page.getByRole('link', { name: 'Publicar política' })).toHaveCount(0);
});

test('la administración ve lo que falta para pasar a operación y va a la sección', async ({
  page,
}) => {
  const pasos: Paso[] = [
    paso('UNIDADES', 'HECHO', { responsable: 'ADMINISTRADOR', total: 2 }),
    paso('COEFICIENTES', 'PENDIENTE', { responsable: 'ADMINISTRADOR' }),
    paso('PROPIETARIOS', 'EN_CURSO', { responsable: 'ADMINISTRADOR', hechos: 1, total: 2 }),
    paso('ADMINISTRADOR', 'HECHO'),
    paso('CONSEJO', 'PENDIENTE', { responsable: 'ADMINISTRADOR', total: 0 }),
    paso('REVISOR_FISCAL', 'PENDIENTE', { obligatorio: false }),
    paso('RECAUDO', 'PENDIENTE', { responsable: 'ADMINISTRADOR', obligatorio: false }),
    paso('OPERACION', 'PENDIENTE', { responsable: 'ADMINISTRADOR' }),
  ];
  const e = new Escenario(page, perfil('Admin', ['ADMIN']));
  e.en('GET', '/conjunto', () => ({
    id: CONJUNTO_ID,
    nombre: 'Conjunto de pruebas E2E',
    nit: '900000000',
    direccion: 'Calle 1 # 2-3',
    ciudad: 'Bogotá',
    telefono: null,
    emailAdministracion: null,
    etapa: 'CONFIGURACION_INICIAL',
    activo: true,
  }))
    .en('GET', '/push/cobertura', () => ({ total: 0, conPush: 0 }))
    .en('GET', '/tablero', () => TABLERO)
    .en('GET', '/configuracion/primeros-pasos', () => ({ completos: false, pasos }))
    .en('GET', '/configuracion', () => ({
      ...configuracionConvivencia(),
      etapa: 'CONFIGURACION_INICIAL',
      sumaCoeficientes: '60.0000',
      coeficientesCompletos: false,
    }));
  await e.iniciar('/inicio');

  await expect(page.getByText('El conjunto está en configuración inicial.')).toBeVisible();
  await expect(page.getByText(/Faltan 4 pasos obligatorios/)).toBeVisible();
  await page.getByRole('link', { name: 'Ver primeros pasos' }).click();

  // El enlace abre los pasos en un diálogo; detrás quedan los formularios.
  const lista = page.getByRole('dialog', { name: 'Primeros pasos' });
  await expect(lista).toBeVisible();
  await expect(page).toHaveURL(/\/admin\/configuracion$/);
  await expect(lista.getByText('2 de 6 pasos obligatorios completos')).toBeVisible();
  await expect(
    lista.getByRole('heading', {
      name: /Registrar el propietario de cada unidad \(En curso \(1 de 2\)\)/,
    }),
  ).toBeVisible();
  // El consejo lo registra la administración con el acta; el revisor fiscal, tuCasa.
  const consejo = lista
    .getByRole('listitem')
    .filter({ hasText: 'Registrar el consejo de administración' });
  await expect(consejo.getByRole('link', { name: 'Ir a miembros del consejo' })).toBeVisible();
  const revisor = lista.getByRole('listitem').filter({ hasText: 'Registrar el revisor fiscal' });
  await expect(revisor.getByText('Lo completa tuCasa')).toBeVisible();
  await expect(revisor.getByRole('button')).toHaveCount(0);

  await lista.getByRole('button', { name: 'Ir a coeficientes' }).click();
  await expect(lista).toBeHidden();
  await expect(page).toHaveURL(/seccion=coeficientes/);
  const titulo = page.getByRole('heading', { level: 2, name: 'Unidades y coeficientes' });
  await expect(titulo).toBeFocused();
  await expect(
    page
      .getByRole('navigation', { name: 'Secciones de la configuración' })
      .getByRole('link', { name: 'Unidades y coeficientes' }),
  ).toHaveAttribute('aria-current', 'page');

  // Sin el diálogo, la pantalla no ocupa espacio con la lista: el avance va en un botón.
  await expect(
    page.getByRole('heading', { name: /Completar los coeficientes al 100/ }),
  ).toHaveCount(0);
  const boton = page.getByRole('button', { name: 'Primeros pasos · 2 de 6' });
  await boton.click();
  await expect(lista).toBeVisible();
  await lista.getByRole('button', { name: 'Cerrar' }).click();
  await expect(lista).toBeHidden();
  await expect(boton).toBeFocused();
  await expect(titulo).toBeVisible();
});

test('en operación no se muestran primeros pasos en el inicio', async ({ page }) => {
  const e = new Escenario(page, perfil('Admin', ['ADMIN']));
  e.en('GET', '/push/cobertura', () => ({ total: 0, conPush: 0 })).en(
    'GET',
    '/tablero',
    () => TABLERO,
  );
  await e.iniciar('/inicio');
  await expect(
    page.getByRole('heading', { level: 1, name: 'Conjunto de pruebas E2E' }),
  ).toBeVisible();
  await expect(page.getByText('El conjunto está en configuración inicial.')).toHaveCount(0);
  expect(e.enviadas('GET', '/configuracion/primeros-pasos')).toHaveLength(0);
});
