import { expect, type Page, test } from '@playwright/test';
import { PUERTO_LANDING } from '../playwright.config';
import type {
  CompromisoAuditoria,
  CompromisoSorteo,
  DetalleAsamblea,
  PagoDuplicado,
} from '../src/app/core/api/tipos';
import {
  configuracionConvivencia,
  devolucion,
  expediente,
  fichaConResidencia,
  reserva,
  ZONA,
} from './soporte/datos';
import { CONJUNTO_ID, Escenario, UNIDAD_ID, fechaEn, membresia, perfil } from './soporte/escenario';
import { abrirSeccion } from './soporte/configuracion';

/**
 * En cada fila (flex o grid) que tiene un campo de Material como hijo directo, los botones, casillas
 * y grupos de botones de la misma línea deben quedar centrados con la caja del campo (no con
 * el campo más su espacio de ayuda). Devuelve los controles desalineados más de 1 px.
 */
async function desalineados(page: Page): Promise<string[]> {
  return page.evaluate(() => {
    const filas = Array.from(document.querySelectorAll<HTMLElement>('main *')).filter((el) => {
      const estilo = getComputedStyle(el);
      return (
        (estilo.display.endsWith('grid') ||
          (estilo.display.endsWith('flex') && !estilo.flexDirection.startsWith('column'))) &&
        Array.from(el.children).some((h) => h.classList.contains('mat-mdc-form-field'))
      );
    });
    const problemas: string[] = [];
    for (const fila of filas) {
      const cajas = Array.from(fila.children)
        .filter((h) => h.classList.contains('mat-mdc-form-field'))
        .map((c) => c.querySelector('.mat-mdc-text-field-wrapper')!.getBoundingClientRect());
      const controles = Array.from(fila.children).filter((h) =>
        h.matches(
          '.mat-mdc-button-base, .mat-mdc-checkbox, .mat-mdc-slide-toggle, .mat-button-toggle-group',
        ),
      );
      for (const control of controles) {
        const r = control.getBoundingClientRect();
        if (r.height === 0) continue;
        // La caja de campo de la misma línea (las filas pueden partirse en el celular).
        const caja = cajas.find((c) => r.top < c.bottom && r.bottom > c.top);
        if (!caja) continue;
        const diferencia = Math.abs(r.top + r.height / 2 - (caja.top + caja.height / 2));
        if (diferencia > 1) {
          problemas.push(
            `${(control.textContent ?? '').trim().slice(0, 30)}: ${diferencia.toFixed(1)} px`,
          );
        }
      }
    }
    return problemas;
  });
}

