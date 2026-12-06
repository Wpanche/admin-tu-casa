import { expect, test } from '@playwright/test';
import type {
  Egreso,
  EnlaceCreado,
  PortalProveedor,
  Proveedor,
  Radicado,
} from '../src/app/core/api/tipos';
import { Escenario, errorApi, fechaEn, perfil } from './soporte/escenario';

const PROVEEDOR_ID = '00000000-0000-4000-8000-000000000a01';
const CATEGORIA_ID = '00000000-0000-4000-8000-000000000a02';
const RADICADO_ID = '00000000-0000-4000-8000-000000000a03';
const EGRESO_ID = '00000000-0000-4000-8000-000000000a04';
const TOKEN = 'enlace-de-prueba-0123456789abcdefghijk';
const ANIO = new Date().getFullYear();

const PROVEEDOR: Proveedor = {
  id: PROVEEDOR_ID,
  nombre: 'Jardines del Valle',
  nit: '900555111-2',
  contacto: null,
  activo: true,
};

function radicado(cambios: Partial<Radicado> = {}): Radicado {
  return {
    id: RADICADO_ID,
    rotulo: `R-${ANIO}-0003`,
    proveedorId: PROVEEDOR_ID,
    proveedorNombre: PROVEEDOR.nombre,
    proveedorNit: PROVEEDOR.nit,
    tipo: 'FACTURA_ELECTRONICA',
    numero: 'FE-1024',
    fechaEmision: fechaEn(-20),
    fechaVencimiento: fechaEn(-2),
    valor: 1_190_000,
    iva: 190_000,
    cufe: 'a'.repeat(96),
    concepto: 'Poda de zonas verdes',
    tieneXml: true,
    origen: 'PROVEEDOR',
    radicadoPor: null,
    radicadoEn: new Date().toISOString(),
    estado: 'RADICADO',
    egresoId: null,
    egresoRotulo: null,
    egresoEstado: null,
    motivoDevolucion: null,
    resueltoEn: null,
    ...cambios,
  };
}

function egreso(): Egreso {
  return {
    id: EGRESO_ID,
    anio: ANIO,
    numero: 12,
    fecha: fechaEn(-20),
    categoriaId: CATEGORIA_ID,
    categoriaNombre: 'Mantenimiento',
    proveedorId: PROVEEDOR_ID,
    proveedorNombre: PROVEEDOR.nombre,
    proveedorNit: PROVEEDOR.nit,
    contratoId: null,
    descripcion: 'Poda de zonas verdes (factura FE-1024)',
    valor: 1_190_000,
    medioPago: 'TRANSFERENCIA',
    tieneComprobante: false,
    movimientoBancarioId: null,
    urgente: false,
    motivoUrgencia: null,
    reglaAprobacion: null,
    valorAcumulado: null,
    estado: 'BORRADOR',
    enviadoEn: null,
    resueltoEn: null,
    fechaPago: null,
    retenciones: 0,
    motivoAnulacion: null,
    registradoPorNombre: 'Ana Administradora',
    registradoEn: new Date().toISOString(),
  };
}

