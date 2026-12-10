import { expect, test } from '@playwright/test';
import type { FacturaElectronica } from '../src/app/core/api/tipos';
import { Escenario, perfil } from './soporte/escenario';

const RECHAZADA_ID = '00000000-0000-4000-8000-000000001101';
const ACEPTADA_ID = '00000000-0000-4000-8000-000000001102';
const RESERVA_ID = '00000000-0000-4000-8000-000000001103';

function factura(cambios: Partial<FacturaElectronica>): FacturaElectronica {
  return {
    id: RECHAZADA_ID,
    origen: 'RESERVA_ZONA',
    origenId: RESERVA_ID,
    descripcion: 'Alquiler Salón social 2026-12-13',
    medioPago: 'NO_DEFINIDO',
    adquirienteTipo: 'PERSONA_NATURAL',
    adquirienteTipoDocumento: 'CC',
    adquirienteNombre: 'Pedro Propietario',
    adquirienteDocumento: '1020304050',
    adquirienteCorreo: null,
    base: 100_000,
    iva: 19_000,
    total: 119_000,
    porcentajeIva: '19.00',
    referencia: 'TC-FE-000000000000400080000000000011010',
    modo: 'PRUEBAS',
    numero: null,
    cufe: null,
    urlPublica: null,
    qrUrl: null,
    estado: 'PENDIENTE',
    intentos: 0,
    proximoIntento: null,
    ultimoError: null,
    creadaEn: new Date().toISOString(),
    validadaEn: null,
    anuladaEn: null,
    detalleRechazo: null,
    notaCredito: null,
    ...cambios,
  };
}

test.describe('Facturación electrónica con Factus', () => {
  test('el administrador corrige el adquiriente de una factura rechazada y la reenvía', async ({
    page,
  }) => {
    const e = new Escenario(page, perfil('Ana Administradora', ['ADMIN']));
    const rechazada = factura({
      estado: 'RECHAZADA',
      intentos: 1,
      detalleRechazo: 'Documento con errores; FAK24: Rechazo: NIT del adquiriente inválido',
    });
    const reenviar = `/contabilidad/facturas/${RECHAZADA_ID}/reenviar`;
    e.en('GET', '/contabilidad/exportaciones', () => [])
      .en('GET', '/contabilidad/facturas', () => [rechazada])
      .en('POST', reenviar, () => ({ ...rechazada, estado: 'PENDIENTE', detalleRechazo: null }));
    await e.iniciar('/contabilidad');
    await page.getByRole('tab', { name: 'Facturación electrónica' }).click();
    await expect(page.getByText('FAK24: Rechazo: NIT del adquiriente inválido')).toBeVisible();

    await page.getByRole('button', { name: 'Corregir y reenviar' }).click();
    await page.getByRole('dialog').getByLabel('Adquiriente').click();
    await page.getByRole('option', { name: 'Persona jurídica (NIT)' }).click();
    await page.getByLabel('NIT').fill('900.123.456-8');
    await page.getByLabel('Razón social').fill('Eventos del Norte SAS');
    await page.getByLabel('Correo para enviar la factura (opcional)').fill('facturas@example.com');
    await page.getByRole('button', { name: 'Reenviar' }).click();

    await expect(page.getByText('quedó en cola para enviarse de nuevo')).toBeVisible();
    expect(e.enviadas('POST', reenviar)[0].cuerpo).toEqual({
      adquiriente: {
        tipo: 'PERSONA_JURIDICA',
        tipoDocumento: 'NIT',
        documento: '900.123.456-8',
        nombre: 'Eventos del Norte SAS',
        correo: 'facturas@example.com',
      },
    });
  });

  test('una factura aceptada muestra su número y se anula con nota crédito', async ({ page }) => {
    const e = new Escenario(page, perfil('Ana Administradora', ['ADMIN']));
    const aceptada = factura({
      id: ACEPTADA_ID,
      estado: 'ACEPTADA',
      numero: 'SETP990000123',
      cufe: 'cufe-de-la-factura-de-pruebas',
      urlPublica: 'https://catalogo-vpfe-hab.dian.gov.co/document/searchqr?documentkey=cufe',
      validadaEn: new Date().toISOString(),
      intentos: 1,
    });
    const anular = `/contabilidad/facturas/${ACEPTADA_ID}/anular`;
    e.en('GET', '/contabilidad/exportaciones', () => [])
      .en('GET', '/contabilidad/facturas', () => [aceptada])
      .en('POST', anular, () => aceptada);
    await e.iniciar('/contabilidad');
    await page.getByRole('tab', { name: 'Facturación electrónica' }).click();
    const enlace = page.getByRole('link', { name: 'SETP990000123' });
    await expect(enlace).toHaveAttribute('href', aceptada.urlPublica ?? '');
    await expect(page.getByText('Aceptada por la DIAN')).toBeVisible();
    await expect(page.getByRole('button', { name: 'Corregir y reenviar' })).toHaveCount(0);

    await page.getByRole('button', { name: 'Anular' }).click();
    await expect(page.getByText('Se emitirá una nota crédito ante la DIAN')).toBeVisible();
    await page.getByLabel('Motivo de la anulación').fill('Reserva cobrada dos veces');
    await page.getByRole('dialog').getByRole('button', { name: 'Anular' }).click();
    await expect(page.getByText('La nota crédito quedó en cola para la DIAN.')).toBeVisible();
    expect(e.enviadas('POST', anular)[0].cuerpo).toEqual({ motivo: 'Reserva cobrada dos veces' });
  });

  test('el revisor ve las facturas sin acciones', async ({ page }) => {
    const e = new Escenario(page, perfil('Raúl Revisor', ['REVISOR_FISCAL']));
    e.en('GET', '/contabilidad/exportaciones', () => []).en('GET', '/contabilidad/facturas', () => [
      factura({ estado: 'RECHAZADA' }),
    ]);
    await e.iniciar('/contabilidad');
    await page.getByRole('tab', { name: 'Facturación electrónica' }).click();
    await expect(page.getByText('Rechazada', { exact: true })).toBeVisible();
    await expect(page.getByRole('button', { name: 'Corregir y reenviar' })).toHaveCount(0);
    await expect(page.getByRole('button', { name: 'Anular' })).toHaveCount(0);
  });
});
