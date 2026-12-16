import { expect, type Page, test } from '@playwright/test';
import type {
  Mascota,
  Membresia,
  Ocupante,
  PagoEnRevision,
  Perfil,
  Rol,
  TipoResidente,
  Unidad,
  Vehiculo,
} from '../src/app/core/api/tipos';
import { configuracionConvivencia } from './soporte/datos';
import {
  CONJUNTO_ID,
  Escenario,
  UNIDAD_ID,
  errorApi,
  fechaEn,
  membresia,
  perfil,
} from './soporte/escenario';

/**
 * El menú de cada rol muestra solo lo que el API le deja abrir, y lo que el menú no muestra
 * tampoco se abre escribiendo la URL.
 */

function residente(
  tipo: TipoResidente,
  reside: boolean,
  veFinanzas = tipo !== 'FAMILIAR',
): Membresia {
  return { ...membresia('RESIDENT'), tipoResidente: tipo, resideEnUnidad: reside, veFinanzas };
}

function perfilCon(nombre: string, ...membresias: Membresia[]): Perfil {
  return { ...perfil(nombre, []), membresias };
}

function conRoles(nombre: string, ...roles: Rol[]): Perfil {
  return perfil(nombre, roles);
}

const UNIDAD: Unidad = {
  id: UNIDAD_ID,
  torreBloque: 'Torre 1',
  numero: '101',
  tipo: 'APARTAMENTO',
  coeficiente: '0.010000',
  activa: true,
};

const OCUPANTE: Ocupante = {
  membresiaId: '00000000-0000-4000-8000-000000000a01',
  usuarioId: '00000000-0000-4000-8000-000000000a02',
  nombreCompleto: 'Pedro Propietario',
  // El API no le da a los órganos de control el correo ni el estado de la cuenta.
  email: null,
  rol: 'RESIDENT',
  tipoResidente: 'PROPIETARIO',
  unidad: 'Torre 1 101',
  unidadId: UNIDAD_ID,
  resideEnUnidad: true,
  activo: true,
  cuentaActiva: null,
  correoSuprimido: null,
  hogarDeId: null,
  fechaInicio: '2024-01-15',
  fechaFin: null,
  veFinanzas: false,
};

const VEHICULO: Vehiculo = {
  id: '00000000-0000-4000-8000-000000000a11',
  unidadId: UNIDAD_ID,
  placa: 'ABC123',
  tipo: 'CARRO',
  marcaColor: 'Mazda gris',
  estado: 'APROBADO',
  motivoRechazo: null,
  revisadoEn: null,
  solicitaParqueadero: false,
};

const MASCOTA: Mascota = {
  id: '00000000-0000-4000-8000-000000000a21',
  unidadId: UNIDAD_ID,
  nombre: 'Luna',
  especie: 'Gato',
  raza: null,
  potencialmentePeligrosa: false,
  vacunasVigentesHasta: fechaEn(90),
  polizaVence: null,
  carneVacunas: {
    id: '00000000-0000-4000-8000-000000000a22',
    nombre: 'vacunas.pdf',
    tipoContenido: 'application/pdf',
    tamanoBytes: 1024,
    subidoEn: new Date().toISOString(),
  },
  poliza: null,
};

const EN_REVISION: PagoEnRevision = {
  pago: {
    id: '00000000-0000-4000-8000-000000000a31',
    unidadId: UNIDAD_ID,
    unidadEtiqueta: 'Torre 1 101',
    cuentaCobroId: null,
    registradoPorNombre: 'Pedro Propietario',
    monto: 320000,
    canal: 'COMPROBANTE',
    metodo: 'TRANSFERENCIA',
    referencia: 'TRX-551',
    tieneComprobante: true,
    estado: 'EN_REVISION',
    movimientoBancarioId: null,
    observacionAdmin: null,
    fechaPago: fechaEn(-1),
    resueltoEn: null,
    recibo: null,
    saldoAFavor: 0,
    creadoEn: new Date().toISOString(),
    anuladoEn: null,
    anuladoPorNombre: null,
    motivoAnulacion: null,
    devolucionFecha: null,
    tieneSoporteAnulacion: false,
  },
  sugeridos: [
    {
      id: '00000000-0000-4000-8000-000000000a41',
      fecha: fechaEn(-1),
      valor: 320000,
      descripcion: 'Transferencia Pedro',
      referencia: null,
      banco: 'Banco de pruebas',
      formato: 'GENERICO_CSV',
      referenciaUnidad: null,
      conciliado: false,
      pagoId: null,
      pagoParqueaderoId: null,
      naturaleza: 'CREDITO',
    },
  ],
};

