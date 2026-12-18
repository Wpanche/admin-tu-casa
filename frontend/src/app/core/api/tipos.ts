import type { components } from './esquema';

/** Tipos de la API, generados desde el OpenAPI del backend (`npm run api:generate`). */
export type Esquema<K extends keyof components['schemas']> = components['schemas'][K];

export type Rol = Esquema<'Rol'>;
export type Perfil = Esquema<'PerfilSalida'>;
export type Membresia = Esquema<'MembresiaSalida'>;
export type Usuario = Esquema<'UsuarioSalida'>;
export type PerfilEntrada = Esquema<'PerfilEntrada'>;
export type Politica = Esquema<'PoliticaSalida'>;
export type PoliticaEntrada = Esquema<'PoliticaEntrada'>;
export type PoliticaVigente = Esquema<'PoliticaVigenteSalida'>;
export type Conjunto = Esquema<'ConjuntoSalida'>;
export type ConjuntoEntrada = Esquema<'ConjuntoEntrada'>;
export type InvitacionAdministrador = Esquema<'InvitacionAdministradorEntrada'>;
export type MembresiaCreada = Esquema<'MembresiaCreadaSalida'>;
export type Miembro = Esquema<'MiembroSalida'>;
export type Unidad = Esquema<'UnidadSalida'>;

/** Error de negocio con el formato `{codigo, mensaje}` que devuelve el backend. */
export class ErrorApi extends Error {
  constructor(
    readonly estado: number,
    readonly codigo: string,
    mensaje: string,
  ) {
    super(mensaje);
  }
}

// Fase 2: configuración, censo, residentes, registros y documentos.
export type Configuracion = Esquema<'ConfiguracionSalida'>;
export type SeccionConfiguracion = Esquema<'SeccionConfiguracion'>;
export type ParametroConfiguracion = Esquema<'ParametroSalida'>;
export type Solicitud = Esquema<'SolicitudSalida'>;
export type EstadoSolicitud = Esquema<'EstadoSolicitud'>;
export type CambioPropuesto = Esquema<'CambioEntrada'>;
export type Voto = Esquema<'Voto'>;
export type TipoUnidad = Esquema<'TipoUnidad'>;
export type UnidadEdicion = Esquema<'UnidadEdicionEntrada'>;
export type Torre = Esquema<'TorreSalida'>;
export type Importacion = Esquema<'ImportacionSalida'>;
export type FilasHoja = Esquema<'FilasHojaSalida'>;
export type ImportacionAplicada = Esquema<'ImportacionAplicadaSalida'>;
export type TipoResidente = Esquema<'TipoResidente'>;
export type Ocupante = Esquema<'OcupanteSalida'>;
export type InvitacionResidente = Esquema<'InvitacionResidenteEntrada'>;
export type TraspasoPropiedad = Esquema<'TraspasoPropiedadEntrada'>;
export type ResidenciaUnidad = Esquema<'ResidenciaUnidadSalida'>;
export type PeriodoResidencia = Esquema<'PeriodoResidenciaSalida'>;
export type OrigenResidencia = Esquema<'OrigenResidencia'>;
export type CambioResidencia = Esquema<'CambioResidenciaEntrada'>;
export type FinArriendo = Esquema<'FinArriendoEntrada'>;
export type InvitacionGuarda = Esquema<'InvitacionGuardaEntrada'>;
export type EstadoCuenta = Esquema<'EstadoCuentaSalida'>;
export type Vehiculo = Esquema<'VehiculoSalida'>;
export type VehiculoEntrada = Esquema<'VehiculoEntrada'>;
export type TipoVehiculo = Esquema<'TipoVehiculo'>;
export type EstadoVehiculo = Esquema<'EstadoVehiculo'>;
export type RequisitoVehiculo = Esquema<'RequisitoVehiculoSalida'>;
export type RequisitoVehiculoEntrada = Esquema<'RequisitoVehiculoEntrada'>;
export type RequisitoVehiculoCambio = Esquema<'RequisitoVehiculoCambio'>;
export type DocumentoVehiculo = Esquema<'DocumentoVehiculoSalida'>;
export type Mascota = Esquema<'MascotaSalida'>;
export type MascotaEntrada = Esquema<'MascotaEntrada'>;
export type Vencimiento = Esquema<'VencimientoSalida'>;
export type Documento = Esquema<'DocumentoSalida'>;
export type CategoriaDocumento = Esquema<'CategoriaDocumento'>;
export type DocumentoEdicion = Esquema<'DocumentoEdicionEntrada'>;
export type Descarga = Esquema<'DescargaSalida'>;
export type ConsejeroEntrada = Esquema<'ConsejeroEntrada'>;
export type RevisorEntrada = Esquema<'RevisorEntrada'>;
export type TipoAdjuntoMascota = 'VACUNAS' | 'POLIZA';

