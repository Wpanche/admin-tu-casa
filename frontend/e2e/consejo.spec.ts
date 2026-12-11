import { expect, test } from '@playwright/test';
import type { CambioConsejo, Perfil, Solicitud, VistaConsejo } from '../src/app/core/api/tipos';
import { configuracionConvivencia } from './soporte/datos';
import { CONJUNTO_ID, Escenario, fechaEn, perfil } from './soporte/escenario';

const ANA = '00000000-0000-4000-8000-000000000901';
const BETO = '00000000-0000-4000-8000-000000000902';
const CARLA = '00000000-0000-4000-8000-000000000903';
const MEMBRESIA_BETO = '00000000-0000-4000-8000-000000000912';
const CAMBIO = '00000000-0000-4000-8000-000000000920';

function vista(cambios: Partial<VistaConsejo> = {}): VistaConsejo {
  return {
    miembros: [
      {
        membresiaId: '00000000-0000-4000-8000-000000000911',
        usuarioId: ANA,
        nombreCompleto: 'Ana Pérez',
        desde: fechaEn(-300),
      },
      {
        membresiaId: MEMBRESIA_BETO,
        usuarioId: BETO,
        nombreCompleto: 'Beto Ruiz',
        desde: fechaEn(-300),
      },
    ],
    candidatos: [{ id: CARLA, nombreCompleto: 'Carla Gómez', unidad: 'Torre 2 302' }],
    periodoHasta: fechaEn(-5),
    vencido: true,
    pendiente: null,
    historial: [],
    puedeVotar: false,
    yaVoto: false,
    elecciones: [],
    ...cambios,
  };
}

function cambio(cambios: Partial<CambioConsejo> = {}): CambioConsejo {
  return {
    id: CAMBIO,
    conjuntoId: CONJUNTO_ID,
    conjuntoNombre: 'Conjunto de pruebas E2E',
    fechaAsamblea: fechaEn(0),
    periodoHasta: fechaEn(364),
    entrantes: [{ id: CARLA, nombreCompleto: 'Carla Gómez', unidad: 'Torre 2 302' }],
    salientes: [{ id: MEMBRESIA_BETO, nombreCompleto: 'Beto Ruiz', unidad: null }],
    revisa: 'CONSEJO',
    estado: 'PENDIENTE',
    motivoRechazo: null,
    propuestoEn: new Date().toISOString(),
    resueltoEn: null,
    votos: [],
    consejerosVigentes: 2,
    votosNecesarios: 2,
    ...cambios,
  };
}

