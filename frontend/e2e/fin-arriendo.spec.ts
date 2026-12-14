import { expect, test } from '@playwright/test';
import type { MisDatos, Ocupante, Perfil } from '../src/app/core/api/tipos';
import { PROPIETARIO, fichaConResidencia } from './soporte/datos';
import { CONJUNTO_ID, Escenario, UNIDAD_ID, fechaEn, perfil } from './soporte/escenario';

const ARRENDATARIA: Ocupante = {
  ...PROPIETARIO,
  membresiaId: '00000000-0000-4000-8000-000000000731',
  usuarioId: '00000000-0000-4000-8000-000000000732',
  nombreCompleto: 'Ana Arrendataria',
  email: 'ana@e2e.local',
  tipoResidente: 'ARRENDATARIO',
  resideEnUnidad: true,
  fechaInicio: fechaEn(-300),
  fechaFin: fechaEn(10),
};

test.describe('Fin del arriendo', () => {
  test('la administración prorroga el arriendo desde la ficha de la unidad', async ({ page }) => {
    const e = fichaConResidencia(new Escenario(page, perfil('Admin', ['ADMIN'])));
    e.en('GET', `/unidades/${UNIDAD_ID}/ocupantes`, () => [PROPIETARIO, ARRENDATARIA]);
    e.en('PUT', `/ocupantes/${ARRENDATARIA.membresiaId}/fin-arriendo`, () => ({
      ...ARRENDATARIA,
      fechaFin: fechaEn(375),
    }));
    await e.iniciar(`/unidades/${UNIDAD_ID}`);

    await page.getByRole('button', { name: 'Prorrogar arriendo' }).click();
    const dialogo = page.getByRole('dialog', { name: 'Prorrogar arriendo' });
    await expect(dialogo).toContainText('Ana Arrendataria, arrendatario desde el');
    await dialogo.getByLabel('Nueva fecha de fin').fill(fechaEn(375));
    await dialogo.getByRole('button', { name: 'Guardar' }).click();
    await expect(dialogo).toBeHidden();
    expect(
      e.enviadas('PUT', `/ocupantes/${ARRENDATARIA.membresiaId}/fin-arriendo`)[0]?.cuerpo,
    ).toEqual({
      fechaFin: fechaEn(375),
    });
    await expect(page.getByText('Fecha de fin del arriendo actualizada.')).toBeVisible();
  });

  test('el arrendatario no ve «Prorrogar arriendo»', async ({ page }) => {
    const e = fichaConResidencia(new Escenario(page, perfil('Ana Arrendataria', ['RESIDENT'])));
    e.en('GET', `/unidades/${UNIDAD_ID}/ocupantes`, () => [PROPIETARIO, ARRENDATARIA]);
    await e.iniciar(`/unidades/${UNIDAD_ID}`);
    await page.getByRole('heading', { name: 'Ocupantes' }).waitFor();
    await expect(page.getByRole('button', { name: 'Prorrogar arriendo' })).toHaveCount(0);
  });

  test('el ex arrendatario llega a «Mis datos» sin entrar al conjunto', async ({ page }) => {
    const exArrendataria: Perfil = {
      ...perfil('Ana Arrendataria', []),
      arriendoTerminadoEl: fechaEn(-3),
    };
    const e = new Escenario(page, exArrendataria);
    const datos: MisDatos = {
      ambitos: [{ conjuntoId: CONJUNTO_ID, nombre: 'Conjunto de pruebas E2E', vigente: false }],
      copias: [],
      solicitudes: [],
      diasRetencionCopia: 7,
    };
    e.en('GET', '/me/datos', () => datos);
    await e.iniciar('/');

    await expect(page.getByRole('heading', { name: 'Tu arriendo terminó' })).toBeVisible();
    await page.getByRole('link', { name: 'Mis datos' }).click();
    await expect(page).toHaveURL(/\/sin-acceso\/mis-datos$/);
    await expect(page.getByRole('heading', { name: 'Mis datos', level: 1 })).toBeVisible();
    await expect(page.getByText('Copia de tus datos')).toBeVisible();
    await expect(page.getByRole('link', { name: 'Salir' })).toBeVisible();
  });
});