// Fase 3: portería, visitas, correspondencia, minuta, trasteos, llamadas y push.
export type Visita = Esquema<'VisitaSalida'>;
export type VisitaEntrada = Esquema<'VisitaEntrada'>;
export type VisitaPorteria = Esquema<'VisitaPorteriaSalida'>;
export type EstadoVisita = Esquema<'EstadoVisita'>;
export type MetodoValidacion = Esquema<'MetodoValidacion'>;
export type ResultadoCodigo = Esquema<'ResultadoCodigoSalida'>;
export type AprobacionEnPorteria = Esquema<'AprobacionEnPorteriaEntrada'>;
export type IngresoEntrada = Esquema<'IngresoEntrada'>;
export type ProtocoloEntrada = Esquema<'ProtocoloEntrada'>;
export type Acceso = Esquema<'AccesoSalida'>;
export type AccesoManual = Esquema<'AccesoManualEntrada'>;
export type TipoAcceso = Esquema<'TipoAcceso'>;
export type ResultadoBusqueda = Esquema<'ResultadoBusquedaSalida'>;
export type FichaUnidad = Esquema<'FichaUnidadSalida'>;
export type UnidadPorteria = Esquema<'UnidadPorteriaSalida'>;
export type Correspondencia = Esquema<'CorrespondenciaSalida'>;
export type TipoCorrespondencia = Esquema<'TipoCorrespondencia'>;
export type EstadoCorrespondencia = Esquema<'EstadoCorrespondencia'>;
export type Minuta = Esquema<'MinutaSalida'>;
export type CategoriaMinuta = Esquema<'CategoriaMinuta'>;
export type Trasteo = Esquema<'TrasteoSalida'>;
export type TrasteoEntrada = Esquema<'TrasteoEntrada'>;
export type TipoTrasteo = Esquema<'TipoTrasteo'>;
export type EstadoTrasteo = Esquema<'EstadoTrasteo'>;
export type PersonaTrasteo = Esquema<'PersonaTrasteoEsquema'>;
export type Llamada = Esquema<'LlamadaSalida'>;
export type EstadoLlamada = Esquema<'EstadoLlamada'>;
export type ConexionLlamada = Esquema<'ConexionLlamadaSalida'>;
export type SuscripcionPush = Esquema<'SuscripcionPushEntrada'>;
export type CoberturaPush = Esquema<'CoberturaPushSalida'>;