test.describe('Miembros del consejo', () => {
  test('la administración registra el cambio que eligió la asamblea', async ({ page }) => {
    const e = new Escenario(page, perfil('Ana Administradora', ['ADMIN']));
    let actual = vista();
    e.en('GET', '/consejo', () => actual).en('POST', '/consejo/cambios', () => {
      actual = vista({ pendiente: cambio() });
      return actual.pendiente;
    });
    await e.iniciar('/consejo-administracion');

    await expect(
      page.getByRole('heading', { level: 1, name: 'Miembros del consejo' }),
    ).toBeVisible();
    await expect(page.getByText(/El periodo del consejo venció/)).toBeVisible();
    const actuales = page.getByRole('region', { name: 'Consejo actual' });
    await expect(actuales.getByText('Ana Pérez')).toBeVisible();

    const formulario = page.getByRole('region', { name: 'Registrar cambio de consejo' });
    const enviar = formulario.getByRole('button', { name: 'Enviar al consejo' });
    await expect(enviar).toBeDisabled();
    await formulario.getByRole('checkbox', { name: 'Beto Ruiz' }).check();
    const entran = formulario.getByRole('combobox', { name: 'Entran al consejo' });
    await entran.fill('gomez');
    await page.getByRole('option', { name: /Carla Gómez/ }).click();
    const elegidos = formulario.getByRole('list', { name: /Entran/ });
    await expect(elegidos.getByRole('listitem')).toHaveText([/Carla Gómez · Torre 2 302/]);
    await expect(entran).toHaveValue('');
    await entran.fill('nadie así');
    await expect(page.getByRole('option', { name: 'Ningún propietario coincide' })).toBeVisible();
    await entran.fill('');
    await page.keyboard.press('Escape');
    // Quitar y volver a elegir desde la lista aparte.
    await elegidos.getByRole('button', { name: 'Quitar a Carla Gómez' }).click();
    await expect(formulario.getByText('Aún no has elegido a nadie.')).toBeVisible();
    await entran.fill('302');
    await page.getByRole('option', { name: /Carla Gómez/ }).click();
    await expect(formulario.getByText('El consejo queda con 2 miembros.')).toBeVisible();
    await formulario.getByLabel('Acta de la asamblea (PDF)').setInputFiles({
      name: 'acta-consejo.pdf',
      mimeType: 'application/pdf',
      buffer: Buffer.from('%PDF-1.4 acta'),
    });
    await enviar.click();

    await expect(page.getByText('Cambio enviado al consejo.')).toBeVisible();
    expect(e.enviadas('POST', '/consejo/cambios')[0].cuerpo).toEqual({
      fechaAsamblea: fechaEn(0),
      periodoHasta: fechaEn(364),
      entrantes: CARLA,
      salientes: MEMBRESIA_BETO,
      acta: 'acta-consejo.pdf',
    });
    const pendiente = page.getByRole('region', { name: 'Cambio por aprobar' });
    await expect(pendiente.getByText('0 de 2 votos a favor necesarios')).toBeVisible();
    await expect(pendiente.getByRole('button', { name: 'Cancelar cambio' })).toBeVisible();
    await expect(pendiente.getByRole('button', { name: 'Aprobar' })).toHaveCount(0);
  });

  test('la administración registra el cambio con el resultado de la elección en asamblea', async ({
    page,
  }) => {
    const e = new Escenario(page, perfil('Ana Administradora', ['ADMIN']));
    const eleccion = {
      votacionId: '00000000-0000-4000-8000-000000000930',
      asambleaId: '00000000-0000-4000-8000-000000000931',
      asambleaTitulo: 'Asamblea ordinaria 2027',
      fecha: new Date(`${fechaEn(-2)}T15:00:00`).toISOString(),
      puestos: 2,
      elegidos: [
        { id: CARLA, nombreCompleto: 'Carla Gómez', unidad: 'Torre 2 302' },
        { id: ANA, nombreCompleto: 'Ana Pérez', unidad: 'Torre 1 101' },
      ],
      empatados: [],
      sinQuorum: false,
    };
    let actual = vista({ elecciones: [eleccion] });
    e.en('GET', '/consejo', () => actual).en('POST', '/consejo/cambios', () => {
      actual = vista({ pendiente: cambio({ eleccion }) });
      return actual.pendiente;
    });
    // Desde la asamblea llega con la elección en el enlace: el formulario ya está lleno.
    await e.iniciar(`/consejo-administracion?eleccion=${eleccion.votacionId}`);

    const formulario = page.getByRole('region', { name: 'Registrar cambio de consejo' });
    await expect(formulario.getByText('En uso')).toBeVisible();
    // Ana sigue (fue reelegida); Beto no quedó elegido y sale; Carla entra.
    await expect(formulario.getByRole('checkbox', { name: 'Beto Ruiz' })).toBeChecked();
    await expect(formulario.getByRole('checkbox', { name: 'Ana Pérez' })).not.toBeChecked();
    await expect(formulario.getByRole('list', { name: /Entran/ }).getByRole('listitem')).toHaveText(
      [/Carla Gómez/],
    );
    await expect(formulario.getByText('El consejo queda con 2 miembros.')).toBeVisible();
    await formulario.getByLabel('Acta de la asamblea (PDF)').setInputFiles({
      name: 'acta.pdf',
      mimeType: 'application/pdf',
      buffer: Buffer.from('%PDF-1.4 acta'),
    });
    await formulario.getByRole('button', { name: 'Enviar al consejo' }).click();

    await expect(page.getByText('Cambio enviado al consejo.')).toBeVisible();
    const cuerpo = e.enviadas('POST', '/consejo/cambios')[0].cuerpo;
    expect(cuerpo).toMatchObject({
      fechaAsamblea: fechaEn(-2),
      entrantes: CARLA,
      salientes: MEMBRESIA_BETO,
      eleccionId: eleccion.votacionId,
    });
    const pendiente = page.getByRole('region', { name: 'Cambio por aprobar' });
    await expect(
      pendiente.getByText('Elegidos: Carla Gómez (Torre 2 302), Ana Pérez (Torre 1 101).'),
    ).toBeVisible();
  });

  test('un consejero rechaza el cambio con un motivo', async ({ page }) => {
    const e = new Escenario(page, perfil('Ana Pérez', ['CONSEJO']));
    e.en('GET', '/consejo', () =>
      vista({ pendiente: cambio(), puedeVotar: true, candidatos: [] }),
    ).en('POST', `/consejo/cambios/${CAMBIO}/votos`, () => ({ estado: 'PENDIENTE' }));
    await e.iniciar('/consejo-administracion');

    const pendiente = page.getByRole('region', { name: 'Cambio por aprobar' });
    await expect(pendiente.getByText('Carla Gómez')).toBeVisible();
    await expect(page.getByRole('region', { name: 'Registrar cambio de consejo' })).toHaveCount(0);
    await pendiente.getByRole('button', { name: 'Rechazar' }).click();
    const dialogo = page.getByRole('dialog', { name: 'Rechazar el cambio de consejo' });
    await dialogo.getByLabel('Motivo').fill('El acta no menciona a Carla');
    await dialogo.getByRole('button', { name: 'Rechazar' }).click();
    await expect(page.getByText('Voto registrado. Faltan votos para decidir.')).toBeVisible();
    expect(e.enviadas('POST', `/consejo/cambios/${CAMBIO}/votos`)[0].cuerpo).toEqual({
      voto: 'RECHAZADO',
      comentario: 'El acta no menciona a Carla',
    });
  });
});

