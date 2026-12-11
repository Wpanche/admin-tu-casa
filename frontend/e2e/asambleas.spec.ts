import { expect, test } from '@playwright/test';
import type {
  Asamblea,
  DetalleAsamblea,
  MiUnidadAsamblea,
  VotacionAsamblea,
} from '../src/app/core/api/tipos';
import { configuracionConvivencia } from './soporte/datos';
import { Escenario, UNIDAD_ID, errorApi, perfil } from './soporte/escenario';
import { abrirSeccion } from './soporte/configuracion';

const ASAMBLEA_ID = '00000000-0000-4000-8000-000000000b01';
const VOTACION_ID = '00000000-0000-4000-8000-000000000b02';

function asamblea(cambios: Partial<Asamblea> = {}): Asamblea {
  return {
    id: ASAMBLEA_ID,
    tipo: 'ORDINARIA',
    convocatoria: 'PRIMERA',
    modalidad: 'MIXTA',
    titulo: 'Asamblea general ordinaria 2027',
    ordenDelDia: ['Verificación del quórum', 'Aprobación de estados financieros'],
    fechaHora: new Date(Date.now() + 20 * 86_400_000).toISOString(),
    lugar: 'Salón comunal',
    enlaceReunion: 'https://reunion.example.com/asamblea',
    sistemaVotacion: 'COEFICIENTE',
    maxPoderes: 2,
    asambleaPreviaId: null,
    estado: 'CONVOCADA',
    convocadaPor: 'Ana Administradora',
    convocadaEn: new Date().toISOString(),
    iniciadaEn: null,
    cerradaEn: null,
    motivoCancelacion: null,
    tieneActa: false,
    actaAdjuntadaEn: null,
    minutosToleranciaQuorum: 15,
    aniosRetencionPoderes: 10,
    poderesDepuradosEn: null,
    eligeConsejo: false,
    ...cambios,
  };
}

function votacion(cambios: Partial<VotacionAsamblea> = {}): VotacionAsamblea {
  return {
    id: VOTACION_ID,
    tipo: 'DECISION',
    orden: 1,
    enunciado: '¿Aprueba los estados financieros de 2026?',
    opciones: ['Sí', 'No'],
    mayoria: 'SIMPLE',
    estado: 'ABIERTA',
    abiertaEn: new Date().toISOString(),
    cerradaEn: null,
    quorumApertura: 55,
    quorumCierre: null,
    sinQuorumAlCierre: false,
    conteo: [
      { opcion: 'Sí', unidades: 1, peso: 30 },
      { opcion: 'No', unidades: 0, peso: 0 },
    ],
    votosEmitidos: 1,
    base: 55,
    umbral: 27.5,
    opcionGanadora: 0,
    decisionAdoptada: false,
    misVotos: {},
    misOpciones: {},
    eleccion: null,
    ...cambios,
  };
}

function detalle(cambios: Partial<DetalleAsamblea> = {}): DetalleAsamblea {
  return {
    asamblea: asamblea(),
    quorum: {
      unidadesPresentes: 0,
      unidadesTotal: 4,
      coeficientePresente: 0,
      coeficienteTotal: 100,
      porcentaje: 0,
      deliberatorio: false,
      representantes: 0,
    },
    esControl: false,
    misUnidades: [],
    poderes: [],
    asistencias: [],
    votaciones: [],
    votos: [],
    segundaConvocatoriaId: null,
    escaneosSoloAdminDesde: null,
    postulaciones: [],
    puedePostularse: false,
    miPostulacionId: null,
    elegibles: [],
    ...cambios,
  };
}

const MI_UNIDAD: MiUnidadAsamblea = {
  unidadId: UNIDAD_ID,
  unidad: 'T1 101',
  coeficiente: 25,
  representacion: 'PROPIETARIO',
  poderOtorgadoId: null,
  poderOtorgadoA: null,
  presente: false,
  origen: null,
};