// Fase 4: parqueaderos, cobros, caja y recaudo.
export type CategoriaParqueadero = Esquema<'CategoriaParqueadero'>;
export type ModalidadParqueadero = Esquema<'ModalidadParqueadero'>;
export type Celda = Esquema<'CeldaSalida'>;
export type CeldaMapa = Esquema<'CeldaMapaSalida'>;
export type EstadoCelda = CeldaMapa['estado'];
export type Mapa = Esquema<'MapaSalida'>;
export type ReglasParqueadero = Esquema<'ReglasParqueaderoSalida'>;
export type Asignacion = Esquema<'AsignacionSalida'>;
export type Asignaciones = Esquema<'AsignacionesSalida'>;
export type Ocupacion = Esquema<'OcupacionSalida'>;
export type Prestamo = Esquema<'PrestamoSalida'>;
export type AvisoLlegada = Esquema<'AvisoLlegadaSalida'>;
export type ValorEnCurso = Esquema<'ValorEnCursoSalida'>;
export type MiParqueadero = Esquema<'MiParqueaderoSalida'>;
export type MiCelda = Esquema<'MiCeldaSalida'>;
export type MiVisitante = Esquema<'MiVisitanteSalida'>;
export type Sorteo = Esquema<'SorteoSalida'>;
export type SorteoEntrada = Esquema<'SorteoEntrada'>;
export type InscritoSorteo = Esquema<'InscritoSorteoSalida'>;
export type MotivoFueraSorteo = Esquema<'MotivoFueraSorteo'>;
export type CompromisoSorteo = Esquema<'CompromisoSorteoSalida'>;
export type EstadoCompromisoSorteo = Esquema<'EstadoCompromisoSorteo'>;
export type PagoDuplicado = Esquema<'PagoDuplicadoSalida'>;
export type EstadoPagoDuplicado = Esquema<'EstadoPagoDuplicado'>;
export type CausaPagoDuplicado = Esquema<'CausaPagoDuplicado'>;
export type ResolucionPagoDuplicado = Esquema<'ResolucionPagoDuplicado'>;
export type CierrePagoDuplicado = Esquema<'CierrePagoDuplicadoEntrada'>;
export type ReporteOcupacion = Esquema<'ReporteOcupacionSalida'>;
export type Cobro = Esquema<'CobroSalida'>;
export type EstadoCobro = Esquema<'EstadoCobro'>;
export type Pago = Esquema<'PagoSalida'>;
export type EstadoPago = Esquema<'EstadoPago'>;
export type MetodoPago = Esquema<'MetodoPago'>;
export type MetodoCobroParqueadero = Esquema<'MetodoCobroParqueadero'>;
export type SalidaParqueadero = Esquema<'SalidaParqueaderoSalida'>;
export type EnlacePago = Esquema<'EnlacePagoSalida'>;
export type LlaveConjunto = Esquema<'LlaveConjuntoSalida'>;
export type Comprobante = Esquema<'ComprobanteSalida'>;
export type TurnoCaja = Esquema<'TurnoCajaSalida'>;
export type MiTurno = Esquema<'MiTurnoSalida'>;
export type ResumenRecaudo = Esquema<'ResumenRecaudoSalida'>;

// Fase 5: cartera y recaudo de cuotas.
export type CuentaCobro = Esquema<'CuentaCobroSalida'>;
export type DetalleCuenta = Esquema<'DetalleCuentaSalida'>;
export type EstadoCuentaCartera = Esquema<'EstadoCuentaCarteraSalida'>;
export type EstadoCuentaCobro = Esquema<'EstadoCuentaCobro'>;
export type ResumenFacturacion = Esquema<'ResumenFacturacionSalida'>;
export type VistaPreviaFacturacion = Esquema<'VistaPreviaFacturacionSalida'>;
export type VistaPreviaAnulacionCuenta = Esquema<'VistaPreviaAnulacionCuentaSalida'>;
export type PagoCuota = Esquema<'PagoCuotaSalida'>;
export type EstadoPagoCuota = Esquema<'EstadoPagoCuota'>;
export type CanalPagoCuota = Esquema<'CanalPagoCuota'>;
export type MetodoPagoCuota = Esquema<'MetodoPagoCuota'>;
export type EnlacePagoCuota = Esquema<'EnlacePagoCuotaSalida'>;
export type PagoEnRevision = Esquema<'PagoEnRevisionSalida'>;
export type MovimientoBancario = Esquema<'MovimientoSalida'>;
export type PagoLlaveParqueadero = Esquema<'PagoLlaveParqueaderoSalida'>;
export type ImportacionExtracto = Esquema<'ImportacionExtractoSalida'>;
export type ResultadoImportacion = Esquema<'ResultadoImportacionSalida'>;
export type FormatoExtracto = Esquema<'FormatoExtracto'>;
export type Fondo = Esquema<'FondoSalida'>;
export type MovimientoFondo = Esquema<'MovimientoFondoSalida'>;
export type TipoMovimientoFondo = Esquema<'TipoMovimientoFondo'>;
export type Indicadores = Esquema<'IndicadoresSalida'>;
export type Certificado = Esquema<'CertificadoSalida'>;
export type TipoCertificado = Esquema<'TipoCertificado'>;
export type EstadoCertificado = Esquema<'EstadoCertificado'>;
export type Verificacion = Esquema<'VerificacionSalida'>;
export type DocumentoGenerado = Esquema<'DocumentoGeneradoSalida'>;
export type TipoDocumentoGenerado = Esquema<'TipoDocumentoGenerado'>;
export type TasaReferencia = Esquema<'TasaReferenciaSalida'>;
export type TasaReferenciaEntrada = Esquema<'TasaReferenciaEntrada'>;
export type Aplicacion = Esquema<'AplicacionSalida'>;
export type MediosPagoCuota = Esquema<'MediosPagoCuotaSalida'>;
export type CanalCuotas = Esquema<'CanalCuotas'>;
export type EstadoCorreo = Esquema<'EstadoCorreo'>;