test('tuCasa valida el primer consejo de un conjunto', async ({ page }) => {
  const sofia: Perfil = { ...perfil('Sofía Plataforma', []), superAdmin: true };
  const e = new Escenario(page, sofia);
  let pendientes = [
    cambio({ revisa: 'PLATAFORMA', salientes: [], consejerosVigentes: 0, votosNecesarios: 1 }),
  ];
  e.en('GET', '/plataforma/cambios-consejo', () => pendientes).en(
    'POST',
    `/plataforma/cambios-consejo/${CAMBIO}/resolver`,
    () => {
      pendientes = [];
      return null;
    },
  );
  await e.iniciar('/plataforma/cambios-consejo');

  const tarjeta = page.getByRole('region', { name: 'Conjunto de pruebas E2E' });
  await expect(tarjeta.getByText('Primer consejo')).toBeVisible();
  const entran = tarjeta.getByRole('region', { name: 'Entran (1)' });
  await expect(entran.getByRole('listitem')).toHaveText([/Carla Gómez\s*Torre 2 302/]);
  await expect(tarjeta.getByRole('region', { name: 'Salen (0)' })).toContainText('Nadie sale');
  await tarjeta.getByRole('button', { name: 'Aprobar' }).click();
  await page.getByRole('dialog').getByRole('button', { name: 'Aprobar' }).click();
  await expect(page.getByText('Cambio aprobado y aplicado.')).toBeVisible();
  await expect(page.getByText('No hay cambios de consejo por revisar.')).toBeVisible();
  expect(e.enviadas('POST', `/plataforma/cambios-consejo/${CAMBIO}/resolver`)[0].cuerpo).toEqual({
    aprobar: true,
    motivo: null,
  });
});

test('el consejero ve en el menú lo que espera su voto', async ({ page }) => {
  const e = new Escenario(page, perfil('Ana Pérez', ['RESIDENT', 'CONSEJO']));
  e.en('GET', '/pendientes', () => [
    {
      clave: 'solicitudes_por_votar',
      texto: 'Solicitudes esperando tu voto',
      cantidad: 2,
      ruta: '/consejo',
    },
    {
      clave: 'cambios_consejo_por_votar',
      texto: 'Cambio de consejo esperando tu voto',
      cantidad: 1,
      ruta: '/consejo-administracion',
    },
  ]).en('GET', '/consejo', () => vista({ pendiente: cambio(), puedeVotar: true, candidatos: [] }));
  await e.iniciar('/inicio');

  const menu = page.getByRole('navigation', { name: 'Menú del conjunto' });
  await expect(
    menu.getByRole('link', { name: /Aprobaciones del consejo.*2 por resolver/ }),
  ).toBeVisible();
  const miembros = menu.getByRole('link', { name: /Miembros del consejo.*1 por resolver/ });
  await expect(miembros).toBeVisible();
  // Sigue viendo su portal de propietario.
  await expect(menu.getByRole('link', { name: 'Mis pagos' })).toBeVisible();

  await page.getByRole('button', { name: 'Notificaciones: 3 por resolver' }).click();
  await page.getByRole('menuitem', { name: /Cambio de consejo esperando tu voto/ }).click();
  await expect(page).toHaveURL(/\/consejo-administracion$/);
  await expect(
    page
      .getByRole('region', { name: 'Cambio por aprobar' })
      .getByRole('button', { name: 'Aprobar' }),
  ).toBeVisible();
});