test.describe('Asambleas de copropietarios', () => {
  test('la administración convoca una asamblea y la instala', async ({ page }) => {
    const e = new Escenario(page, perfil('Ana Administradora', ['ADMIN']));
    let lista: Asamblea[] = [];
    let actual = detalle({ esControl: true });
    e.en('GET', '/asambleas', () => lista)
      .en('POST', '/asambleas', () => {
        lista = [asamblea()];
        return asamblea();
      })
      .en('GET', '/asambleas/reglamento', () => ({
        sistemaVotacion: 'UNIDAD',
        maxPoderes: 3,
        minutosToleranciaQuorum: 15,
        aniosRetencionPoderes: 10,
      }))
      .en('GET', `/asambleas/${ASAMBLEA_ID}`, () => actual)
      .en('GET', '/conjunto/unidades', () => [])
      .en('POST', `/asambleas/${ASAMBLEA_ID}/inicio`, () => {
        actual = detalle({
          esControl: true,
          asamblea: asamblea({ estado: 'EN_CURSO', iniciadaEn: new Date().toISOString() }),
        });
        return actual.asamblea;
      });
    await e.iniciar('/asambleas');

    await page.getByRole('button', { name: 'Convocar asamblea' }).click();
    const formulario = page.getByRole('region', { name: 'Convocar asamblea' });
    // Arranca con el sistema de votación y el límite de poderes del reglamento.
    await expect(formulario.getByLabel('Poderes por persona')).toHaveValue('3');
    await expect(formulario.getByText('Reglamento: Un voto por unidad')).toBeVisible();
    await formulario.getByLabel('Título').fill('Asamblea general ordinaria 2027');
    await formulario.getByLabel('Fecha y hora').fill('2030-03-15T09:00');
    await formulario.getByLabel('Lugar').fill('Salón comunal');
    await formulario
      .getByLabel('Enlace de la videollamada')
      .fill('https://reunion.example.com/asamblea');
    await formulario
      .getByLabel('Orden del día')
      .fill('Verificación del quórum\nAprobación de estados financieros');
    await formulario.getByRole('button', { name: 'Convocar' }).click();

    await expect(page).toHaveURL(new RegExp(`/asambleas/${ASAMBLEA_ID}$`));
    expect(e.enviadas('POST', '/asambleas')[0].cuerpo).toMatchObject({
      tipo: 'ORDINARIA',
      modalidad: 'MIXTA',
      titulo: 'Asamblea general ordinaria 2027',
      ordenDelDia: ['Verificación del quórum', 'Aprobación de estados financieros'],
      lugar: 'Salón comunal',
      enlaceReunion: 'https://reunion.example.com/asamblea',
      sistemaVotacion: 'UNIDAD',
      maxPoderes: 3,
      asambleaPreviaId: null,
    });
    await expect(
      page.getByRole('heading', { name: 'Asamblea general ordinaria 2027' }),
    ).toBeVisible();
    await expect(page.getByText('Convocada', { exact: true })).toBeVisible();

    await page.getByRole('button', { name: 'Instalar la reunión' }).click();
    await expect(page.getByText('Reunión instalada. Se avisó a los propietarios.')).toBeVisible();
    await expect(page.getByRole('button', { name: 'Cerrar asamblea' })).toBeVisible();
    await expect(page.getByRole('button', { name: 'Declarar sin quórum' })).toBeVisible();
  });

  test('un propietario registra su asistencia virtual y vota', async ({ page }) => {
    const e = new Escenario(page, perfil('Pedro Propietario', ['RESIDENT']));
    const enCurso = asamblea({ estado: 'EN_CURSO', iniciadaEn: new Date().toISOString() });
    let actual = detalle({
      asamblea: enCurso,
      misUnidades: [MI_UNIDAD],
      votaciones: [votacion()],
      quorum: {
        unidadesPresentes: 2,
        unidadesTotal: 4,
        coeficientePresente: 30,
        coeficienteTotal: 100,
        porcentaje: 30,
        deliberatorio: false,
        representantes: 2,
      },
    });
    e.en('GET', `/asambleas/${ASAMBLEA_ID}`, () => actual)
      .en('POST', `/asambleas/${ASAMBLEA_ID}/mi-asistencia`, () => {
        actual = {
          ...actual,
          misUnidades: [{ ...MI_UNIDAD, presente: true, origen: 'APP' }],
          quorum: {
            ...actual.quorum,
            unidadesPresentes: 3,
            coeficientePresente: 55,
            porcentaje: 55,
            deliberatorio: true,
          },
        };
        return [];
      })
      .en('POST', `/asambleas/${ASAMBLEA_ID}/votaciones/${VOTACION_ID}/votos`, () => {
        actual = {
          ...actual,
          votaciones: [
            votacion({
              conteo: [
                { opcion: 'Sí', unidades: 2, peso: 55 },
                { opcion: 'No', unidades: 0, peso: 0 },
              ],
              votosEmitidos: 2,
              decisionAdoptada: true,
              misVotos: { [UNIDAD_ID]: 0 },
            }),
          ],
        };
        return { votos: 1 };
      });
    await e.iniciar(`/asambleas/${ASAMBLEA_ID}`);

    await expect(
      page.getByText('Aún no hay quórum: se necesita más del 50 % del coeficiente.'),
    ).toBeVisible();
    await page.getByRole('button', { name: 'Registrar mi asistencia' }).click();
    await expect(page.getByText('Asistencia registrada: ya cuentas en el quórum')).toBeVisible();
    await expect(
      page.getByText('Hay quórum para deliberar y decidir (más del 50 % del coeficiente).'),
    ).toBeVisible();
    await expect(page.getByRole('button', { name: 'Retirarme' })).toBeVisible();

    // Elegir la opción no vota: primero se confirma.
    await page.getByRole('button', { name: 'Sí', exact: true }).click();
    await expect(
      page.getByText('Vas a votar «Sí» por T1 101. El voto no se cambia.'),
    ).toBeVisible();
    expect(
      e.enviadas('POST', `/asambleas/${ASAMBLEA_ID}/votaciones/${VOTACION_ID}/votos`),
    ).toHaveLength(0);
    await page.getByRole('button', { name: 'Confirmar voto' }).click();
    await expect(page.getByText('Voto registrado: Sí')).toBeVisible();
    expect(
      e.enviadas('POST', `/asambleas/${ASAMBLEA_ID}/votaciones/${VOTACION_ID}/votos`)[0].cuerpo,
    ).toEqual({ opcion: 0, unidadIds: [UNIDAD_ID] });
    await expect(page.getByText('Votaste por T1 101: Sí. El voto no se cambia.')).toBeVisible();
  });

  test('un apoderado vota distinto por cada unidad que representa', async ({ page }) => {
    const e = new Escenario(page, perfil('Ana Apoderada', ['RESIDENT']));
    const OTRA_ID = '00000000-0000-4000-8000-000000000b03';
    const otra: MiUnidadAsamblea = {
      ...MI_UNIDAD,
      unidadId: OTRA_ID,
      unidad: 'T1 102',
      representacion: 'APODERADO',
      presente: true,
      origen: 'APP',
    };
    let actual = detalle({
      asamblea: asamblea({ estado: 'EN_CURSO', iniciadaEn: new Date().toISOString() }),
      misUnidades: [{ ...MI_UNIDAD, presente: true, origen: 'APP' }, otra],
      votaciones: [votacion()],
    });
    e.en('GET', `/asambleas/${ASAMBLEA_ID}`, () => actual).en(
      'POST',
      `/asambleas/${ASAMBLEA_ID}/votaciones/${VOTACION_ID}/votos`,
      () => {
        actual = { ...actual, votaciones: [votacion({ misVotos: { [OTRA_ID]: 1 } })] };
        return { votos: 1 };
      },
    );
    await e.iniciar(`/asambleas/${ASAMBLEA_ID}`);

    await expect(page.getByText('Tu voto (T1 101, T1 102):')).toBeVisible();
    await page.getByRole('button', { name: 'Votar distinto por unidad' }).click();
    await page.getByRole('button', { name: 'No por T1 102' }).click();
    await expect(
      page.getByText('Vas a votar «No» por T1 102. El voto no se cambia.'),
    ).toBeVisible();
    await page.getByRole('button', { name: 'Confirmar voto' }).click();
    await expect(page.getByText('Voto registrado: No')).toBeVisible();
    expect(
      e.enviadas('POST', `/asambleas/${ASAMBLEA_ID}/votaciones/${VOTACION_ID}/votos`)[0].cuerpo,
    ).toEqual({ opcion: 1, unidadIds: [OTRA_ID] });
    // Queda pendiente la otra unidad.
    await expect(page.getByRole('button', { name: 'Sí por T1 101' })).toBeVisible();
  });

  test('la mesa solo registra votos de quien llegó al salón', async ({ page }) => {
    const e = new Escenario(page, perfil('Ana Administradora', ['ADMIN']));
    const asistencia = (
      unidadId: string,
      unidad: string,
      origen: 'APP' | 'MESA',
    ): DetalleAsamblea['asistencias'][number] => ({
      id: unidadId.replace('-000000000c', '-000000000d'),
      unidadId,
      unidad,
      representacion: 'PROPIETARIO',
      origen,
      asistente: null,
      coeficiente: 25,
      llegadaEn: new Date().toISOString(),
      retiroEn: null,
      retiradaPor: null,
      motivoRetiro: null,
    });
    const actual = detalle({
      esControl: true,
      asamblea: asamblea({ estado: 'EN_CURSO', iniciadaEn: new Date().toISOString() }),
      votaciones: [votacion()],
      asistencias: [
        asistencia('00000000-0000-4000-8000-000000000c01', 'T1 101', 'APP'),
        asistencia('00000000-0000-4000-8000-000000000c02', 'T1 102', 'MESA'),
      ],
    });
    e.en('GET', `/asambleas/${ASAMBLEA_ID}`, () => actual)
      .en('GET', '/conjunto/unidades', () => [])
      .en(
        'POST',
        `/asambleas/${ASAMBLEA_ID}/asistencias/00000000-0000-4000-8000-000000000c01/retiro`,
        () => null,
      );
    await e.iniciar(`/asambleas/${ASAMBLEA_ID}`);

    const mesa = page.getByRole('form', { name: `Voto de la mesa en ${votacion().enunciado}` });
    await mesa.getByLabel('Unidad presente').click();
    await expect(page.getByRole('option', { name: 'T1 102' })).toBeVisible();
    await expect(page.getByRole('option', { name: 'T1 101' })).toHaveCount(0);
    await page.keyboard.press('Escape');

    // Retirar a quien se registró desde la app pide el motivo.
    await page.getByRole('tab', { name: 'Asistencia' }).click();
    await page.getByRole('button', { name: 'Registrar el retiro de la unidad T1 101' }).click();
    await page.getByRole('dialog').getByLabel('Motivo').fill('Se desconectó y no volvió');
    await page.getByRole('dialog').getByRole('button', { name: 'Registrar retiro' }).click();
    await expect(page.getByText('Retiro de la unidad T1 101 registrado')).toBeVisible();
    expect(
      e.enviadas(
        'POST',
        `/asambleas/${ASAMBLEA_ID}/asistencias/00000000-0000-4000-8000-000000000c01/retiro`,
      )[0].cuerpo,
    ).toEqual({ motivo: 'Se desconectó y no volvió' });
  });

  test('un propietario se postula al consejo y la ve en la lista', async ({ page }) => {
    const e = new Escenario(page, perfil('Pedro Propietario', ['RESIDENT']));
    const beto = {
      id: '00000000-0000-4000-8000-000000000c01',
      usuarioId: '00000000-0000-4000-8000-000000000c11',
      nombreCompleto: 'Beto Ruiz',
      presentacion: null,
      postuladaEn: new Date().toISOString(),
      porLaMesa: true,
    };
    let actual = detalle({
      asamblea: asamblea({ eligeConsejo: true }),
      misUnidades: [MI_UNIDAD],
      postulaciones: [beto],
      puedePostularse: true,
    });
    e.en('GET', `/asambleas/${ASAMBLEA_ID}`, () => actual).en(
      'POST',
      `/asambleas/${ASAMBLEA_ID}/postulaciones`,
      () => {
        const mia = {
          ...beto,
          id: '00000000-0000-4000-8000-000000000c02',
          usuarioId: '00000000-0000-4000-8000-000000000c12',
          nombreCompleto: 'Pedro Propietario',
          presentacion: 'Contador de profesión',
          porLaMesa: false,
        };
        actual = {
          ...actual,
          postulaciones: [beto, mia],
          puedePostularse: false,
          miPostulacionId: mia.id,
        };
        return mia;
      },
    );
    await e.iniciar(`/asambleas/${ASAMBLEA_ID}`);

    await page.getByRole('tab', { name: 'Elección del consejo' }).click();
    await expect(page.getByRole('heading', { name: 'Postulantes (1)' })).toBeVisible();
    await expect(page.getByText('· la registró la mesa')).toBeVisible();
    await page.getByLabel('Preséntate (opcional)').fill('  Contador de profesión ');
    await page.getByRole('button', { name: 'Postularme al consejo' }).click();

    await expect(page.getByText('Te postulaste al consejo')).toBeVisible();
    expect(e.enviadas('POST', `/asambleas/${ASAMBLEA_ID}/postulaciones`)[0].cuerpo).toEqual({
      presentacion: 'Contador de profesión',
    });
    await expect(page.getByRole('heading', { name: 'Postulantes (2)' })).toBeVisible();
    await expect(page.getByText('Contador de profesión')).toBeVisible();
    await expect(page.getByRole('button', { name: 'Retirar mi postulación' })).toBeVisible();
    await expect(page.getByRole('button', { name: 'Postularme al consejo' })).toHaveCount(0);
  });

  test('en la elección cada unidad marca hasta tantos postulantes como puestos', async ({
    page,
  }) => {
    const e = new Escenario(page, perfil('Pedro Propietario', ['RESIDENT']));
    const eleccion = votacion({
      tipo: 'ELECCION_CONSEJO',
      enunciado: 'Elección del consejo de administración (2 puestos)',
      opciones: ['Ana Pérez (T1 102)', 'Beto Ruiz (T1 103)', 'Carla Gómez (T1 104)'],
      conteo: [
        { opcion: 'Ana Pérez (T1 102)', unidades: 1, peso: 30 },
        { opcion: 'Beto Ruiz (T1 103)', unidades: 0, peso: 0 },
        { opcion: 'Carla Gómez (T1 104)', unidades: 1, peso: 30 },
      ],
      eleccion: { puestos: 2, elegidos: [], empatados: [], puestosLibres: 2 },
    });
    let actual = detalle({
      asamblea: asamblea({
        estado: 'EN_CURSO',
        iniciadaEn: new Date().toISOString(),
        eligeConsejo: true,
      }),
      misUnidades: [{ ...MI_UNIDAD, presente: true, origen: 'APP' }],
      votaciones: [eleccion],
    });
    const votos = `/asambleas/${ASAMBLEA_ID}/votaciones/${VOTACION_ID}/votos`;
    e.en('GET', `/asambleas/${ASAMBLEA_ID}`, () => actual).en('POST', votos, () => {
      actual = {
        ...actual,
        votaciones: [
          {
            ...eleccion,
            votosEmitidos: 2,
            misVotos: { [UNIDAD_ID]: 0 },
            misOpciones: { [UNIDAD_ID]: [0, 2] },
          },
        ],
      };
      return { votos: 1 };
    });
    await e.iniciar(`/asambleas/${ASAMBLEA_ID}`);

    // La elección no aparece entre las votaciones de decisión.
    await expect(page.getByText('Aún no hay votaciones.')).toBeVisible();
    await page.getByRole('tab', { name: 'Elección del consejo' }).click();
    await expect(
      page.getByRole('heading', { name: 'Elección del consejo de administración (2 puestos)' }),
    ).toBeVisible();
    const papeleta = page.getByRole('group', { name: /Tu voto \(T1 101\)/ });
    await papeleta.getByRole('checkbox', { name: 'Ana Pérez (T1 102)' }).check();
    await papeleta.getByRole('checkbox', { name: 'Carla Gómez (T1 104)' }).check();
    await expect(papeleta.getByRole('checkbox', { name: 'Beto Ruiz (T1 103)' })).toBeDisabled();
    await expect(papeleta).toContainText('(2 de 2)');
    await page.getByRole('button', { name: 'Votar', exact: true }).click();
    await expect(
      page.getByText(
        'Vas a votar por Ana Pérez (T1 102), Carla Gómez (T1 104) con T1 101. El voto no se cambia.',
      ),
    ).toBeVisible();
    expect(e.enviadas('POST', votos)).toHaveLength(0);
    await page.getByRole('button', { name: 'Confirmar voto' }).click();

    await expect(page.getByText('Voto registrado')).toBeVisible();
    expect(e.enviadas('POST', votos)[0].cuerpo).toEqual({
      opciones: [0, 2],
      unidadIds: [UNIDAD_ID],
    });
    await expect(
      page.getByText('Votaste por Ana Pérez (T1 102), Carla Gómez (T1 104). El voto no se cambia.'),
    ).toBeVisible();
  });

  test('la administración abre las postulaciones, prepara la elección y lleva el resultado al consejo', async ({
    page,
  }) => {
    const e = new Escenario(page, perfil('Ana Administradora', ['ADMIN']));
    const ana = {
      id: '00000000-0000-4000-8000-000000000c21',
      nombreCompleto: 'Ana Pérez',
      unidad: 'T1 102',
    };
    let actual = detalle({ esControl: true });
    const postulacion = {
      id: '00000000-0000-4000-8000-000000000c03',
      usuarioId: ana.id,
      nombreCompleto: ana.nombreCompleto,
      presentacion: null,
      postuladaEn: new Date().toISOString(),
      porLaMesa: true,
    };
    e.en('GET', `/asambleas/${ASAMBLEA_ID}`, () => actual)
      .en('GET', '/conjunto/unidades', () => [])
      .en('POST', `/asambleas/${ASAMBLEA_ID}/eleccion-consejo`, () => {
        actual = { ...actual, asamblea: asamblea({ eligeConsejo: true }), elegibles: [ana] };
        return actual.asamblea;
      })
      .en('POST', `/asambleas/${ASAMBLEA_ID}/postulaciones-mesa`, () => {
        actual = { ...actual, postulaciones: [postulacion], elegibles: [] };
        return postulacion;
      })
      .en('POST', `/asambleas/${ASAMBLEA_ID}/eleccion-consejo/votacion`, () => {
        const v = votacion({
          tipo: 'ELECCION_CONSEJO',
          estado: 'CERRADA',
          enunciado: 'Elección del consejo de administración (1 puesto)',
          opciones: ['Ana Pérez (T1 102)'],
          conteo: [{ opcion: 'Ana Pérez (T1 102)', unidades: 3, peso: 70 }],
          votosEmitidos: 3,
          eleccion: { puestos: 1, elegidos: [0], empatados: [], puestosLibres: 0 },
        });
        actual = { ...actual, votaciones: [v] };
        return v;
      });
    await e.iniciar(`/asambleas/${ASAMBLEA_ID}`);

    await page.getByRole('tab', { name: 'Elección del consejo' }).click();
    await page.getByRole('button', { name: 'Elegir consejo en esta asamblea' }).click();
    await expect(page.getByText('Postulaciones al consejo abiertas')).toBeVisible();
    await page.getByRole('combobox', { name: 'Postular a un propietario' }).click();
    await page.getByRole('option', { name: 'Ana Pérez · T1 102' }).click();
    await page.getByRole('button', { name: 'Postular', exact: true }).click();
    await expect(page.getByRole('heading', { name: 'Postulantes (1)' })).toBeVisible();
    // Con un postulante se propone un puesto.
    await expect(page.getByRole('spinbutton', { name: 'Puestos del consejo' })).toHaveValue('1');
    await page.getByRole('button', { name: 'Preparar la elección' }).click();
    await page.getByRole('dialog').getByRole('button', { name: 'Preparar' }).click();

    await expect(page.getByText('Elegido', { exact: true })).toBeVisible();
    expect(
      e.enviadas('POST', `/asambleas/${ASAMBLEA_ID}/eleccion-consejo/votacion`)[0].cuerpo,
    ).toEqual({ puestos: 1 });
    await expect(page.getByText('Elegidos: Ana Pérez (T1 102).')).toBeVisible();
    await expect(
      page.getByRole('link', { name: 'Registrar el cambio de consejo' }),
    ).toHaveAttribute('href', `/consejo-administracion?eleccion=${VOTACION_ID}`);
  });

  test('la copia escaneada del poder solo la ve la administración tras el plazo de impugnación', async ({
    page,
  }) => {
    const cerrada = new Date(Date.now() - 120 * 86_400_000).toISOString();
    const actaEn = new Date(Date.now() - 90 * 86_400_000).toISOString();
    const poder = (
      n: number,
      estadoEscaneo: DetalleAsamblea['poderes'][number]['estadoEscaneo'],
    ): DetalleAsamblea['poderes'][number] => ({
      id: `00000000-0000-4000-8000-000000000e0${n}`,
      unidadId: `00000000-0000-4000-8000-000000000f0${n}`,
      unidad: `T1 10${n}`,
      otorgadoPor: null,
      apoderadoNombre: `Apoderado ${n}`,
      apoderadoDocumento: estadoEscaneo === 'ELIMINADO' ? null : `5211122${n}`,
      apoderadoTieneCuenta: null,
      enPapel: true,
      estadoEscaneo,
      registradoEn: cerrada,
    });
    const vencida = detalle({
      esControl: true,
      asamblea: asamblea({
        estado: 'CERRADA',
        iniciadaEn: cerrada,
        cerradaEn: cerrada,
        tieneActa: true,
        actaAdjuntadaEn: actaEn,
      }),
      escaneosSoloAdminDesde: new Date(Date.now() - 29 * 86_400_000).toISOString(),
      poderes: [poder(1, 'SOLO_ADMIN'), poder(2, 'ELIMINADO')],
    });
    const consejo = new Escenario(page, perfil('Carla Consejera', ['CONSEJO']));
    consejo.en('GET', `/asambleas/${ASAMBLEA_ID}`, () => vencida);
    await consejo.iniciar(`/asambleas/${ASAMBLEA_ID}`);
    await page.getByRole('tab', { name: 'Poderes' }).click();
    await expect(page.getByText('Venció el plazo de impugnación')).toBeVisible();
    await expect(page.getByText('Solo la administración', { exact: true })).toBeVisible();
    await expect(page.getByText('Copia borrada')).toBeVisible();
    await expect(page.getByText('Documento borrado por retención')).toBeVisible();
    await expect(page.getByRole('button', { name: 'Ver poder' })).toHaveCount(0);
    await page.unrouteAll({ behavior: 'ignoreErrors' });

    const admin = new Escenario(page, perfil('Ana Administradora', ['ADMIN']));
    admin
      .en('GET', `/asambleas/${ASAMBLEA_ID}`, () => vencida)
      .en('GET', '/conjunto/unidades', () => [])
      .en('GET', `/asambleas/${ASAMBLEA_ID}/poderes/${poder(1, null).id}/documento`, () => ({
        url: 'https://almacen.example.com/poder.pdf',
      }));
    await admin.iniciar(`/asambleas/${ASAMBLEA_ID}`);
    await page.getByRole('tab', { name: 'Poderes' }).click();
    await expect(
      page.getByRole('button', { name: 'Ver el poder de la unidad T1 101 (queda registrado)' }),
    ).toBeVisible();
    await expect(
      page.getByRole('button', { name: /Ver el poder de la unidad T1 102/ }),
    ).toHaveCount(0);
  });

  test('sin acta no corre el plazo de impugnación y el detalle muestra las reglas de la asamblea', async ({
    page,
  }) => {
    const cerrada = new Date(Date.now() - 400 * 86_400_000).toISOString();
    const sinActa = detalle({
      esControl: true,
      asamblea: asamblea({
        estado: 'CERRADA',
        iniciadaEn: cerrada,
        cerradaEn: cerrada,
        minutosToleranciaQuorum: 20,
        aniosRetencionPoderes: 3,
      }),
      escaneosSoloAdminDesde: null,
      poderes: [
        {
          id: '00000000-0000-4000-8000-000000000e01',
          unidadId: '00000000-0000-4000-8000-000000000f01',
          unidad: 'T1 101',
          otorgadoPor: null,
          apoderadoNombre: 'Apoderado 1',
          apoderadoDocumento: '52111221',
          apoderadoTieneCuenta: null,
          enPapel: true,
          estadoEscaneo: 'DISPONIBLE',
          registradoEn: cerrada,
        },
      ],
    });
    const consejo = new Escenario(page, perfil('Carla Consejera', ['CONSEJO']));
    consejo.en('GET', `/asambleas/${ASAMBLEA_ID}`, () => sinActa);
    await consejo.iniciar(`/asambleas/${ASAMBLEA_ID}`);
    // La tolerancia y la retención son las que la asamblea guardó al convocarse.
    await expect(page.getByTestId('tolerancia-quorum')).toHaveText(
      '20 minutos después de la hora convocada',
    );
    await expect(page.getByTestId('retencion-poderes')).toHaveText(
      '3 años desde la fecha de la asamblea',
    );
    await page.getByRole('tab', { name: 'Poderes' }).click();
    await expect(page.getByTestId('plazo-impugnacion')).toContainText(
      'empieza cuando se adjunte el acta',
    );
    await expect(page.getByRole('button', { name: 'Ver poder' })).toBeVisible();
  });

  test('la administración ajusta el reglamento de las asambleas', async ({ page }) => {
    const e = new Escenario(page, perfil('Ana Administradora', ['ADMIN']));
    e.en('GET', '/configuracion', configuracionConvivencia).en(
      'POST',
      '/configuracion/cambios',
      () => ({ id: '00000000-0000-4000-8000-000000000a01', estado: 'PENDIENTE' }),
    );
    await e.iniciar('/admin/configuracion');
    await abrirSeccion(page, 'Reglamento');
    const tolerancia = page.getByLabel(
      'Minutos de espera después de la hora convocada antes de declarar sin quórum',
    );
    await expect(tolerancia).toHaveValue('0');
    await tolerancia.fill('15');
    await page.getByLabel('Poderes por apoderado por defecto (vacío: sin límite)').fill('2');
    await page.getByRole('button', { name: 'Enviar al consejo' }).click();
    await page.getByRole('dialog').getByLabel('Motivo del cambio').fill('Reforma del reglamento');
    await page.getByRole('dialog').getByRole('button', { name: 'Enviar' }).click();
    await expect(page.getByText('Solicitud enviada al consejo.')).toBeVisible();
    expect(e.enviadas('POST', '/configuracion/cambios')[0].cuerpo).toEqual({
      motivo: 'Reforma del reglamento',
      cambios: [
        { parametro: 'reglamento.max_poderes', valor: 2 },
        { parametro: 'reglamento.minutos_tolerancia_quorum', valor: 15 },
      ],
    });
  });

  test('un arrendatario ve que las asambleas son de los propietarios', async ({ page }) => {
    const e = new Escenario(page, perfil('Ramiro Arrendatario', ['RESIDENT']));
    e.en('GET', `/asambleas/${ASAMBLEA_ID}`, () =>
      errorApi(403, 'SIN_PERMISO', 'Solo propietarios y apoderados'),
    );
    await e.iniciar(`/asambleas/${ASAMBLEA_ID}`);
    await expect(
      page.getByText('Las asambleas son para los propietarios y sus apoderados.'),
    ).toBeVisible();
  });

  test('la lista de asambleas responde 403 a quien no es propietario', async ({ page }) => {
    const e = new Escenario(page, perfil('Ramiro Arrendatario', ['RESIDENT']));
    e.en('GET', '/asambleas', () => errorApi(403, 'ROL_INSUFICIENTE', 'Sin acceso'));
    await e.iniciar('/asambleas');
    await expect(
      page.getByText('Las asambleas son para los propietarios y sus apoderados.'),
    ).toBeVisible();
  });
});
