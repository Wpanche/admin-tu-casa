import type { Page, Request, Route } from '@playwright/test';
import type { Membresia, Perfil, Rol } from '../../src/app/core/api/tipos';

/** URL del API que ve la app durante las pruebas; nunca se llama de verdad. */
export const API = 'http://api.e2e.local/api/v1';
const CLIENTE_COGNITO = 'cliente-e2e';
export const REGION_COGNITO = 'us-east-1';

export const CONJUNTO_ID = '00000000-0000-4000-8000-000000000001';
export const UNIDAD_ID = '00000000-0000-4000-8000-000000000101';

export interface Llamada {
  readonly metodo: string;
  readonly ruta: string;
  readonly cuerpo: unknown;
}

/** Respuesta con un código HTTP distinto al habitual (p. ej. un error de negocio). */
export class Respuesta {
  constructor(
    readonly estado: number,
    readonly cuerpo: unknown,
  ) {}
}

/** Error de negocio con el formato `{codigo, mensaje}` del backend. */
export function errorApi(estado: number, codigo: string, mensaje: string): Respuesta {
  return new Respuesta(estado, { codigo, mensaje });
}

type Manejador = (peticion: Request, parametros: URLSearchParams) => unknown;

function base64url(valor: object): string {
  return Buffer.from(JSON.stringify(valor)).toString('base64url');
}

/** JWT sin firma con vencimiento lejano: Amplify solo lo decodifica para saber si hay sesión. */
export function token(usuario: string, uso: 'access' | 'id'): string {
  const ahora = Math.floor(Date.now() / 1000);
  const carga = { sub: usuario, username: usuario, token_use: uso, iat: ahora, exp: ahora + 3600 };
  return `${base64url({ alg: 'none', typ: 'JWT' })}.${base64url(carga)}.e2e`;
}

export function membresia(rol: Rol, indice = 0): Membresia {
  const conUnidad = rol === 'RESIDENT';
  return {
    id: `00000000-0000-4000-8000-0000000002${String(indice).padStart(2, '0')}`,
    conjuntoId: CONJUNTO_ID,
    conjuntoNombre: 'Conjunto de pruebas E2E',
    rol,
    unidadId: conUnidad ? UNIDAD_ID : null,
    unidad: conUnidad ? 'Torre 1 101' : null,
    tipoResidente: conUnidad ? 'PROPIETARIO' : null,
    resideEnUnidad: conUnidad,
    fechaFin: null,
    veFinanzas: conUnidad,
  };
}

export function perfil(nombre: string, roles: Rol[]): Perfil {
  return {
    usuario: {
      id: '00000000-0000-4000-8000-000000000301',
      email: 'persona@e2e.local',
      nombreCompleto: nombre,
      telefono: null,
      documentoIdentidad: null,
    },
    superAdmin: false,
    membresias: roles.map((r, i) => membresia(r, i)),
    politicaDatosAceptada: true,
    politicaDatosPublicada: true,
    mfaRequerido: false,
    conjuntosConPoder: [],
  };
}

/**
 * Doble del API para una prueba: cada ruta `MÉTODO /ruta` responde con lo que la prueba define
 * y queda registrada para verificar lo que la app envió. Una ruta sin definir responde 404.
 */
export class Escenario {
  readonly llamadas: Llamada[] = [];
  private readonly rutas = new Map<string, Manejador>();

  constructor(
    private readonly page: Page,
    usuario: Perfil,
  ) {
    this.en('GET', '/me', () => usuario);
    this.en('GET', '/conjunto', () => ({
      id: CONJUNTO_ID,
      nombre: 'Conjunto de pruebas E2E',
      nit: '900000000',
      direccion: 'Calle 1 # 2-3',
      ciudad: 'Bogotá',
      telefono: null,
      emailAdministracion: null,
      etapa: 'EN_OPERACION',
      activo: true,
      colorPrincipal: null,
      usarColorEnPortal: false,
    }));
    // Avisos en vivo que el residente consulta desde el marco de la app.
    this.en('GET', '/visitas/en-porteria', () => []);
    this.en('GET', '/llamadas/entrantes', () => []);
    // Portería consulta siempre los domicilios esperados.
    this.en('GET', '/domicilios/esperados', () => []);
    // Zonas comunes consulta las restricciones por sanción de convivencia.
    this.en('GET', '/convivencia/restricciones', () => []);
    // y la política de devolución (la de fábrica: todo con cualquier anticipación) y, para la
    // administración, las devoluciones pendientes de pago.
    this.en('GET', '/zonas-comunes/politica-devolucion', () => [
      { horasMinimas: 0, porcentaje: 100 },
    ]);
    this.en('GET', '/reservas/devoluciones', () => []);
    // La campana de la barra superior: sin avisos ni trámites por resolver.
    this.en('GET', '/notificaciones', () => ({ sinLeer: 0, notificaciones: [] }));
    this.en('GET', '/pendientes', () => []);
    // Novedades del conjunto en la pantalla de inicio.
    this.en('GET', '/novedades', () => []);
  }