test.describe('Alineación de filas con campos', () => {
  for (const ancho of [1280, 375]) {
    test(`portería, PQRS, mantenimientos y reporte de parqueaderos a ${ancho} px`, async ({
      page,
    }) => {
      await page.setViewportSize({ width: ancho, height: 900 });
      const e = new Escenario(page, perfil('Admin', ['ADMIN', 'GUARD', 'RESIDENT']));
      e.en('GET', '/porteria/accesos', () => [])
        .en('GET', '/porteria/trasteos', () => [])
        .en('GET', '/pqrs', () => [])
        .en('GET', '/mantenimientos/activos', () => [])
        .en('GET', '/mantenimientos/planes', () => [])
        .en('GET', '/proveedores', () => [])
        .en('GET', '/polizas', () => [])
        .en('GET', '/contratos', () => [])
        .en('GET', '/parqueaderos/reportes/ocupacion', () => ({
          desde: '2026-11-05',
          hasta: '2026-12-04',
          usoPorHora: [],
          celdasMasUsadas: [],
          excesos: [],
        }));

      await e.iniciar('/porteria');
      await page.getByRole('button', { name: /Escanear QR/ }).waitFor();
      expect(await desalineados(page)).toEqual([]);

      for (const ruta of ['/pqrs', '/mantenimientos']) {
        await page.evaluate((r) => history.pushState({}, '', r), ruta);
        await page.evaluate(() => dispatchEvent(new PopStateEvent('popstate')));
        await page.locator('main .mat-mdc-form-field').first().waitFor();
        expect(await desalineados(page), ruta).toEqual([]);
      }

      await page.evaluate(() => history.pushState({}, '', '/admin/parqueaderos'));
      await page.evaluate(() => dispatchEvent(new PopStateEvent('popstate')));
      await page.getByRole('tab', { name: 'Reporte de ocupación' }).click();
      await page.getByRole('button', { name: 'Consultar' }).waitFor();
      expect(await desalineados(page), 'reporte de ocupación').toEqual([]);
    });
  }

  for (const ancho of [1280, 375]) {
    test(`otros ingresos del presupuesto a ${ancho} px`, async ({ page }) => {
      await page.setViewportSize({ width: ancho, height: 900 });
      const anio = new Date().getFullYear();
      const ingresos = [{ nombre: 'Parqueadero de visitantes', valor: 2_400_000 }];
      const e = new Escenario(page, perfil('Admin', ['ADMIN']));
      e.en('GET', `/presupuestos/${anio}`, () => ({
        anio,
        borrador: {
          gastos: [],
          ingresos,
          totalGastos: 0,
          totalIngresos: 2_400_000,
          aRepartir: 0,
          cuotaMensual: 0,
          porcentajeFondo: '1.00',
          fondoMensual: 0,
        },
        borradorDifiere: true,
        versiones: [],
        cuotaVigente: 0,
      })).en('GET', `/presupuestos/${anio}/cuotas`, () => ({
        anio,
        cuotaMensual: 0,
        fondoMensual: 0,
        sumaCoeficientes: '100.0000',
        cuotas: [],
      }));
      await e.iniciar('/presupuesto');
      await page.getByRole('tab', { name: 'Borrador y aprobación' }).click();
      await page.getByLabel('Concepto').waitFor();
      expect(await desalineados(page)).toEqual([]);
    });
  }

  for (const ancho of [1280, 375]) {
    test(`enlaces de radicación de proveedores a ${ancho} px`, async ({ page }) => {
      await page.setViewportSize({ width: ancho, height: 900 });
      const e = new Escenario(page, perfil('Admin', ['ADMIN']));
      e.en('GET', '/radicados', () => [])
        .en('GET', '/proveedores', () => [])
        .en('GET', '/egresos/categorias', () => [])
        .en('GET', '/radicacion/enlaces', () => []);
      await e.iniciar('/radicacion');
      await page.getByRole('tab', { name: 'Enlaces de proveedores' }).click();
      await page.getByLabel('Días de vigencia').waitFor();
      expect(await desalineados(page)).toEqual([]);
    });
  }

  for (const ancho of [1280, 375]) {
    test(`consola de vigilancia antifraude y bandeja de señales a ${ancho} px`, async ({
      page,
    }) => {
      await page.setViewportSize({ width: ancho, height: 900 });
      const conjunto = {
        id: CONJUNTO_ID,
        nombre: 'Conjunto de pruebas E2E',
        nit: '900000000',
        direccion: 'Calle 1 # 2-3',
        ciudad: 'Bogotá',
        telefono: null,
        emailAdministracion: null,
        etapa: 'EN_OPERACION',
        activo: true,
      };
      const plataforma = new Escenario(page, { ...perfil('Plataforma', []), superAdmin: true });
      plataforma
        .en('GET', '/plataforma/ia', () => ({ configurada: true, modelo: 'modelo-e2e' }))
        .en('GET', '/plataforma/conjuntos', () => [conjunto])
        .en('GET', '/plataforma/ia/habilitaciones', () => [])
        .en('GET', '/plataforma/ia/consumo', () => [])
        .en('GET', `/plataforma/ia/habilitaciones/${CONJUNTO_ID}/revisiones`, () => [])
        .en('GET', `/plataforma/ia/habilitaciones/${CONJUNTO_ID}/bitacora`, () => []);
      await plataforma.iniciar('/plataforma/ia');
      await page.getByRole('button', { name: 'Gestionar' }).click();
      await page.getByLabel('Tope mensual (USD)').waitFor();
      expect(await desalineados(page), 'consola').toEqual([]);
      await page.unrouteAll({ behavior: 'ignoreErrors' });

      const consejo = new Escenario(page, perfil('Consejera', ['CONSEJO']));
      consejo
        .en('GET', '/senales/disponibilidad', () => ({ puedeRevisar: true }))
        .en('GET', '/senales', () => []);
      await consejo.iniciar('/control/senales');
      await page.getByRole('heading', { name: 'Señales de riesgo' }).waitFor();
      expect(await desalineados(page), 'bandeja').toEqual([]);
    });
  }

  for (const ancho of [1280, 375]) {
    test(`poderes, asistencia y votaciones de una asamblea a ${ancho} px`, async ({ page }) => {
      await page.setViewportSize({ width: ancho, height: 900 });
      const e = new Escenario(page, perfil('Admin', ['ADMIN', 'RESIDENT']));
      const id = '00000000-0000-4000-8000-000000000b01';
      let estado: 'CONVOCADA' | 'EN_CURSO' = 'CONVOCADA';
      const detalle = (): DetalleAsamblea => ({
        asamblea: {
          id,
          tipo: 'ORDINARIA',
          convocatoria: 'PRIMERA',
          modalidad: 'MIXTA',
          titulo: 'Asamblea ordinaria',
          ordenDelDia: ['Verificación del quórum'],
          fechaHora: new Date().toISOString(),
          lugar: 'Salón comunal',
          enlaceReunion: 'https://reunion.example.com/a',
          sistemaVotacion: 'COEFICIENTE',
          maxPoderes: null,
          asambleaPreviaId: null,
          estado,
          convocadaPor: 'Admin',
          convocadaEn: new Date().toISOString(),
          iniciadaEn: estado === 'EN_CURSO' ? new Date().toISOString() : null,
          cerradaEn: null,
          motivoCancelacion: null,
          tieneActa: false,
          actaAdjuntadaEn: null,
          minutosToleranciaQuorum: 15,
          aniosRetencionPoderes: 10,
          poderesDepuradosEn: null,
          eligeConsejo: false,
        },
        quorum: {
          unidadesPresentes: 0,
          unidadesTotal: 2,
          coeficientePresente: 0,
          coeficienteTotal: 100,
          porcentaje: 0,
          deliberatorio: false,
          representantes: 0,
        },
        esControl: true,
        misUnidades: [
          {
            unidadId: UNIDAD_ID,
            unidad: 'T1 101',
            coeficiente: 50,
            representacion: 'PROPIETARIO',
            poderOtorgadoId: null,
            poderOtorgadoA: null,
            presente: false,
            origen: null,
          },
        ],
        poderes: [],
        asistencias: [],
        votaciones: [
          {
            id: '00000000-0000-4000-8000-000000000b02',
            tipo: 'DECISION',
            orden: 1,
            enunciado: '¿Aprueba el presupuesto?',
            opciones: ['Sí', 'No'],
            mayoria: 'SIMPLE',
            estado: estado === 'EN_CURSO' ? 'ABIERTA' : 'PREPARADA',
            abiertaEn: null,
            cerradaEn: null,
            quorumApertura: null,
            quorumCierre: null,
            sinQuorumAlCierre: false,
            conteo: [],
            votosEmitidos: 0,
            base: 0,
            umbral: 0,
            opcionGanadora: null,
            decisionAdoptada: false,
            misVotos: {},
            misOpciones: {},
            eleccion: null,
          },
        ],
        votos: [],
        segundaConvocatoriaId: null,
        escaneosSoloAdminDesde: null,
        postulaciones: [],
        puedePostularse: false,
        miPostulacionId: null,
        elegibles: [],
      });
      e.en('GET', `/asambleas/${id}`, detalle).en('GET', '/conjunto/unidades', () => []);
      await e.iniciar(`/asambleas/${id}`);
      await page.getByRole('tab', { name: 'Poderes' }).click();
      await page.getByRole('button', { name: 'Dar poder' }).waitFor();
      expect(await desalineados(page)).toEqual([]);

      estado = 'EN_CURSO';
      await page.reload();
      await page.getByRole('heading', { name: '1. ¿Aprueba el presupuesto?' }).waitFor();
      expect(await desalineados(page)).toEqual([]);
      await page.getByRole('tab', { name: 'Asistencia' }).click();
      await page.getByRole('button', { name: 'Registrar llegada' }).waitFor();
      expect(await desalineados(page)).toEqual([]);

      // Cerrada y vencido el plazo de impugnación: las copias escaneadas en cada estado.
      const cerrada = new Date(Date.now() - 90 * 86_400_000).toISOString();
      const poder = (
        n: number,
        estadoEscaneo: DetalleAsamblea['poderes'][number]['estadoEscaneo'],
      ): DetalleAsamblea['poderes'][number] => ({
        id: `00000000-0000-4000-8000-000000000e0${n}`,
        unidadId: `00000000-0000-4000-8000-000000000f0${n}`,
        unidad: `T1 10${n}`,
        otorgadoPor: estadoEscaneo ? null : 'Propietario',
        apoderadoNombre: 'Apoderado con un nombre bastante largo',
        apoderadoDocumento: estadoEscaneo === 'ELIMINADO' ? null : '52111222',
        apoderadoTieneCuenta: false,
        enPapel: estadoEscaneo !== null,
        estadoEscaneo,
        registradoEn: cerrada,
      });
      const base = detalle();
      e.en('GET', `/asambleas/${id}`, () => ({
        ...base,
        asamblea: {
          ...base.asamblea,
          estado: 'CERRADA',
          cerradaEn: cerrada,
          tieneActa: true,
          actaAdjuntadaEn: cerrada,
        },
        votaciones: [],
        escaneosSoloAdminDesde: new Date(Date.now() - 29 * 86_400_000).toISOString(),
        poderes: [poder(1, 'SOLO_ADMIN'), poder(2, 'ELIMINADO'), poder(3, null)],
      }));
      await page.reload();
      await page.getByRole('tab', { name: 'Poderes' }).click();
      await page.getByText('Copia borrada').waitFor();
      expect(await desalineados(page), 'copias escaneadas de los poderes').toEqual([]);
    });
  }

  for (const ancho of [1280, 375]) {
    test(`comercio vecinal: tiendas cerca, emprendimientos y consola a ${ancho} px`, async ({
      page,
    }) => {
      await page.setViewportSize({ width: ancho, height: 900 });
      const categoria = {
        id: '00000000-0000-4000-8000-000000001701',
        nombre: 'Panaderías',
        activa: true,
      };
      const tienda = {
        id: '00000000-0000-4000-8000-000000001711',
        razonSocial: 'Panadería de pruebas SAS',
        nombreComercial: 'Panadería de pruebas',
        tipoDocumento: 'NIT',
        documento: '900123456-7',
        direccion: 'Calle 10 # 20-30',
        latitud: '4.600000',
        longitud: '-74.080000',
        categoriaId: categoria.id,
        categoriaNombre: categoria.nombre,
        descripcion: 'Pan artesanal todos los días.',
        horario: null,
        contacto: { whatsapp: '3001234567', telefono: null, sitioWeb: null },
        estado: 'VERIFICADA',
        verificadaEn: '2026-12-01T15:00:00Z',
        motivoSuspension: null,
        creadaEn: '2026-12-01T15:00:00Z',
      };
      const residente = new Escenario(page, perfil('Residente', ['RESIDENT']));
      residente
        .en('GET', '/comercio/disponibilidad', () => ({
          emprendimientos: true,
          tiendas: true,
          ocultaTarjeta: true,
        }))
        .en('GET', '/comercio/categorias', () => [categoria])
        .en('GET', '/comercio/tiendas', () => [{ ...tienda, distanciaKm: '0.40' }])
        .en('GET', '/comercio/emprendimientos', () => [])
        .en('GET', '/comercio/emprendimientos/mios', () => []);
      await residente.iniciar('/comercio/tiendas');
      await page.getByRole('heading', { name: 'Panadería de pruebas' }).waitFor();
      expect(await desalineados(page), 'tiendas cerca').toEqual([]);

      await page.evaluate(() => history.pushState({}, '', '/comercio/emprendimientos'));
      await page.evaluate(() => dispatchEvent(new PopStateEvent('popstate')));
      await page.getByRole('button', { name: /Publicar emprendimiento/ }).click();
      await page.getByLabel('Nombre del emprendimiento').waitFor();
      expect(await desalineados(page), 'emprendimientos').toEqual([]);
      await page.unrouteAll({ behavior: 'ignoreErrors' });

      const plataforma = new Escenario(page, { ...perfil('Plataforma', []), superAdmin: true });
      plataforma
        .en('GET', '/plataforma/comercio/tiendas', () => [tienda])
        .en('GET', '/plataforma/comercio/categorias', () => [categoria])
        .en('GET', '/plataforma/comercio/planes', () => [])
        .en('GET', '/plataforma/comercio/reportes', () => [])
        .en('GET', '/plataforma/comercio/conjuntos', () => [
          {
            conjuntoId: CONJUNTO_ID,
            conjuntoNombre: 'Conjunto de pruebas E2E',
            ciudad: 'Bogotá',
            latitud: null,
            longitud: null,
          },
        ])
        .en('GET', `/plataforma/comercio/tiendas/${tienda.id}/pautas`, () => [])
        .en('GET', `/plataforma/comercio/tiendas/${tienda.id}/estadisticas`, () => []);
      await plataforma.iniciar('/plataforma/comercio');
      await page.getByRole('button', { name: 'Gestionar' }).click();
      await page.getByRole('button', { name: 'Crear pauta' }).waitFor();
      expect(await desalineados(page), 'tiendas y pautas').toEqual([]);
      for (const [pestana, campo] of [
        ['Planes', 'Radio (km)'],
        ['Categorías', 'Nueva categoría'],
        ['Ubicación de conjuntos', 'Latitud'],
      ]) {
        await page.getByRole('tab', { name: pestana }).click();
        await page.getByLabel(campo).first().waitFor();
        expect(await desalineados(page), pestana).toEqual([]);
      }
    });

    test(`domicilios del residente, de portería y de plataforma a ${ancho} px`, async ({
      page,
    }) => {
      await page.setViewportSize({ width: ancho, height: 900 });
      const appId = '00000000-0000-4000-8000-000000000901';
      const residente = new Escenario(page, perfil('Ana Residente', ['RESIDENT']));
      residente
        .en('GET', '/domicilios/apps', () => [{ id: appId, nombre: 'App E2E', aceptada: true }])
        .en('GET', '/domicilios/vinculaciones', () => []);
      await residente.iniciar('/domicilios');
      await page.getByRole('button', { name: 'Vincular App E2E' }).waitFor();
      expect(await desalineados(page), 'mis domicilios').toEqual([]);
      await page.unrouteAll({ behavior: 'ignoreErrors' });

      const guarda = new Escenario(page, perfil('Gloria Guarda', ['GUARD']));
      const ahora = Date.now();
      guarda
        .en('GET', '/porteria/accesos', () => [])
        .en('GET', '/porteria/trasteos', () => [])
        .en('GET', '/domicilios/esperados', () => [
          {
            id: '00000000-0000-4000-8000-000000000902',
            unidadId: UNIDAD_ID,
            unidadEtiqueta: 'Torre 1 101',
            origen: 'MANUAL',
            aplicacion: null,
            comercio: 'Farmacia E2E',
            domiciliarioNombre: null,
            domiciliarioDocumento: null,
            placa: null,
            llegadaEstimada: null,
            desde: new Date(ahora).toISOString(),
            venceEn: new Date(ahora + 3_600_000).toISOString(),
            estado: 'ESPERADO',
            registroAccesoId: null,
          },
        ]);
      await guarda.iniciar('/porteria');
      await page.getByRole('button', { name: /Registrar ingreso de Farmacia E2E/ }).waitFor();
      expect(await desalineados(page), 'portería con domicilios').toEqual([]);
      await page.unrouteAll({ behavior: 'ignoreErrors' });

      const plataforma = new Escenario(page, { ...perfil('Plataforma', []), superAdmin: true });
      plataforma
        .en('GET', '/plataforma/domicilios/apps', () => [
          {
            id: appId,
            nombre: 'App E2E',
            urlEventos: 'https://app.e2e.local/eventos',
            secretoPista: 'f00d',
            estado: 'ACTIVO',
            creadoEn: new Date(ahora).toISOString(),
          },
        ])
        .en('GET', '/plataforma/domicilios/eventos', () => []);
      await plataforma.iniciar('/plataforma/domicilios');
      await page.getByRole('button', { name: 'Nuevo secreto' }).waitFor();
      expect(await desalineados(page), 'apps de domicilios').toEqual([]);
    });

    test(`configuración por secciones y campos de archivo a ${ancho} px`, async ({ page }) => {
      await page.setViewportSize({ width: ancho, height: 900 });
      const admin = new Escenario(page, perfil('Admin', ['ADMIN']));
      admin
        .en('GET', '/configuracion', () => ({
          ...configuracionConvivencia(),
          secciones: [
            {
              seccion: 'GENERAL',
              parametros: [
                ['nombre', 'Nombre del conjunto', 'Conjunto de pruebas E2E'],
                ['nit', 'NIT', '900000000'],
                ['direccion', 'Dirección', 'Calle 1 # 2-3'],
                ['ciudad', 'Ciudad', 'Bogotá'],
                ['telefono', 'Teléfono', null],
                ['email_administracion', 'Correo de la administración', null],
              ].map(([campo, etiqueta, valor]) => ({
                parametro: `general.${campo}`,
                etiqueta,
                valor,
                pendiente: false,
              })),
            },
          ],
        }))
        .en('GET', '/comunicados', () => []);
      await admin.iniciar('/admin/configuracion');
      await expect(page.getByLabel('NIT')).toHaveValue('900000000');
      expect(await desalineados(page), 'datos generales').toEqual([]);
      // Ninguna ayuda se monta sobre el campo o el grupo siguiente.
      const cajas = await page
        .locator('main tc-seccion-general .mat-mdc-form-field, main tc-seccion-general legend')
        .evaluateAll((el) => el.map((c) => c.getBoundingClientRect()));
      const enOrden = [...cajas].sort((a, b) => a.top - b.top || a.left - b.left);
      for (let i = 1; i < enOrden.length; i++) {
        const previo = enOrden[i - 1]!;
        const actual = enOrden[i]!;
        if (actual.top > previo.top + 1)
          expect(actual.top).toBeGreaterThanOrEqual(previo.bottom - 1);
      }
      expect(
        await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth),
      ).toBe(true);

      await abrirSeccion(page, 'Parqueaderos');
      const csv = page.locator('tc-campo-archivo').filter({ hasText: 'Plantilla de celdas' });
      await expect(csv).toContainText('Formato: Excel o CSV');
      const pasosCarga = await page
        .locator('tc-seccion-parqueaderos .tc-carga-pasos > li')
        .evaluateAll((el) => el.map((c) => c.getBoundingClientRect().left));
      expect(new Set(pasosCarga.map(Math.round)).size, 'pasos de la carga').toBe(1);
      const panel = await page.locator('.tc-config-panel').boundingBox();
      const campo = await csv.boundingBox();
      expect(campo!.x + campo!.width).toBeLessThanOrEqual(panel!.x + panel!.width + 1);

      await page.goto('/comunicados');
      const adjunto = page.locator('tc-campo-archivo').filter({ hasText: 'Adjunto (opcional)' });
      await expect(adjunto).toContainText('Formato: PDF, JPG o PNG');
      await page.getByLabel('Adjunto (opcional)').setInputFiles({
        name: 'aviso.pdf',
        mimeType: 'application/pdf',
        buffer: Buffer.from('%PDF-1.4'),
      });
      await expect(adjunto).toContainText('aviso.pdf');
      expect(await desalineados(page), 'comunicado con adjunto').toEqual([]);
      expect(
        await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth),
      ).toBe(true);
    });

    test(`retención de datos del conjunto y de la plataforma a ${ancho} px`, async ({ page }) => {
      await page.setViewportSize({ width: ancho, height: 900 });
      const admin = new Escenario(page, perfil('Admin', ['ADMIN']));
      admin.en('GET', '/configuracion', () => ({
        ...configuracionConvivencia(),
        secciones: [
          {
            seccion: 'RETENCION',
            parametros: [
              {
                parametro: 'retencion.dias_emprendimientos_cerrados',
                etiqueta: 'Días para anonimizar emprendimientos cerrados',
                valor: 90,
                pendiente: false,
              },
            ],
          },
        ],
      }));
      await admin.iniciar('/admin/configuracion');
      await abrirSeccion(page, 'Retención de datos');
      await expect(page.getByLabel('Días para anonimizar emprendimientos cerrados')).toHaveValue(
        '90',
      );
      expect(await desalineados(page), 'retención del conjunto').toEqual([]);
      await page.unrouteAll({ behavior: 'ignoreErrors' });

      const plataforma = new Escenario(page, { ...perfil('Plataforma', []), superAdmin: true });
      plataforma.en('GET', '/plataforma/retencion', () => ({
        diasEventosDomicilios: 90,
        diasCuerpoCorreos: 90,
        diasAvisosPush: 30,
        actualizadoEn: null,
      }));
      await plataforma.iniciar('/plataforma/retencion');
      await expect(page.getByLabel('Avisos push cerrados (días)')).toHaveValue('30');
      expect(await desalineados(page), 'retención de la plataforma').toEqual([]);
      // Ninguna ayuda se monta sobre el campo siguiente.
      const cajas = await page
        .locator('main .mat-mdc-form-field')
        .evaluateAll((campos) => campos.map((c) => c.getBoundingClientRect()));
      for (let i = 1; i < cajas.length; i++) {
        expect(cajas[i]!.top).toBeGreaterThanOrEqual(cajas[i - 1]!.bottom - 1);
      }
      expect(
        await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth),
      ).toBe(true);
    });

    test(`restricción por sanción: conductas, zonas y reservas a ${ancho} px`, async ({ page }) => {
      await page.setViewportSize({ width: ancho, height: 900 });
      const admin = new Escenario(page, perfil('Admin', ['ADMIN']));
      admin.en('GET', '/configuracion', configuracionConvivencia);
      await admin.iniciar('/admin/configuracion');
      await abrirSeccion(page, 'Convivencia');
      await page.getByLabel('Restricción (días)').waitFor();
      expect(await desalineados(page), 'conductas sancionables').toEqual([]);
      await abrirSeccion(page, 'Zonas comunes');
      await page.getByLabel('Zona esencial').waitFor();
      expect(await desalineados(page), 'zonas comunes').toEqual([]);
      await abrirSeccion(page, 'Reglamento');
      await page.getByLabel('Años de retención de los poderes escaneados').waitFor();
      expect(await desalineados(page), 'reglamento').toEqual([]);
      await page.unrouteAll({ behavior: 'ignoreErrors' });

      const residente = new Escenario(page, perfil('Ana Residente', ['RESIDENT']));
      residente
        .en('GET', '/zonas-comunes', () => [ZONA])
        .en('GET', `/zonas-comunes/${ZONA.id}/ocupacion`, () => [])
        .en('GET', '/reservas', () => [])
        .en('GET', '/convivencia/restricciones', () => [
          {
            procesoId: '00000000-0000-4000-8000-000000000801',
            radicado: 'CONV-2026-0001',
            unidadId: UNIDAD_ID,
            unidadEtiqueta: 'Torre 1 101',
            desde: fechaEn(0),
            hasta: fechaEn(29),
          },
        ]);
      await residente.iniciar('/zonas-comunes');
      await page.getByRole('region', { name: 'Restricción por sanción' }).waitFor();
      expect(await desalineados(page), 'reservas con restricción').toEqual([]);
    });

    test(`devoluciones: tramos, pago pendiente y remisión a la asamblea a ${ancho} px`, async ({
      page,
    }) => {
      await page.setViewportSize({ width: ancho, height: 900 });
      const admin = new Escenario(page, perfil('Admin', ['ADMIN']));
      const cancelada = reserva({
        estado: 'CANCELADA',
        valor: 150000,
        pagadaEn: new Date().toISOString(),
        devolucion: devolucion(),
      });
      const proceso = expediente({ estado: 'PENDIENTE_INSTANCIA' }, []);
      admin
        .en('GET', '/configuracion', configuracionConvivencia)
        .en('GET', '/zonas-comunes', () => [ZONA])
        .en('GET', `/zonas-comunes/${ZONA.id}/ocupacion`, () => [])
        .en('GET', '/reservas', () => [cancelada])
        .en('GET', '/reservas/devoluciones', () => [cancelada])
        .en('GET', `/convivencia/procesos/${proceso.proceso.id}`, () => proceso);
      await admin.iniciar('/admin/configuracion');
      await abrirSeccion(page, 'Zonas comunes');
      await page.getByRole('button', { name: 'Agregar tramo' }).click();
      await page.getByRole('button', { name: 'Quitar' }).first().waitFor();
      expect(await desalineados(page), 'tramos de devolución').toEqual([]);

      await page.goto('/zonas-comunes');
      await page.getByRole('button', { name: 'Marcar pagada' }).click();
      await page.getByLabel('Referencia').waitFor();
      expect(await desalineados(page), 'pago de la devolución').toEqual([]);

      await page.goto(`/convivencia/${proceso.proceso.id}`);
      await page.getByRole('button', { name: 'Remitir a la asamblea' }).click();
      await page.getByLabel('Multa (opcional)').waitFor();
      expect(await desalineados(page), 'remisión a la asamblea').toEqual([]);
    });
  }

  for (const ancho of [1280, 375]) {
    test(`suscripción de un conjunto y parámetros de la plataforma a ${ancho} px`, async ({
      page,
    }) => {
      await page.setViewportSize({ width: ancho, height: 900 });
      const ruta = `/plataforma/conjuntos/${CONJUNTO_ID}`;
      const plataforma = new Escenario(page, { ...perfil('Plataforma', []), superAdmin: true });
      plataforma
        .en('GET', ruta, () => ({
          id: CONJUNTO_ID,
          nombre: 'Conjunto de pruebas E2E',
          nit: '900000000',
          direccion: 'Calle 1 # 2-3',
          ciudad: 'Bogotá',
          telefono: null,
          emailAdministracion: null,
          etapa: 'EN_OPERACION',
          activo: true,
        }))
        .en('GET', `${ruta}/actas`, () => [])
        .en('GET', `${ruta}/organos`, () => [])
        .en('GET', `${ruta}/propietarios`, () => [])
        .en('GET', '/plataforma/suscripciones', () => [])
        .en('GET', '/plataforma/metricas', () => ({
          conjuntosActivos: 1,
          viviendasTotales: 120,
          suscripciones: {},
          ingresosRecurrentesMensuales: 0,
          saldoVencido: 0,
          recaudadoMes: 0,
          sinSuscripcion: [
            {
              id: CONJUNTO_ID,
              nombre: 'Conjunto de pruebas E2E',
              creadoEl: fechaEn(-5),
              graciaHasta: fechaEn(25),
            },
          ],
        }))
        .en('GET', '/plataforma/tarifas', () => [])
        .en('GET', '/plataforma/datos-facturacion', () => null)
        .en('GET', '/plataforma/parametros-suscripcion', () => ({
          diasGraciaSinSuscripcion: 30,
          diasAvisoFinGracia: 7,
        }));
      await plataforma.iniciar(ruta);
      await page.getByRole('button', { name: 'Crear suscripción' }).waitFor();
      await expect(page.locator('[data-gracia]')).toContainText('Está en prueba hasta el');
      expect(await desalineados(page), 'conjunto sin suscripción').toEqual([]);
      await page.goto('/plataforma/tarifas');
      await page.getByLabel('Días de gracia sin tarifa').waitFor();
      expect(await desalineados(page), 'tarifa y parámetros').toEqual([]);
    });
  }

  for (const ancho of [1280, 375]) {
    test(`«Mis datos» y solicitudes de los titulares a ${ancho} px`, async ({ page }) => {
      await page.setViewportSize({ width: ancho, height: 900 });
      const solicitud = {
        id: '00000000-0000-4000-8000-000000000d01',
        radicado: 'HD-2026-0001',
        conjuntoId: CONJUNTO_ID,
        conjuntoNombre: 'Conjunto de pruebas E2E',
        titularNombre: 'Ana Titular',
        titularEmail: 'ana@e2e.local',
        tipo: 'CONSULTA' as const,
        descripcion: 'Qué datos míos guardan.',
        estado: 'RADICADA' as const,
        radicadaEn: new Date().toISOString(),
        venceEl: fechaEn(5),
        prorrogadaEn: null,
        motivoProrroga: null,
        respuesta: null,
        respondidaPor: null,
        resueltaEn: null,
        conservado: [],
        supresionAplicadaEn: null,
      };
      const detalle = { solicitud, alcance: null, diasHabilesRestantes: 3, porVencer: false };
      const e = new Escenario(page, perfil('Admin', ['ADMIN', 'RESIDENT']));
      e.en('GET', '/me/datos', () => ({
        ambitos: [{ conjuntoId: CONJUNTO_ID, nombre: 'Conjunto de pruebas E2E', vigente: true }],
        copias: [],
        solicitudes: [solicitud],
        diasRetencionCopia: 7,
      }))
        .en('GET', '/solicitudes-titular', () => [detalle])
        .en('GET', `/solicitudes-titular/${solicitud.id}`, () => detalle);

      await e.iniciar('/cuenta/mis-datos');
      await page.getByLabel('Descripción').waitFor();
      expect(await desalineados(page), 'mis datos').toEqual([]);

      for (const ruta of ['/solicitudes-titular', `/solicitudes-titular/${solicitud.id}`]) {
        await page.evaluate((r) => history.pushState({}, '', r), ruta);
        await page.evaluate(() => dispatchEvent(new PopStateEvent('popstate')));
        await page.locator('main .mat-mdc-form-field').first().waitFor();
        expect(await desalineados(page), ruta).toEqual([]);
      }
    });
  }

  for (const ancho of [1280, 375]) {
    test(`ficha de la unidad con residencia y su historial a ${ancho} px`, async ({ page }) => {
      await page.setViewportSize({ width: ancho, height: 900 });
      const e = fichaConResidencia(new Escenario(page, perfil('Admin', ['ADMIN'])));
      await e.iniciar(`/unidades/${UNIDAD_ID}`);
      await page.getByText(/^Historial de residencia/).click();
      await page.getByRole('columnheader', { name: /Motivo/ }).waitFor();
      await page.getByRole('button', { name: 'Registrar vehículo' }).waitFor();
      expect(await desalineados(page), 'ficha de la unidad').toEqual([]);
      // Sin desborde horizontal de la página (las tablas se desplazan dentro de su contenedor).
      const desborde = await page.evaluate(
        () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
      );
      expect(desborde).toBeLessThanOrEqual(0);
    });
  }

  for (const ancho of [1280, 375]) {
    test(`página pública del conjunto: ficha, fotos y empleos a ${ancho} px`, async ({ page }) => {
      await page.setViewportSize({ width: ancho, height: 900 });
      const e = new Escenario(page, perfil('Admin', ['ADMIN']));
      e.en('GET', '/vitrina', () => ({
        nombreConjunto: 'Conjunto de pruebas E2E',
        direccionConjunto: 'Calle 1 # 2-3',
        ciudad: 'Bogotá',
        direccionWeb: 'conjunto-de-pruebas-e2e',
        publicada: false,
        guardada: true,
        descripcion: '',
        servicios: [],
        mostrarDireccion: true,
        correoContacto: null,
        telefonoContacto: null,
        actualizadaEn: null,
        fotos: [],
        vacantes: [],
        puedeEditar: true,
      }));
      await e.iniciar('/pagina-publica');
      await page.getByLabel('Dirección web').waitFor();
      expect(await desalineados(page), 'ficha').toEqual([]);
      await page.getByRole('tab', { name: 'Fotos' }).click();
      await page.getByLabel('Descripción de la foto').waitFor();
      expect(await desalineados(page), 'fotos').toEqual([]);
      await page.getByRole('tab', { name: 'Empleos' }).click();
      await page.getByRole('textbox', { name: 'Cargo' }).waitFor();
      expect(await desalineados(page), 'empleos').toEqual([]);
      const desborde = await page.evaluate(
        () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
      );
      expect(desborde).toBeLessThanOrEqual(0);
    });
  }

  for (const ancho of [1280, 375]) {
    test(`arriendos y ventas: propietario y revisión a ${ancho} px`, async ({ page }) => {
      await page.setViewportSize({ width: ancho, height: 900 });
      const ahora = new Date().toISOString();
      const anuncio = {
        id: '00000000-0000-4000-8000-00000000a001',
        tipo: 'ARRIENDO' as const,
        tipoUnidad: 'APARTAMENTO' as const,
        titulo: 'Apartamento con vista a la montaña',
        descripcion: 'Tres habitaciones, dos baños, cocina abierta y balcón con buena luz.',
        precio: 2_300_000,
        areaM2: 78.5,
        habitaciones: 3,
        banos: 2,
        parqueaderos: 1,
        contactoNombre: 'Laura Gómez',
        telefono: '3001234567',
        correo: null,
        fotos: [{ id: '00000000-0000-4000-8000-00000000af01', descripcion: 'Sala comedor' }],
        unidadId: UNIDAD_ID,
        unidadEtiqueta: 'Torre 1 101',
        publicadoPorNombre: 'Laura Gómez',
        estado: 'APROBADO' as const,
        motivoRechazo: null,
        motivoRetiro: null,
        revisadoEn: ahora,
        venceEn: ahora,
        retiradoEn: null,
        creadoEn: ahora,
        actualizadoEn: ahora,
      };
      const e = new Escenario(page, perfil('Laura', ['RESIDENT', 'ADMIN']));
      e.en('GET', '/anuncios/mios', () => ({
        anuncios: [anuncio],
        unidades: [{ id: UNIDAD_ID, torreBloque: 'Torre 1', numero: '101', tipo: 'APARTAMENTO' }],
      }))
        .en('GET', '/anuncios', () => [{ ...anuncio, estado: 'PENDIENTE' }])
        .en('GET', '/vitrina', () => ({
          nombreConjunto: 'Conjunto de pruebas E2E',
          direccionConjunto: 'Calle 1 # 2-3',
          ciudad: 'Bogotá',
          direccionWeb: 'conjunto-de-pruebas-e2e',
          publicada: true,
          guardada: true,
          descripcion: '',
          servicios: [],
          mostrarDireccion: true,
          correoContacto: null,
          telefonoContacto: null,
          actualizadaEn: null,
          fotos: [],
          vacantes: [],
          puedeEditar: true,
        }));
      await e.iniciar('/mis-anuncios');
      await page.getByLabel('Descripción de la foto').waitFor();
      expect(await desalineados(page), 'mis anuncios').toEqual([]);
      await page.getByRole('button', { name: 'Nuevo anuncio' }).click();
      await page.getByLabel('Canon mensual').waitFor();
      expect(await desalineados(page), 'nuevo anuncio').toEqual([]);
      await page.getByRole('button', { name: 'Editar' }).click();
      await page.getByRole('button', { name: 'Guardar y enviar a revisión' }).waitFor();
      expect(await desalineados(page), 'editar anuncio').toEqual([]);
      let desborde = await page.evaluate(
        () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
      );
      expect(desborde).toBeLessThanOrEqual(0);

      await page.goto('/pagina-publica');
      await page.getByRole('tab', { name: 'Arriendos y ventas' }).click();
      await page.getByRole('button', { name: 'Aprobar' }).waitFor();
      expect(await desalineados(page), 'revisión de anuncios').toEqual([]);
      desborde = await page.evaluate(
        () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
      );
      expect(desborde).toBeLessThanOrEqual(0);
    });
  }

  for (const ancho of [1280, 375]) {
    test(`licitaciones: listado, detalle y propuesta del proveedor a ${ancho} px`, async ({
      page,
    }) => {
      await page.setViewportSize({ width: ancho, height: 900 });
      const id = '00000000-0000-4000-8000-00000000c001';
      const licitacion = {
        id,
        titulo: 'Impermeabilización de cubiertas',
        descripcion: 'Impermeabilizar las cubiertas de las torres 1 a 4 con manto asfáltico.',
        categoriaId: 'c1',
        categoriaNombre: 'Mantenimiento',
        publica: true,
        cierraEn: new Date(Date.now() + 72 * 3_600_000).toISOString(),
        estado: 'ABIERTA' as const,
        abiertaEn: new Date().toISOString(),
        propuestaId: null,
        motivoEleccion: null,
        justificacion: null,
        propuestasRecibidas: null,
        reglaAprobacion: null,
        motivoCierre: null,
        resueltaEn: null,
        creadaEn: new Date().toISOString(),
      };
      const e = new Escenario(page, perfil('Admin', ['ADMIN']));
      e.en('GET', '/licitaciones', () => [{ ...licitacion, invitados: 2, recibidas: 1 }])
        .en('GET', '/egresos/categorias', () => [
          { id: 'c1', nombre: 'Mantenimiento', activa: true, presupuestos: {} },
        ])
        .en('GET', '/proveedores', () => [])
        .en('GET', `/licitaciones/${id}`, () => ({
          licitacion,
          invitaciones: [],
          recibidas: 1,
          propuestas: [],
          cerrada: false,
          minPropuestas: 3,
          umbral: 5_000_000,
          votos: [],
          escrutinio: null,
          puedeEditar: true,
          puedeVotar: false,
        }))
        .en('GET', '/publico/licitaciones/token-e2e', () => ({
          conjunto: 'Conjunto de pruebas E2E',
          ciudad: 'Bogotá',
          proveedor: 'Proveedor E2E S.A.S.',
          titulo: licitacion.titulo,
          descripcion: licitacion.descripcion,
          categoria: 'Mantenimiento',
          cierraEn: licitacion.cierraEn,
          abierta: true,
          propuesta: null,
        }));
      await e.iniciar('/licitaciones');
      await page.getByLabel('Título').waitFor();
      expect(await desalineados(page), 'listado').toEqual([]);
      await page.getByRole('link', { name: licitacion.titulo }).click();
      await page.getByLabel('Correo del proveedor').waitFor();
      expect(await desalineados(page), 'detalle').toEqual([]);
      await page.goto('/licitacion/token-e2e');
      await page.getByLabel('Valor total con impuestos').waitFor();
      expect(await desalineados(page), 'propuesta').toEqual([]);
      const desborde = await page.evaluate(
        () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
      );
      expect(desborde).toBeLessThanOrEqual(0);
    });
  }
});

