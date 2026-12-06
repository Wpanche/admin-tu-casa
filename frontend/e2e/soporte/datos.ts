import type {
  Comunicado,
  Configuracion,
  DetallePqrs,
  Expediente,
  Pqrs,
  Reserva,
  ZonaComun,
} from '../../src/app/core/api/tipos';
import { UNIDAD_ID, fechaEn } from './escenario';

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
    reembolsadaEn: null,
    reembolsoValor: null,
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
