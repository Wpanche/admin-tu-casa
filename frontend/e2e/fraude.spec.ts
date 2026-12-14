import { expect, test } from '@playwright/test';
import type {
  Conjunto,
  EntradaBitacoraVigilancia,
  HabilitacionIA,
  Hallazgo,
  Perfil,
  RevisionIA,
  Rol,
  SenalRiesgo,
} from '../src/app/core/api/tipos';
import { CONJUNTO_ID, Escenario, errorApi, fechaEn, perfil } from './soporte/escenario';

const SENAL_REGLA = '00000000-0000-4000-8000-000000000901';
const SENAL_IA = '00000000-0000-4000-8000-000000000902';
const HALLAZGO_ID = '00000000-0000-4000-8000-000000000903';
const EGRESO_ID = '00000000-0000-4000-8000-000000000904';

function senal(cambios: Partial<SenalRiesgo>): SenalRiesgo {
  return {
    id: SENAL_REGLA,
    numero: 1,
    tipo: 'SOPORTE_REPETIDO',
    origen: 'REGLA',
    severidad: 'ALTA',
    confianza: '1.00',
    explicacion: 'El mismo archivo de soporte respalda los egresos 2026-4 y 2026-7.',
    evidencias: [{ tipo: 'EGRESO', id: EGRESO_ID }],
    estado: 'NUEVA',
    periodoDesde: fechaEn(-30),
    periodoHasta: fechaEn(-1),
    creadaEn: new Date().toISOString(),
    revisadaPorNombre: null,
    revisadaEn: null,
    motivoDescarte: null,
    hallazgoId: null,
    ...cambios,
  };
}

function conjunto(): Conjunto {
  return {
    id: CONJUNTO_ID,
    nombre: 'Conjunto de pruebas E2E',
    nit: '900000000',
    direccion: 'Calle 1 # 2-3',
    ciudad: 'Bogotá',
    telefono: null,
    emailAdministracion: null,
    etapa: 'EN_OPERACION',
    usarColorEnPortal: false,
    activo: true,
  };
}

function superAdmin(): Perfil {
  return { ...perfil('Sofía Plataforma', []), superAdmin: true };
}

/** Con la vigilancia apagada, la API del conjunto responde 404 en todas sus rutas. */
function apagada(e: Escenario): Escenario {
  const noDisponible = () => errorApi(404, 'VIGILANCIA_NO_DISPONIBLE', 'No encontrado');
  return e.en('GET', '/senales/disponibilidad', noDisponible).en('GET', '/senales', noDisponible);
}