// Fase 6: comunidad (zonas, reservas, comunicados, PQRS) y gestión (convivencia, contratos, mantenimientos).
export type ZonaComun = Esquema<'ZonaComunSalida'>;
export type Reserva = Esquema<'ReservaSalida'>;
export type LlaveBreB = Esquema<'LlaveBreBSalida'>;
/** Lo que la portería ve de una reserva del día: sin valor ni datos del solicitante. */
export type ReservaPorteria = Esquema<'ReservaPorteriaSalida'>;
export type ReservaEntrada = Esquema<'ReservaEntrada'>;
export type EstadoReserva = Esquema<'EstadoReserva'>;
export type Devolucion = Esquema<'DevolucionSalida'>;
export type EstadoDevolucion = Esquema<'EstadoDevolucion'>;
export type TramoDevolucion = Esquema<'TramoDevolucionSalida'>;
export type FranjaOcupada = Esquema<'FranjaOcupadaSalida'>;
export type Comunicado = Esquema<'ComunicadoSalida'>;
export type ComunicadoEntrada = Esquema<'ComunicadoEntrada'>;
export type CategoriaComunicado = Esquema<'CategoriaComunicado'>;
export type Pqrs = Esquema<'PqrsSalida'>;
export type MensajePqrs = Esquema<'MensajePqrsSalida'>;
export type DetallePqrs = Esquema<'DetallePqrsSalida'>;
export type ResumenPqrs = Esquema<'ResumenPqrsSalida'>;
export type TipoPqrs = Esquema<'TipoPqrs'>;
export type EstadoPqrs = Esquema<'EstadoPqrs'>;
export type Conducta = Esquema<'ConductaSalida'>;
export type ProcesoEntrada = Esquema<'ProcesoEntrada'>;
export type Proceso = Esquema<'ProcesoSalida'>;
/** Sanción en firme que impide a la unidad reservar zonas comunes no esenciales. */
export type RestriccionZonas = Esquema<'RestriccionSalida'>;
export type Actuacion = Esquema<'ActuacionSalida'>;
export type VotoSancion = Esquema<'VotoSancionSalida'>;
export type Expediente = Esquema<'ExpedienteSalida'>;
export type EstadoSancion = Esquema<'EstadoSancion'>;
export type OrganoDecisor = Esquema<'OrganoDecisor'>;
export type OrigenSancion = Esquema<'OrigenSancion'>;
export type TipoActuacion = Esquema<'TipoActuacion'>;
export type Proveedor = Esquema<'ProveedorSalida'>;
export type ProveedorEntrada = Esquema<'ProveedorEntrada'>;
export type Contrato = Esquema<'ContratoSalida'>;
export type Poliza = Esquema<'PolizaSalida'>;
export type TipoPoliza = Esquema<'TipoPoliza'>;
export type ActivoMantenimiento = Esquema<'ActivoSalida'>;
export type ActivoEntrada = Esquema<'ActivoEntrada'>;
export type PlanMantenimiento = Esquema<'PlanSalida'>;
export type PlanEntrada = Esquema<'PlanEntrada'>;
export type Ejecucion = Esquema<'EjecucionSalida'>;
export type Tablero = Esquema<'TableroSalida'>;
export type Bandeja = Esquema<'BandejaSalida'>;
export type Notificacion = Esquema<'NotificacionSalida'>;
export type Pendiente = Esquema<'PendienteSalida'>;
export type Novedad = Esquema<'NovedadSalida'>;
export type TipoNovedad = Esquema<'TipoNovedad'>;