const HASH = 'a'.repeat(64);
const CELDA_ID = '00000000-0000-4000-8000-000000000901';
const ALGORITMO = 'sha256(semilla + salto de línea + lista canónica)';

function compromisoParqueadero(): CompromisoSorteo {
  return {
    id: '00000000-0000-4000-8000-000000000902',
    publicadoEn: new Date().toISOString(),
    vigenciaHasta: fechaEn(180),
    hash: HASH,
    algoritmoCompromiso: ALGORITMO,
    listaCanonica: `vivienda:${UNIDAD_ID}\ncelda:${CELDA_ID}`,
    participantes: [UNIDAD_ID],
    celdas: [CELDA_ID],
    estado: 'PUBLICADO',
    porVehiculo: false,
    semilla: null,
    hashCoincide: null,
    sorteoId: null,
    ejecutadoEn: null,
    anuladoEn: null,
    motivoAnulacion: null,
  };
}

function pagoDuplicado(): PagoDuplicado {
  return {
    id: '00000000-0000-4000-8000-000000000903',
    pagoId: '00000000-0000-4000-8000-000000000904',
    cobroId: '00000000-0000-4000-8000-000000000905',
    cobroConsecutivo: 'PQ-2026-0001',
    unidadId: UNIDAD_ID,
    unidadEtiqueta: 'Torre 1 101',
    metodo: 'WOMPI_NEQUI',
    referencia: 'ref-e2e',
    wompiTransaccionId: 'trx-e2e-1',
    monto: 120_000,
    causa: 'COBRO_SALDADO',
    detectadoEn: new Date().toISOString(),
    estado: 'ABIERTO',
    resolucion: null,
    motivo: null,
    fechaResolucion: null,
    cerradoPorNombre: null,
    cerradoEn: null,
  };
}