test('el inicio muestra los votos pendientes del consejo y las novedades del conjunto', async ({
  page,
}) => {
  const e = new Escenario(page, perfil('Ana Pérez', ['RESIDENT', 'CONSEJO']));
  e.en('GET', '/pendientes', () => [
    {
      clave: 'cambios_consejo_por_votar',
      texto: 'Cambio de consejo esperando tu voto',
      cantidad: 1,
      ruta: '/consejo-administracion',
    },
    {
      clave: 'solicitudes_por_votar',
      texto: 'Solicitudes esperando tu voto',
      cantidad: 2,
      ruta: '/consejo',
    },
  ])
    .en('GET', '/novedades', () => [
      {
        clave: 'postulacion:1',
        tipo: 'POSTULACION_CONSEJO',
        titulo: 'Postúlate al consejo de administración',
        detalle: 'La asamblea «Asamblea ordinaria 2027» elige consejo',
        fecha: new Date().toISOString(),
        ruta: '/asambleas/00000000-0000-4000-8000-000000000b01',
        destacada: true,
      },
      {
        clave: 'comunicado:1',
        tipo: 'COMUNICADO',
        titulo: 'Corte de agua',
        detalle: 'Comunicado de Ana Administradora',
        fecha: new Date().toISOString(),
        ruta: '/comunicados',
        destacada: false,
      },
      {
        clave: 'consejo:1',
        tipo: 'CONSEJO',
        titulo: 'Hay cambios en el consejo de administración',
        detalle: 'Entran: Carla Gómez',
        fecha: new Date().toISOString(),
        ruta: null,
        destacada: false,
      },
    ])
    .en('GET', '/tablero', () => ({
      pqrsAbiertas: 0,
      pqrsHorasPromedioRespuesta: null,
      accesosHoy: 0,
      reservasPendientes: 0,
      procesosConvivenciaActivos: 0,
      polizasVencidas: 0,
      polizasPorVencer: 0,
      contratosPorVencer: 0,
      mantenimientosVencidos: 0,
    }))
    .en('GET', '/consejo', () => vista({ pendiente: cambio(), puedeVotar: true, candidatos: [] }));
  await e.iniciar('/inicio');

  const porResolver = page.getByRole('region', { name: 'Por resolver' });
  await expect(porResolver.getByRole('link')).toHaveText([
    /Cambio de consejo esperando tu voto\s*1/,
    /Solicitudes esperando tu voto\s*2/,
  ]);
  const novedades = page.getByRole('region', { name: 'Novedades del conjunto' });
  await expect(novedades.getByRole('listitem')).toHaveText([
    /Postúlate al consejo de administración/,
    /Corte de agua/,
    /Hay cambios en el consejo de administración.*Entran: Carla Gómez/,
  ]);
  // La novedad informativa no es un enlace.
  await expect(novedades.getByRole('link')).toHaveCount(2);

  await porResolver.getByRole('link', { name: /Cambio de consejo esperando tu voto/ }).click();
  await expect(page).toHaveURL(/\/consejo-administracion$/);
});

test('el consejo consulta la configuración y sabe quién cambia cada dato', async ({ page }) => {
  const e = new Escenario(page, perfil('Ana Consejo', ['RESIDENT', 'CONSEJO']));
  let pidioCatalogo = false;
  e.en('GET', '/configuracion', configuracionConvivencia)
    .en('GET', '/configuracion/solicitudes', () => [])
    .en('GET', '/documentos', () => [])
    .en('GET', '/contabilidad/catalogo', () => {
      pidioCatalogo = true;
      return [];
    });
  await e.iniciar('/consejo?seccion=porteria');
  await expect(page.getByText(/Aquí consultas la configuración vigente/)).toBeVisible();
  await expect(
    page.getByText(/Solo consulta\. Estos datos los cambia la administración/),
  ).toBeVisible();

  await page.getByRole('link', { name: 'Contabilidad' }).click();
  await expect(
    page.getByText(/Las cuentas del PUC las consultan la administración, el revisor fiscal/),
  ).toBeVisible();
  await expect(page.getByRole('alert')).toHaveCount(0);
  expect(pidioCatalogo).toBe(false);
});