// Fase 7: egresos, control, propietarios auditores, contabilidad e informes de transparencia.
export type Egreso = Esquema<'EgresoSalida'>;
export type DetalleEgreso = Esquema<'DetalleEgresoSalida'>;
export type EstadoEgreso = Esquema<'EstadoEgreso'>;
export type MedioPagoEgreso = Esquema<'MedioPagoEgreso'>;
export type DecisionVoto = Esquema<'DecisionVoto'>;
export type CategoriaEgreso = Esquema<'CategoriaEgresoSalida'>;
export type AlertaControl = Esquema<'AlertaSalida'>;
export type TipoAlertaControl = Esquema<'TipoAlertaControl'>;
export type Inscripcion = Esquema<'InscripcionSalida'>;
export type TurnoAuditoria = Esquema<'TurnoSalida'>;
export type CompromisoAuditoria = Esquema<'CompromisoAuditoriaSalida'>;
export type EstadoTurnoAuditoria = Esquema<'EstadoTurnoAuditoria'>;
export type Hallazgo = Esquema<'HallazgoSalida'>;
export type DetalleHallazgo = Esquema<'DetalleHallazgoSalida'>;
export type HallazgoEntrada = Esquema<'HallazgoEntrada'>;
export type SeveridadHallazgo = Esquema<'SeveridadHallazgo'>;
export type EstadoHallazgo = Esquema<'EstadoHallazgo'>;
export type TipoEvidencia = Esquema<'TipoEvidencia'>;
export type AccesoSensible = Esquema<'AccesoSensibleSalida'>;
export type ElementoCatalogo = Esquema<'ElementoCatalogoSalida'>;
export type OrigenMapeo = Esquema<'OrigenMapeo'>;
export type Exportacion = Esquema<'ExportacionSalida'>;
export type ExportacionGenerada = Esquema<'ExportacionGeneradaSalida'>;
export type FormatoContable = Esquema<'FormatoContable'>;
export type FacturaElectronica = Esquema<'FacturaSalida'>;
export type EstadoFactura = Esquema<'EstadoFactura'>;
export type EstadoNotaCredito = Esquema<'EstadoNotaCredito'>;
export type AdquirienteEntrada = Esquema<'AdquirienteEntrada'>;
export type TipoAdquiriente = Esquema<'TipoAdquiriente'>;
export type TipoDocumentoAdquiriente = Esquema<'TipoDocumentoAdquiriente'>;
export type MedioPagoFactura = Esquema<'MedioPagoFactura'>;
export type Informe = Esquema<'InformeSalida'>;
export type DetalleInforme = Esquema<'DetalleInformeSalida'>;
export type TipoInforme = Esquema<'TipoInforme'>;

// Fase 8: plataforma SaaS (tarifa base, suscripciones, facturas y métricas).
export type Tarifa = Esquema<'TarifaSalida'>;
export type TarifaEntrada = Esquema<'TarifaEntrada'>;
export type Tramo = Esquema<'TramoEsquema'>;
export type DatosFacturacion = Esquema<'DatosFacturacionEsquema'>;
export type PresenciaComercial = Esquema<'PresenciaComercialEsquema'>;
export type RetencionPlataforma = Esquema<'RetencionPlataformaSalida'>;
export type RetencionPlataformaEntrada = Esquema<'RetencionPlataformaEntrada'>;
export type ParametrosSuscripcion = Esquema<'ParametrosSuscripcionEsquema'>;
export type Suscripcion = Esquema<'SuscripcionSalida'>;
export type SuscripcionEntrada = Esquema<'SuscripcionEntrada'>;
export type DetalleSuscripcion = Esquema<'DetalleSuscripcionSalida'>;
export type EstadoSuscripcion = Esquema<'EstadoSuscripcion'>;
export type Periodicidad = Esquema<'Periodicidad'>;
export type TipoCondicion = Esquema<'TipoCondicion'>;
export type CondicionNegociada = Esquema<'CondicionSalida'>;
export type CondicionEntrada = Esquema<'CondicionEntrada'>;
export type FacturaSuscripcion = Esquema<'FacturaSuscripcionSalida'>;
export type EstadoFacturaSuscripcion = Esquema<'EstadoFacturaSuscripcion'>;
export type DetalleFacturaSuscripcion = Esquema<'DetalleFacturaSalida'>;
export type PagoSuscripcionEntrada = Esquema<'PagoEntrada'>;
export type MetodoPagoSuscripcion = Esquema<'MetodoPagoSuscripcion'>;
export type MetricasPlataforma = Esquema<'MetricasSalida'>;
export type SuscripcionConjunto = Esquema<'SuscripcionConjuntoSalida'>;