function compromisoAuditoria(): CompromisoAuditoria {
  const usuarioId = '00000000-0000-4000-8000-000000000301';
  return {
    id: '00000000-0000-4000-8000-000000000906',
    periodo: '2026-12',
    publicadoEn: new Date().toISOString(),
    ejecutableDesde: new Date(Date.now() + 86_400_000).toISOString(),
    hash: HASH,
    algoritmoCompromiso: ALGORITMO,
    listaCanonica: `periodo:2026-12\ncandidato:${usuarioId}|${UNIDAD_ID}|0|-`,
    candidatos: [{ usuarioId, unidadId: UNIDAD_ID, turnos: 0, ultimoPeriodo: null }],
    estado: 'PUBLICADO',
    semilla: null,
    hashCoincide: null,
    reproducido: null,
    ejecutadoEn: null,
    anuladoEn: null,
    motivoAnulacion: null,
  };
}

test.describe('Alineación de sorteos con compromiso, pagos duplicados y vehículos', () => {
  for (const ancho of [1280, 375]) {
    test(`compromiso del sorteo y bandeja de pagos duplicados a ${ancho} px`, async ({ page }) => {
      await page.setViewportSize({ width: ancho, height: 900 });
      const e = new Escenario(page, perfil('Admin', ['ADMIN']));
      e.en('GET', '/parqueaderos/sorteos', () => [])
        .en('GET', '/parqueaderos/sorteos/compromisos', () => [compromisoParqueadero()])
        .en('GET', '/parqueaderos/asignaciones', () => ({ celdas: [], asignaciones: [] }))
        .en('GET', '/parqueaderos/sorteos/inscritos', () => [])
        .en('GET', '/parqueaderos/pagos-duplicados', () => [pagoDuplicado()]);

      await e.iniciar('/admin/parqueaderos?pestana=sorteo');
      await page.getByRole('heading', { name: 'Compromiso publicado' }).waitFor();
      await expect(page.getByText(HASH)).toBeVisible();
      await expect(page.getByRole('button', { name: 'Realizar sorteo' })).toBeVisible();
      await expect(page.getByRole('button', { name: 'Anular compromiso' })).toBeVisible();
      expect(await desalineados(page), 'compromiso publicado').toEqual([]);

      await page.getByRole('tab', { name: 'Pagos duplicados' }).click();
      await page.getByRole('region', { name: 'Pagos duplicados' }).waitFor();
      await expect(page.getByText('PQ-2026-0001')).toBeVisible();
      expect(await desalineados(page), 'pagos duplicados').toEqual([]);

      await page.getByRole('button', { name: /Cerrar el pago duplicado/ }).click();
      const dialogo = page.getByRole('dialog', { name: 'Cerrar pago duplicado' });
      await dialogo.getByLabel('Motivo').waitFor();
      const desborde = await dialogo.evaluate((d) => d.scrollWidth - d.clientWidth);
      expect(desborde, 'el diálogo de cierre cabe en la pantalla').toBeLessThanOrEqual(1);
    });

    test(`compromiso del sorteo de auditores a ${ancho} px`, async ({ page }) => {
      await page.setViewportSize({ width: ancho, height: 900 });
      const e = new Escenario(page, perfil('Admin', ['ADMIN']));
      e.en('GET', '/auditoria/hallazgos', () => [])
        .en('GET', '/auditoria/inscripciones', () => [])
        .en('GET', '/auditoria/turnos', () => [])
        .en('GET', '/auditoria/compromisos', () => [compromisoAuditoria()]);
      await e.iniciar('/control?pestana=auditores');
      await page.getByRole('heading', { name: 'Compromisos del sorteo' }).waitFor();
      await expect(page.getByText(HASH)).toBeVisible();
      await expect(page.getByRole('button', { name: 'Anular compromiso' })).toBeVisible();
      expect(await desalineados(page)).toEqual([]);
    });

    test(`registro de vehículos solo para quien vive en la unidad a ${ancho} px`, async ({
      page,
    }) => {
      await page.setViewportSize({ width: ancho, height: 900 });
      const conUnidad = (e: Escenario, resideEnUnidad: boolean) =>
        e
          .en('GET', `/unidades/${UNIDAD_ID}`, () => ({
            id: UNIDAD_ID,
            torreBloque: 'Torre 1',
            numero: '101',
            tipo: 'APARTAMENTO',
            coeficiente: '1.0000',
            activa: true,
          }))
          .en('GET', `/unidades/${UNIDAD_ID}/ocupantes`, () => [
            {
              membresiaId: membresia('RESIDENT').id,
              usuarioId: '00000000-0000-4000-8000-000000000301',
              nombreCompleto: 'Pedro Propietario',
              email: 'persona@e2e.local',
              rol: 'RESIDENT',
              tipoResidente: 'PROPIETARIO',
              unidad: 'Torre 1 101',
              activo: true,
              cuentaActiva: true,
              correoSuprimido: false,
              resideEnUnidad,
              hogarDeId: null,
              fechaInicio: fechaEn(-30),
              fechaFin: null,
              veFinanzas: true,
            },
          ])
          .en('GET', '/vehiculos', () => [])
          .en('GET', '/mascotas', () => []);

      await conUnidad(new Escenario(page, perfil('Pedro Propietario', ['RESIDENT'])), true).iniciar(
        `/unidades/${UNIDAD_ID}`,
      );
      await page.getByRole('button', { name: 'Registrar vehículo' }).waitFor();
      expect(await desalineados(page), 'residente que vive en la unidad').toEqual([]);
      await page.unrouteAll({ behavior: 'ignoreErrors' });

      const propietario = perfil('Pedro Propietario', ['RESIDENT']);
      const noReside = {
        ...propietario,
        membresias: [{ ...membresia('RESIDENT'), resideEnUnidad: false }],
      };
      await conUnidad(new Escenario(page, noReside), false).iniciar(`/unidades/${UNIDAD_ID}`);
      await page.getByRole('heading', { name: 'Vehículos' }).waitFor();
      await expect(
        page.getByText('El registro de vehículos es para quien vive en la unidad'),
      ).toBeVisible();
      await expect(page.getByRole('button', { name: 'Registrar vehículo' })).toHaveCount(0);
      expect(await desalineados(page), 'propietario que no vive en la unidad').toEqual([]);
    });
  }
});