test('el consejo revisa por secciones la configuración para pasar a operación y vota', async ({
  page,
}) => {
  const e = new Escenario(page, perfil('Ana Consejo', ['RESIDENT', 'CONSEJO']));
  const yo = '00000000-0000-4000-8000-000000000301';
  const solicitud: Solicitud = {
    id: '00000000-0000-4000-8000-000000000641',
    tipo: 'CONFIGURACION_INICIAL',
    estado: 'PENDIENTE',
    motivo: 'Configuración completa para pasar a operación',
    propuestaPorId: '00000000-0000-4000-8000-000000000399',
    propuestaPorNombre: 'Admin',
    creadaEn: new Date().toISOString(),
    expiraEn: fechaEn(7) + 'T12:00:00Z',
    resueltaEn: null,
    aplicadaEn: null,
    motivoResolucion: null,
    cambios: [
      {
        seccion: 'GENERAL',
        parametro: 'general.nombre',
        etiqueta: 'Nombre del conjunto',
        anterior: 'Prado',
        nuevo: 'Prado',
      },
      {
        seccion: 'PORTERIA',
        parametro: 'porteria.minutos_espera_aprobacion',
        etiqueta: 'Minutos de espera',
        anterior: 3,
        nuevo: 3,
      },
      {
        seccion: 'PORTERIA',
        parametro: 'porteria.meses_retencion_visitantes',
        etiqueta: 'Meses de retención de visitantes',
        anterior: 12,
        nuevo: 12,
      },
      {
        seccion: 'GENERAL',
        parametro: 'conjunto.etapa',
        etiqueta: 'Etapa del conjunto',
        anterior: 'CONFIGURACION_INICIAL',
        nuevo: 'EN_OPERACION',
      },
    ],
    aprobadores: [
      { usuarioId: yo, nombre: 'Ana Consejo', voto: null, comentario: null, votadoEn: null },
      {
        usuarioId: '00000000-0000-4000-8000-000000000398',
        nombre: 'Beto Consejo',
        voto: 'APROBADA',
        comentario: null,
        votadoEn: new Date().toISOString(),
      },
    ],
  };
  let votos = 0;
  e.en('GET', '/configuracion', () => ({
    ...configuracionConvivencia(),
    etapa: 'CONFIGURACION_INICIAL',
    solicitudOperacion: solicitud,
  }))
    .en('GET', '/configuracion/solicitudes', () => [solicitud])
    .en('POST', `/configuracion/solicitudes/${solicitud.id}/votos`, () => {
      votos++;
      return { ...solicitud, estado: 'APROBADA' };
    });
  await e.iniciar('/consejo?seccion=porteria');
  // Fuera de Solicitudes, un aviso lleva a votar en lugar de repetir la solicitud completa.
  await page.getByRole('button', { name: 'Revisar y votar' }).click();
  await expect(page).toHaveURL(/seccion=solicitudes/);
  await expect(page.getByRole('heading', { name: 'Votos del consejo' })).toBeVisible();
  await expect(page.getByText(/1 de 2 aprobaron/)).toBeVisible();
  await expect(page.getByRole('timer', { name: /Tiempo para votar: \d+ d/ })).toBeVisible();
  await page.screenshot({});
  await expect(page.getByRole('progressbar', { name: 'Consejeros que aprobaron' })).toHaveAttribute(
    'aria-valuenow',
    '1',
  );
  await expect(page.getByText(/pasa de configuración inicial a operación/)).toBeVisible();
  await expect(page.getByText(/3 datos en 2 secciones/)).toBeVisible();
  await expect(page.getByText('Etapa del conjunto')).toHaveCount(0);

  await page.getByText('Portería', { exact: true }).last().click();
  await expect(page.getByText('Meses de retención de visitantes')).toBeVisible();
  await page.getByLabel('Buscar un dato').fill('nombre');
  await expect(page.getByText('Nombre del conjunto')).toBeVisible();
  await expect(page.getByText('Meses de retención de visitantes')).toHaveCount(0);

  await page.getByRole('button', { name: 'Aprobar' }).click();
  await expect.poll(() => votos).toBe(1);
});
