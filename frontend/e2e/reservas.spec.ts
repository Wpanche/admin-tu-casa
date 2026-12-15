import { expect, test } from '@playwright/test';
import { devolucion, reserva, ZONA } from './soporte/datos';
import { Escenario, UNIDAD_ID, errorApi, fechaEn, perfil } from './soporte/escenario';

test.describe('Zonas comunes y reservas', () => {
  test('el residente ve la ocupación y el servidor bloquea la reserva si la unidad está en mora', async ({
    page,
  }) => {
    const e = new Escenario(page, perfil('Ana Residente', ['RESIDENT']));
    e.en('GET', '/zonas-comunes', () => [ZONA])
      .en('GET', `/zonas-comunes/${ZONA.id}/ocupacion`, () => [
        {
          fecha: fechaEn(1),
          horaInicio: '18:00:00',
          horaFin: '20:00:00',
          estado: 'CONFIRMADA',
          propia: false,
        },
      ])
      .en('GET', '/reservas', () => [])
      .en('POST', '/reservas', () =>
        errorApi(
          409,
          'UNIDAD_EN_MORA',
          'Tu unidad presenta saldo vencido; ponte al día para reservar',
        ),
      );
    await e.iniciar('/zonas-comunes');

    await expect(page.getByText('18:00–20:00')).toBeVisible();
    // El calendario se carga con la pantalla y trae sus textos en español.
    await page.getByRole('button', { name: 'Abrir el calendario' }).click();
    await expect(page.getByRole('button', { name: 'Mes siguiente' })).toBeVisible();
    // Material ignora el cierre mientras el calendario aún se está abriendo.
    await expect(async () => {
      await page.keyboard.press('Escape');
      await expect(page.getByRole('dialog')).toBeHidden({ timeout: 500 });
    }).toPass();
    await page.getByLabel('Fecha').fill(fechaEn(2));
    await page.getByLabel('Desde').fill('10:00');
    await page.getByLabel('Hasta').fill('12:00');
    await page.getByLabel('Asistentes').fill('8');
    const reservar = page.getByRole('button', { name: 'Reservar' });
    // Sin aceptar el reglamento el formulario no se envía y el foco va a la casilla pendiente.
    await reservar.click();
    const reglamento = page.getByLabel(/Acepto el reglamento de uso de/);
    await expect(reglamento).toBeFocused();
    expect(e.enviadas('POST', '/reservas')).toHaveLength(0);
    await reglamento.check();
    await reservar.click();

    await expect(
      page.getByText('Tu unidad presenta saldo vencido; ponte al día para reservar'),
    ).toBeVisible();
    const [enviada] = e.enviadas('POST', '/reservas');
    expect(enviada.cuerpo).toMatchObject({
      zonaId: ZONA.id,
      unidadId: UNIDAD_ID,
      fecha: fechaEn(2),
      horaInicio: '10:00',
      horaFin: '12:00',
      asistentes: 8,
      aceptoReglamento: true,
    });
  });

  test('el residente reserva y la reserva queda confirmada', async ({ page }) => {
    const e = new Escenario(page, perfil('Ana Residente', ['RESIDENT']));
    const creadas: ReturnType<typeof reserva>[] = [];
    e.en('GET', '/zonas-comunes', () => [ZONA])
      .en('GET', `/zonas-comunes/${ZONA.id}/ocupacion`, () => [])
      .en('GET', '/reservas', () => creadas)
      .en('POST', '/reservas', () => {
        const nueva = reserva({ fecha: fechaEn(2) });
        creadas.push(nueva);
        return nueva;
      });
    await e.iniciar('/zonas-comunes');
    await page.getByLabel('Fecha').fill(fechaEn(2));
    await page.getByLabel('Desde').fill('10:00');
    await page.getByLabel('Hasta').fill('12:00');
    await page.getByLabel(/Acepto el reglamento de uso de/).check();
    await page.getByRole('button', { name: 'Reservar' }).click();
    await expect(page.getByText('Reserva confirmada.')).toBeVisible();
    await expect(page.getByRole('cell', { name: 'Confirmada' })).toBeVisible();
  });

  test('el residente elige la zona en tarjetas, el día en el calendario y ve qué va a reservar', async ({
    page,
  }) => {
    const GYM = {
      ...ZONA,
      id: '00000000-0000-4000-8000-000000000402',
      nombre: 'GYM',
      descripcion: 'Usar toalla.',
      capacidad: 4,
      horarioApertura: '05:00:00',
      horarioCierre: '22:00:00',
      anticipacionDias: 3,
    };
    const e = new Escenario(page, perfil('Ana Residente', ['RESIDENT']));
    let enviada: unknown = null;
    e.en('GET', '/zonas-comunes', () => [ZONA, GYM])
      .en('GET', `/zonas-comunes/${ZONA.id}/ocupacion`, () => [])
      .en('GET', `/zonas-comunes/${GYM.id}/ocupacion`, () => [])
      .en('GET', '/reservas', () => [])
      .en('POST', '/reservas', (peticion) => {
        enviada = peticion.postDataJSON();
        return reserva({ zonaId: GYM.id, zonaNombre: 'GYM', fecha: fechaEn(2) });
      });
    await e.iniciar('/zonas-comunes');
    const salon = page.getByRole('button', { name: /^Salón social/ });
    const gym = page.getByRole('button', { name: /^GYM/ });
    await expect(salon).toHaveAttribute('aria-pressed', 'true');
    await gym.click();
    await expect(gym).toHaveAttribute('aria-pressed', 'true');
    await expect(page.getByRole('heading', { name: 'GYM', level: 2 })).toBeVisible();
    await expect(page.getByText('Usar toalla.')).toBeVisible();
    // El GYM se reserva con 3 días de anticipación: el resto del calendario no se puede elegir.
    const dias = page
      .getByRole('list', { name: 'Disponibilidad de GYM por día' })
      .getByRole('button');
    await expect(dias.nth(4)).toBeDisabled();
    await dias.nth(2).click();
    await expect(dias.nth(2)).toHaveAttribute('aria-pressed', 'true');
    await expect(page.getByLabel('Fecha')).not.toHaveValue('');
    await page.getByLabel('Desde').fill('07:00');
    await page.getByLabel('Hasta').fill('08:00');
    await page.getByLabel('Acepto el reglamento de uso de GYM').check();
    await expect(
      page.getByText(/Vas a reservar GYM el .* de 07:00 a 08:00 para 1 persona\./),
    ).toBeVisible();
    await page.getByRole('button', { name: 'Reservar GYM' }).click();
    await expect(page.getByText('Reserva confirmada.')).toBeVisible();
    expect(enviada).toMatchObject({ zonaId: GYM.id, fecha: fechaEn(2) });
  });

  test('el residente paga el alquiler aprobado con la llave Bre-B y envía el comprobante', async ({
    page,
  }) => {
    const e = new Escenario(page, perfil('Ana Residente', ['RESIDENT']));
    const creadas: ReturnType<typeof reserva>[] = [];
    e.en('GET', '/zonas-comunes', () => [{ ...ZONA, valorAlquiler: 150000 }])
      .en('GET', `/zonas-comunes/${ZONA.id}/ocupacion`, () => [])
      .en('GET', '/reservas', () => creadas)
      .en('POST', '/reservas', () => {
        const nueva = reserva({ fecha: fechaEn(2), estado: 'APROBADA', valor: 150000 });
        creadas.push(nueva);
        return nueva;
      })
      .en('GET', '/reservas/pago/llave', () => ({
        llave: '@conjuntoprueba',
        tipo: 'ALFANUMERICA',
        banco: 'Banco de pruebas',
        titular: 'Conjunto de pruebas E2E',
        nitTitular: null,
      }))
      .en('POST', `/reservas/${reserva().id}/pago`, () => {
        creadas[0] = {
          ...creadas[0],
          pagoReportadoEn: new Date().toISOString(),
          pagoReferencia: 'M123456',
        };
        return creadas[0];
      });
    await e.iniciar('/zonas-comunes');
    await page.getByLabel('Fecha').fill(fechaEn(2));
    await page.getByLabel('Desde').fill('10:00');
    await page.getByLabel('Hasta').fill('12:00');
    await page.getByLabel(/Acepto el reglamento de uso de/).check();
    await page.getByRole('button', { name: 'Reservar' }).click();

    // Al apartar una zona con alquiler se ofrece el pago de una vez, con la llave del conjunto.
    const dialogo = page.getByRole('dialog', { name: 'Pagar la reserva' });
    await expect(dialogo.getByText('@conjuntoprueba')).toBeVisible();
    await expect(dialogo.getByText('$150.000')).toBeVisible();
    // Sin comprobante no se envía.
    await dialogo.getByRole('button', { name: 'Enviar comprobante' }).click();
    await expect(dialogo.getByRole('alert')).toContainText('Adjunta el comprobante');
    expect(e.enviadas('POST', `/reservas/${reserva().id}/pago`)).toHaveLength(0);

    await dialogo.getByLabel('Comprobante del pago').setInputFiles({
      name: 'pago.pdf',
      mimeType: 'application/pdf',
      buffer: Buffer.from('%PDF-1.4\n%%EOF\n'),
    });
    await dialogo.getByLabel('Número de la transferencia (opcional)').fill('M123456');
    await dialogo.getByRole('button', { name: 'Enviar comprobante' }).click();

    await expect(dialogo).toBeHidden();
    await expect(page.getByText('Pago por verificar')).toBeVisible();
    await expect(page.getByRole('button', { name: 'Pagar' })).toHaveCount(0);
    expect(e.enviadas('POST', `/reservas/${reserva().id}/pago`)[0].cuerpo).toMatchObject({
      referencia: 'M123456',
    });
  });

  test('la administración aprueba primero y confirma solo con el pago reportado', async ({
    page,
  }) => {
    const e = new Escenario(page, perfil('Admin', ['ADMIN']));
    let r = reserva({ estado: 'PENDIENTE_PAGO', valor: 150000 });
    e.en('GET', '/zonas-comunes', () => [ZONA])
      .en('GET', `/zonas-comunes/${ZONA.id}/ocupacion`, () => [])
      .en('GET', '/reservas', () => [r])
      .en('POST', `/reservas/${r.id}/resolucion`, () => {
        r = { ...r, estado: 'APROBADA' };
        return r;
      });
    await e.iniciar('/zonas-comunes');
    await expect(page.getByRole('cell', { name: 'Por aprobar' })).toBeVisible();
    await expect(page.getByRole('button', { name: 'Confirmar pago' })).toHaveCount(0);
    await page.getByRole('button', { name: 'Aprobar' }).click();

    // Aprobada y sin comprobante: espera el pago; no hay cómo confirmarla todavía.
    await expect(page.getByRole('cell', { name: 'Aprobada · por pagar' })).toBeVisible();
    await expect(page.getByRole('button', { name: 'Aprobar' })).toHaveCount(0);
    await expect(page.getByRole('button', { name: 'Confirmar pago' })).toHaveCount(0);
    await expect(page.getByRole('button', { name: 'Rechazar' })).toBeVisible();
  });

  test('la administración devuelve un comprobante que no pudo verificar', async ({ page }) => {
    const e = new Escenario(page, perfil('Admin', ['ADMIN']));
    let pendiente = reserva({
      estado: 'APROBADA',
      valor: 150000,
      pagoReportadoEn: new Date().toISOString(),
      pagoReferencia: 'M123456',
    });
    e.en('GET', '/zonas-comunes', () => [ZONA])
      .en('GET', `/zonas-comunes/${ZONA.id}/ocupacion`, () => [])
      .en('GET', '/reservas', () => [pendiente])
      .en('POST', `/reservas/${pendiente.id}/pago/devolucion`, () => {
        pendiente = {
          ...pendiente,
          pagoReportadoEn: null,
          pagoReferencia: null,
          pagoDevueltoMotivo: 'No llegó la transferencia',
        };
        return pendiente;
      });
    await e.iniciar('/zonas-comunes');
    await expect(page.getByText('Pago por verificar')).toBeVisible();
    await expect(page.getByRole('button', { name: 'Confirmar pago' })).toBeVisible();
    await page.getByRole('button', { name: 'Devolver pago' }).click();
    await page
      .getByLabel('Por qué no se pudo verificar (se envía al residente)')
      .fill('No llegó la transferencia');
    await page.getByRole('dialog').getByRole('button', { name: 'Devolver pago' }).click();
    await expect(page.getByText('Pago no verificado')).toBeVisible();
    expect(e.enviadas('POST', `/reservas/${pendiente.id}/pago/devolucion`)[0].cuerpo).toEqual({
      motivo: 'No llegó la transferencia',
    });
  });

  test('la administración rechaza una reserva pendiente con motivo', async ({ page }) => {
    const e = new Escenario(page, perfil('Admin', ['ADMIN']));
    let pendiente = reserva({ estado: 'PENDIENTE_PAGO', valor: 150000 });
    e.en('GET', '/zonas-comunes', () => [ZONA])
      .en('GET', `/zonas-comunes/${ZONA.id}/ocupacion`, () => [])
      .en('GET', '/reservas', () => [pendiente])
      .en('POST', `/reservas/${pendiente.id}/resolucion`, () => {
        pendiente = { ...pendiente, estado: 'RECHAZADA', motivo: 'El salón está en mantenimiento' };
        return pendiente;
      });
    await e.iniciar('/zonas-comunes');
    await page.getByRole('button', { name: 'Rechazar' }).click();
    await page.getByLabel('Motivo (se envía al residente)').fill('El salón está en mantenimiento');
    await page.getByRole('dialog').getByRole('button', { name: 'Rechazar' }).click();
    await expect(page.getByRole('cell', { name: /Rechazada/ })).toBeVisible();
    expect(e.enviadas('POST', `/reservas/${pendiente.id}/resolucion`)[0].cuerpo).toEqual({
      aprobar: false,
      motivo: 'El salón está en mantenimiento',
    });
  });

  test('portería ve las reservas del día sin valor ni nombre de quien reservó', async ({
    page,
  }) => {
    const e = new Escenario(page, perfil('Pedro Guarda', ['GUARD']));
    e.en('GET', '/zonas-comunes', () => [ZONA])
      .en('GET', `/zonas-comunes/${ZONA.id}/ocupacion`, () => [])
      .en('GET', '/porteria/reservas', () => [
        {
          id: '00000000-0000-4000-8000-000000000502',
          zonaNombre: ZONA.nombre,
          unidadEtiqueta: 'Torre 1 101',
          fecha: fechaEn(0),
          horaInicio: '10:00:00',
          horaFin: '12:00:00',
          asistentes: 10,
          estado: 'CONFIRMADA',
        },
      ]);
    await e.iniciar('/zonas-comunes');
    const hoy = page.getByRole('region', { name: 'Reservas de hoy' });
    await expect(hoy.getByText('· Torre 1 101 · 10 asistentes')).toBeVisible();
    await expect(hoy.getByText('Ana Residente')).toHaveCount(0);
  });

  test('el propietario que no vive en la unidad consulta sus reservas pero no reserva', async ({
    page,
  }) => {
    const base = perfil('Olga Propietaria', ['RESIDENT']);
    const e = new Escenario(page, {
      ...base,
      membresias: base.membresias.map((m) => ({ ...m, resideEnUnidad: false })),
    });
    const cancelada = reserva({
      estado: 'CANCELADA',
      valor: 150000,
      pagadaEn: new Date().toISOString(),
      devolucion: devolucion({
        estado: 'PAGADA',
        medio: 'TRANSFERENCIA',
        fechaPago: fechaEn(0),
        referencia: 'TRF-123',
        pagadaEn: new Date().toISOString(),
        pagadaPorNombre: 'Admin',
      }),
    });
    e.en('GET', '/zonas-comunes', () => [ZONA])
      .en('GET', `/zonas-comunes/${ZONA.id}/ocupacion`, () => [])
      .en('GET', '/reservas', () => [cancelada]);
    await e.iniciar('/zonas-comunes');
    await expect(page.getByRole('heading', { name: 'Mis reservas' })).toBeVisible();
    await expect(page.getByText(/Devolución de \$\s?75\.000 pagada/)).toBeVisible();
    await expect(page.getByText(/ref\. TRF-123/)).toBeVisible();
    await expect(page.getByRole('heading', { name: /^Reservar/ })).toHaveCount(0);
  });

  test('el residente ve cuánto se le devolvería antes de cancelar una reserva pagada', async ({
    page,
  }) => {
    const e = new Escenario(page, perfil('Ana Residente', ['RESIDENT']));
    // Reserva dentro de 30 días: con la política de abajo corresponde el tramo de 72 h (100 %).
    let pagada = reserva({ fecha: fechaEn(30), valor: 150000, pagadaEn: new Date().toISOString() });
    e.en('GET', '/zonas-comunes', () => [ZONA])
      .en('GET', `/zonas-comunes/${ZONA.id}/ocupacion`, () => [])
      .en('GET', '/zonas-comunes/politica-devolucion', () => [
        { horasMinimas: 0, porcentaje: 0 },
        { horasMinimas: 24, porcentaje: 50 },
        { horasMinimas: 72, porcentaje: 100 },
      ])
      .en('GET', '/reservas', () => [pagada])
      .en('POST', `/reservas/${pagada.id}/cancelar`, () => {
        pagada = {
          ...pagada,
          estado: 'CANCELADA',
          devolucion: devolucion({ porcentaje: 100, valor: 150000, horasMinimasTramo: 72 }),
        };
        return pagada;
      });
    await e.iniciar('/zonas-comunes');
    await page.getByRole('button', { name: 'Cancelar' }).click();
    const dialogo = page.getByRole('dialog');
    await expect(dialogo).toContainText(/se te devolverán \$\s?150\.000 \(100 %\)/);
    await expect(dialogo).toContainText('100 % con 72 h o más; 50 % con 24 h o más');
    await dialogo.getByRole('button', { name: 'Cancelar reserva' }).click();
    await expect(page.getByText(/Devolución pendiente de \$\s?150\.000 \(100 %\)/)).toBeVisible();
  });

  test('la administración marca pagada una devolución pendiente', async ({ page }) => {
    const e = new Escenario(page, perfil('Admin', ['ADMIN']));
    let cancelada = reserva({
      estado: 'CANCELADA',
      valor: 150000,
      pagadaEn: new Date().toISOString(),
      devolucion: devolucion(),
    });
    e.en('GET', '/zonas-comunes', () => [ZONA])
      .en('GET', `/zonas-comunes/${ZONA.id}/ocupacion`, () => [])
      .en('GET', '/reservas', () => [cancelada])
      .en('GET', '/reservas/devoluciones', () =>
        cancelada.devolucion?.estado === 'PENDIENTE' ? [cancelada] : [],
      )
      .en('POST', `/reservas/${cancelada.id}/devolucion/pago`, () => {
        cancelada = {
          ...cancelada,
          devolucion: devolucion({
            estado: 'PAGADA',
            medio: 'TRANSFERENCIA',
            fechaPago: fechaEn(0),
            referencia: 'TRF-987',
            pagadaEn: new Date().toISOString(),
            pagadaPorNombre: 'Admin',
          }),
        };
        return cancelada;
      });
    await e.iniciar('/zonas-comunes');
    const pendientes = page.getByRole('region', { name: 'Devoluciones pendientes' });
    await expect(pendientes).toContainText(/\$\s?75\.000/);
    await pendientes.getByRole('button', { name: 'Marcar pagada' }).click();
    const formulario = page.getByRole('form', { name: 'Pago de la devolución' });
    // El selector muestra la fecha como se escribe en Colombia: 31/12/2026.
    const [anio, mes, dia] = fechaEn(0).split('-');
    await expect(formulario.getByLabel('Fecha del pago')).toHaveValue(`${dia}/${mes}/${anio}`);
    await formulario.getByLabel('Referencia').fill('TRF-987');
    await formulario.getByRole('button', { name: 'Registrar pago' }).click();
    await expect(page.getByText('Devolución registrada como pagada.')).toBeVisible();
    await expect(pendientes).toContainText('No hay devoluciones pendientes.');
    await expect(page.getByText(/Devolución de \$\s?75\.000 pagada/)).toBeVisible();
    expect(e.enviadas('POST', `/reservas/${cancelada.id}/devolucion/pago`)).toHaveLength(1);
  });

  test('una devolución en efectivo se registra sin referencia', async ({ page }) => {
    const e = new Escenario(page, perfil('Admin', ['ADMIN']));
    let cancelada = reserva({
      estado: 'CANCELADA',
      valor: 150000,
      pagadaEn: new Date().toISOString(),
      devolucion: devolucion(),
    });
    e.en('GET', '/zonas-comunes', () => [ZONA])
      .en('GET', `/zonas-comunes/${ZONA.id}/ocupacion`, () => [])
      .en('GET', '/reservas', () => [cancelada])
      .en('GET', '/reservas/devoluciones', () =>
        cancelada.devolucion?.estado === 'PENDIENTE' ? [cancelada] : [],
      )
      .en('POST', `/reservas/${cancelada.id}/devolucion/pago`, () => {
        cancelada = {
          ...cancelada,
          devolucion: devolucion({
            estado: 'PAGADA',
            medio: 'EFECTIVO',
            fechaPago: fechaEn(0),
            referencia: null,
            pagadaEn: new Date().toISOString(),
            pagadaPorNombre: 'Admin',
          }),
        };
        return cancelada;
      });
    await e.iniciar('/zonas-comunes');
    const pendientes = page.getByRole('region', { name: 'Devoluciones pendientes' });
    await pendientes.getByRole('button', { name: 'Marcar pagada' }).click();
    const formulario = page.getByRole('form', { name: 'Pago de la devolución' });
    // Con transferencia la referencia sigue siendo obligatoria.
    await formulario.getByRole('button', { name: 'Registrar pago' }).click();
    expect(e.enviadas('POST', `/reservas/${cancelada.id}/devolucion/pago`)).toHaveLength(0);
    await formulario.getByLabel('Medio').click();
    await page.getByRole('option', { name: 'Efectivo' }).click();
    await expect(formulario.getByLabel('Referencia (opcional)')).toBeVisible();
    await formulario.getByRole('button', { name: 'Registrar pago' }).click();
    await expect(page.getByText('Devolución registrada como pagada.')).toBeVisible();
    expect(e.enviadas('POST', `/reservas/${cancelada.id}/devolucion/pago`)).toHaveLength(1);
  });

  test('el auditor consulta las zonas sin listar reservas ni ver errores', async ({ page }) => {
    const e = new Escenario(page, perfil('Ana Auditora', ['AUDITOR']));
    e.en('GET', '/zonas-comunes', () => [ZONA]).en(
      'GET',
      `/zonas-comunes/${ZONA.id}/ocupacion`,
      () => [],
    );
    await e.iniciar('/zonas-comunes');
    await expect(page.getByText(ZONA.nombre).first()).toBeVisible();
    await expect(page.getByRole('heading', { name: 'Mis reservas' })).toHaveCount(0);
    await expect(page.getByRole('alert')).toHaveCount(0);
    expect(e.enviadas('GET', '/reservas')).toHaveLength(0);
  });

  test('la unidad con restricción por sanción la ve y el servidor rechaza la zona no esencial', async ({
    page,
  }) => {
    const e = new Escenario(page, perfil('Ana Residente', ['RESIDENT']));
    const procesoId = '00000000-0000-4000-8000-000000000801';
    const [anio, mes, dia] = fechaEn(29).split('-');
    e.en('GET', '/zonas-comunes', () => [ZONA])
      .en('GET', `/zonas-comunes/${ZONA.id}/ocupacion`, () => [])
      .en('GET', '/reservas', () => [])
      .en('GET', '/convivencia/restricciones', () => [
        {
          procesoId,
          radicado: 'CONV-2026-0001',
          unidadId: UNIDAD_ID,
          unidadEtiqueta: 'Torre 1 101',
          desde: fechaEn(0),
          hasta: fechaEn(29),
        },
      ])
      .en('POST', '/reservas', () =>
        errorApi(
          409,
          'UNIDAD_RESTRINGIDA',
          `La unidad no puede reservar zonas comunes no esenciales hasta el ${dia}/${mes}/${anio} por la sanción CONV-2026-0001`,
        ),
      );
    await e.iniciar('/zonas-comunes');

    const aviso = page.getByRole('region', { name: 'Restricción por sanción' });
    await expect(aviso).toContainText(`al ${dia}/${mes}/${anio}`);
    await expect(aviso.getByRole('link', { name: 'CONV-2026-0001' })).toHaveAttribute(
      'href',
      `/convivencia/${procesoId}`,
    );
    await expect(aviso).toContainText('Las zonas esenciales se siguen reservando con normalidad.');

    await page.getByLabel('Fecha').fill(fechaEn(2));
    await page.getByLabel('Desde').fill('10:00');
    await page.getByLabel('Hasta').fill('12:00');
    await page.getByLabel(/Acepto el reglamento de uso de/).check();
    await page.getByRole('button', { name: 'Reservar' }).click();
    await expect(
      page.getByText(/no puede reservar zonas comunes no esenciales hasta el .* por la sanción/),
    ).toBeVisible();
  });
});