// Fase 9: revisión de fraude con IA (habilitación, revisiones y señales de riesgo).
export type EstadoIA = Esquema<'EstadoIASalida'>;
export type HabilitacionIA = Esquema<'HabilitacionIASalida'>;
export type HabilitacionIAEntrada = Esquema<'HabilitacionIAEntrada'>;
export type ParametrosRevision = Esquema<'ParametrosRevisionEsquema-Output'>;
export type FrecuenciaRevision = Esquema<'FrecuenciaRevision'>;
export type RevisionIA = Esquema<'RevisionIASalida'>;
export type EstadoRevisionIA = Esquema<'EstadoRevisionIA'>;
export type SenalRiesgo = Esquema<'SenalSalida'>;
export type EstadoSenal = Esquema<'EstadoSenal'>;
export type TipoSenal = Esquema<'TipoSenal'>;
export type OrigenSenal = Esquema<'OrigenSenal'>;
export type SeveridadSenal = Esquema<'SeveridadSenal'>;
export type ConversionSenalEntrada = Esquema<'ConversionSenalEntrada'>;

// Fase 16: vigilancia antifraude como complemento oculto (bitácora, consumo y disponibilidad).
export type AccionVigilancia = Esquema<'AccionVigilancia'>;
export type EntradaBitacoraVigilancia = Esquema<'EntradaBitacoraSalida'>;
export type ConsumoMensualIA = Esquema<'ConsumoMensualSalida'>;
export type DisponibilidadSenales = Esquema<'DisponibilidadSenalesSalida'>;

// Fase 13: presupuesto anual aprobado por la asamblea y su ejecución.
export type Presupuesto = Esquema<'PresupuestoSalida'>;
export type ProyectoPresupuesto = Esquema<'ProyectoSalida'>;
export type VersionPresupuesto = Esquema<'VersionSalida'>;
export type IngresoPresupuesto = Esquema<'IngresoPresupuestoEntrada'>;
export type SimulacionCuotas = Esquema<'SimulacionSalida'>;
export type CuotaUnidad = Esquema<'CuotaUnidadSalida'>;
export type EjecucionPresupuestal = Esquema<'EjecucionPresupuestoSalida'>;
export type LineaEjecucion = Esquema<'LineaEjecucionSalida'>;
export type EstadoRubro = Esquema<'EstadoRubro'>;

// Fase 14: radicación de facturas electrónicas y cuentas de cobro de proveedores.
export type Radicado = Esquema<'RadicadoSalida'>;
export type EstadoRadicado = Esquema<'EstadoRadicado'>;
export type TipoDocumentoProveedor = Esquema<'TipoDocumentoProveedor'>;
export type OrigenRadicado = Esquema<'OrigenRadicado'>;
export type EgresoDesdeRadicado = Esquema<'EgresoDesdeRadicadoEntrada'>;
export type RadicadoConEgreso = Esquema<'RadicadoConEgresoSalida'>;
export type EnlaceRadicacion = Esquema<'EnlaceRadicacionSalida'>;
export type EnlaceRadicacionEntrada = Esquema<'EnlaceRadicacionEntrada'>;
export type EnlaceCreado = Esquema<'EnlaceCreadoSalida'>;
export type PortalProveedor = Esquema<'PortalProveedorSalida'>;
export type RadicadoProveedor = Esquema<'RadicadoProveedorSalida'>;
export type EstadoParaProveedor = Esquema<'EstadoParaProveedor'>;

