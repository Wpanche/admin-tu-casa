import type {
  Comunicado,
  Configuracion,
  DetallePqrs,
  Devolucion,
  Expediente,
  Ocupante,
  PeriodoResidencia,
  Pqrs,
  Reserva,
  ResidenciaUnidad,
  Unidad,
  ZonaComun,
} from '../../src/app/core/api/tipos';
import { type Escenario, UNIDAD_ID, fechaEn } from './escenario';

/** Datos de prueba con la forma exacta del contrato del API (tipos generados del OpenAPI). */
export const ZONA: ZonaComun = {
  id: '00000000-0000-4000-8000-000000000401',
  nombre: 'Salón social',
  descripcion: 'Entregar limpio.',
  capacidad: 40,
  valorAlquiler: 0,
  requiereAprobacion: false,
  bloquearSiEnMora: true,
  horarioApertura: '08:00:00',
  horarioCierre: '22:00:00',
  maxHoras: 4,
  anticipacionDias: 30,
  activa: true,
  esencial: false,
};

export function reserva(cambios: Partial<Reserva> = {}): Reserva {
  return {
    id: '00000000-0000-4000-8000-000000000501',
    zonaId: ZONA.id,
    zonaNombre: ZONA.nombre,
    unidadId: UNIDAD_ID,
    unidadEtiqueta: 'Torre 1 101',
    solicitanteNombre: 'Ana Residente',
    fecha: fechaEn(3),
    horaInicio: '10:00:00',
    horaFin: '12:00:00',
    asistentes: 10,
    observaciones: null,
    valor: 0,
    estado: 'CONFIRMADA',
    motivo: null,
    creadaEn: new Date().toISOString(),
    pagadaEn: null,
    devolucion: null,
    pagoReportadoEn: null,
    pagoReferencia: null,
    pagoDevueltoMotivo: null,
    ...cambios,
  };
}

/** Devolución de una reserva pagada y cancelada (por defecto, pendiente de pago). */
export function devolucion(cambios: Partial<Devolucion> = {}): Devolucion {
  return {
    estado: 'PENDIENTE',
    valorPagado: 150000,
    porcentaje: 50,
    valor: 75000,
    motivo: 'Cambio de planes',
    horasAnticipacion: '30.00',
    horasMinimasTramo: 24,
    creadaEn: new Date().toISOString(),
    medio: null,
    fechaPago: null,
    referencia: null,
    tieneSoporte: false,
    pagadaEn: null,
    pagadaPorNombre: null,
    ...cambios,
  };
}

export function comunicado(cambios: Partial<Comunicado> = {}): Comunicado {
  return {
    id: '00000000-0000-4000-8000-000000000601',
    titulo: 'Corte de agua',
    contenido: 'El martes no habrá agua.',
    categoria: 'MANTENIMIENTO',
    fijado: false,
    autorNombre: 'Administración',
    adjuntoNombre: null,
    publicadoEn: new Date().toISOString(),
    editadoEn: null,
    ...cambios,
  };
}

export function pqrs(cambios: Partial<Pqrs> = {}): Pqrs {
  const ahora = new Date().toISOString();
  return {
    id: '00000000-0000-4000-8000-000000000701',
    radicado: `PQRS-${new Date().getFullYear()}-0001`,
    unidadId: UNIDAD_ID,
    unidadEtiqueta: 'Torre 1 101',
    creadoPorNombre: 'Ana Residente',
    tipo: 'QUEJA',
    asunto: 'Ruido en la noche',
    descripcion: 'Música alta después de las 10 p. m.',
    tieneEvidencia: false,
    estado: 'ABIERTO',
    creadoEn: ahora,
    actualizadoEn: ahora,
    resueltoEn: null,
    cerradoEn: null,
    ...cambios,
  };
}

export function detallePqrs(
  base: Pqrs,
  mensajes: DetallePqrs['mensajes'] = [],
  puedoResponder = true,
): DetallePqrs {
  return { pqrs: base, mensajes, puedoResponder };
}