/**
 * En la lista de primeros pasos los íconos, los textos y los botones de todos los pasos quedan en
 * las mismas columnas, y la página no se desborda a lo ancho. Devuelve lo que no cuadra.
 */
async function pasosDesalineados(page: Page): Promise<string[]> {
  return page.evaluate(() => {
    const problemas: string[] = [];
    const pasos = Array.from(document.querySelectorAll<HTMLElement>('.tc-paso'));
    const bordes = (selector: string, lado: 'left' | 'right') =>
      pasos
        .map((p) => p.querySelector(selector)?.getBoundingClientRect()[lado])
        .filter((x): x is number => x !== undefined);
    const igual = (nombre: string, valores: number[]) => {
      if (valores.length && Math.max(...valores) - Math.min(...valores) > 1) {
        problemas.push(`${nombre}: ${valores.map((v) => v.toFixed(1)).join(', ')}`);
      }
    };
    igual('íconos', bordes('.tc-paso-icono', 'left'));
    igual('títulos', bordes('.tc-paso-titulo', 'left'));
    const angosto = window.innerWidth < 600;
    igual('botones', bordes('.tc-paso-accion', angosto ? 'left' : 'right'));
    if (angosto) {
      for (const p of pasos) {
        const boton = p.querySelector('.tc-paso-accion')?.getBoundingClientRect();
        const titulo = p.querySelector('.tc-paso-titulo')!.getBoundingClientRect();
        if (boton && Math.abs(boton.left - titulo.left) > 1)
          problemas.push('botón fuera de la columna del texto');
      }
    }
    if (document.documentElement.scrollWidth > window.innerWidth)
      problemas.push('desborde horizontal');
    return problemas;
  });
}

