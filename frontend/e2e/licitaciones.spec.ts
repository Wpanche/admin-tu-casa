import { expect, test } from '@playwright/test';
import type {
  DetalleLicitacion,
  Licitacion,
  PortalPropuesta,
  PropuestaLicitacion,
  RegistroProveedor,
  ResumenLicitacion,
} from '../src/app/core/api/tipos';
import { Escenario, errorApi, perfil } from './soporte/escenario';

const ID = '00000000-0000-4000-8000-00000000c001';
const CATEGORIA = '00000000-0000-4000-8000-00000000c0a1';
const TOKEN = 'token-de-invitacion-e2e-0123456789abcdef';
const HORA = 3_600_000;

function licitacion(cambios: Partial<Licitacion> = {}): Licitacion {
  return {
    id: ID,
    titulo: 'Impermeabilización de cubiertas',
    descripcion: 'Impermeabilizar las cubiertas de las torres 1 a 4 con manto asfáltico.',
    categoriaId: CATEGORIA,
    categoriaNombre: 'Mantenimiento',
    publica: true,
    cierraEn: new Date(Date.now() + 72 * HORA).toISOString(),
    estado: 'ABIERTA',
    abiertaEn: new Date(Date.now() - 24 * HORA).toISOString(),
    propuestaId: null,
    motivoEleccion: null,
    justificacion: null,
    propuestasRecibidas: null,
    reglaAprobacion: null,
    motivoCierre: null,
    resueltaEn: null,
    creadaEn: new Date(Date.now() - 48 * HORA).toISOString(),
    ...cambios,
  };
}

function detalle(cambios: Partial<DetalleLicitacion> = {}): DetalleLicitacion {
  return {
    licitacion: licitacion(),
    invitaciones: [],
    recibidas: 0,
    propuestas: [],
    cerrada: false,
    minPropuestas: 3,
    umbral: 5_000_000,
    votos: [],
    escrutinio: null,
    puedeEditar: true,
    puedeVotar: false,
    ...cambios,
  };
}

function propuesta(n: number, valor: number): PropuestaLicitacion {
  return {
    id: `00000000-0000-4000-8000-00000000d00${n}`,
    proveedorId: `00000000-0000-4000-8000-00000000e00${n}`,
    proveedorNombre: `Proveedor ${n} S.A.S.`,
    proveedorNit: `90000000${n}-1`,
    valor,
    plazoDias: 30 + n,
    descripcion: `Propuesta técnica del proveedor ${n}.`,
    versiones: 1,
    enviadaEn: new Date(Date.now() - 30 * HORA).toISOString(),
    actualizadaEn: new Date(Date.now() - 30 * HORA).toISOString(),
  };
}

