import { expect, test } from '@playwright/test';
import { PROPIETARIO, fichaConResidencia } from './soporte/datos';
import { Escenario, UNIDAD_ID, fechaEn, perfil } from './soporte/escenario';

test.describe('Residencia en la ficha de la unidad', () => {
  test('la administración ve el historial y confirma la residencia pendiente', async ({ page }) => {
    const e = fichaConResidencia(new Escenario(page, perfil('Admin', ['ADMIN'])));
    e.en('PUT', `/ocupantes/${PROPIETARIO.membresiaId}/residencia`, () => null);
    await e.iniciar(`/unidades/${UNIDAD_ID}`);

    const seccion = page.getByRole('region', { name: 'Residencia' });
    await expect(seccion.getByRole('note')).toContainText(
      'Terminó el arriendo: confirma si Pedro Propietario vuelve a vivir en la unidad.',
    );
    await expect(seccion).toContainText('Nadie figura como residente.');
    await seccion.getByText('Historial de residencia (2)').click();
    const historial = seccion.getByRole('table');
    await expect(historial.getByRole('row')).toHaveCount(3);
    await expect(historial).toContainText('Arriendo de la unidad');
    await expect(historial).toContainText('Registro del ocupante');
    await expect(page.getByText('Residencia por confirmar')).toBeVisible();

    await seccion.getByRole('button', { name: 'Confirmar residencia' }).click();
    const dialogo = page.getByRole('dialog', { name: 'Cambiar residencia' });
    await expect(dialogo.getByRole('radio', { name: 'Vive en la unidad', exact: true })).toBeChecked();
    await expect(dialogo.getByRole('button', { name: 'Guardar' })).toBeDisabled();
    await dialogo.getByLabel('Motivo').fill('Terminó el arriendo y volvió');
    await dialogo.getByRole('button', { name: 'Guardar' }).click();
    await expect(dialogo).toBeHidden();
    expect(e.enviadas('PUT', `/ocupantes/${PROPIETARIO.membresiaId}/residencia`)[0]?.cuerpo).toEqual({
      resideEnUnidad: true,
      fechaEfectiva: fechaEn(0),
      motivo: 'Terminó el arriendo y volvió',
    });
  });

  test('el residente sin propiedad no consulta la residencia', async ({ page }) => {
    const e = fichaConResidencia(new Escenario(page, perfil('Ana Arrendataria', ['RESIDENT'])));
    await e.iniciar(`/unidades/${UNIDAD_ID}`);
    await page.getByRole('heading', { name: 'Ocupantes' }).waitFor();
    await expect(page.getByRole('region', { name: 'Residencia' })).toHaveCount(0);
    await expect(page.getByRole('button', { name: 'Cambiar residencia' })).toHaveCount(0);
    expect(e.enviadas('GET', `/unidades/${UNIDAD_ID}/residencia`)).toEqual([]);
  });
});
