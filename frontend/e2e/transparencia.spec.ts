import { expect, test } from '@playwright/test';
import type {
  DetalleEgreso,
  DetalleInforme,
  Egreso,
  Informe,
  Inscripcion,
  TurnoAuditoria,
} from '../src/app/core/api/tipos';
import { Escenario, UNIDAD_ID, errorApi, fechaEn, perfil } from './soporte/escenario';

const EGRESO_ID = '00000000-0000-4000-8000-000000000701';
const CATEGORIA_ID = '00000000-0000-4000-8000-000000000702';
const PROVEEDOR_ID = '00000000-0000-4000-8000-000000000703';
const USUARIO_ID = '00000000-0000-4000-8000-000000000301';

function egreso(cambios: Partial<Egreso> = {}): Egreso {
  return {
    id: EGRESO_ID,
    anio: 2026,
    numero: 7,
    fecha: fechaEn(-2),
    categoriaId: CATEGORIA_ID,
    categoriaNombre: 'Vigilancia',
    proveedorId: PROVEEDOR_ID,
    proveedorNombre: 'Seguridad Andina SAS',
    proveedorNit: '900777888',
    contratoId: null,
    descripcion: 'Servicio de vigilancia de noviembre',
    valor: 4_800_000,
    medioPago: 'TRANSFERENCIA',
    tieneComprobante: false,
    movimientoBancarioId: null,
    urgente: false,
    motivoUrgencia: null,
    reglaAprobacion: 'MAYORIA',
    valorAcumulado: 4_800_000,
    estado: 'PENDIENTE_APROBACION',
    enviadoEn: new Date().toISOString(),
    resueltoEn: null,
    fechaPago: null,
    retenciones: 0,
    motivoAnulacion: null,
    registradoPorNombre: 'Ana Administradora',
    registradoEn: new Date().toISOString(),
    ...cambios,
  };
}

function detalle(base: Egreso, votos: DetalleEgreso['votos'], puedoVotar: boolean): DetalleEgreso {
  const aFavor = votos.filter((v) => v.decision === 'APROBAR').length;
  return {
    egreso: base,
    votos,
    escrutinio: { aFavor, enContra: votos.length - aFavor, habilitados: 3 },
    puedoVotar,
  };
}

function turno(cambios: Partial<TurnoAuditoria> = {}): TurnoAuditoria {
  return {
    id: '00000000-0000-4000-8000-000000000711',
    periodo: '2026-12',
    auditorId: USUARIO_ID,
    auditorNombre: 'Pedro Propietario',
    estado: 'ASIGNADO',
    semilla: 'a1b2c3',
    candidatos: [],
    sorteadoEn: new Date().toISOString(),
    aceptaAntesDe: new Date(Date.now() + 3 * 86_400_000).toISOString(),
    inicio: fechaEn(1),
    fin: fechaEn(30),
    finCierre: fechaEn(40),
    aceptadoEn: null,
    informeCierre: null,
    cerradoEn: null,
    ...cambios,
  };
}

