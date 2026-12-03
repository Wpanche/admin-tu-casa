import { expect, test } from '@playwright/test';
import { createServer, type ServerResponse } from 'node:http';
import type { AddressInfo } from 'node:net';
import type { CeldaMapa, Mapa, Ocupacion } from '../src/app/core/api/tipos';
import { API, Escenario, perfil, UNIDAD_ID } from './soporte/escenario';

/**
 * Criterio 7: el mapa de parqueaderos de portería refleja una asignación o liberación en menos
 * de 3 segundos, sin recargar la página. El servidor avisa por SSE (`GET /eventos`); aquí un
 * servidor HTTP local mantiene ese flujo abierto y emite los avisos cuando la prueba lo pide.
 */
const LIMITE_MS = 3000;
const CELDA_ID = '00000000-0000-4000-8000-000000000a01';

function celda(ocupacion: Ocupacion | null): CeldaMapa {
  return {
    celda: {
      id: CELDA_ID,
      codigo: 'V-01',
      zona: 'Visitantes',
      tipoVehiculo: 'CARRO',
      categoria: 'VISITANTE',
      unidadPrivadaId: null,
      unidadPrivadaEtiqueta: null,
      fueraDeServicio: false,
      motivoFueraServicio: null,
    },
    estado: ocupacion ? 'OCUPADA_VISITANTE' : 'LIBRE',
    asignacion: null,
    ocupacion,
    prestamo: null,
    aviso: null,
    enCurso: null,
  };
}

function mapa(ocupacion: Ocupacion | null): Mapa {
  return {
    reglas: {
      modalidad: 'MIXTO',
      horasMaxVisitante: 4,
      permitePrestamo: false,
      minutosVigenciaAvisoLlegada: 30,
      cobroActivo: false,
    },
    celdas: [celda(ocupacion)],
    ahora: new Date().toISOString(),
  };
}

const OCUPACION: Ocupacion = {
  id: '00000000-0000-4000-8000-000000000a02',
  parqueaderoId: CELDA_ID,
  tipo: 'VISITANTE',
  unidadId: UNIDAD_ID,
  unidadEtiqueta: 'Torre 1 101',
  registroAccesoId: null,
  vehiculoId: null,
  placa: 'ABC123',
  tipoVehiculo: 'CARRO',
  inicio: new Date().toISOString(),
  finPrevisto: null,
  fin: null,
  excedida: false,
};

/** Flujo SSE real (cabeceras enviadas, cuerpo abierto) al que la prueba escribe avisos. */
async function servidorEventos(): Promise<{
  url: string;
  conectado: Promise<void>;
  emitir: (tipo: string) => void;
  cerrar: () => Promise<void>;
}> {
  let flujo: ServerResponse | null = null;
  let avisarConexion: () => void = () => undefined;
  const conectado = new Promise<void>((resolver) => (avisarConexion = resolver));
  const servidor = createServer((_peticion, respuesta) => {
    respuesta.writeHead(200, {
      'Content-Type': 'text/event-stream',
      'Cache-Control': 'no-cache',
      'Access-Control-Allow-Origin': '*',
    });
    respuesta.write(': conectado\n\n');
    flujo = respuesta;
    avisarConexion();
  });
  await new Promise<void>((resolver) => servidor.listen(0, '127.0.0.1', resolver));
  const { port } = servidor.address() as AddressInfo;
  return {
    url: `http://127.0.0.1:${port}/eventos`,
    conectado,
    emitir: (tipo) =>
      flujo?.write(
        `event: ${tipo}\ndata: ${JSON.stringify({ datos: { parqueaderoId: CELDA_ID } })}\n\n`,
      ),
    cerrar: () =>
      new Promise((resolver) => {
        flujo?.end();
        servidor.closeAllConnections();
        servidor.close(() => resolver());
      }),
  };
}

test('el mapa refleja una asignación y una liberación en menos de 3 s sin recargar', async ({
  page,
}) => {
  const sse = await servidorEventos();
  try {
    let estado = mapa(null);
    const e = new Escenario(page, perfil('Gloria Guarda', ['GUARD']))
      .en('GET', '/parqueaderos/mapa', () => estado)
      .en('GET', '/porteria/accesos', () => []);
    const navegaciones: string[] = [];
    page.on('framenavigated', (marco) => {
      if (marco === page.mainFrame()) navegaciones.push(marco.url());
    });
    await e.iniciar('/parqueaderos/mapa');
    // Va después del doble del API para atender primero `/eventos` (si la app ya lo pidió y
    // recibió 404, reintenta al segundo y llega aquí).
    await page.route(`${API}/eventos`, (route) => route.continue({ url: sse.url }));

    const v01 = page.getByRole('button', { name: /^Celda V-01,/ });
    await expect(v01).toHaveAttribute('aria-label', 'Celda V-01, Libre');
    await sse.conectado;
    await page.evaluate(() => ((window as unknown as { sinRecargar: boolean }).sinRecargar = true));
    const cargasIniciales = e.enviadas('GET', '/parqueaderos/mapa').length;
    const navegacionesIniciales = navegaciones.length;

    // Asignación hecha en otra tableta o por el administrador.
    estado = mapa(OCUPACION);
    let inicio = Date.now();
    sse.emitir('PARQUEADEROS');
    await expect(v01).toHaveAttribute(
      'aria-label',
      /^Celda V-01, Visitante, placa ABC123, Torre 1 101/,
      {
        timeout: LIMITE_MS,
      },
    );
    expect(Date.now() - inicio).toBeLessThan(LIMITE_MS);

    // Liberación.
    estado = mapa(null);
    inicio = Date.now();
    sse.emitir('PARQUEADEROS');
    await expect(v01).toHaveAttribute('aria-label', 'Celda V-01, Libre', { timeout: LIMITE_MS });
    expect(Date.now() - inicio).toBeLessThan(LIMITE_MS);

    // Sin recargar: la ventana es la misma, no hubo navegación y solo se volvió a pedir el mapa.
    expect(
      await page.evaluate(() => (window as unknown as { sinRecargar?: boolean }).sinRecargar),
    ).toBe(true);
    expect(navegaciones.length).toBe(navegacionesIniciales);
    expect(e.enviadas('GET', '/parqueaderos/mapa').length).toBe(cargasIniciales + 2);
  } finally {
    await sse.cerrar();
  }
});