test.describe('Licitaciones', () => {
  test('la administración crea un borrador y lo abre', async ({ page }) => {
    const e = new Escenario(page, perfil('Admin', ['ADMIN']));
    const borrador = detalle({ licitacion: licitacion({ estado: 'BORRADOR', abiertaEn: null }) });
    e.en('GET', '/licitaciones', () => [])
      .en('GET', '/egresos/categorias', () => [
        { id: CATEGORIA, nombre: 'Mantenimiento', activa: true, presupuestos: {} },
      ])
      .en('GET', '/proveedores', () => [])
      .en('POST', '/licitaciones', () => ({ id: ID }))
      .en('GET', `/licitaciones/${ID}`, () => borrador)
      .en('POST', `/licitaciones/${ID}/apertura`, () => detalle());
    await e.iniciar('/licitaciones');

    await expect(page.getByRole('heading', { name: 'Licitaciones y proveedores' })).toBeVisible();
    await expect(page.getByText('Todavía no hay licitaciones.')).toBeVisible();
    await page.getByLabel('Título').fill('Impermeabilización de cubiertas');
    await page
      .getByLabel('Qué se necesita')
      .fill('Impermeabilizar las cubiertas de las torres 1 a 4 con manto asfáltico.');
    await page.getByLabel('Categoría de gasto').click();
    await page.getByRole('option', { name: 'Mantenimiento' }).click();
    await page.getByRole('button', { name: 'Crear borrador' }).click();

    await expect(page).toHaveURL(new RegExp(`/licitaciones/${ID}$`));
    const cuerpo = e.enviadas('POST', '/licitaciones')[0].cuerpo as Record<string, unknown>;
    expect(cuerpo).toMatchObject({
      titulo: 'Impermeabilización de cubiertas',
      categoriaId: CATEGORIA,
      publica: true,
    });
    expect(Date.parse(cuerpo['cierraEn'] as string)).toBeGreaterThan(Date.now());

    await expect(page.getByText('Borrador', { exact: true })).toBeVisible();
    await page.getByRole('button', { name: 'Abrir y recibir propuestas' }).click();
    await expect(
      page.getByText('Licitación abierta. Ya puedes invitar proveedores.'),
    ).toBeVisible();
    await expect(page.getByRole('heading', { name: 'Invitar proveedores' })).toBeVisible();
  });

  test('invita proveedores y las propuestas quedan selladas hasta el cierre', async ({ page }) => {
    const e = new Escenario(page, perfil('Admin', ['ADMIN']));
    let actual = detalle({ recibidas: 2 });
    e.en('GET', `/licitaciones/${ID}`, () => actual)
      .en('GET', '/proveedores', () => [
        {
          id: 'p1',
          nombre: 'Cubiertas del Norte S.A.S.',
          nit: '900111222',
          contacto: null,
          activo: true,
        },
        { id: 'p2', nombre: 'Proveedor inactivo', nit: '900333444', contacto: null, activo: false },
      ])
      .en('POST', `/licitaciones/${ID}/invitaciones`, () => {
        actual = detalle({
          recibidas: 2,
          invitaciones: [
            {
              id: 'i1',
              proveedorId: 'p1',
              proveedorNombre: 'Cubiertas del Norte S.A.S.',
              proveedorNit: '900111222',
              correo: 'ventas@cubiertas.example.com',
              creadaEn: new Date().toISOString(),
            },
          ],
        });
        return { id: 'i1' };
      });
    await e.iniciar(`/licitaciones/${ID}`);

    await expect(page.getByText('2 recibidas · mínimo 3 (selladas hasta el cierre)')).toBeVisible();
    await expect(page.getByRole('heading', { name: 'Propuestas' })).toHaveCount(0);

    await page.getByRole('combobox', { name: 'Proveedor' }).click();
    await expect(page.getByRole('option', { name: /Proveedor inactivo/ })).toHaveCount(0);
    await page.getByRole('option', { name: /Cubiertas del Norte/ }).click();
    await page.getByLabel('Correo del proveedor').fill('ventas@cubiertas.example.com');
    await page.getByRole('button', { name: 'Enviar invitación' }).click();

    await expect(page.getByText('Invitación enviada por correo.')).toBeVisible();
    expect(e.enviadas('POST', `/licitaciones/${ID}/invitaciones`)[0].cuerpo).toEqual({
      proveedorId: 'p1',
      correo: 'ventas@cubiertas.example.com',
    });
    const invitados = page.getByRole('region', { name: 'Invitados' });
    await expect(invitados.getByText('ventas@cubiertas.example.com')).toBeVisible();
  });

  test('con pocas propuestas desde el umbral pide motivo y justificación', async ({ page }) => {
    const e = new Escenario(page, perfil('Admin', ['ADMIN']));
    const propuestas = [propuesta(1, 6_000_000), propuesta(2, 7_500_000)];
    const cerrada = detalle({
      licitacion: licitacion({ cierraEn: new Date(Date.now() - HORA).toISOString() }),
      recibidas: 2,
      propuestas,
      cerrada: true,
    });
    e.en('GET', `/licitaciones/${ID}`, () => cerrada)
      .en('GET', '/proveedores', () => [])
      .en('POST', `/licitaciones/${ID}/adjudicacion`, () =>
        detalle({
          ...cerrada,
          licitacion: licitacion({
            estado: 'EN_JUSTIFICACION',
            propuestaId: propuestas[1].id,
            reglaAprobacion: 'UNANIMIDAD',
          }),
          escrutinio: { aFavor: 0, enContra: 0, habilitados: 3 },
        }),
      );
    await e.iniciar(`/licitaciones/${ID}`);

    const tabla = page.getByRole('region', { name: 'Propuestas' });
    await expect(tabla.getByText('$7.500.000')).toBeVisible();
    await tabla
      .getByRole('row', { name: /Proveedor 2/ })
      .getByRole('button', { name: 'Elegir' })
      .click();

    await expect(page.getByText('Llegaron 2 de 3 propuestas')).toBeVisible();
    await page.getByRole('button', { name: 'Enviar al consejo' }).click();
    expect(e.enviadas('POST', `/licitaciones/${ID}/adjudicacion`)).toHaveLength(0);

    await page
      .getByLabel('Por qué no eliges la propuesta de menor valor')
      .fill('Ofrece diez años de garantía frente a dos de la otra propuesta.');
    await page
      .getByLabel('Justificación para el consejo')
      .fill('Solo dos empresas atienden cubiertas de esta altura en la ciudad.');
    await page.getByRole('button', { name: 'Enviar al consejo' }).click();

    await expect(page.getByText('el consejo la vota antes de adjudicar')).toBeVisible();
    expect(e.enviadas('POST', `/licitaciones/${ID}/adjudicacion`)[0].cuerpo).toEqual({
      propuestaId: propuestas[1].id,
      motivo: 'Ofrece diez años de garantía frente a dos de la otra propuesta.',
      justificacion: 'Solo dos empresas atienden cubiertas de esta altura en la ciudad.',
    });
    await expect(page.getByRole('heading', { name: 'Votación del consejo' })).toBeVisible();
  });

  test('bajo el umbral y eligiendo la menor se adjudica sin más', async ({ page }) => {
    const e = new Escenario(page, perfil('Admin', ['ADMIN']));
    const propuestas = [propuesta(1, 900_000), propuesta(2, 1_200_000)];
    const cerrada = detalle({ recibidas: 2, propuestas, cerrada: true });
    e.en('GET', `/licitaciones/${ID}`, () => cerrada)
      .en('GET', '/proveedores', () => [])
      .en('POST', `/licitaciones/${ID}/adjudicacion`, () => ({
        ...cerrada,
        licitacion: licitacion({ estado: 'ADJUDICADA', propuestaId: propuestas[0].id }),
      }));
    await e.iniciar(`/licitaciones/${ID}`);

    await page
      .getByRole('row', { name: /Proveedor 1/ })
      .getByRole('button', { name: 'Elegir' })
      .click();
    await expect(page.getByLabel('Por qué no eliges la propuesta de menor valor')).toHaveCount(0);
    await expect(page.getByLabel('Justificación para el consejo')).toHaveCount(0);
    await page.getByRole('button', { name: 'Adjudicar' }).click();

    await expect(page.getByText('Licitación adjudicada a Proveedor 1 S.A.S.')).toBeVisible();
    expect(e.enviadas('POST', `/licitaciones/${ID}/adjudicacion`)[0].cuerpo).toEqual({
      propuestaId: propuestas[0].id,
      motivo: null,
      justificacion: null,
    });
    await expect(page.getByText('Elegida')).toBeVisible();
  });

  test('el consejo vota la justificación', async ({ page }) => {
    const e = new Escenario(page, perfil('Consejera', ['CONSEJO']));
    const propuestas = [propuesta(1, 6_000_000)];
    const enVotacion = detalle({
      licitacion: licitacion({
        estado: 'EN_JUSTIFICACION',
        propuestaId: propuestas[0].id,
        justificacion: 'Solo una empresa certificada respondió en el plazo.',
        reglaAprobacion: 'MAYORIA',
      }),
      recibidas: 1,
      propuestas,
      cerrada: true,
      escrutinio: { aFavor: 1, enContra: 0, habilitados: 3 },
      votos: [
        {
          consejeroId: 'c1',
          consejeroNombre: 'Consejero Uno',
          decision: 'APROBAR',
          comentario: null,
          fecha: new Date().toISOString(),
        },
      ],
      puedeEditar: false,
      puedeVotar: true,
    });
    e.en('GET', `/licitaciones/${ID}`, () => enVotacion).en(
      'POST',
      `/licitaciones/${ID}/votos`,
      () => ({ ...enVotacion, puedeVotar: false }),
    );
    await e.iniciar(`/licitaciones/${ID}`);

    await expect(
      page.getByText('Solo una empresa certificada respondió en el plazo.'),
    ).toBeVisible();
    await expect(page.getByText('Consejero Uno: Aprueba')).toBeVisible();
    await expect(page.getByRole('button', { name: 'Elegir' })).toHaveCount(0);
    await expect(page.getByRole('button', { name: 'Cancelar licitación' })).toHaveCount(0);

    await page.getByRole('button', { name: 'Rechazar' }).click();
    await page.getByRole('dialog').getByLabel('Comentario').fill('Hay que invitar a más empresas.');
    await page.getByRole('dialog').getByRole('button', { name: 'Rechazar' }).click();
    await expect(page.getByText('Voto registrado.')).toBeVisible();
    expect(e.enviadas('POST', `/licitaciones/${ID}/votos`)[0].cuerpo).toEqual({
      decision: 'RECHAZAR',
      comentario: 'Hay que invitar a más empresas.',
    });
  });

  test('la administración revisa los registros de proveedores', async ({ page }) => {
    const e = new Escenario(page, perfil('Admin', ['ADMIN']));
    const pendiente: RegistroProveedor = {
      id: 'r1',
      nombre: 'Jardines del Valle S.A.S.',
      nit: '900444555-1',
      contactoNombre: 'Laura Contacto',
      correo: 'laura@jardines.example.com',
      telefono: '3005550000',
      servicios: 'Mantenimiento de zonas verdes y poda de árboles.',
      tieneCamara: false,
      recibidoEn: new Date().toISOString(),
      estado: 'PENDIENTE',
      proveedorId: null,
      motivoRechazo: null,
      resueltoEn: null,
    };
    const resumen: ResumenLicitacion = { ...licitacion(), invitados: 3, recibidas: 1 };
    e.en('GET', '/licitaciones', () => [resumen])
      .en('GET', '/egresos/categorias', () => [])
      .en('GET', '/proveedores/registros', () => [pendiente])
      .en('POST', '/proveedores/registros/r1/aprobacion', () => ({
        ...pendiente,
        estado: 'APROBADO',
        proveedorId: 'p9',
        resueltoEn: new Date().toISOString(),
      }));
    await e.iniciar('/licitaciones');

    await expect(page.getByRole('link', { name: 'Impermeabilización de cubiertas' })).toBeVisible();
    await page.getByRole('tab', { name: 'Registros de proveedores' }).click();
    await expect(page.getByText('Jardines del Valle S.A.S. · NIT 900444555-1')).toBeVisible();
    await expect(page.getByRole('button', { name: 'Ver cámara de comercio' })).toHaveCount(0);
    await page.getByRole('button', { name: 'Aprobar' }).click();
    await expect(
      page.getByText('Jardines del Valle S.A.S. quedó en el listado de proveedores.'),
    ).toBeVisible();
    await expect(page.getByText('Aprobado', { exact: true })).toBeVisible();
    await expect(page.getByRole('button', { name: 'Aprobar' })).toHaveCount(0);
  });

  test('la auditoría consulta sin poder crear ni aprobar', async ({ page }) => {
    const e = new Escenario(page, perfil('Auditora', ['AUDITOR']));
    e.en('GET', '/licitaciones', () => []).en('GET', '/proveedores/registros', () => []);
    await e.iniciar('/licitaciones');
    await expect(page.getByRole('heading', { name: 'Licitaciones y proveedores' })).toBeVisible();
    await expect(page.getByRole('heading', { name: 'Nueva licitación' })).toHaveCount(0);
    expect(e.enviadas('GET', '/egresos/categorias')).toHaveLength(0);
  });

  test('el residente no ve el menú de licitaciones', async ({ page }) => {
    const e = new Escenario(page, perfil('Residente', ['RESIDENTE']));
    await e.iniciar('/inicio');
    await expect(page.getByRole('link', { name: 'Licitaciones' })).toHaveCount(0);
  });
});