test.describe('Vigilancia antifraude con IA', () => {
  test('apagada no aparece para ningún rol del conjunto', async ({ page }) => {
    const roles: Rol[][] = [['CONSEJO'], ['AUDITOR'], ['REVISOR_FISCAL'], ['ADMIN', 'CONSEJO']];
    for (const r of roles) {
      const e = apagada(new Escenario(page, perfil('Persona del conjunto', r)));
      await e.iniciar('/inicio');
      await expect(page.getByRole('navigation').first()).toBeVisible();
      await expect(page.getByRole('link', { name: 'Señales de riesgo' })).toHaveCount(0);
      await expect(page.getByText(/vigilancia|antifraude/i)).toHaveCount(0);
      // Ni siquiera con la dirección: vuelve al inicio sin mostrar la bandeja.
      await page.goto('/control/senales');
      await expect(page).not.toHaveURL(/\/control\/senales/);
      await expect(page.getByRole('heading', { name: 'Señales de riesgo' })).toHaveCount(0);
      await page.unrouteAll({ behavior: 'ignoreErrors' });
    }
  });

  test('encendida la ve el revisor fiscal', async ({ page }) => {
    const e = new Escenario(page, perfil('Rita Revisora', ['REVISOR_FISCAL']));
    e.en('GET', '/senales/disponibilidad', () => ({ puedeRevisar: true })).en(
      'GET',
      '/senales',
      () => [senal({})],
    );
    await e.iniciar('/inicio');
    await page.getByRole('link', { name: 'Señales de riesgo' }).click();
    await expect(page.getByTestId('senal-1')).toBeVisible();
  });

  test('el consejo descarta una señal y convierte otra en hallazgo', async ({ page }) => {
    const e = new Escenario(page, perfil('Carlos Consejero', ['CONSEJO']));
    let senales = [
      senal({}),
      senal({
        id: SENAL_IA,
        numero: 2,
        tipo: 'SOPORTE_NO_COINCIDE',
        origen: 'IA',
        confianza: '0.83',
        explicacion: 'La factura es por $ 8.500.000 y el egreso por $ 8.000.000.',
      }),
    ];
    e.en('GET', '/senales/disponibilidad', () => ({ puedeRevisar: true }))
      .en('GET', '/senales', () => senales)
      .en('POST', `/senales/${SENAL_REGLA}/descarte`, () => {
        senales = senales.map((s) =>
          s.id === SENAL_REGLA
            ? { ...s, estado: 'DESCARTADA', motivoDescarte: 'Factura por cada visita' }
            : s,
        );
        return senales[0];
      })
      .en('POST', `/senales/${SENAL_IA}/hallazgo`, (): Hallazgo => ({
        id: HALLAZGO_ID,
        numero: 3,
        autorNombre: 'Carlos Consejero',
        rolAutor: 'CONSEJO',
        titulo: 'Factura que no coincide',
        descripcion: 'Pedir la factura original.',
        evidencias: [{ tipo: 'EGRESO', id: EGRESO_ID }],
        severidad: 'ALERTA',
        estado: 'ABIERTO',
        fechaLimiteRespuesta: fechaEn(15),
        respondidoEn: null,
        publicado: false,
        cerradoEn: null,
        creadoEn: new Date().toISOString(),
      }));
    await e.iniciar('/control/senales');
    await expect(page.getByRole('link', { name: 'Señales de riesgo' })).toBeVisible();
    await expect(page.getByText('83 %')).toBeVisible();

    const regla = page.getByTestId('senal-1');
    await regla.getByRole('button', { name: 'Descartar' }).click();
    await regla.getByLabel('Motivo del descarte').fill('Factura por cada visita');
    await regla.getByRole('button', { name: 'Confirmar descarte' }).click();
    await expect(regla.getByText('Motivo del descarte: Factura por cada visita')).toBeVisible();
    expect(e.enviadas('POST', `/senales/${SENAL_REGLA}/descarte`)[0].cuerpo).toEqual({
      motivo: 'Factura por cada visita',
    });

    const ia = page.getByTestId('senal-2');
    await ia.getByRole('button', { name: 'Convertir en hallazgo' }).click();
    await expect(ia.getByLabel('Título del hallazgo')).toHaveValue(
      'El soporte no coincide con el registro',
    );
    await ia.getByLabel('Título del hallazgo').fill('Factura que no coincide');
    await ia.getByLabel('Descripción').fill('Pedir la factura original.');
    await ia.getByRole('button', { name: 'Crear hallazgo' }).click();
    await expect(page).toHaveURL(new RegExp(`/control/hallazgos/${HALLAZGO_ID}$`));
    expect(e.enviadas('POST', `/senales/${SENAL_IA}/hallazgo`)[0].cuerpo).toEqual({
      titulo: 'Factura que no coincide',
      severidad: 'ALERTA',
      descripcion: 'Pedir la factura original.',
    });
  });

  test('el administrador que también es consejero no ve la bandeja', async ({ page }) => {
    const e = new Escenario(page, perfil('Ana Administradora', ['ADMIN', 'CONSEJO']));
    await e.iniciar('/inicio');
    await expect(page.getByRole('link', { name: 'Egresos' })).toBeVisible();
    await expect(page.getByRole('link', { name: 'Señales de riesgo' })).toHaveCount(0);
  });

  test('el súper administrador la enciende con tope y ve bitácora y consumo', async ({ page }) => {
    const e = new Escenario(page, superAdmin());
    let habilitaciones: HabilitacionIA[] = [];
    let bitacora: EntradaBitacoraVigilancia[] = [];
    const revisiones: RevisionIA[] = [
      {
        id: '00000000-0000-4000-8000-000000000905',
        conjuntoId: CONJUNTO_ID,
        periodoDesde: fechaEn(-31),
        periodoHasta: fechaEn(-1),
        estado: 'FALLIDA',
        manual: false,
        registrosRevisados: 140,
        documentosLeidos: 3,
        tokensEntrada: 12_000,
        tokensSalida: 900,
        costoEstimadoUsd: '0.049500',
        versionReglas: 'motor-1',
        versionPrompt: 'instrucciones-1',
        modelo: 'modelo-e2e',
        limiteAlcanzado: false,
        error: 'El modelo no respondió',
        intentos: 1,
        senales: 2,
        encoladaEn: new Date().toISOString(),
        iniciadaEn: new Date().toISOString(),
        terminadaEn: new Date().toISOString(),
        casosIaSinSenal: 1,
      },
    ];
    e.en('GET', '/plataforma/ia', () => ({ configurada: true, modelo: 'modelo-e2e' }))
      .en('GET', '/plataforma/conjuntos', () => [conjunto()])
      .en('GET', '/plataforma/ia/habilitaciones', () => habilitaciones)
      .en('GET', `/plataforma/ia/habilitaciones/${CONJUNTO_ID}/revisiones`, () => revisiones)
      .en('GET', `/plataforma/ia/habilitaciones/${CONJUNTO_ID}/bitacora`, () => bitacora)
      .en('GET', '/plataforma/ia/consumo', () => [
        {
          conjuntoId: CONJUNTO_ID,
          conjuntoNombre: 'Conjunto de pruebas E2E',
          mes: fechaEn(0).slice(0, 7),
          revisiones: 1,
          documentosLeidos: 3,
          tokensEntrada: 12_000,
          tokensSalida: 900,
          costoUsd: '0.049500',
        },
      ])
      .en('PUT', `/plataforma/ia/habilitaciones/${CONJUNTO_ID}`, () => {
        bitacora = [
          {
            id: 1,
            accion: 'ACTIVADA',
            motivo: 'Piloto aprobado',
            limiteMensualUsd: '25.00',
            frecuencia: 'SEMANAL',
            mes: null,
            costoMesUsd: null,
            registradaPorNombre: 'Sofía Plataforma',
            registradaEn: new Date().toISOString(),
          },
        ];
        habilitaciones = [
          {
            conjuntoId: CONJUNTO_ID,
            conjuntoNombre: 'Conjunto de pruebas E2E',
            habilitada: true,
            habilitadaEn: new Date().toISOString(),
            motivo: 'Piloto aprobado',
            limiteMensualUsd: '25.00',
            frecuencia: 'SEMANAL',
            parametros: {
              diasHistorial: 180,
              factorDesviacion: '2.00',
              pctBajoUmbral: 10,
              diasProveedorNuevo: 60,
              minRepeticiones: 3,
              pctConcentracion: 50,
              diasSinMovimiento: 10,
              maxDocumentosIa: 20,
              pctSobrecosto: 60,
              minCotizaciones: 2,
            },
            versionReglas: 'motor-1',
            deshabilitadaEn: null,
            motivoDeshabilitacion: null,
            costoMesUsd: '0.049500',
          },
        ];
        return habilitaciones[0];
      });
    await e.iniciar('/plataforma/ia');
    await expect(page.getByText('modelo-e2e')).toBeVisible();
    await expect(page.getByText('Nunca encendida')).toBeVisible();
    await expect(page.getByTestId('consumo-ia').getByText('12000 / 900')).toBeVisible();
    await page.getByRole('button', { name: 'Gestionar' }).click();
    await expect(page.getByText('El modelo no respondió')).toBeVisible();
    await expect(page.getByText('La IA no encontró nada en 1 casos')).toBeVisible();
    await page.getByLabel('Motivo', { exact: true }).fill('Piloto aprobado');
    await page.getByLabel('Tope mensual (USD)').fill('25.00');
    await page.getByRole('combobox', { name: 'Frecuencia' }).click();
    await page.getByRole('option', { name: 'Semanal' }).click();
    await page.getByRole('button', { name: 'Encender' }).click();
    await expect(page.getByText('0.049500 / 25.00')).toBeVisible();
    const registro = page.getByTestId('bitacora-vigilancia');
    await expect(registro.getByRole('cell', { name: 'Activada' })).toBeVisible();
    await expect(registro.getByRole('cell', { name: 'Sofía Plataforma' })).toBeVisible();
    expect(e.enviadas('PUT', `/plataforma/ia/habilitaciones/${CONJUNTO_ID}`)[0].cuerpo).toEqual({
      motivo: 'Piloto aprobado',
      limiteMensualUsd: '25.00',
      frecuencia: 'SEMANAL',
      parametros: null,
    });
  });
});
