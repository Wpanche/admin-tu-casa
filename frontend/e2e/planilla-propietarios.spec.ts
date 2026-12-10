import { expect, test, type Locator } from '@playwright/test';
import type { Miembro, Ocupante, Unidad } from '../src/app/core/api/tipos';
import { Escenario, errorApi, perfil } from './soporte/escenario';

/** Planilla de propietarios: se pega desde Excel, se valida por fila y se invita en bloque. */

const ID = (n: number) => `00000000-0000-4000-8000-0000000051${String(n).padStart(2, '0')}`;

function unidad(n: number, numero: string, tipo: Unidad['tipo'] = 'APARTAMENTO'): Unidad {
  return { id: ID(n), torreBloque: 'Torre 1', numero, tipo, coeficiente: '2.5000', activa: true };
}

const UNIDADES: Unidad[] = [
  unidad(1, '101'),
  unidad(2, '102'),
  unidad(3, '103'),
  unidad(4, '104'),
  unidad(5, 'L1', 'LOCAL'),
];

const PROPIETARIO_101: Miembro = {
  membresiaId: '00000000-0000-4000-8000-000000005201',
  usuarioId: '00000000-0000-4000-8000-000000005301',
  nombreCompleto: 'Marta Ríos',
  email: 'marta@correo.co',
  rol: 'RESIDENT',
  tipoResidente: 'PROPIETARIO',
  unidad: 'Torre 1 101',
  unidadId: ID(1),
  resideEnUnidad: true,
  activo: true,
  cuentaActiva: true,
  correoSuprimido: false,
};

function ocupante(unidadId: string, nombre: string, email: string, reside: boolean): Ocupante {
  return {
    ...PROPIETARIO_101,
    membresiaId: `${unidadId.slice(0, -4)}9${unidadId.slice(-3)}`,
    nombreCompleto: nombre,
    email,
    unidadId,
    resideEnUnidad: reside,
    hogarDeId: null,
    fechaInicio: '2026-12-10',
    fechaFin: null,
    veFinanzas: false,
  };
}

async function pegar(celda: Locator, texto: string): Promise<void> {
  await celda.focus();
  await celda.evaluate((el, valor) => {
    const datos = new DataTransfer();
    datos.setData('text/plain', valor);
    el.dispatchEvent(new ClipboardEvent('paste', { clipboardData: datos, bubbles: true, cancelable: true }));
  }, texto);
}

test('la administración pega propietarios desde Excel y los invita en bloque', async ({ page }) => {
  const e = new Escenario(page, perfil('Admin', ['ADMIN']))
    .en('GET', '/unidades', () => UNIDADES)
    .en('GET', '/usuarios', () => [PROPIETARIO_101]);
  for (const u of UNIDADES) {
    e.en('POST', `/unidades/${u.id}/ocupantes`, (peticion) => {
      const cuerpo = peticion.postDataJSON() as { nombreCompleto: string; email: string; resideEnUnidad: boolean };
      if (cuerpo.email === 'ya@correo.co') {
        return errorApi(409, 'MEMBRESIA_EXISTENTE', 'La persona ya está registrada en esta unidad');
      }
      return ocupante(u.id, cuerpo.nombreCompleto, cuerpo.email, cuerpo.resideEnUnidad);
    });
  }
  await e.iniciar('/unidades');

  await page.getByRole('radio', { name: 'Propietarios' }).click();
  // Por defecto solo las unidades sin propietario: 101 ya tiene.
  await expect(page.getByRole('checkbox', { name: 'Solo unidades sin propietario (4)' })).toBeChecked();
  await expect(page.getByLabel('Nombre del propietario de Torre 1 101')).toHaveCount(0);

  await pegar(
    page.getByLabel('Nombre del propietario de Torre 1 102'),
    'Ana Gómez\tana@correo.co\tSí\r\nLuis Díaz\tluis@correo\tNo\r\nYa Registrado\tya@correo.co\tsí\r\n',
  );
  await expect(page.getByText('Se pegaron 3 filas.')).toBeVisible();
  await expect(page.getByLabel('Correo del propietario de Torre 1 103')).toHaveValue('luis@correo');
  await expect(page.getByLabel('El propietario de Torre 1 103 reside en la unidad')).not.toBeChecked();
  // El local arranca como «no reside».
  await expect(page.getByLabel('El propietario de Torre 1 L1 reside en la unidad')).not.toBeChecked();

  // Un correo sin dominio bloquea el registro hasta corregirlo.
  const invitar = page.getByRole('button', { name: 'Invitar 3 propietarios' });
  await expect(invitar).toBeDisabled();
  await expect(page.getByText('Hay 1 fila incompleta')).toBeVisible();
  const correo103 = page.getByLabel('Correo del propietario de Torre 1 103');
  await correo103.fill('luis@correo.co');
  await correo103.press('Enter');
  await expect(page.getByLabel('Correo del propietario de Torre 1 104')).toBeFocused();

  await invitar.click();
  await expect(page.getByText('2 propietarios invitados. 1 con error')).toBeVisible();
  const fila = (numero: string) => page.getByRole('row', { name: new RegExp(`Torre 1 ${numero}`) });
  await expect(fila('102')).toContainText('Invitado');
  await expect(fila('102')).toContainText('Ana Gómez');
  await expect(fila('104')).toContainText('La persona ya está registrada en esta unidad');
  // La fila con error conserva lo escrito para corregirla.
  await expect(page.getByLabel('Correo del propietario de Torre 1 104')).toHaveValue('ya@correo.co');

  expect(e.enviadas('POST', `/unidades/${ID(3)}/ocupantes`)[0].cuerpo).toEqual({
    tipo: 'PROPIETARIO',
    nombreCompleto: 'Luis Díaz',
    email: 'luis@correo.co',
    resideEnUnidad: false,
  });
  expect(e.enviadas('POST', `/unidades/${ID(5)}/ocupantes`)).toHaveLength(0);
});

test('un residente no ve la planilla de propietarios', async ({ page }) => {
  await new Escenario(page, perfil('Residente', ['RESIDENT']))
    .en('GET', '/unidades', () => [UNIDADES[0]])
    .iniciar('/unidades');
  await expect(page.getByRole('cell', { name: '101' })).toBeVisible();
  await expect(page.getByRole('radio', { name: 'Propietarios' })).toHaveCount(0);
});