test.describe('Propuesta del proveedor invitado', () => {
  function portal(cambios: Partial<PortalPropuesta> = {}): PortalPropuesta {
    return {
      conjunto: 'Conjunto Los Pinos',
      ciudad: 'Medellín',
      proveedor: 'Cubiertas del Norte S.A.S.',
      titulo: 'Impermeabilización de cubiertas',
      descripcion: 'Impermeabilizar las cubiertas de las torres 1 a 4.',
      categoria: 'Mantenimiento',
      cierraEn: new Date(Date.now() + 48 * HORA).toISOString(),
      abierta: true,
      propuesta: null,
      ...cambios,
    };
  }

  test('envía su propuesta sellada y luego la puede reemplazar', async ({ page }) => {
    const e = new Escenario(page, perfil('Sin sesión', []));
    e.en('GET', `/publico/licitaciones/${TOKEN}`, () => portal()).en(
      'POST',
      `/publico/licitaciones/${TOKEN}`,
      () =>
        portal({
          propuesta: {
            valor: 6_000_000,
            plazoDias: 45,
            descripcion: 'Manto asfáltico de 4 mm con garantía de diez años.',
            versiones: 1,
            actualizadaEn: new Date().toISOString(),
          },
        }),
    );
    await e.iniciarSinSesion(`/licitacion/${TOKEN}`);

    await expect(
      page.getByRole('heading', { name: 'Impermeabilización de cubiertas' }),
    ).toBeVisible();
    await expect(page.getByText('Conjunto Los Pinos · Medellín')).toBeVisible();
    await page.getByLabel('Valor total con impuestos').fill('6000000');
    await page.getByLabel('Plazo de ejecución (días)').fill('45');
    await page
      .getByLabel('Resumen de la propuesta')
      .fill('Manto asfáltico de 4 mm con garantía de diez años.');
    await expect(page.getByRole('button', { name: 'Enviar propuesta' })).toBeDisabled();
    await page.getByLabel('Propuesta detallada (PDF)').setInputFiles({
      name: 'propuesta.pdf',
      mimeType: 'application/pdf',
      buffer: Buffer.from('%PDF-1.4 propuesta'),
    });
    await page.getByRole('button', { name: 'Enviar propuesta' }).click();

    await expect(page.getByText('Recibimos tu propuesta por $6.000.000.')).toBeVisible();
    expect(e.enviadas('POST', `/publico/licitaciones/${TOKEN}`)[0].cuerpo).toEqual({
      valor: '6000000',
      plazoDias: '45',
      descripcion: 'Manto asfáltico de 4 mm con garantía de diez años.',
      documento: 'propuesta.pdf',
    });
    await expect(page.getByRole('heading', { name: 'Tu propuesta' })).toBeVisible();
    await expect(page.getByRole('button', { name: 'Reemplazar propuesta' })).toBeVisible();
  });

  test('cerrada ya no recibe propuestas', async ({ page }) => {
    const e = new Escenario(page, perfil('Sin sesión', []));
    e.en('GET', `/publico/licitaciones/${TOKEN}`, () => portal({ abierta: false }));
    await e.iniciarSinSesion(`/licitacion/${TOKEN}`);
    await expect(page.getByText('La licitación cerró y ya no recibe propuestas.')).toBeVisible();
    await expect(page.getByRole('button', { name: 'Enviar propuesta' })).toHaveCount(0);
  });

  test('un enlace que no existe lo dice', async ({ page }) => {
    const e = new Escenario(page, perfil('Sin sesión', []));
    e.en('GET', `/publico/licitaciones/${TOKEN}`, () =>
      errorApi(404, 'INVITACION_NO_ENCONTRADA', 'La invitación no existe'),
    );
    await e.iniciarSinSesion(`/licitacion/${TOKEN}`);
    await expect(page.getByRole('heading', { name: 'Enlace no válido' })).toBeVisible();
  });
});