export function expediente(
  cambios: Partial<Expediente['proceso']> = {},
  votos: Expediente['votos'] = null,
  puedoVotar = false,
): Expediente {
  const ahora = new Date().toISOString();
  return {
    proceso: {
      id: '00000000-0000-4000-8000-000000000801',
      radicado: `CONV-${new Date().getFullYear()}-0001`,
      unidadId: UNIDAD_ID,
      unidadEtiqueta: 'Torre 1 101',
      conducta: 'Ruido excesivo',
      articulo: 'Art. 20',
      organoDecisor: 'CONSEJO',
      hechos: 'Ruido reiterado reportado por vecinos.',
      origen: 'ADMIN',
      pqrsId: null,
      estado: 'EN_DECISION',
      plazoDescargos: fechaEn(-1),
      plazoRecurso: null,
      ronda: 'DECISION',
      consejerosRequeridos: 3,
      valorMulta: null,
      enFirmeEn: null,
      cobrada: false,
      abiertoEn: ahora,
      actualizadoEn: ahora,
      diasRestriccion: null,
      restriccionDesde: null,
      restriccionHasta: null,
      ...cambios,
    },
    actuaciones: [
      {
        id: '00000000-0000-4000-8000-000000000901',
        tipo: 'APERTURA',
        autorNombre: 'Administración',
        texto: 'Se abre el proceso.',
        tieneAdjunto: false,
        actaDocumentoId: null,
        fecha: ahora,
      },
    ],
    votos,
    puedoVotar,
  };
}

export const CONDUCTA_ID = '00000000-0000-4000-8000-000000000611';
export const ZONA_ESENCIAL_ID = '00000000-0000-4000-8000-000000000612';

/** Configuración en operación con una conducta y una zona (Fase 19). */
export function configuracionConvivencia(): Configuracion {
  return {
    etapa: 'EN_OPERACION',
    sumaCoeficientes: '100.0000',
    coeficientesCompletos: true,
    solicitudOperacion: null,
    secciones: [
      {
        seccion: 'CONVIVENCIA',
        parametros: [
          {
            parametro: 'convivencia.dias_descargos',
            etiqueta: 'Días hábiles para presentar descargos',
            valor: 5,
            pendiente: false,
          },
          {
            parametro: 'convivencia.dias_recurso',
            etiqueta: 'Días hábiles para interponer el recurso',
            valor: 5,
            pendiente: false,
          },
          {
            parametro: `convivencia.conducta.${CONDUCTA_ID}`,
            etiqueta: 'Conducta: Daños en el salón',
            valor: {
              nombre: 'Daños en el salón',
              articulo: 'Art. 40',
              organoDecisor: 'CONSEJO',
              valorMulta: 0,
              activa: true,
              diasRestriccion: 0,
            },
            pendiente: false,
          },
        ],
      },
      {
        seccion: 'ZONAS_COMUNES',
        parametros: [
          {
            parametro: 'zonas.horas_vencimiento_pendiente',
            etiqueta: 'Horas para confirmar una reserva pendiente',
            valor: 48,
            pendiente: false,
          },
          {
            parametro: 'zonas.max_reservas_activas',
            etiqueta: 'Reservas activas por unidad en una misma zona',
            valor: 2,
            pendiente: false,
          },
          {
            parametro: 'zonas.horas_pago_externo',
            etiqueta: 'Horas para que un externo pague una reserva aprobada',
            valor: 24,
            pendiente: false,
          },
          {
            parametro: 'zonas.tramos_devolucion',
            etiqueta: 'Devolución al cancelar una reserva pagada',
            valor: [{ horasMinimas: 0, porcentaje: 100 }],
            pendiente: false,
          },
          {
            parametro: `zonas.zona.${ZONA_ESENCIAL_ID}`,
            etiqueta: 'Zona: Lavandería',
            valor: {
              nombre: 'Lavandería',
              descripcion: null,
              capacidad: 4,
              valorAlquiler: 0,
              requiereAprobacion: false,
              bloquearSiEnMora: true,
              horarioApertura: '08:00',
              horarioCierre: '20:00',
              maxHoras: 2,
              anticipacionDias: 7,
              activa: true,
              esencial: false,
              alquilerExternos: true,
              valorExternos: 50_000,
            },
            pendiente: false,
          },
        ],
      },
      {
        seccion: 'REGLAMENTO',
        parametros: [
          {
            parametro: 'reglamento.minutos_tolerancia_quorum',
            etiqueta: 'Minutos de espera después de la hora convocada antes de declarar sin quórum',
            valor: 0,
            pendiente: false,
          },
          {
            parametro: 'reglamento.sistema_votacion',
            etiqueta: 'Sistema de votación por defecto',
            valor: 'COEFICIENTE',
            pendiente: false,
          },
          {
            parametro: 'reglamento.max_poderes',
            etiqueta: 'Poderes por apoderado por defecto (vacío: sin límite)',
            valor: null,
            pendiente: false,
          },
          {
            parametro: 'reglamento.anios_retencion_poderes',
            etiqueta: 'Años de retención de los poderes escaneados',
            valor: 10,
            pendiente: false,
          },
        ],
      },
    ],
  };
}