// Fase 15: asambleas de copropietarios.
export type Asamblea = Esquema<'AsambleaSalida'>;
export type DetalleAsamblea = Esquema<'DetalleAsambleaSalida'>;
export type ConvocatoriaAsamblea = Esquema<'ConvocatoriaEntrada'>;
export type TipoAsamblea = Esquema<'TipoAsamblea'>;
export type ModalidadAsamblea = Esquema<'ModalidadAsamblea'>;
export type EstadoAsamblea = Esquema<'EstadoAsamblea'>;
export type SistemaVotacion = Esquema<'SistemaVotacion'>;
export type MayoriaVotacion = Esquema<'MayoriaVotacion'>;
export type EstadoVotacion = Esquema<'EstadoVotacion'>;
export type Representacion = Esquema<'Representacion'>;
export type OrigenAsistencia = Esquema<'OrigenAsistencia'>;
export type RetiroAsistencia = Esquema<'RetiroAsistencia'>;
export type QuorumAsamblea = Esquema<'QuorumSalida'>;
export type PoderAsamblea = Esquema<'PoderSalida'>;
export type PoderEntrada = Esquema<'PoderEntrada'>;
export type AsistenciaAsamblea = Esquema<'AsistenciaSalida'>;
export type MiUnidadAsamblea = Esquema<'MiUnidadSalida'>;
export type VotacionAsamblea = Esquema<'VotacionSalida'>;
export type PostulacionConsejo = Esquema<'PostulacionSalida'>;
export type VotacionEntrada = Esquema<'VotacionEntrada'>;
export type VotoAsamblea = Esquema<'VotoSalida'>;
export type ReglamentoAsambleas = Esquema<'ReglamentoSalida'>;
export type EstadoEscaneoPoder = Esquema<'EstadoEscaneoPoder'>;

// Fase 17: comercio vecinal (tiendas cercanas, pautas y emprendimientos).
export type CategoriaComercio = Esquema<'CategoriaSalida'>;
export type CategoriaComercioEntrada = Esquema<'CategoriaEntrada'>;
export type ContactoComercio = Esquema<'ContactoEsquema'>;
export type UbicacionConjunto = Esquema<'UbicacionConjuntoSalida'>;
export type UbicacionEntrada = Esquema<'UbicacionEntrada'>;
export type Tienda = Esquema<'TiendaSalida'>;
export type TiendaEntrada = Esquema<'TiendaEntrada'>;
export type TipoDocumentoTienda = Esquema<'TipoDocumentoTienda'>;
export type EstadoTienda = Esquema<'EstadoTienda'>;
export type PlanPublicidad = Esquema<'PlanPublicidadSalida'>;
export type PlanPublicidadEntrada = Esquema<'PlanPublicidadEntrada'>;
export type Pauta = Esquema<'PautaSalida'>;
export type PautaEntrada = Esquema<'PautaEntrada'>;
export type EstadoPauta = Esquema<'EstadoPauta'>;
export type EstadisticaPauta = Esquema<'EstadisticaSalida'>;
export type ReportePublicacion = Esquema<'ReporteSalida'>;
export type EstadoReporte = Esquema<'EstadoReporte'>;
export type TipoPublicacion = Esquema<'TipoPublicacion'>;
export type DisponibilidadComercio = Esquema<'DisponibilidadComercioSalida'>;
export type TiendaCercana = Esquema<'TiendaCercanaSalida'>;
export type TiendaEnConjunto = Esquema<'TiendaEnConjuntoSalida'>;
export type Emprendimiento = Esquema<'EmprendimientoSalida'>;
export type EstadoEmprendimiento = Esquema<'EstadoEmprendimiento'>;
export type OrigenEmprendimiento = Esquema<'OrigenEmprendimiento'>;

// Fase 18: integración abierta de domicilios.
export type AppDomicilios = Esquema<'AppDomiciliosSalida'>;
export type AppDomiciliosEntrada = Esquema<'AppDomiciliosEntrada'>;
export type AppConSecreto = Esquema<'AppConSecretoSalida'>;
export type EventoDomicilios = Esquema<'EventoDomiciliosSalida'>;
export type AppEnConjunto = Esquema<'AppEnConjuntoSalida'>;
export type VinculacionDomicilios = Esquema<'VinculacionSalida'>;
export type CodigoVinculacion = Esquema<'CodigoVinculacionSalida'>;
export type DomicilioEsperado = Esquema<'DomicilioSalida'>;
export type EsperaDomicilio = Esquema<'EsperaEntrada'>;
export type IngresoDomicilio = Esquema<'IngresoDomicilioEntrada'>;
export type EstadoDomicilio = Esquema<'EstadoDomicilio'>;
export type OrigenDomicilio = Esquema<'OrigenDomicilio'>;
export type EstadoAppDomicilios = Esquema<'EstadoAppDomicilios'>;
export type EstadoEventoDomicilios = Esquema<'EstadoEventoDomicilios'>;
export type DireccionEventoDomicilios = Esquema<'DireccionEvento'>;

