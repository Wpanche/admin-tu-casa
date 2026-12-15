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
    recaudoMesPorcentaje: 82.5,
    visitantesActivosAhora: 4,
    reservasHoy: 6,
  }));
  await e.iniciar('/inicio');
  await expect(page.getByRole('link', { name: /PQRS abiertas\s*3/ })).toBeVisible();
  await expect(page.getByText('Accesos de hoy')).toBeVisible();
  await expect(page.getByText('27', { exact: true })).toBeVisible();
  await expect(page.getByText('1 póliza vencida')).toBeVisible();
  await expect(page.getByText('2 contratos por vencer')).toBeVisible();
  await expect(page.getByRole('link', { name: /Recaudo del mes\s*82,5 %/ })).toHaveAttribute(
    'href',
    '/admin/cartera',
  );
  await expect(
    page.getByRole('listitem').filter({ hasText: 'Visitantes dentro ahora' }),
  ).toContainText('4');
  await expect(page.getByRole('link', { name: /Reservas de hoy\s*6/ })).toBeVisible();
});

test('sin cuentas de cobro del mes el recaudo no inventa un porcentaje', async ({ page }) => {
  const e = new Escenario(page, perfil('Consejera', ['CONSEJO']));
  e.en('GET', '/tablero', () => ({
    pqrsAbiertas: 0,
    pqrsHorasPromedioRespuesta: null,
    accesosHoy: 0,
    reservasPendientes: 0,
    procesosConvivenciaActivos: 0,
    polizasVencidas: 0,
    polizasPorVencer: 0,
    contratosPorVencer: 0,
    mantenimientosVencidos: 0,
    recaudoMesPorcentaje: null,
    visitantesActivosAhora: 0,
    reservasHoy: 0,
  }));
  await e.iniciar('/inicio');
  const recaudo = page.getByRole('link', { name: /Recaudo del mes/ });
  await expect(recaudo).toContainText('Aún no hay cuentas de cobro este mes');
  await expect(recaudo).not.toContainText('%');
});

test('el residente no ve los indicadores del tablero', async ({ page }) => {
  const e = new Escenario(page, perfil('Residente', ['RESIDENT']));
  await e.iniciar('/inicio');
  await expect(page.getByRole('heading', { name: 'Novedades del conjunto' })).toBeVisible();
  await expect(page.getByText('Recaudo del mes')).toHaveCount(0);
  expect(e.enviadas('GET', '/tablero')).toHaveLength(0);
});