/** Propietario de la unidad que dejó de residir por un arriendo que ya terminó. */
export const PROPIETARIO: Ocupante = {
  membresiaId: '00000000-0000-4000-8000-000000000701',
  usuarioId: '00000000-0000-4000-8000-000000000711',
  nombreCompleto: 'Pedro Propietario',
  email: 'pedro@e2e.local',
  rol: 'RESIDENT',
  tipoResidente: 'PROPIETARIO',
  unidad: 'Torre 1 101',
  activo: true,
  cuentaActiva: true,
  correoSuprimido: false,
  resideEnUnidad: false,
  hogarDeId: null,
  fechaInicio: fechaEn(-400),
  fechaFin: null,
  veFinanzas: false,
};

export function periodoResidencia(cambios: Partial<PeriodoResidencia> = {}): PeriodoResidencia {
  return {
    id: '00000000-0000-4000-8000-000000000721',
    membresiaId: PROPIETARIO.membresiaId,
    usuarioId: PROPIETARIO.usuarioId,
    nombreCompleto: PROPIETARIO.nombreCompleto,
    tipoResidente: 'PROPIETARIO',
    reside: false,
    desde: fechaEn(-200),
    hasta: null,
    origen: 'ARRIENDO',
    motivo: null,
    porConfirmar: true,
    ...cambios,
  };
}

/** Ficha de la unidad con un propietario cuya residencia está por confirmar. */
export function fichaConResidencia(e: Escenario): Escenario {
  const unidad: Unidad = {
    id: UNIDAD_ID,
    torreBloque: 'Torre 1',
    numero: '101',
    tipo: 'APARTAMENTO',
    coeficiente: '1.0000',
    activa: true,
  };
  const pendiente = periodoResidencia();
  const residencia: ResidenciaUnidad = {
    residentes: [],
    porConfirmar: [pendiente],
    historial: [
      pendiente,
      periodoResidencia({
        id: '00000000-0000-4000-8000-000000000722',
        reside: true,
        desde: fechaEn(-400),
        hasta: fechaEn(-200),
        origen: 'REGISTRO',
        porConfirmar: false,
      }),
    ],
  };
  return e
    .en('GET', `/unidades/${UNIDAD_ID}`, () => unidad)
    .en('GET', `/unidades/${UNIDAD_ID}/ocupantes`, () => [PROPIETARIO])
    .en('GET', `/unidades/${UNIDAD_ID}/residencia`, () => residencia)
    .en('GET', '/vehiculos', () => [])
    .en('GET', '/mascotas', () => []);
}