test.describe('Transparencia y control', () => {
  test('el consejero aprueba un egreso pendiente', async ({ page }) => {
    const e = new Escenario(page, perfil('Carlos Consejero', ['CONSEJO']));
    let actual = detalle(egreso(), [], true);
    const ruta = `/egresos/${EGRESO_ID}`;
    e.en('GET', ruta, () => actual).en('POST', `${ruta}/votos`, () => {
      actual = detalle(
        egreso({ estado: 'APROBADO' }),
        [
          {
            consejeroId: USUARIO_ID,
            consejeroNombre: 'Carlos Consejero',
            decision: 'APROBAR',
            comentario: 'Conforme al contrato',
            fecha: new Date().toISOString(),
          },
        ],
        false,
      );
      return actual;
    });
    await e.iniciar(ruta);
    await expect(page.getByText('Pendiente de aprobación')).toBeVisible();
    await page.getByRole('button', { name: 'Aprobar', exact: true }).click();
    await page.getByLabel('Comentario').fill('Conforme al contrato');
    await page.getByRole('dialog').getByRole('button', { name: 'Aprobar' }).click();
    await expect(page.getByText('Aprobado', { exact: true })).toBeVisible();
    await expect(page.getByText('A favor: 1')).toBeVisible();
    await expect(page.getByRole('button', { name: 'Aprobar', exact: true })).toHaveCount(0);
    expect(e.enviadas('POST', `${ruta}/votos`)[0].cuerpo).toEqual({
      decision: 'APROBAR',
      comentario: 'Conforme al contrato',
    });
  });

  test('la administración registra el pago de un egreso aprobado con su comprobante', async ({
    page,
  }) => {
    const e = new Escenario(page, perfil('Ana Administradora', ['ADMIN']));
    let actual = detalle(egreso({ estado: 'APROBADO' }), [], false);
    const ruta = `/egresos/${EGRESO_ID}`;
    e.en('GET', ruta, () => actual)
      .en('GET', '/egresos/debitos', () => [])
      .en('POST', `${ruta}/pago`, () => {
        actual = detalle(
          egreso({ estado: 'PAGADO', fechaPago: fechaEn(0), tieneComprobante: true }),
          [],
          false,
        );
        return actual;
      });
    await e.iniciar(ruta);
    await page.getByLabel('Comprobante de pago').setInputFiles({
      name: 'comprobante.pdf',
      mimeType: 'application/pdf',
      buffer: Buffer.from('%PDF-1.4'),
    });
    await page.getByLabel('Retenciones (opcional)').fill('24000');
    await page.getByRole('button', { name: 'Registrar pago' }).click();
    await expect(page.getByRole('button', { name: 'Ver comprobante de pago' })).toBeVisible();
    await expect(page.getByText('No hay débitos sin ligar')).toBeVisible();
    expect(e.enviadas('POST', `${ruta}/pago`)[0].cuerpo).toEqual({
      fechaPago: fechaEn(0),
      comprobante: 'comprobante.pdf',
      retenciones: '24000',
    });
  });

  test('el propietario se inscribe y acepta su turno de auditoría', async ({ page }) => {
    const e = new Escenario(page, perfil('Pedro Propietario', ['RESIDENT']));
    let inscripciones: Inscripcion[] = [];
    let turnos: TurnoAuditoria[] = [];
    e.en('GET', '/auditoria/hallazgos', () => [])
      .en('GET', '/auditoria/inscripciones', () => inscripciones)
      .en('GET', '/auditoria/turnos', () => turnos)
      .en('GET', '/auditoria/compromisos', () => [])
      .en('POST', '/auditoria/inscripciones', () => {
        inscripciones = [
          {
            id: '00000000-0000-4000-8000-000000000712',
            usuarioId: USUARIO_ID,
            usuarioNombre: 'Pedro Propietario',
            unidadId: UNIDAD_ID,
            unidadEtiqueta: 'Torre 1 101',
            inscritaEn: new Date().toISOString(),
          },
        ];
        turnos = [turno()];
        return inscripciones[0];
      });
    // El aviso del sorteo abre directamente la pestaña de propietarios auditores.
    await e.iniciar('/control?pestana=auditores');
    await expect(page.getByRole('link', { name: 'Control y auditoría' })).toBeVisible();
    await expect(page.getByRole('tab', { name: 'Alertas' })).toHaveCount(0);
    await expect(page.getByRole('tab', { name: 'Propietarios auditores' })).toHaveAttribute(
      'aria-selected',
      'true',
    );
    await page.getByRole('button', { name: 'Inscribirme' }).click();
    await expect(page.getByText('por la unidad Torre 1 101')).toBeVisible();
    expect(e.enviadas('POST', '/auditoria/inscripciones')[0].cuerpo).toEqual({
      unidadId: UNIDAD_ID,
    });

    const aceptacion = `/auditoria/turnos/${turno().id}/aceptacion`;
    e.en('POST', aceptacion, () => {
      turnos = [turno({ estado: 'ACEPTADO', aceptadoEn: new Date().toISOString() })];
      return turnos[0];
    });
    await page.getByRole('button', { name: 'Acepto el turno y la confidencialidad' }).click();
    await expect(page.getByRole('button', { name: 'Presentar informe de cierre' })).toBeVisible();
    expect(e.enviadas('POST', aceptacion)[0].cuerpo).toEqual({ aceptaConfidencialidad: true });
  });

  test('la exportación contable avisa qué cuentas faltan', async ({ page }) => {
    const e = new Escenario(page, perfil('Ana Administradora', ['ADMIN']));
    e.en('GET', '/contabilidad/exportaciones', () => [])
      .en('GET', '/contabilidad/facturas', () => [])
      .en('POST', '/contabilidad/exportaciones', () =>
        errorApi(
          422,
          'MAPEOS_CONTABLES_FALTANTES',
          'Faltan cuentas del PUC para: Concepto de cobro Administración',
        ),
      );
    await e.iniciar('/contabilidad');
    await page.getByLabel('Mes cerrado').fill('2026-11');
    await page.getByRole('button', { name: 'Exportar' }).click();
    await expect(page.getByText('Faltan cuentas del PUC para: Concepto de cobro')).toBeVisible();
    expect(e.enviadas('POST', '/contabilidad/exportaciones')[0].cuerpo).toEqual({
      periodo: '2026-11',
      formato: null,
    });
  });

  test('el propietario consulta el informe mensual con cifras agregadas', async ({ page }) => {
    const e = new Escenario(page, perfil('Pedro Propietario', ['RESIDENT']));
    const informe: Informe = {
      id: '00000000-0000-4000-8000-000000000721',
      tipo: 'MENSUAL',
      periodo: '2026-11',
      publicadoEn: new Date().toISOString(),
      enviadoAPropietarios: true,
    };
    const datos: DetalleInforme = {
      ...informe,
      datos: {
        desde: '2026-11-01',
        hasta: '2026-11-30',
        recaudo: {
          facturado: 30_000_000,
          recaudado: 27_000_000,
          porcentaje: '90.00',
          meses: [],
          canales: [{ canal: 'WOMPI', pagos: 40, total: 27_000_000 }],
        },
        cartera: {
          vencida: 3_000_000,
          unidadesEnMora: 4,
          unidades: 60,
          fondoImprevistos: 9_000_000,
        },
        egresos: {
          total: 4_800_000,
          categorias: [
            {
              categoria: 'Vigilancia',
              pagado: 4_800_000,
              egresos: 1,
              presupuestoAnual: 57_600_000,
              ejecucion: '8.33',
            },
          ],
          aprobacion: { APROBADO_CONSEJO: 1 },
        },
        control: {
          alertas: { DEBITO_SIN_EGRESO: 1 },
          hallazgos: {},
          hallazgosPublicados: [
            { numero: 1, titulo: 'Pagos sin soporte', severidad: 'ALERTA', estado: 'ABIERTO' },
          ],
          turnosAuditoria: {},
        },
      },
    };
    e.en('GET', '/transparencia/informes', () => [informe]).en(
      'GET',
      `/transparencia/informes/${informe.id}`,
      () => datos,
    );
    await e.iniciar('/transparencia');
    await expect(page.getByRole('heading', { name: 'Mensual 2026-11' })).toBeVisible();
    await expect(page.getByText('(90.00 %)')).toBeVisible();
    await expect(page.getByText('en 4 de 60 unidades')).toBeVisible();
    await expect(page.getByRole('cell', { name: '8.33 %' })).toBeVisible();
    await expect(page.getByText('Débito sin egreso: 1')).toBeVisible();
    await expect(page.getByText('1. Pagos sin soporte (Alerta, Abierto)')).toBeVisible();
    await expect(page.getByRole('button', { name: /Publicar/ })).toHaveCount(0);
  });
});