  /** Define (o reemplaza) la respuesta de una ruta del API. */
  en(metodo: string, ruta: string, manejador: Manejador): this {
    this.rutas.set(`${metodo} ${ruta}`, manejador);
    return this;
  }

  enviadas(metodo: string, ruta: string): Llamada[] {
    return this.llamadas.filter((l) => l.metodo === metodo && l.ruta === ruta);
  }

  async iniciar(ruta: string): Promise<void> {
    const usuario = 'usuario-e2e';
    const prefijo = `CognitoIdentityServiceProvider.${CLIENTE_COGNITO}`;
    const almacen: Record<string, string> = {
      [`${prefijo}.LastAuthUser`]: usuario,
      [`${prefijo}.${usuario}.accessToken`]: token(usuario, 'access'),
      [`${prefijo}.${usuario}.idToken`]: token(usuario, 'id'),
      [`${prefijo}.${usuario}.refreshToken`]: 'refresh-e2e',
      [`${prefijo}.${usuario}.clockDrift`]: '0',
    };
    await this.page.addInitScript((valores) => {
      for (const [clave, valor] of Object.entries(valores)) localStorage.setItem(clave, valor);
    }, almacen);
    await this.iniciarSinSesion(ruta);
  }

  /** Valores que se agregan al `config.json` simulado (p. ej. `paginaPublicaUrl`). */
  configuracion: Record<string, unknown> = {};

  /** Carga la app sin sesión de Cognito (pantallas de ingreso); el API queda igual de simulado. */
  async iniciarSinSesion(ruta: string): Promise<void> {
    await this.page.route('**/config.json', (route) =>
      route.fulfill({
        json: {
          apiUrl: API,
          cognito: {
            region: REGION_COGNITO,
            userPoolId: 'us-east-1_e2e',
            clientId: CLIENTE_COGNITO,
          },
          ...this.configuracion,
        },
      }),
    );
    await this.page.route(`${API}/**`, (route) => this.responder(route));
    await this.page.goto(ruta);
  }

  private async responder(route: Route): Promise<void> {
    const peticion = route.request();
    const url = new URL(peticion.url());
    const ruta = url.pathname.replace(/^\/api\/v1/, '');
    const metodo = peticion.method();
    let cuerpo: unknown = null;
    const tipo = (await peticion.headerValue('content-type')) ?? '';
    if (tipo.includes('application/json')) cuerpo = peticion.postDataJSON();
    else if (tipo.includes('multipart/form-data')) cuerpo = multipart(peticion);
    this.llamadas.push({ metodo, ruta, cuerpo });
    const manejador = this.rutas.get(`${metodo} ${ruta}`);
    if (!manejador) {
      await route.fulfill({
        status: 404,
        json: { codigo: 'SIN_DOBLE', mensaje: `Sin respuesta definida para ${metodo} ${ruta}` },
      });
      return;
    }
    const resultado = manejador(peticion, url.searchParams);
    if (resultado instanceof Respuesta) {
      await route.fulfill({ status: resultado.estado, json: resultado.cuerpo });
    } else {
      await route.fulfill({ status: metodo === 'POST' ? 201 : 200, json: resultado ?? null });
    }
  }
}

/** Campos de texto de un cuerpo multipart (los archivos se reportan por nombre). */
function multipart(peticion: Request): Record<string, string> {
  const datos = peticion.postDataBuffer()?.toString('utf8') ?? '';
  const campos: Record<string, string> = {};
  for (const parte of datos.split(/-{2,}[^\r\n]+\r\n/)) {
    const nombre = /name="([^"]+)"/.exec(parte)?.[1];
    if (!nombre) continue;
    const archivo = /filename="([^"]*)"/.exec(parte)?.[1];
    const valor = parte.split('\r\n\r\n').slice(1).join('\r\n\r\n').replace(/\r\n$/, '');
    campos[nombre] = archivo ?? valor;
  }
  return campos;
}

/** Fecha local `YYYY-MM-DD` desplazada `dias` desde hoy. */
export function fechaEn(dias: number): string {
  const d = new Date();
  d.setDate(d.getDate() + dias);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
}
