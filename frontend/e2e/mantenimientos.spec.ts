import { expect, test } from '@playwright/test';
import type { Contrato } from '../src/app/core/api/tipos';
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