test.describe('Alineación de los primeros pasos', () => {
  const paso = (clave: string, estado: string, cambios: Record<string, unknown> = {}) => ({
    clave,
    estado,
    obligatorio: true,
    responsable: 'TUCASA',
    hechos: null,
    total: null,
    ...cambios,
  });

  for (const ancho of [1280, 375]) {
    test(`primeros pasos de la plataforma a ${ancho} px`, async ({ page }) => {
      await page.setViewportSize({ width: ancho, height: 900 });
      const e = new Escenario(page, { ...perfil('Plataforma', []), superAdmin: true });
      e.en('GET', '/plataforma/primeros-pasos', () => ({
        completos: false,
        pasos: [
          paso('POLITICA_PUBLICADA', 'HECHO'),
          paso('POLITICA_ACEPTADA', 'HECHO'),
          paso('TARIFA_BASE', 'PENDIENTE'),
          paso('DATOS_FACTURACION', 'PENDIENTE'),
          paso('TASA_REFERENCIA', 'PENDIENTE', { obligatorio: false }),
          paso('PRIMER_CONJUNTO', 'HECHO'),
          paso('ADMINISTRADORES', 'EN_CURSO', { hechos: 1, total: 3 }),
        ],
      }));
      await e.iniciar('/plataforma/primeros-pasos');
      await expect(page.getByRole('link', { name: 'Ir a la tarifa' })).toBeVisible();
      expect(await pasosDesalineados(page)).toEqual([]);
    });

    test(`primeros pasos del conjunto en configuración a ${ancho} px`, async ({ page }) => {
      await page.setViewportSize({ width: ancho, height: 900 });
      const e = new Escenario(page, perfil('Admin', ['ADMIN']));
      e.en('GET', '/configuracion', () => ({
        ...configuracionConvivencia(),
        etapa: 'CONFIGURACION_INICIAL',
      })).en('GET', '/configuracion/primeros-pasos', () => ({
        completos: false,
        pasos: [
          paso('UNIDADES', 'HECHO', { responsable: 'ADMINISTRADOR', total: 12 }),
          paso('COEFICIENTES', 'PENDIENTE', { responsable: 'ADMINISTRADOR' }),
          paso('PROPIETARIOS', 'EN_CURSO', { responsable: 'ADMINISTRADOR', hechos: 4, total: 12 }),
          paso('ADMINISTRADOR', 'HECHO'),
          paso('CONSEJO', 'PENDIENTE', { total: 0 }),
          paso('REVISOR_FISCAL', 'PENDIENTE', { obligatorio: false }),
          paso('RECAUDO', 'PENDIENTE', { responsable: 'ADMINISTRADOR', obligatorio: false }),
          paso('OPERACION', 'PENDIENTE', { responsable: 'ADMINISTRADOR' }),
        ],
      }));
      await e.iniciar('/admin/configuracion');
      // Los pasos van en un diálogo: la pantalla abre con los formularios a la vista.
      await expect(page.getByRole('heading', { level: 2, name: 'Datos generales' })).toBeVisible();
      await page.getByRole('button', { name: /^Primeros pasos · 2 de 6/ }).click();
      const dialogo = page.getByRole('dialog', { name: 'Primeros pasos' });
      await expect(dialogo.getByRole('button', { name: 'Ir a coeficientes' })).toBeVisible();
      expect(await pasosDesalineados(page)).toEqual([]);
      const caja = await dialogo.boundingBox();
      expect(caja!.x).toBeGreaterThanOrEqual(0);
      expect(caja!.x + caja!.width).toBeLessThanOrEqual(ancho);
    });
  }

  for (const ancho of [1280, 375]) {
    test(`reservas de externos: panel, página del externo y solicitud a ${ancho} px`, async ({
      page,
    }) => {
      await page.setViewportSize({ width: ancho, height: 900 });
      const fecha = fechaEn(3);
      const ahora = new Date().toISOString();
      const pago = {
        id: '00000000-0000-4000-8000-00000000e101',
        metodo: 'LLAVE_BRE_B' as const,
        monto: 200_000,
        estado: 'EN_REVISION' as const,
        referenciaTransferencia: 'M12345',
        motivoRechazo: null,
        creadoEn: ahora,
      };
      const franja = {
        id: '00000000-0000-4000-8000-00000000e001',
        recurso: 'ZONA' as const,
        recursoId: '00000000-0000-4000-8000-00000000e201',
        recursoNombre: 'Salón social',
        fecha,
        horaInicio: '10:00:00',
        horaFin: '14:00:00',
        dias: null,
        desde: `${fecha}T10:00:00-05:00`,
        hasta: `${fecha}T14:00:00-05:00`,
        asistentes: 20,
        tipoVehiculo: null,
        placa: null,
        valor: 200_000,
        estado: 'PAGO_EN_REVISION' as const,
        pagarAntes: ahora,
        motivo: null,
        creadaEn: ahora,
        pagos: [pago],
      };
      const e = new Escenario(page, perfil('Admin', ['ADMIN']));
      e.en('GET', '/reservas-externas/hoy', () => [
        { ...reservaAdmin(franja), estado: 'CONFIRMADA' },
      ])
        .en('GET', '/reservas-externas', () => [
          reservaAdmin(franja),
          {
            ...reservaAdmin(franja),
            id: '00000000-0000-4000-8000-00000000e002',
            estado: 'SOLICITADA',
            pagos: [],
          },
        ])
        .en('GET', '/publico/reservas-externas/token-de-la-reserva-externa-e2e-0123456789', () => ({
          ...franja,
          estado: 'APROBADA',
          pagos: [],
          conjuntoNombre: 'Conjunto Los Pinos',
          nombre: 'Laura Gómez',
          correo: 'laura@correo.example.com',
          wompi: true,
          llaveBreb: {
            llave: '3001234567',
            tipo: 'CELULAR',
            banco: 'Banco registrado en la prueba',
            titular: 'Conjunto Los Pinos',
            nitTitular: null,
          },
          puedePagar: true,
          puedeCancelar: true,
        }));
      await e.iniciar('/reservas-externas');
      await page.getByRole('button', { name: 'Recibida' }).waitFor();
      expect(await desalineados(page), 'panel de reservas de externos').toEqual([]);
      let desborde = await page.evaluate(
        () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
      );
      expect(desborde).toBeLessThanOrEqual(0);

      await page.goto('/reserva-externa/token-de-la-reserva-externa-e2e-0123456789');
      await page.getByLabel('Referencia de la transferencia').waitFor();
      expect(await desalineados(page), 'página del externo').toEqual([]);
      desborde = await page.evaluate(
        () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
      );
      expect(desborde).toBeLessThanOrEqual(0);

      // Formulario de solicitud en la página pública del conjunto (otra aplicación).
      await page.unrouteAll({ behavior: 'ignoreErrors' });
      const base = '**/api/v1/publico/conjuntos/conjunto-de-prueba';
      await page.route('**/config.json', (r) =>
        r.fulfill({ json: { portalUrl: 'https://portal.pruebas.example.com' } }),
      );
      await page.route(base, (r) =>
        r.fulfill({
          json: {
            nombre: 'Conjunto Los Pinos',
            ciudad: 'Medellín',
            direccion: null,
            descripcion: 'Descripción registrada en la prueba para la página pública.',
            servicios: [],
            correoContacto: null,
            telefonoContacto: null,
            fotos: [],
            vacantes: [],
            licitaciones: [],
            anuncios: [],
          },
        }),
      );
      await page.route(`${base}/reservas-externas`, (r) =>
        r.fulfill({
          json: {
            zonas: [
              {
                id: franja.recursoId,
                nombre: 'Salón social',
                descripcion: null,
                capacidad: 40,
                valor: 200_000,
                horarioApertura: '08:00:00',
                horarioCierre: '22:00:00',
                maxHoras: 4,
                anticipacionDias: 30,
              },
            ],
            celdas: [],
            valorDiaCelda: 0,
            maxDiasCelda: 3,
            wompi: true,
            breb: true,
          },
        }),
      );
      await page.route(/\/reservas-externas\/ocupacion\?/, (r) => r.fulfill({ json: [] }));
      await page.goto(`http://localhost:${PUERTO_LANDING}/c/conjunto-de-prueba/reservas`);
      await page.getByRole('combobox', { name: 'Espacio' }).click();
      await page.getByRole('option', { name: /Salón social/ }).click();
      await page.getByLabel('Personas').waitFor();
      expect(await desalineados(page), 'solicitud de reserva').toEqual([]);
      desborde = await page.evaluate(
        () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
      );
      expect(desborde).toBeLessThanOrEqual(0);
    });
  }
});

/** Reserva de un externo como la ve la administración: la franja con los datos de quien pidió. */
function reservaAdmin<T extends object>(franja: T): T & Record<string, unknown> {
  return {
    ...franja,
    nombre: 'Laura Gómez',
    tipoDocumento: 'CC',
    documento: '1020304050',
    correo: 'laura@correo.example.com',
    telefono: '3109876543',
    observaciones: 'Cumpleaños',
    resueltaEn: null,
    pagadaEn: null,
    canceladaPor: null,
  };
}