test.describe('Radicación de facturas y cuentas de cobro', () => {
  test('la administración convierte en egreso una factura vencida y crea el enlace del proveedor', async ({
    page,
  }) => {
    const e = new Escenario(page, perfil('Ana Administradora', ['ADMIN']));
    let bandeja: Radicado[] = [radicado()];
    e.en('GET', '/radicados', () => bandeja)
      .en('GET', '/proveedores', () => [PROVEEDOR])
      .en('GET', '/egresos/categorias', () => [
        { id: CATEGORIA_ID, nombre: 'Mantenimiento', activa: true, presupuestos: {} },
      ])
      .en('GET', '/radicacion/enlaces', () => [])
      .en('POST', `/radicados/${RADICADO_ID}/egreso`, () => {
        bandeja = [];
        return {
          radicado: radicado({
            estado: 'EN_EGRESO',
            egresoId: EGRESO_ID,
            egresoRotulo: `E-${ANIO}-0012`,
            egresoEstado: 'BORRADOR',
          }),
          egreso: egreso(),
        };
      })
      .en('POST', '/radicacion/enlaces', (): EnlaceCreado => ({
        enlace: {
          id: '00000000-0000-4000-8000-000000000a05',
          proveedorId: PROVEEDOR_ID,
          proveedorNombre: PROVEEDOR.nombre,
          correo: 'facturas@proveedor.example.com',
          creadoEn: new Date().toISOString(),
          venceEn: new Date(Date.now() + 90 * 86_400_000).toISOString(),
        },
        url: `https://portal.example.com/radicar/${TOKEN}`,
      }));
    await e.iniciar('/radicacion');

    await expect(
      page.getByText(/1 documento por gestionar, por \$\s?1\.190\.000\. 1 está vencido/),
    ).toBeVisible();
    const fila = page.getByRole('row', { name: /FE-1024/ });
    await expect(fila.getByText('Venció hace 2 días')).toBeVisible();
    await expect(fila.getByText('Por el proveedor')).toBeVisible();

    await fila.getByRole('button', { name: 'Crear egreso' }).click();
    const dialogo = page.getByRole('dialog', { name: 'Crear egreso' });
    await dialogo.getByLabel('Categoría').click();
    await page.getByRole('option', { name: 'Mantenimiento' }).click();
    await dialogo.getByRole('button', { name: 'Crear egreso' }).click();
    await expect(page.getByText('Egreso creado en borrador')).toBeVisible();
    expect(e.enviadas('POST', `/radicados/${RADICADO_ID}/egreso`)[0].cuerpo).toEqual({
      categoriaId: CATEGORIA_ID,
      medioPago: 'TRANSFERENCIA',
      descripcion: 'Poda de zonas verdes (factura FE-1024)',
    });
    await expect(page.getByText('No hay documentos en este estado.')).toBeVisible();

    await page.getByRole('tab', { name: 'Enlaces de proveedores' }).click();
    const enlaces = page.getByRole('tabpanel', { name: 'Enlaces de proveedores' });
    await enlaces.getByLabel('Proveedor').click();
    await page.getByRole('option', { name: PROVEEDOR.nombre }).click();
    await enlaces
      .getByLabel('Correo para enviarlo (opcional)')
      .fill('facturas@proveedor.example.com');
    await enlaces.getByRole('button', { name: 'Crear enlace' }).click();
    await expect(page.getByText(`https://portal.example.com/radicar/${TOKEN}`)).toBeVisible();
    expect(e.enviadas('POST', '/radicacion/enlaces')[0].cuerpo).toEqual({
      proveedorId: PROVEEDOR_ID,
      correo: 'facturas@proveedor.example.com',
      dias: 90,
    });
  });

  test('el proveedor radica una cuenta de cobro con su enlace y ve lo devuelto', async ({
    page,
  }) => {
    const e = new Escenario(page, perfil('Sin sesión', []));
    let portal: PortalProveedor = {
      conjunto: 'Conjunto Los Pinos',
      proveedor: PROVEEDOR.nombre,
      proveedorNit: '900555111-2',
      venceEn: new Date(Date.now() + 30 * 86_400_000).toISOString(),
      radicados: [
        {
          rotulo: `R-${ANIO}-0001`,
          tipo: 'CUENTA_COBRO',
          numero: 'CC-6',
          valor: 200_000,
          radicadoEn: new Date().toISOString(),
          estado: 'DEVUELTO',
          motivoDevolucion: 'Falta la firma del contratista',
        },
      ],
    };
    e.en('GET', `/publico/radicacion/${TOKEN}`, () => portal).en(
      'POST',
      `/publico/radicacion/${TOKEN}`,
      () => {
        const nuevo = {
          rotulo: `R-${ANIO}-0002`,
          tipo: 'CUENTA_COBRO' as const,
          numero: 'CC-7',
          valor: 350_000,
          radicadoEn: new Date().toISOString(),
          estado: 'RECIBIDO' as const,
          motivoDevolucion: null,
        };
        portal = { ...portal, radicados: [nuevo, ...portal.radicados] };
        return nuevo;
      },
    );
    await e.iniciarSinSesion(`/radicar/${TOKEN}`);

    await expect(
      page.getByRole('heading', { name: 'Radicar facturas a Conjunto Los Pinos' }),
    ).toBeVisible();
    await expect(
      page.getByText('Motivo de la devolución: Falta la firma del contratista'),
    ).toBeVisible();

    await page.getByRole('radio', { name: 'Cuenta de cobro' }).click();
    await expect(page.getByLabel('Proveedor')).toHaveCount(0);
    await page.getByLabel('Número de la cuenta de cobro').fill('CC-7');
    await page.getByLabel('Valor total').fill('350000');
    await page.getByLabel('Concepto').fill('Arreglo de la puerta del shut de basuras');
    await page.getByRole('button', { name: 'Radicar' }).click();
    await expect(page.getByText('Adjunta la cuenta de cobro firmada.')).toBeVisible();
    await page.getByLabel('Cuenta de cobro firmada (PDF o foto)').setInputFiles({
      name: 'cc-7.pdf',
      mimeType: 'application/pdf',
      buffer: Buffer.from('%PDF-1.4 cuenta de cobro'),
    });
    await page.getByRole('button', { name: 'Radicar' }).click();
    await expect(page.getByText(`Número de radicado: R-${ANIO}-0002`)).toBeVisible();
    expect(e.enviadas('POST', `/publico/radicacion/${TOKEN}`)[0].cuerpo).toMatchObject({
      tipo: 'CUENTA_COBRO',
      numero: 'CC-7',
      valor: '350000',
      fechaEmision: fechaEn(0),
      concepto: 'Arreglo de la puerta del shut de basuras',
      documento: 'cc-7.pdf',
    });
    await expect(page.getByText('Recibido')).toBeVisible();
  });

  test('un enlace vencido o reemplazado lo explica', async ({ page }) => {
    const e = new Escenario(page, perfil('Sin sesión', []));
    e.en('GET', `/publico/radicacion/${TOKEN}`, () =>
      errorApi(404, 'ENLACE_NO_VALIDO', 'El enlace no existe o ya no está vigente'),
    );
    await e.iniciarSinSesion(`/radicar/${TOKEN}`);
    await expect(page.getByRole('heading', { name: 'Enlace no válido' })).toBeVisible();
  });
});