/** La ficha de la unidad tal como la responde el API a un órgano de control. */
function fichaDeControl(e: Escenario): Escenario {
  return e
    .en('GET', '/unidades', () => [UNIDAD])
    .en('GET', `/unidades/${UNIDAD_ID}`, () => UNIDAD)
    .en('GET', `/unidades/${UNIDAD_ID}/ocupantes`, () => [OCUPANTE])
    .en('GET', '/vehiculos', () => [VEHICULO])
    .en('GET', '/mascotas', () => [MASCOTA]);
}

function menu(page: Page) {
  return page.getByRole('navigation', { name: 'Menú del conjunto' });
}

async function verMenu(page: Page, visibles: string[], ocultas: string[]): Promise<void> {
  const nav = menu(page);
  await expect(nav.getByRole('link', { name: 'Inicio', exact: true })).toBeVisible();
  for (const texto of visibles) {
    await expect(nav.getByRole('link', { name: texto, exact: true }), texto).toBeVisible();
  }
  for (const texto of ocultas) {
    await expect(nav.getByRole('link', { name: texto, exact: true }), texto).toHaveCount(0);
  }
}

test.describe('Menú por rol', () => {
  test('el consejo ve control y finanzas en lectura, sin portería ni contabilidad', async ({
    page,
  }) => {
    await new Escenario(page, conRoles('Carla Consejo', 'CONSEJO')).iniciar('/inicio');
    await verMenu(
      page,
      ['Cartera', 'Egresos', 'Presupuesto', 'Aprobaciones del consejo', 'Miembros del consejo'],
      ['Portería', 'Caja', 'Contabilidad', 'Usuarios', 'Mis pagos', 'Mis visitas'],
    );
  });

  test('el auditor y el revisor fiscal ven la contabilidad; el auditor no descarga', async ({
    page,
  }) => {
    const e = new Escenario(page, conRoles('Andrés Auditor', 'AUDITOR'))
      .en('GET', '/contabilidad/exportaciones', () => [
        {
          id: '00000000-0000-4000-8000-000000000901',
          periodo: '2026-11',
          formato: 'GENERICO_CSV',
          registros: 12,
          generadaEn: '2026-12-01T10:00:00-05:00',
          generadaPorNombre: 'Admin',
          hashSha256: 'abc123',
        },
      ])
      .en('GET', '/contabilidad/facturas', () => []);
    await e.iniciar('/inicio');
    await verMenu(
      page,
      ['Cartera', 'Contabilidad', 'Control y auditoría'],
      ['Aprobaciones del consejo', 'Miembros del consejo', 'Caja', 'Convivencia'],
    );

    await menu(page).getByRole('link', { name: 'Contabilidad', exact: true }).click();
    await expect(page).toHaveURL(/\/contabilidad$/);
    await expect(page.getByRole('cell', { name: '2026-11', exact: true })).toBeVisible();
    await expect(page.getByRole('button', { name: 'Descargar' })).toHaveCount(0);
  });

  test('el revisor fiscal ve la contabilidad', async ({ page }) => {
    await new Escenario(page, conRoles('Rita Revisora', 'REVISOR_FISCAL')).iniciar('/inicio');
    await verMenu(page, ['Contabilidad', 'Cartera'], ['Aprobaciones del consejo', 'Usuarios']);
  });

  for (const [nombre, rol] of [
    ['el consejo', 'CONSEJO'],
    ['el auditor', 'AUDITOR'],
    ['el revisor fiscal', 'REVISOR_FISCAL'],
  ] as const) {
    test(`${nombre} consulta la bandeja de pagos por revisar sin aprobar ni rechazar`, async ({
      page,
    }) => {
      const e = new Escenario(page, conRoles('Control', rol))
        .en('GET', '/cartera/bandeja', () => [EN_REVISION])
        .en('GET', `/cartera/pagos/${EN_REVISION.pago.id}/comprobante`, () => ({
          url: 'about:blank',
        }));
      await e.iniciar('/admin/cartera?pestana=pagos');
      await expect(page.getByRole('tab', { name: 'Pagos por revisar' })).toHaveAttribute(
        'aria-selected',
        'true',
      );
      await expect(page.getByText('Torre 1 101 · $')).toBeVisible();
      await expect(page.getByText(/Transferencia Pedro/)).toBeVisible();
      await expect(page.getByText(/Los consultas en solo lectura/)).toBeVisible();
      await expect(page.getByRole('button', { name: 'Ver comprobante' })).toBeVisible();
      await expect(page.getByRole('button', { name: 'Aprobar' })).toHaveCount(0);
      await expect(page.getByRole('button', { name: 'Rechazar' })).toHaveCount(0);
      await expect(page.getByRole('radio')).toHaveCount(0);
    });
  }

  for (const [nombre, rol] of [
    ['el consejo', 'CONSEJO'],
    ['el auditor', 'AUDITOR'],
  ] as const) {
    test(`${nombre} abre la ficha de la unidad en solo lectura`, async ({ page }) => {
      const e = fichaDeControl(new Escenario(page, conRoles('Control', rol)));
      await e.iniciar('/unidades');
      await page.getByRole('link', { name: '101', exact: true }).click();
      await expect(page).toHaveURL(new RegExp(`/unidades/${UNIDAD_ID}$`));
      await expect(page.getByRole('heading', { name: 'Torre 1 · 101' })).toBeVisible();
      await expect(page.getByText('Consulta en solo lectura.')).toBeVisible();
      await expect(page.getByRole('cell', { name: /Pedro Propietario/ })).toBeVisible();
      await expect(page.getByRole('cell', { name: 'ABC123' })).toBeVisible();
      await expect(page.getByText('Luna')).toBeVisible();
      await expect(page.getByText('Cargado')).toBeVisible();
      // Ninguna acción de escritura ni descarga de documentos personales.
      for (const accion of [
        'Invitar ocupante',
        'Traspasar propiedad',
        'Cambiar residencia',
        'Retirar',
        'Registrar vehículo',
        'Registrar mascota',
        'Editar',
        'Documentos de ABC123',
        'Ver carné de vacunas de Luna',
      ]) {
        await expect(page.getByRole('button', { name: accion }), accion).toHaveCount(0);
      }
      await expect(page.getByText('Subir', { exact: true })).toHaveCount(0);
      await expect(page.getByText('Reemplazar', { exact: true })).toHaveCount(0);
    });
  }

  test('el auditor consulta la configuración sin votar ni proponer cambios', async ({ page }) => {
    const solicitud = {
      id: '00000000-0000-4000-8000-000000000a51',
      tipo: 'CAMBIO' as const,
      estado: 'PENDIENTE' as const,
      motivo: 'Ajuste de la portería',
      propuestaPorId: '00000000-0000-4000-8000-000000000399',
      propuestaPorNombre: 'Admin',
      creadaEn: new Date().toISOString(),
      expiraEn: fechaEn(7) + 'T12:00:00Z',
      resueltaEn: null,
      aplicadaEn: null,
      motivoResolucion: null,
      cambios: [
        {
          seccion: 'PORTERIA' as const,
          parametro: 'porteria.minutos_espera_aprobacion',
          etiqueta: 'Minutos de espera',
          anterior: 3,
          nuevo: 5,
        },
      ],
      aprobadores: [
        {
          usuarioId: '00000000-0000-4000-8000-000000000398',
          nombre: 'Beto Consejo',
          voto: null,
          comentario: null,
          votadoEn: null,
        },
      ],
    };
    const e = new Escenario(page, conRoles('Andrés Auditor', 'AUDITOR'))
      .en('GET', '/configuracion', configuracionConvivencia)
      .en('GET', '/configuracion/solicitudes', () => [solicitud])
      .en('GET', '/documentos', () => [])
      .en('GET', '/contabilidad/catalogo', () => []);
    await e.iniciar('/inicio');
    await verMenu(page, ['Configuración'], ['Aprobaciones del consejo']);
    await menu(page).getByRole('link', { name: 'Configuración', exact: true }).click();
    await expect(page).toHaveURL(/\/configuracion/);
    await expect(page.getByRole('heading', { name: 'Configuración del conjunto' })).toBeVisible();
    await expect(page.getByText(/tú no votas ni cambias nada/)).toBeVisible();

    const secciones = page.getByRole('navigation', { name: 'Secciones de la configuración' });
    await secciones.getByRole('link', { name: 'Portería' }).click();
    await expect(
      page.getByText(/Solo consulta\. Estos datos los cambia la administración/),
    ).toBeVisible();
    await expect(
      page.getByRole('button', { name: /Enviar al consejo|Aplicar cambios/ }),
    ).toHaveCount(0);

    await secciones.getByRole('link', { name: 'Solicitudes' }).click();
    await expect(page.getByText('Ajuste de la portería').first()).toBeVisible();
    await page.getByText('Ajuste de la portería').first().click();
    await expect(page.getByRole('button', { name: 'Aprobar' })).toHaveCount(0);
    await expect(page.getByRole('button', { name: 'Rechazar' })).toHaveCount(0);
    await expect(page.getByRole('button', { name: 'Revisar y votar' })).toHaveCount(0);
    expect(e.llamadas.filter((l) => l.metodo !== 'GET')).toEqual([]);

    // La pantalla de la administración y la del consejo siguen cerradas para el auditor.
    for (const ruta of ['/admin/configuracion', '/consejo']) {
      await page.goto(ruta);
      await expect(page, ruta).toHaveURL(/\/inicio$/);
    }
  });

  test('el guarda ve su operación y las unidades sin enlace al detalle', async ({ page }) => {
    const e = new Escenario(page, conRoles('Gabriel Guarda', 'GUARD')).en(
      'GET',
      '/unidades',
      () => [UNIDAD],
    );
    await e.iniciar('/inicio');
    await verMenu(
      page,
      ['Portería', 'Correspondencia', 'Trasteos', 'Minuta y accesos', 'Unidades'],
      ['Cartera', 'Documentos', 'PQRS', 'Mis visitas', 'Usuarios'],
    );

    await menu(page).getByRole('link', { name: 'Unidades', exact: true }).click();
    await expect(page.getByRole('cell', { name: '101', exact: true })).toBeVisible();
    await expect(page.getByRole('link', { name: '101', exact: true })).toHaveCount(0);

    // Por URL tampoco: el API le responde 404 al detalle.
    await page.goto(`/unidades/${UNIDAD_ID}`);
    await expect(page).toHaveURL(/\/unidades$/);
  });

  test('el propietario no residente no ve ni abre lo de quien vive en la unidad', async ({
    page,
  }) => {
    const e = new Escenario(page, perfilCon('Pedro Propietario', residente('PROPIETARIO', false)));
    await e.iniciar('/inicio');
    await verMenu(
      page,
      ['Mis pagos', 'Mi estado de cuenta', 'Asambleas', 'Presupuesto', 'Arrendar o vender'],
      ['Mis visitas', 'Mi parqueadero', 'Mis domicilios', 'Correspondencia', 'Trasteos'],
    );

    for (const ruta of [
      '/visitas',
      '/parqueadero',
      '/domicilios',
      '/correspondencia',
      '/trasteos',
    ]) {
      await page.goto(ruta);
      await expect(page, ruta).toHaveURL(/\/inicio$/);
    }
  });

  test('el arrendatario no ve ni abre lo que es de los propietarios', async ({ page }) => {
    const e = new Escenario(page, perfilCon('Laura Arrendataria', residente('ARRENDATARIO', true)));
    await e.iniciar('/inicio');
    await verMenu(
      page,
      ['Mis visitas', 'Mi parqueadero', 'Correspondencia', 'Mis pagos', 'Convivencia'],
      [
        'Asambleas',
        'Presupuesto',
        'Control y auditoría',
        'Informes de transparencia',
        'Arrendar o vender',
      ],
    );

    for (const ruta of ['/presupuesto', '/control', '/transparencia']) {
      await page.goto(ruta);
      await expect(page, ruta).toHaveURL(/\/inicio$/);
    }
  });

  test('el familiar sin «Ve finanzas» no ve ni abre el estado de cuenta', async ({ page }) => {
    const e = new Escenario(page, perfilCon('Felipe Familiar', residente('FAMILIAR', true)));
    await e.iniciar('/inicio');
    await verMenu(page, ['Mis pagos', 'Mis visitas'], ['Mi estado de cuenta']);
    await page.goto('/cartera');
    await expect(page).toHaveURL(/\/inicio$/);
  });

  test('el familiar con «Ve finanzas» ve su estado de cuenta', async ({ page }) => {
    const e = new Escenario(page, perfilCon('Fabiola Familiar', residente('FAMILIAR', true, true)))
      .en('GET', `/cartera/unidades/${UNIDAD_ID}/estado-cuenta`, () =>
        errorApi(404, 'UNIDAD_NO_ENCONTRADA', 'La unidad no existe'),
      )
      .en('GET', '/cartera/medios-pago', () => ({ canales: [] }))
      .en('GET', '/cartera/pagos', () => [])
      .en('GET', '/cartera/certificados', () => []);
    await e.iniciar('/inicio');
    await verMenu(page, ['Mi estado de cuenta'], []);
    await menu(page).getByRole('link', { name: 'Mi estado de cuenta', exact: true }).click();
    await expect(page).toHaveURL(/\/cartera$/);
    // Si el titular le quitó el permiso después de entrar, el API lo dice con un aviso claro.
    await expect(
      page.getByText('No tienes acceso al estado de cuenta de esta unidad.'),
    ).toBeVisible();
    await expect(page.getByText('La unidad no existe')).toHaveCount(0);
  });

  test('el arrendatario con un poder ve las asambleas en el menú', async ({ page }) => {
    const apoderado: Perfil = {
      ...perfilCon('Laura Arrendataria', residente('ARRENDATARIO', true)),
      conjuntosConPoder: [CONJUNTO_ID],
    };
    const e = new Escenario(page, apoderado).en('GET', '/asambleas', () => []);
    await e.iniciar('/inicio');
    await verMenu(page, ['Asambleas'], ['Presupuesto', 'Arrendar o vender']);
    await menu(page).getByRole('link', { name: 'Asambleas', exact: true }).click();
    await expect(page).toHaveURL(/\/asambleas$/);
  });
});
