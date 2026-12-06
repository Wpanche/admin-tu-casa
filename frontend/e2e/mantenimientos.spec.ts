import { expect, test } from '@playwright/test';
import type {
  ActivoMantenimiento,
  Contrato,
  PlanMantenimiento,
  Poliza,
} from '../src/app/core/api/tipos';
import { Escenario, fechaEn, perfil } from './soporte/escenario';

function contrato(cambios: Partial<Contrato>): Contrato {
  return {
    id: '00000000-0000-4000-8000-000000000801',
    proveedorId: '00000000-0000-4000-8000-000000000802',
    proveedorNombre: 'Vigilancia de pruebas',
    objeto: 'Servicio de vigilancia',
    valorMensual: 900_000,
    inicio: fechaEn(-400),
    fin: fechaEn(-5),
    renovacionAutomatica: false,
    diasAlerta: 30,
    cotizaciones: 3,
    terminadoEn: null,
    ...cambios,
  };
}

test('un contrato con renovación automática no se muestra vencido al pasar su fecha de fin', async ({
  page,
}) => {
  const e = new Escenario(page, perfil('Admin', ['ADMIN']));
  e.en('GET', '/mantenimientos/activos', () => [])
    .en('GET', '/mantenimientos/planes', () => [])
    .en('GET', '/proveedores', () => [])
    .en('GET', '/polizas', () => [])
    .en('GET', '/contratos', () => [
      contrato({ renovacionAutomatica: true }),
      contrato({
        id: '00000000-0000-4000-8000-000000000803',
        objeto: 'Aseo de zonas comunes',
      }),
    ]);
  await e.iniciar('/mantenimientos');
  await page.getByRole('tab', { name: 'Contratos' }).click();
  await expect(
    page.getByRole('row', { name: /Servicio de vigilancia.*Renovado automáticamente/ }),
  ).toBeVisible();
  await expect(page.getByRole('row', { name: /Aseo de zonas comunes.*Vencido/ })).toBeVisible();
});

const ACTIVO: ActivoMantenimiento = {
  id: '00000000-0000-4000-8000-000000000811',
  nombre: 'Ascensor torre 1',
  tipo: 'Ascensor',
  ubicacion: null,
  requiereCertificacion: true,
  activo: true,
};

const PLAN: PlanMantenimiento = {
  id: '00000000-0000-4000-8000-000000000812',
  activoId: ACTIVO.id,
  activoNombre: ACTIVO.nombre,
  actividad: 'Revisión mensual',
  frecuenciaDias: 30,
  proveedorId: null,
  proveedorNombre: null,
  proximaFecha: fechaEn(5),
  diasAlerta: 10,
  activo: true,
};

test('aplazar un plan de mantenimiento pide el motivo y lo envía', async ({ page }) => {
  const e = new Escenario(page, perfil('Admin', ['ADMIN']));
  e.en('GET', '/mantenimientos/activos', () => [ACTIVO])
    .en('GET', '/mantenimientos/planes', () => [PLAN])
    .en('GET', '/proveedores', () => [])
    .en('GET', '/polizas', () => [])
    .en('GET', '/contratos', () => [])
    .en('PUT', `/mantenimientos/planes/${PLAN.id}`, () => ({ ...PLAN, proximaFecha: fechaEn(40) }));
  await e.iniciar('/mantenimientos');
  await page.getByRole('row', { name: /Revisión mensual/ }).getByRole('button', { name: 'Editar' }).click();
  await page.getByLabel('Próxima fecha').fill(fechaEn(40));
  await page.getByRole('button', { name: 'Guardar' }).click();
  const dialogo = page.getByRole('dialog');
  await expect(dialogo.getByText('Aplazar el mantenimiento')).toBeVisible();
  await dialogo.getByLabel('Motivo (queda en la auditoría)').fill('El proveedor reprogramó la visita');
  await dialogo.getByRole('button', { name: 'Guardar' }).click();
  await expect.poll(() => e.enviadas('PUT', `/mantenimientos/planes/${PLAN.id}`).length).toBe(1);
  expect(e.enviadas('PUT', `/mantenimientos/planes/${PLAN.id}`)[0].cuerpo).toMatchObject({
    proximaFecha: fechaEn(40),
    motivo: 'El proveedor reprogramó la visita',
  });
});

test('una póliza renovada se marca como tal y deja de mostrarse por vencer', async ({ page }) => {
  const anterior: Poliza = {
    id: '00000000-0000-4000-8000-000000000821',
    tipo: 'AREAS_COMUNES',
    aseguradora: 'Aseguradora de pruebas',
    numero: 'POL-1',
    valorAsegurado: 500_000_000,
    inicio: fechaEn(-360),
    vence: fechaEn(5),
    reemplazaAId: null,
    reemplazadaPorId: '00000000-0000-4000-8000-000000000822',
  };
  const nueva: Poliza = {
    ...anterior,
    id: '00000000-0000-4000-8000-000000000822',
    inicio: fechaEn(5),
    vence: fechaEn(370),
    reemplazaAId: anterior.id,
    reemplazadaPorId: null,
  };
  const e = new Escenario(page, perfil('Admin', ['ADMIN']));
  e.en('GET', '/mantenimientos/activos', () => [])
    .en('GET', '/mantenimientos/planes', () => [])
    .en('GET', '/proveedores', () => [])
    .en('GET', '/polizas', () => [anterior, nueva])
    .en('GET', '/contratos', () => []);
  await e.iniciar('/mantenimientos');
  await page.getByRole('tab', { name: 'Pólizas' }).click();
  await expect(page.getByRole('row', { name: /POL-1.*Renovada/ })).toHaveCount(1);
  await expect(page.getByRole('row', { name: /POL-1.*Vigente/ })).toHaveCount(1);
  await expect(page.getByText(/Vence en \d+ días/)).toHaveCount(0);
});