// «Mis datos»: derechos de los titulares (Ley 1581 de 2012).
export type MisDatos = Esquema<'MisDatosSalida'>;
export type AmbitoTitular = Esquema<'AmbitoTitularSalida'>;
export type CopiaDatos = Esquema<'CopiaDatosSalida'>;
export type EstadoCopiaDatos = Esquema<'EstadoExportacion'>;
export type SolicitudTitular = Esquema<'SolicitudTitularSalida'>;
export type SolicitudTitularEntrada = Esquema<'SolicitudTitularEntrada'>;
export type TipoSolicitudTitular = Esquema<'TipoSolicitudTitular'>;
export type EstadoSolicitudTitular = Esquema<'EstadoSolicitudTitular'>;
export type DetalleSolicitudTitular = Esquema<'DetalleSolicitudTitularSalida'>;
export type RespuestaSolicitudTitular = Esquema<'RespuestaSolicitudEntrada'>;
export type PrimerosPasos = Esquema<'PrimerosPasosSalida'>;
export type Paso = Esquema<'PrimerPasoSalida'>;
export type Vitrina = Esquema<'VitrinaSalida'>;
export type VitrinaEntrada = Esquema<'VitrinaEntrada'>;
export type Vacante = Esquema<'VacanteSalida'>;
export type VacanteEntrada = Esquema<'VacanteEntrada'>;
export type TipoContrato = Esquema<'TipoContrato'>;

// Licitaciones y registro público de proveedores.
export type RegistroProveedor = Esquema<'RegistroSalida'>;
export type EstadoRegistro = Esquema<'EstadoRegistro'>;
export type Licitacion = Esquema<'LicitacionSalida'>;
export type ResumenLicitacion = Esquema<'ResumenLicitacionSalida'>;
export type DetalleLicitacion = Esquema<'DetalleLicitacionSalida'>;
export type LicitacionEntrada = Esquema<'LicitacionEntrada'>;
export type EstadoLicitacion = Esquema<'EstadoLicitacion'>;
export type PropuestaLicitacion = Esquema<'PropuestaSalida'>;
export type PortalPropuesta = Esquema<'PortalPropuestaSalida'>;

// Unidades en arriendo y en venta.
export type Anuncio = Esquema<'AnuncioSalida'>;
export type MisAnuncios = Esquema<'MisAnunciosSalida'>;
export type UnidadPropia = Esquema<'UnidadPropiaSalida'>;
export type AnuncioDatos = Esquema<'AnuncioDatosEntrada'>;
export type NuevoAnuncio = Esquema<'NuevoAnuncioEntrada'>;
export type TipoAnuncio = Esquema<'TipoAnuncio'>;
export type EstadoAnuncio = Esquema<'EstadoAnuncio'>;

// -- reservas de externos (README, 6.31) -------------------------------------------------
export type ReservaExterna = Esquema<'ReservaExternaSalida'>;
export type ReservaExternaPublica = Esquema<'ReservaExternaPublicaSalida'>;
export type PagoExterno = Esquema<'PagoExternoSalida'>;
export type EnlacePagoExterno = Esquema<'EnlacePagoExternoSalida'>;
export type EstadoReservaExterna = Esquema<'EstadoReservaExterna'>;
export type EstadoPagoExterno = Esquema<'EstadoPagoExterno'>;
export type RecursoExterno = Esquema<'RecursoExterno'>;

export type VistaConsejo = Esquema<'ConsejoSalida'>;
export type CambioConsejo = Esquema<'CambioConsejoSalida'>;
export type PersonaCambioConsejo = Esquema<'PersonaCambioSalida'>;
export type EleccionConsejo = Esquema<'EleccionConsejoSalida'>;
export type Consejero = Esquema<'ConsejeroSalida'>;
export type VotoCambioConsejo = Esquema<'VotoCambioConsejo'>;
export type EstadoCambioConsejo = Esquema<'EstadoCambioConsejo'>;
