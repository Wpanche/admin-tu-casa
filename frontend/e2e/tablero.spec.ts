import { expect, test } from '@playwright/test';
import { Escenario, perfil } from './soporte/escenario';

test('el tablero de inicio muestra PQRS abiertas, accesos del día y vencimientos', async ({
  page,
}) => {
  const e = new Escenario(page, perfil('Admin', ['ADMIN']));
  e.en('GET', '/push/cobertura', () => ({ total: 10, conPush: 4 })).en('GET', '/tablero', () => ({
    pqrsAbiertas: 3,
    pqrsHorasPromedioRespuesta: 5.5,
    accesosHoy: 27,
    reservasPendientes: 2,
    procesosConvivenciaActivos: 1,
    polizasVencidas: 1,
    polizasPorVencer: 0,
    contratosPorVencer: 2,
    mantenimientosVencidos: 0,
  }));
  await e.iniciar('/inicio');
  await expect(page.getByRole('link', { name: /PQRS abiertas\s*3/ })).toBeVisible();
  await expect(page.getByText('Accesos de hoy')).toBeVisible();
  await expect(page.getByText('27', { exact: true })).toBeVisible();
  await expect(page.getByText('1 pólizas vencidas')).toBeVisible();
  await expect(page.getByText('2 contratos por vencer')).toBeVisible();
});
