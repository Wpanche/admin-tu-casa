import { expect, test } from '@playwright/test';
import type { Miembro } from '../src/app/core/api/tipos';
import { Escenario, perfil } from './soporte/escenario';

function miembro(n: number, nombre: string, cambios: Partial<Miembro> = {}): Miembro {
  return {
    membresiaId: `00000000-0000-4000-8000-0000000005${String(n).padStart(2, '0')}`,
    usuarioId: `00000000-0000-4000-8000-0000000006${String(n).padStart(2, '0')}`,
    nombreCompleto: nombre,
    email: `${nombre.split(' ')[0].toLowerCase()}@pruebas.example.com`,
    rol: 'GUARD',
    tipoResidente: null,
    unidad: null,
    resideEnUnidad: false,
    activo: true,
    cuentaActiva: true,
    correoSuprimido: false,
    ...cambios,
  };
}

const GUARDA = miembro(1, 'Pedro Guarda');
const RESIDENTE = miembro(2, 'Laura Residente', {
  rol: 'RESIDENT',
  tipoResidente: 'PROPIETARIO',
  unidad: 'Torre 1 · 101',
  resideEnUnidad: true,
});

test.describe('Personal de seguridad', () => {
  test('la administración ve solo a los guardas, invita uno y desactiva otro', async ({ page }) => {
    const e = new Escenario(page, perfil('Admin', ['ADMIN']));
    let miembros = [GUARDA, RESIDENTE];
    const nuevo = miembro(3, 'Marta Celadora');
    e.en('GET', '/usuarios', () => miembros)
      .en('POST', '/usuarios/guardas', () => {
        miembros = [...miembros, nuevo];
        return nuevo;
      })
      .en('POST', `/usuarios/${GUARDA.membresiaId}/desactivar`, () => {
        miembros = miembros.map((m) => (m === GUARDA ? { ...m, activo: false } : m));
        return null;
      });
    await e.iniciar('/inicio');

    await page.getByRole('link', { name: 'Personal de seguridad' }).click();
    await expect(page.getByRole('heading', { name: 'Personal de seguridad' })).toBeVisible();
    const tabla = page.getByRole('region', { name: 'Personal de seguridad' });
    await expect(tabla.getByText('Pedro Guarda')).toBeVisible();
    // Los residentes se gestionan en Usuarios, no aquí.
    await expect(tabla.getByText('Laura Residente')).toHaveCount(0);

    await page.getByRole('button', { name: 'Invitar guarda' }).click();
    const dialogo = page.getByRole('dialog', { name: 'Invitar guarda de portería' });
    await dialogo.getByLabel('Nombre completo').fill('Marta Celadora');
    await dialogo.getByLabel('Correo electrónico').fill('Marta@Pruebas.example.com ');
    await dialogo.getByRole('button', { name: 'Invitar' }).click();
    await expect(page.getByText('Invitación enviada.')).toBeVisible();
    await expect(tabla.getByText('Marta Celadora')).toBeVisible();
    expect(e.enviadas('POST', '/usuarios/guardas')[0].cuerpo).toEqual({
      nombreCompleto: 'Marta Celadora',
      email: 'marta@pruebas.example.com',
    });

    await tabla.getByRole('button', { name: 'Acciones de Pedro Guarda' }).click();
    await page.getByRole('menuitem', { name: 'Desactivar' }).click();
    // Desactivar pide confirmación: cancelar no envía nada.
    const confirmacion = page.getByRole('dialog', { name: '¿Desactivar a Pedro Guarda?' });
    await confirmacion.getByRole('button', { name: 'Cancelar' }).click();
    expect(e.enviadas('POST', `/usuarios/${GUARDA.membresiaId}/desactivar`)).toHaveLength(0);
    await tabla.getByRole('button', { name: 'Acciones de Pedro Guarda' }).click();
    await page.getByRole('menuitem', { name: 'Desactivar' }).click();
    await confirmacion.getByRole('button', { name: 'Desactivar' }).click();
    await expect(page.getByText('Acceso desactivado.')).toBeVisible();
    await expect(tabla.getByRole('row', { name: /Pedro Guarda/ })).toContainText('Inactivo');
  });

  test('una cuenta existente conserva su nombre y se avisa', async ({ page }) => {
    const e = new Escenario(page, perfil('Admin', ['ADMIN']));
    e.en('GET', '/usuarios', () => []).en('POST', '/usuarios/guardas', () =>
      miembro(4, 'Nombre Registrado'),
    );
    await e.iniciar('/admin/seguridad');
    await page.getByRole('button', { name: 'Invitar guarda' }).first().click();
    const dialogo = page.getByRole('dialog', { name: 'Invitar guarda de portería' });
    await dialogo.getByLabel('Nombre completo').fill('Otro Nombre');
    await dialogo.getByLabel('Correo electrónico').fill('nombre@pruebas.example.com');
    await dialogo.getByRole('button', { name: 'Invitar' }).click();
    await expect(page.getByText(/se conservó su nombre: Nombre Registrado/)).toBeVisible();
  });

  test('los administradores y consejeros no tienen acciones de cuenta', async ({ page }) => {
    const e = new Escenario(page, perfil('Admin', ['ADMIN']));
    e.en('GET', '/usuarios', () => [miembro(5, 'Ana Consejera', { rol: 'CONSEJO' }), RESIDENTE]);
    await e.iniciar('/admin/usuarios');
    await page.getByRole('button', { name: 'Acciones de Ana Consejera' }).click();
    await expect(page.getByText('los gestiona tuCasa')).toBeVisible();
    await expect(page.getByRole('menuitem', { name: 'Desactivar' })).toHaveCount(0);
    await page.keyboard.press('Escape');
    // Al cerrar el menú el foco vuelve al botón y su tooltip puede tapar el de la fila siguiente:
    // se abre con el teclado, que no depende de dónde quede el tooltip.
    await page.getByRole('button', { name: 'Acciones de Laura Residente' }).press('Enter');
    await page.getByRole('menuitem', { name: 'Restablecer verificación en dos pasos' }).click();
    await expect(
      page.getByRole('dialog', { name: '¿Restablecer la verificación en dos pasos?' }),
    ).toBeVisible();
  });

  test('sin guardas invita a crear el primero', async ({ page }) => {
    const e = new Escenario(page, perfil('Admin', ['ADMIN']));
    e.en('GET', '/usuarios', () => [RESIDENTE]);
    await e.iniciar('/admin/seguridad');
    await expect(page.getByText('Aún no hay guardas.')).toBeVisible();
  });

  test('el consejo no ve la opción', async ({ page }) => {
    const e = new Escenario(page, perfil('Consejera', ['CONSEJO']));
    await e.iniciar('/');
    await expect(page.getByRole('link', { name: 'Personal de seguridad' })).toHaveCount(0);
  });
});
