import { expect, test } from '@playwright/test';
import type { Ocupante } from '../src/app/core/api/tipos';
import { Escenario, UNIDAD_ID, perfil } from './soporte/escenario';

/** Traspaso de propiedad (venta) y retiro de propietarios con al menos uno por unidad. */

/** El usuario de `perfil()`: así la ficha lo reconoce como propietario de la unidad. */
const YO = '00000000-0000-4000-8000-000000000301';
const ID = (n: number) => `00000000-0000-4000-8000-0000000071${String(n).padStart(2, '0')}`;

function ocupante(n: number, nombre: string, cambios: Partial<Ocupante> = {}): Ocupante {
  return {
    membresiaId: ID(n),
    usuarioId: ID(50 + n),
    nombreCompleto: nombre,
    email: `${nombre.split(' ')[0].toLowerCase()}@correo.co`,
    rol: 'RESIDENT',
    tipoResidente: 'PROPIETARIO',
    unidad: 'Torre 1 101',
    unidadId: UNIDAD_ID,
    resideEnUnidad: true,
    activo: true,
    cuentaActiva: true,
    correoSuprimido: false,
    hogarDeId: null,
    fechaInicio: '2024-01-15',
    fechaFin: null,
    veFinanzas: false,
    ...cambios,
  };
}

function ficha(e: Escenario, ocupantes: () => Ocupante[]): Escenario {
  return e
    .en('GET', `/unidades/${UNIDAD_ID}`, () => ({
      id: UNIDAD_ID,
      torreBloque: 'Torre 1',
      numero: '101',
      tipo: 'APARTAMENTO',
      coeficiente: '2.5000',
      activa: true,
    }))
    .en('GET', `/unidades/${UNIDAD_ID}/ocupantes`, ocupantes)
    .en('GET', `/unidades/${UNIDAD_ID}/residencia`, () => ({ residentes: [], porConfirmar: [], historial: [] }))
    .en('GET', '/vehiculos', () => [])
    .en('GET', '/mascotas', () => []);
}

test('la administración registra la venta: entra la compradora y sale el vendedor con su hogar', async ({ page }) => {
  const vendedor = ocupante(1, 'Pedro Vendedor');
  const hija = ocupante(2, 'Lina Vendedor', { tipoResidente: 'FAMILIAR', hogarDeId: vendedor.membresiaId });
  let ocupantes = [vendedor, hija];
  const e = ficha(new Escenario(page, perfil('Admin', ['ADMIN'])), () => ocupantes).en(
    'POST',
    `/unidades/${UNIDAD_ID}/traspaso`,
    () => {
      ocupantes = [ocupante(3, 'Ana Compradora', { fechaInicio: '2026-11-30' })];
      return ocupantes;
    },
  );
  await e.iniciar(`/unidades/${UNIDAD_ID}`);

  // El único propietario no se retira: sale con un traspaso.
  const filaVendedor = page.getByRole('row', { name: /^Pedro Vendedor/ });
  await expect(filaVendedor).toBeVisible();
  await expect(filaVendedor.getByRole('button', { name: 'Retirar' })).toHaveCount(0);

  await page.getByRole('button', { name: 'Traspasar propiedad' }).click();
  const dialogo = page.getByRole('dialog');
  await expect(dialogo.getByRole('checkbox', { name: /Pedro Vendedor/ })).toBeChecked();
  await dialogo.getByLabel('Fecha del traspaso').fill('2026-11-30');
  await dialogo.getByLabel('Nombre completo').fill('Ana Compradora');
  await dialogo.getByLabel('Correo electrónico').fill('Ana@Correo.co');
  await dialogo.getByRole('checkbox', { name: 'Reside' }).uncheck();
  // Antes de confirmar se ve quién sale: el vendedor y su hogar.
  const aviso = dialogo.getByRole('note');
  await expect(aviso).toContainText('Salen de la unidad el 30/11/2026');
  await expect(aviso).toContainText('Pedro Vendedor');
  await expect(aviso).toContainText('Lina Vendedor (de su hogar)');

  await dialogo.getByRole('button', { name: 'Registrar traspaso' }).click();
  await expect(page.getByText('Traspaso registrado')).toBeVisible();
  await expect(page.getByRole('row', { name: /Ana Compradora/ })).toBeVisible();
  expect(e.enviadas('POST', `/unidades/${UNIDAD_ID}/traspaso`)[0].cuerpo).toEqual({
    fecha: '2026-11-30',
    salientes: [vendedor.membresiaId],
    nuevos: [{ nombreCompleto: 'Ana Compradora', email: 'ana@correo.co', resideEnUnidad: false }],
  });
});

test('un propietario retira a su copropietario, con confirmación, si queda al menos uno', async ({ page }) => {
  const yo = ocupante(1, 'Yo Propietario', { usuarioId: YO });
  const socio = ocupante(2, 'Socio Copropietario');
  let ocupantes = [yo, socio];
  const e = ficha(new Escenario(page, perfil('Propietario', ['RESIDENT'])), () => ocupantes).en(
    'POST',
    `/ocupantes/${socio.membresiaId}/terminar`,
    () => {
      ocupantes = [yo];
      return null;
    },
  );
  await e.iniciar(`/unidades/${UNIDAD_ID}`);
  await expect(page.getByRole('button', { name: 'Traspasar propiedad' })).toHaveCount(0);

  const filaSocio = page.getByRole('row', { name: /Socio Copropietario/ });
  await filaSocio.getByRole('button', { name: 'Retirar' }).click();
  const dialogo = page.getByRole('dialog');
  await expect(dialogo).toContainText('Socio Copropietario deja de ser propietario de la unidad desde hoy.');
  // Cancelar no retira a nadie.
  await dialogo.getByRole('button', { name: 'Cancelar' }).click();
  expect(e.enviadas('POST', `/ocupantes/${socio.membresiaId}/terminar`)).toHaveLength(0);

  await filaSocio.getByRole('button', { name: 'Retirar' }).click();
  await page.getByRole('dialog').getByRole('button', { name: 'Retirar' }).click();
  await expect(filaSocio).toHaveCount(0);
  // Ahora es el único propietario: ya no puede retirarse.
  await expect(page.getByRole('row', { name: /Yo Propietario/ }).getByRole('button', { name: 'Retirar' })).toHaveCount(0);
});
