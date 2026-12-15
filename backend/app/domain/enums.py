from enum import StrEnum


class Rol(StrEnum):
    ADMIN = "ADMIN"
    CONSEJO = "CONSEJO"
    AUDITOR = "AUDITOR"
    REVISOR_FISCAL = "REVISOR_FISCAL"
    GUARD = "GUARD"
    RESIDENT = "RESIDENT"


# Roles cuyas cuentas solo gestiona la plataforma o el consejo, nunca el ADMIN.
ROLES_DE_CONTROL = frozenset({Rol.ADMIN, Rol.CONSEJO, Rol.AUDITOR, Rol.REVISOR_FISCAL})

# Roles que el ADMIN gestiona como operación diaria.
ROLES_OPERATIVOS = frozenset({Rol.GUARD, Rol.RESIDENT})

# Roles que exigen MFA para operar.
ROLES_CON_MFA = frozenset({Rol.ADMIN})

# Roles que quedan en solo lectura cuando la suscripción del conjunto está suspendida.
ROLES_ADMINISTRACION = frozenset({Rol.ADMIN})


class TipoResidente(StrEnum):
    PROPIETARIO = "PROPIETARIO"
    ARRENDATARIO = "ARRENDATARIO"
    FAMILIAR = "FAMILIAR"


class OrigenResidencia(StrEnum):
    """Por qué empezó un periodo del historial de residencia."""

    REGISTRO = "REGISTRO"
    ADMIN = "ADMIN"
    ARRIENDO = "ARRIENDO"
    HOGAR = "HOGAR"


class EtapaConjunto(StrEnum):
    CONFIGURACION_INICIAL = "CONFIGURACION_INICIAL"
    EN_OPERACION = "EN_OPERACION"


class TipoUnidad(StrEnum):
    APARTAMENTO = "APARTAMENTO"
    CASA = "CASA"
    LOCAL = "LOCAL"
    PARQUEADERO = "PARQUEADERO"


GRUPO_SUPER_ADMIN = "super-admin"


class CategoriaDocumento(StrEnum):
    REGLAMENTO_PH = "REGLAMENTO_PH"
    MANUAL_CONVIVENCIA = "MANUAL_CONVIVENCIA"
    ACTA_ASAMBLEA = "ACTA_ASAMBLEA"
    ESTADOS_FINANCIEROS = "ESTADOS_FINANCIEROS"


class TipoVehiculo(StrEnum):
    CARRO = "CARRO"
    MOTO = "MOTO"
    BICICLETA = "BICICLETA"


class EstadoVehiculo(StrEnum):
    """Revisión de la administración: solo los aprobados entran al sorteo de parqueaderos."""

    PENDIENTE = "PENDIENTE"
    APROBADO = "APROBADO"
    RECHAZADO = "RECHAZADO"


class MotivoFueraSorteo(StrEnum):
    """Por qué un vehículo inscrito no entra al sorteo de parqueaderos (README, 6.33)."""

    SUPERA_CUPO = "SUPERA_CUPO"
    POR_REVISAR = "POR_REVISAR"
    RECHAZADO = "RECHAZADO"
    DOCUMENTOS_INCOMPLETOS = "DOCUMENTOS_INCOMPLETOS"
    SALDO_VENCIDO = "SALDO_VENCIDO"


class SeccionConfiguracion(StrEnum):
    GENERAL = "GENERAL"
    COEFICIENTES = "COEFICIENTES"
    ADMINISTRADORES = "ADMINISTRADORES"
    PORTERIA = "PORTERIA"
    PARQUEADEROS = "PARQUEADEROS"
    RECAUDO = "RECAUDO"
    CARTERA = "CARTERA"
    ZONAS_COMUNES = "ZONAS_COMUNES"
    CONVIVENCIA = "CONVIVENCIA"
    EGRESOS = "EGRESOS"
    AUDITORIA = "AUDITORIA"
    CONTABILIDAD = "CONTABILIDAD"
    COMERCIO = "COMERCIO"
    DOMICILIOS = "DOMICILIOS"
    REGLAMENTO = "REGLAMENTO"
    RETENCION = "RETENCION"


class TipoSolicitud(StrEnum):
    # Cambio aplicado sin aprobación durante la configuración inicial.
    DIRECTO = "DIRECTO"
    # Cambio que espera la aprobación unánime del consejo.
    APROBACION = "APROBACION"
    # Aprobación de la configuración inicial completa para pasar a operación.
    CONFIGURACION_INICIAL = "CONFIGURACION_INICIAL"


class EstadoSolicitud(StrEnum):
    PENDIENTE = "PENDIENTE"
    APROBADA = "APROBADA"
    RECHAZADA = "RECHAZADA"
    CANCELADA = "CANCELADA"
    VENCIDA = "VENCIDA"


class Voto(StrEnum):
    APROBADA = "APROBADA"
    RECHAZADA = "RECHAZADA"


class EstadoCorreo(StrEnum):
    EN_COLA = "EN_COLA"
    # Tomado por un despachador, que lo está enviando fuera de la transacción.
    ENVIANDO = "ENVIANDO"
    ENVIADO = "ENVIADO"
    ENTREGADO = "ENTREGADO"
    REBOTADO = "REBOTADO"
    QUEJA = "QUEJA"
    FALLIDO = "FALLIDO"
    # El destinatario está en la lista de supresión (rebote permanente o queja): no se envía.
    SUPRIMIDO = "SUPRIMIDO"
    # El conjunto quedó inactivo con el correo en cola: nunca se enviará.
    DESCARTADO = "DESCARTADO"


class MotivoSupresion(StrEnum):
    REBOTE = "REBOTE"
    QUEJA = "QUEJA"


class OrigenVisita(StrEnum):
    PREVIA = "PREVIA"
    EN_PORTERIA = "EN_PORTERIA"


class EstadoVisita(StrEnum):
    ESPERANDO_RESIDENTE = "ESPERANDO_RESIDENTE"
    PENDIENTE = "PENDIENTE"
    USADO = "USADO"
    RECHAZADO = "RECHAZADO"
    EXPIRADO = "EXPIRADO"
    CANCELADO = "CANCELADO"


class TipoAcceso(StrEnum):
    VISITANTE = "VISITANTE"
    DOMICILIO = "DOMICILIO"
    PROVEEDOR = "PROVEEDOR"


class TipoIntentoPorteria(StrEnum):
    """Búsqueda de portería sin resultado que cuenta para el límite de intentos del guarda."""

    CODIGO = "CODIGO"
    DOCUMENTO = "DOCUMENTO"


class MetodoValidacion(StrEnum):
    QR = "QR"
    CODIGO_CORTO = "CODIGO_CORTO"
    DOCUMENTO = "DOCUMENTO"
    BUSQUEDA_UNIDAD = "BUSQUEDA_UNIDAD"
    APROBACION_RESIDENTE = "APROBACION_RESIDENTE"
    PROTOCOLO_CONJUNTO = "PROTOCOLO_CONJUNTO"
    # Domicilio anunciado por una app integrada o por el residente (Fase 18).
    DOMICILIO_ESPERADO = "DOMICILIO_ESPERADO"


class TipoCorrespondencia(StrEnum):
    PAQUETE = "PAQUETE"
    SOBRE = "SOBRE"
    DOMICILIO = "DOMICILIO"
    RECIBO_PUBLICO = "RECIBO_PUBLICO"


class EstadoCorrespondencia(StrEnum):
    EN_PORTERIA = "EN_PORTERIA"
    ENTREGADO = "ENTREGADO"


class CategoriaMinuta(StrEnum):
    NOVEDAD = "NOVEDAD"
    RONDA = "RONDA"
    INCIDENTE = "INCIDENTE"
    ENTREGA_TURNO = "ENTREGA_TURNO"


class TipoTrasteo(StrEnum):
    ENTRADA = "ENTRADA"
    SALIDA = "SALIDA"


class EstadoTrasteo(StrEnum):
    SOLICITADO = "SOLICITADO"
    APROBADO = "APROBADO"
    RECHAZADO = "RECHAZADO"
    EN_CURSO = "EN_CURSO"
    TERMINADO = "TERMINADO"
    CANCELADO = "CANCELADO"


class EstadoLlamada(StrEnum):
    TIMBRANDO = "TIMBRANDO"
    CONTESTADA = "CONTESTADA"
    NO_CONTESTADA = "NO_CONTESTADA"
    RECHAZADA = "RECHAZADA"
    TERMINADA = "TERMINADA"


class ModalidadParqueadero(StrEnum):
    PRIVADO = "PRIVADO"
    COMUNAL = "COMUNAL"
    MIXTO = "MIXTO"
    SIN_PARQUEADERO = "SIN_PARQUEADERO"


class CategoriaParqueadero(StrEnum):
    PRIVADO = "PRIVADO"
    COMUNAL = "COMUNAL"
    VISITANTE = "VISITANTE"
    MOVILIDAD_REDUCIDA = "MOVILIDAD_REDUCIDA"


# Categorías de celda que admite cada modalidad.
CATEGORIAS_POR_MODALIDAD: dict[ModalidadParqueadero, frozenset[CategoriaParqueadero]] = {
    ModalidadParqueadero.PRIVADO: frozenset(
        {
            CategoriaParqueadero.PRIVADO,
            CategoriaParqueadero.VISITANTE,
            CategoriaParqueadero.MOVILIDAD_REDUCIDA,
        }
    ),
    ModalidadParqueadero.COMUNAL: frozenset(
        {
            CategoriaParqueadero.COMUNAL,
            CategoriaParqueadero.VISITANTE,
            CategoriaParqueadero.MOVILIDAD_REDUCIDA,
        }
    ),
    ModalidadParqueadero.MIXTO: frozenset(CategoriaParqueadero),
    ModalidadParqueadero.SIN_PARQUEADERO: frozenset(),
}

# Celdas que se asignan a viviendas; las demás son para visitantes.
CATEGORIAS_ASIGNABLES = frozenset({CategoriaParqueadero.PRIVADO, CategoriaParqueadero.COMUNAL})


class EstadoCelda(StrEnum):
    LIBRE = "LIBRE"
    # Celda asignada a una vivienda, vacía y sin ofrecer en préstamo, o reservada por un
    # externo durante su franja (README, 6.31).
    RESERVADA = "RESERVADA"
    OCUPADA_RESIDENTE = "OCUPADA_RESIDENTE"
    OCUPADA_VISITANTE = "OCUPADA_VISITANTE"
    PRESTADA = "PRESTADA"
    RESIDENTE_EN_CAMINO = "RESIDENTE_EN_CAMINO"
    TIEMPO_EXCEDIDO = "TIEMPO_EXCEDIDO"
    FUERA_DE_SERVICIO = "FUERA_DE_SERVICIO"


class OrigenAsignacion(StrEnum):
    PROPIEDAD = "PROPIEDAD"
    ASIGNACION_ADMIN = "ASIGNACION_ADMIN"
    SORTEO = "SORTEO"


class EstadoPrestamo(StrEnum):
    ACTIVA = "ACTIVA"
    FINALIZADA = "FINALIZADA"
    CANCELADA = "CANCELADA"


class TipoOcupacion(StrEnum):
    RESIDENTE = "RESIDENTE"
    VISITANTE = "VISITANTE"


class EstadoAvisoLlegada(StrEnum):
    ACTIVO = "ACTIVO"
    CELDA_LIBERADA = "CELDA_LIBERADA"
    CUMPLIDO = "CUMPLIDO"
    CANCELADO = "CANCELADO"
    VENCIDO = "VENCIDO"


class ModoInicioCobro(StrEnum):
    DESDE_FIN_TIEMPO_GRATIS = "DESDE_FIN_TIEMPO_GRATIS"
    DESDE_INGRESO = "DESDE_INGRESO"


class UnidadCobro(StrEnum):
    HORA_O_FRACCION = "HORA_O_FRACCION"
    FRACCION_MINUTOS = "FRACCION_MINUTOS"
    MINUTO = "MINUTO"


class MetodoCobroParqueadero(StrEnum):
    """Métodos que el conjunto habilita para cobrar el parqueadero."""

    EFECTIVO = "EFECTIVO"
    WOMPI = "WOMPI"
    LLAVE_BRE_B = "LLAVE_BRE_B"
    CARGO_A_UNIDAD = "CARGO_A_UNIDAD"


class EstadoCobro(StrEnum):
    PENDIENTE = "PENDIENTE"
    PAGADO = "PAGADO"
    EXONERADO = "EXONERADO"
    CARGADO_A_UNIDAD = "CARGADO_A_UNIDAD"


class MetodoPago(StrEnum):
    EFECTIVO = "EFECTIVO"
    WOMPI_NEQUI = "WOMPI_NEQUI"
    WOMPI_OTRO = "WOMPI_OTRO"
    LLAVE_BRE_B = "LLAVE_BRE_B"


class EstadoPago(StrEnum):
    PENDIENTE = "PENDIENTE"
    APROBADO = "APROBADO"
    POR_CONCILIAR = "POR_CONCILIAR"
    RECHAZADO = "RECHAZADO"
    ANULADO = "ANULADO"


# Pagos que cuentan como recibidos para saldar un cobro.
PAGOS_EFECTIVOS = frozenset({EstadoPago.APROBADO, EstadoPago.POR_CONCILIAR})


class CausaPagoDuplicado(StrEnum):
    # El cobro ya estaba saldado cuando llegó la aprobación del pago.
    COBRO_SALDADO = "COBRO_SALDADO"
    # El cobro seguía pendiente, pero el valor del pago ya no coincidía con el del cobro.
    VALOR_DISTINTO = "VALOR_DISTINTO"


class EstadoPagoDuplicado(StrEnum):
    ABIERTO = "ABIERTO"
    CERRADO = "CERRADO"


class ResolucionPagoDuplicado(StrEnum):
    DEVUELTO = "DEVUELTO"
    ABONADO_A_UNIDAD = "ABONADO_A_UNIDAD"
    OTRO = "OTRO"


class EstadoCompromisoSorteo(StrEnum):
    """Compromiso previo de un sorteo: publicado (hash visible, semilla secreta), ejecutado
    (semilla revelada y sorteo hecho) o anulado (semilla revelada, sin sorteo)."""

    PUBLICADO = "PUBLICADO"
    EJECUTADO = "EJECUTADO"
    ANULADO = "ANULADO"


class ModoWompi(StrEnum):
    PRUEBAS = "PRUEBAS"
    PRODUCCION = "PRODUCCION"


class CanalCuotas(StrEnum):
    WOMPI = "WOMPI"
    LLAVE_BRE_B = "LLAVE_BRE_B"
    COMPROBANTE = "COMPROBANTE"


class TipoLlaveBreB(StrEnum):
    NIT = "NIT"
    CELULAR = "CELULAR"
    CORREO = "CORREO"
    ALFANUMERICA = "ALFANUMERICA"


# -- Cartera y recaudo (Fase 5) -------------------------------------------------------------


class TipoConcepto(StrEnum):
    ORDINARIA = "ORDINARIA"
    EXTRAORDINARIA = "EXTRAORDINARIA"
    FONDO_IMPREVISTOS = "FONDO_IMPREVISTOS"
    MULTA = "MULTA"
    OTRO = "OTRO"


class EstadoCuentaCobro(StrEnum):
    PENDIENTE = "PENDIENTE"
    PAGO_PARCIAL = "PAGO_PARCIAL"
    PAGADA = "PAGADA"
    VENCIDA = "VENCIDA"
    # Anulada por la administración: no se cobra y su saldo es cero (queda como historia).
    ANULADA = "ANULADA"


class EstadoCartera(StrEnum):
    AL_DIA = "AL_DIA"
    EN_MORA = "EN_MORA"


class CanalPagoCuota(StrEnum):
    WOMPI = "WOMPI"
    LLAVE_BRE_B = "LLAVE_BRE_B"
    COMPROBANTE = "COMPROBANTE"
    EFECTIVO = "EFECTIVO"
    RECAUDO_BANCARIO = "RECAUDO_BANCARIO"


class MetodoPagoCuota(StrEnum):
    PSE = "PSE"
    NEQUI = "NEQUI"
    DAVIPLATA = "DAVIPLATA"
    TARJETA = "TARJETA"
    BRE_B = "BRE_B"
    TRANSFERENCIA = "TRANSFERENCIA"
    CONSIGNACION = "CONSIGNACION"
    EFECTIVO = "EFECTIVO"
    OTRO = "OTRO"


class EstadoPagoCuota(StrEnum):
    PENDIENTE_PASARELA = "PENDIENTE_PASARELA"
    EN_REVISION = "EN_REVISION"
    APROBADO = "APROBADO"
    RECHAZADO = "RECHAZADO"
    ANULADO = "ANULADO"


class TipoMovimientoFondo(StrEnum):
    APORTE = "APORTE"
    USO = "USO"
    RENDIMIENTO = "RENDIMIENTO"
    AJUSTE = "AJUSTE"


class FormatoExtracto(StrEnum):
    BANCOLOMBIA = "BANCOLOMBIA"
    DAVIVIENDA = "DAVIVIENDA"
    GENERICO_CSV = "GENERICO_CSV"
    RECAUDO_REFERENCIADO = "RECAUDO_REFERENCIADO"


class TipoCertificado(StrEnum):
    PAZ_Y_SALVO = "PAZ_Y_SALVO"
    CERTIFICADO_DEUDA = "CERTIFICADO_DEUDA"


class EstadoCertificado(StrEnum):
    SOLICITADO = "SOLICITADO"
    EMITIDO = "EMITIDO"
    RECHAZADO = "RECHAZADO"
    ANULADO = "ANULADO"


class TipoDocumentoGenerado(StrEnum):
    CUENTA_COBRO = "CUENTA_COBRO"
    RECIBO_PAGO = "RECIBO_PAGO"
    PAZ_Y_SALVO = "PAZ_Y_SALVO"
    CERTIFICADO_DEUDA = "CERTIFICADO_DEUDA"
    INFORME_RECAUDO = "INFORME_RECAUDO"
    INFORME_TRANSPARENCIA = "INFORME_TRANSPARENCIA"
    CITACION_DESCARGOS = "CITACION_DESCARGOS"
    DECISION_SANCION = "DECISION_SANCION"
    FACTURA_SUSCRIPCION = "FACTURA_SUSCRIPCION"


# -- Fase 6: zonas comunes, comunicados, PQRS, convivencia y mantenimientos ----------------


class EstadoReserva(StrEnum):
    # Espera la aprobación de la administración (el nombre es histórico).
    PENDIENTE_PAGO = "PENDIENTE_PAGO"
    # Aprobada; espera el pago del alquiler y su verificación.
    APROBADA = "APROBADA"
    CONFIRMADA = "CONFIRMADA"
    RECHAZADA = "RECHAZADA"
    CANCELADA = "CANCELADA"


class EstadoDevolucion(StrEnum):
    """Devolución del alquiler de una reserva pagada que se cancela."""

    # La política de devolución dio 0 %: no hay nada que devolver (queda constancia).
    SIN_DEVOLUCION = "SIN_DEVOLUCION"
    PENDIENTE = "PENDIENTE"
    PAGADA = "PAGADA"


class CategoriaComunicado(StrEnum):
    GENERAL = "GENERAL"
    MANTENIMIENTO = "MANTENIMIENTO"
    SEGURIDAD = "SEGURIDAD"
    ASAMBLEA = "ASAMBLEA"


class TipoPqrs(StrEnum):
    PETICION = "PETICION"
    QUEJA = "QUEJA"
    RECLAMO = "RECLAMO"
    SUGERENCIA = "SUGERENCIA"


class EstadoPqrs(StrEnum):
    ABIERTO = "ABIERTO"
    EN_PROCESO = "EN_PROCESO"
    RESUELTO = "RESUELTO"
    CERRADO = "CERRADO"


class OrganoDecisor(StrEnum):
    CONSEJO = "CONSEJO"
    ASAMBLEA = "ASAMBLEA"


class OrigenSancion(StrEnum):
    PQRS = "PQRS"
    MINUTA = "MINUTA"
    ADMIN = "ADMIN"


class EstadoSancion(StrEnum):
    ABIERTO = "ABIERTO"
    CITADO_A_DESCARGOS = "CITADO_A_DESCARGOS"
    EN_DECISION = "EN_DECISION"
    SANCIONADO = "SANCIONADO"
    ARCHIVADO = "ARCHIVADO"
    EN_RECURSO = "EN_RECURSO"
    EN_FIRME = "EN_FIRME"
    # Ningún consejero puede votar: la administración reabre la votación, registra la decisión
    # de la asamblea o archiva. No corre ningún plazo en contra de la unidad.
    PENDIENTE_INSTANCIA = "PENDIENTE_INSTANCIA"


class RondaSancion(StrEnum):
    DECISION = "DECISION"
    RECURSO = "RECURSO"


class TipoActuacion(StrEnum):
    APERTURA = "APERTURA"
    CITACION = "CITACION"
    DESCARGOS = "DESCARGOS"
    PRUEBA = "PRUEBA"
    DECISION = "DECISION"
    RECURSO = "RECURSO"
    DECISION_RECURSO = "DECISION_RECURSO"
    ARCHIVO = "ARCHIVO"
    FIRMEZA = "FIRMEZA"
    # Constancia de los consejeros que no votan por residir en la unidad del proceso.
    IMPEDIMENTO = "IMPEDIMENTO"
    # El proceso queda sin consejeros habilitados para votar (pendiente de instancia).
    SIN_INSTANCIA = "SIN_INSTANCIA"
    # La administración reabre la votación del consejo de un proceso pendiente de instancia.
    REAPERTURA = "REAPERTURA"
    # La administración remite el proceso a la asamblea y registra lo que ella decidió.
    REMISION_ASAMBLEA = "REMISION_ASAMBLEA"


class TipoPoliza(StrEnum):
    AREAS_COMUNES = "AREAS_COMUNES"
    RESPONSABILIDAD_CIVIL = "RESPONSABILIDAD_CIVIL"
    MANEJO = "MANEJO"
    OTRA = "OTRA"


# -- Fase 7: transparencia, auditoría e informes ----------------------------------------------


class NaturalezaMovimiento(StrEnum):
    CREDITO = "CREDITO"
    DEBITO = "DEBITO"


class MedioPagoEgreso(StrEnum):
    TRANSFERENCIA = "TRANSFERENCIA"
    CHEQUE = "CHEQUE"
    EFECTIVO = "EFECTIVO"
    CONSIGNACION = "CONSIGNACION"
    DEBITO_AUTOMATICO = "DEBITO_AUTOMATICO"


class ReglaAprobacion(StrEnum):
    MAYORIA = "MAYORIA"
    UNANIMIDAD = "UNANIMIDAD"


class EstadoEgreso(StrEnum):
    BORRADOR = "BORRADOR"
    PENDIENTE_APROBACION = "PENDIENTE_APROBACION"
    APROBADO = "APROBADO"
    RECHAZADO = "RECHAZADO"
    PAGADO = "PAGADO"
    PENDIENTE_RATIFICACION = "PENDIENTE_RATIFICACION"
    RATIFICADO = "RATIFICADO"
    NO_RATIFICADO = "NO_RATIFICADO"
    ANULADO = "ANULADO"


class DecisionVoto(StrEnum):
    APROBAR = "APROBAR"
    RECHAZAR = "RECHAZAR"


class EstadoTurnoAuditoria(StrEnum):
    ASIGNADO = "ASIGNADO"
    ACEPTADO = "ACEPTADO"
    DECLINADO = "DECLINADO"
    CERRADO = "CERRADO"
    SIN_CIERRE = "SIN_CIERRE"
    # El auditor dejó de ser elegible durante el turno (vendió la unidad, asumió un rol
    # incompatible): pierde el rol AUDITOR.
    REVOCADO = "REVOCADO"


class SeveridadHallazgo(StrEnum):
    OBSERVACION = "OBSERVACION"
    ALERTA = "ALERTA"
    CRITICO = "CRITICO"


class EstadoHallazgo(StrEnum):
    ABIERTO = "ABIERTO"
    RESPONDIDO = "RESPONDIDO"
    CERRADO = "CERRADO"


class TipoEvidencia(StrEnum):
    PAGO_CUOTA = "PAGO_CUOTA"
    EGRESO = "EGRESO"
    MOVIMIENTO_BANCARIO = "MOVIMIENTO_BANCARIO"
    COBRO_PARQUEADERO = "COBRO_PARQUEADERO"
    TURNO_CAJA = "TURNO_CAJA"
    CUENTA_COBRO = "CUENTA_COBRO"
    SOLICITUD_CONFIGURACION = "SOLICITUD_CONFIGURACION"
    RADICADO = "RADICADO"
    CONTRATO = "CONTRATO"
    ASAMBLEA = "ASAMBLEA"


class TipoAlertaControl(StrEnum):
    PAGO_SIN_RESPALDO = "PAGO_SIN_RESPALDO"
    SOPORTE_DUPLICADO = "SOPORTE_DUPLICADO"
    EXONERACION_ALTA = "EXONERACION_ALTA"
    DIFERENCIA_CAJA = "DIFERENCIA_CAJA"
    CAMBIO_CONFIGURACION = "CAMBIO_CONFIGURACION"
    DEBITO_SIN_EGRESO = "DEBITO_SIN_EGRESO"
    EGRESO_NO_RATIFICADO = "EGRESO_NO_RATIFICADO"
    PRESUPUESTO_EXCEDIDO = "PRESUPUESTO_EXCEDIDO"


class FormatoContable(StrEnum):
    SIIGO = "SIIGO"
    WORLD_OFFICE = "WORLD_OFFICE"
    HELISA = "HELISA"
    CSV_GENERICO = "CSV_GENERICO"


class OrigenMapeo(StrEnum):
    CONCEPTO_COBRO = "CONCEPTO_COBRO"
    CATEGORIA_EGRESO = "CATEGORIA_EGRESO"
    CANAL_RECAUDO = "CANAL_RECAUDO"
    FONDO = "FONDO"
    CUENTA_BASE = "CUENTA_BASE"


class CuentaBase(StrEnum):
    """Contrapartidas de los asientos que no dependen de un concepto o categoría."""

    CARTERA = "CARTERA"
    INGRESO_INTERESES = "INGRESO_INTERESES"
    INGRESO_MULTAS = "INGRESO_MULTAS"
    INGRESO_PARQUEADERO = "INGRESO_PARQUEADERO"
    INGRESO_ZONAS = "INGRESO_ZONAS"
    SALDO_A_FAVOR = "SALDO_A_FAVOR"
    BANCOS = "BANCOS"
    CAJA = "CAJA"
    IVA_POR_PAGAR = "IVA_POR_PAGAR"


class TipoComprobante(StrEnum):
    CAUSACION = "CAUSACION"
    RECAUDO = "RECAUDO"
    EGRESO = "EGRESO"


class TipoHechoContable(StrEnum):
    """Operación del sistema que origina un asiento contable."""

    CAUSACION = "CAUSACION"
    INTERES = "INTERES"
    RECAUDO = "RECAUDO"
    APLICACION_SALDO = "APLICACION_SALDO"
    PAGO_PARQUEADERO = "PAGO_PARQUEADERO"
    RESERVA_ZONA = "RESERVA_ZONA"
    # Devolución del alquiler de una reserva pagada que se canceló.
    REEMBOLSO_RESERVA = "REEMBOLSO_RESERVA"
    EGRESO = "EGRESO"
    # Reversos fechados el día de la anulación de una cuenta de cobro o de un pago aprobado.
    ANULACION_CAUSACION = "ANULACION_CAUSACION"
    ANULACION_INTERES = "ANULACION_INTERES"
    ANULACION_RECAUDO = "ANULACION_RECAUDO"
    # Lo que un pago abonó a una cuenta anulada vuelve a ser saldo a favor.
    REVERSO_APLICACION = "REVERSO_APLICACION"


class OrigenFactura(StrEnum):
    COBRO_PARQUEADERO = "COBRO_PARQUEADERO"
    RESERVA_ZONA = "RESERVA_ZONA"
    RESERVA_EXTERNA = "RESERVA_EXTERNA"
    OTRO_INGRESO_GRAVADO = "OTRO_INGRESO_GRAVADO"


class EstadoFactura(StrEnum):
    PENDIENTE = "PENDIENTE"
    ENVIADA = "ENVIADA"
    ACEPTADA = "ACEPTADA"
    RECHAZADA = "RECHAZADA"
    # Anulada ante la DIAN con una nota crédito, o antes de enviarse.
    ANULADA = "ANULADA"


class EstadoNotaCredito(StrEnum):
    PENDIENTE = "PENDIENTE"
    ENVIADA = "ENVIADA"
    ACEPTADA = "ACEPTADA"
    RECHAZADA = "RECHAZADA"


class ModoFacturacion(StrEnum):
    """Ambiente del proveedor tecnológico: sandbox de pruebas o producción ante la DIAN."""

    PRUEBAS = "PRUEBAS"
    PRODUCCION = "PRODUCCION"


class MedioPagoFactura(StrEnum):
    EFECTIVO = "EFECTIVO"
    TRANSFERENCIA = "TRANSFERENCIA"
    NO_DEFINIDO = "NO_DEFINIDO"
    OTRO = "OTRO"


class TipoAdquiriente(StrEnum):
    CONSUMIDOR_FINAL = "CONSUMIDOR_FINAL"
    PERSONA_NATURAL = "PERSONA_NATURAL"
    PERSONA_JURIDICA = "PERSONA_JURIDICA"


class TipoDocumentoAdquiriente(StrEnum):
    CC = "CC"
    CE = "CE"
    TI = "TI"
    NIT = "NIT"
    PASAPORTE = "PASAPORTE"
    PPT = "PPT"


class TipoInforme(StrEnum):
    MENSUAL = "MENSUAL"
    ANUAL_ASAMBLEA = "ANUAL_ASAMBLEA"


class EstadoSuscripcion(StrEnum):
    PRUEBA = "PRUEBA"
    ACTIVA = "ACTIVA"
    EN_MORA = "EN_MORA"
    SUSPENDIDA = "SUSPENDIDA"
    CANCELADA = "CANCELADA"


class Periodicidad(StrEnum):
    MENSUAL = "MENSUAL"
    ANUAL = "ANUAL"


class TipoCondicion(StrEnum):
    PRECIO_POR_VIVIENDA = "PRECIO_POR_VIVIENDA"
    PRECIO_FIJO_MENSUAL = "PRECIO_FIJO_MENSUAL"
    DESCUENTO_PCT = "DESCUENTO_PCT"
    MINIMO_MENSUAL = "MINIMO_MENSUAL"
    DESCUENTO_ANUAL_PCT = "DESCUENTO_ANUAL_PCT"
    DIAS_PRUEBA = "DIAS_PRUEBA"
    DIAS_GRACIA = "DIAS_GRACIA"


class EstadoFacturaSuscripcion(StrEnum):
    PENDIENTE = "PENDIENTE"
    PAGADA = "PAGADA"
    VENCIDA = "VENCIDA"
    ANULADA = "ANULADA"


class MetodoPagoSuscripcion(StrEnum):
    TRANSFERENCIA = "TRANSFERENCIA"
    CONSIGNACION = "CONSIGNACION"


# -- Fase 9: revisión de fraude con IA ------------------------------------------------------


class FrecuenciaRevision(StrEnum):
    SEMANAL = "SEMANAL"
    MENSUAL = "MENSUAL"


class EstadoRevisionIA(StrEnum):
    EN_COLA = "EN_COLA"
    EN_PROCESO = "EN_PROCESO"
    COMPLETADA = "COMPLETADA"
    FALLIDA = "FALLIDA"
    # El módulo se apagó antes de que la revisión terminara: no guarda señales ni avisa.
    CANCELADA = "CANCELADA"


class OrigenSenal(StrEnum):
    REGLA = "REGLA"
    ESTADISTICA = "ESTADISTICA"
    IA = "IA"


class SeveridadSenal(StrEnum):
    BAJA = "BAJA"
    MEDIA = "MEDIA"
    ALTA = "ALTA"


class EstadoSenal(StrEnum):
    NUEVA = "NUEVA"
    EN_REVISION = "EN_REVISION"
    DESCARTADA = "DESCARTADA"
    CONVERTIDA_EN_HALLAZGO = "CONVERTIDA_EN_HALLAZGO"


class AccionVigilancia(StrEnum):
    ACTIVADA = "ACTIVADA"
    ACTUALIZADA = "ACTUALIZADA"
    APAGADA = "APAGADA"
    PAUSADA_POR_TOPE = "PAUSADA_POR_TOPE"


class TipoSenal(StrEnum):
    # Reglas: verificaciones exactas.
    EGRESO_NO_RATIFICADO = "EGRESO_NO_RATIFICADO"
    SOPORTE_REPETIDO = "SOPORTE_REPETIDO"
    FACTURA_REPETIDA = "FACTURA_REPETIDA"
    PAGO_SIN_MOVIMIENTO = "PAGO_SIN_MOVIMIENTO"
    ANULACIONES_REPETIDAS = "ANULACIONES_REPETIDAS"
    # Estadística: comparación con el historial del conjunto.
    GASTO_CATEGORIA_ATIPICO = "GASTO_CATEGORIA_ATIPICO"
    PROVEEDOR_NUEVO_PAGO_ALTO = "PROVEEDOR_NUEVO_PAGO_ALTO"
    FRACCIONAMIENTO = "FRACCIONAMIENTO"
    EXONERACIONES_CONCENTRADAS = "EXONERACIONES_CONCENTRADAS"
    DIFERENCIAS_CAJA_CONCENTRADAS = "DIFERENCIAS_CAJA_CONCENTRADAS"
    # Fase 16: sobrecostos, proveedores, soportes, recaudo, urgencias, cambios y asambleas.
    SOBRECOSTO_CONTRATO = "SOBRECOSTO_CONTRATO"
    SOBRECOSTO_HISTORICO = "SOBRECOSTO_HISTORICO"
    PRESUPUESTO_SOBREEJECUTADO = "PRESUPUESTO_SOBREEJECUTADO"
    CONCENTRACION_PROVEEDOR = "CONCENTRACION_PROVEEDOR"
    PROVEEDOR_VINCULADO = "PROVEEDOR_VINCULADO"
    CONTRATO_SIN_COTIZACIONES = "CONTRATO_SIN_COTIZACIONES"
    EFECTIVO_SIN_CONSIGNAR = "EFECTIVO_SIN_CONSIGNAR"
    URGENCIAS_FRECUENTES = "URGENCIAS_FRECUENTES"
    PAGO_SIN_SOPORTE = "PAGO_SIN_SOPORTE"
    CAMBIO_SENSIBLE = "CAMBIO_SENSIBLE"
    PODERES_CONCENTRADOS = "PODERES_CONCENTRADOS"
    VOTACION_ATIPICA = "VOTACION_ATIPICA"
    # IA: lectura de soportes y contexto.
    SOPORTE_NO_COINCIDE = "SOPORTE_NO_COINCIDE"
    COMPROBANTE_SOSPECHOSO = "COMPROBANTE_SOSPECHOSO"
    FACTURA_POSTERIOR_AL_PAGO = "FACTURA_POSTERIOR_AL_PAGO"
    CONCEPTO_NO_CORRESPONDE = "CONCEPTO_NO_CORRESPONDE"
    PATRON_COMBINADO = "PATRON_COMBINADO"


TIPOS_SENAL_IA = frozenset(
    {
        TipoSenal.SOPORTE_NO_COINCIDE,
        TipoSenal.COMPROBANTE_SOSPECHOSO,
        TipoSenal.FACTURA_POSTERIOR_AL_PAGO,
        TipoSenal.CONCEPTO_NO_CORRESPONDE,
        TipoSenal.PATRON_COMBINADO,
    }
)

# Quienes revisan las señales. El ADMIN nunca las ve mientras están en revisión.
ROLES_REVISAN_SENALES = frozenset({Rol.CONSEJO, Rol.AUDITOR, Rol.REVISOR_FISCAL})


class TipoDocumentoProveedor(StrEnum):
    # Factura electrónica de venta validada por la DIAN (se lee del XML).
    FACTURA_ELECTRONICA = "FACTURA_ELECTRONICA"
    # Cuenta de cobro de quien no está obligado a facturar (los datos se digitan).
    CUENTA_COBRO = "CUENTA_COBRO"


class EstadoRadicado(StrEnum):
    RADICADO = "RADICADO"
    EN_EGRESO = "EN_EGRESO"
    DEVUELTO = "DEVUELTO"


class OrigenRadicado(StrEnum):
    ADMINISTRACION = "ADMINISTRACION"
    PROVEEDOR = "PROVEEDOR"


class TipoAsamblea(StrEnum):
    ORDINARIA = "ORDINARIA"
    EXTRAORDINARIA = "EXTRAORDINARIA"


class Convocatoria(StrEnum):
    PRIMERA = "PRIMERA"
    # Reunión por derecho propio tras una asamblea sin quórum (Ley 675, art. 41): decide
    # válidamente con un número plural de propietarios, cualquiera que sea su coeficiente.
    SEGUNDA = "SEGUNDA"


class ModalidadAsamblea(StrEnum):
    PRESENCIAL = "PRESENCIAL"
    VIRTUAL = "VIRTUAL"
    MIXTA = "MIXTA"


class SistemaVotacion(StrEnum):
    # Cada unidad vota con su coeficiente de copropiedad (Ley 675, art. 37).
    COEFICIENTE = "COEFICIENTE"
    # Un voto por unidad, cuando el reglamento así lo dispone.
    UNIDAD = "UNIDAD"


class EstadoEscaneoPoder(StrEnum):
    """Copia escaneada de un poder en papel según el plazo de impugnación y la retención."""

    # Mientras corre el plazo de impugnación: la administración y los órganos de control.
    DISPONIBLE = "DISPONIBLE"
    # Vencido el plazo de impugnación: solo la administración, y cada descarga queda auditada.
    SOLO_ADMIN = "SOLO_ADMIN"
    # Vencida la retención del reglamento: la copia y el documento del apoderado se borraron.
    ELIMINADO = "ELIMINADO"


class EstadoAsamblea(StrEnum):
    CONVOCADA = "CONVOCADA"
    EN_CURSO = "EN_CURSO"
    CERRADA = "CERRADA"
    SIN_QUORUM = "SIN_QUORUM"
    CANCELADA = "CANCELADA"


class Representacion(StrEnum):
    PROPIETARIO = "PROPIETARIO"
    APODERADO = "APODERADO"


class OrigenAsistencia(StrEnum):
    # El propietario o apoderado la registró desde la app (reunión virtual o mixta).
    APP = "APP"
    # La mesa (administración) la registró en el salón (reunión presencial o mixta).
    MESA = "MESA"


class RetiroAsistencia(StrEnum):
    """Quién cerró la asistencia."""

    ASISTENTE = "ASISTENTE"
    MESA = "MESA"
    # Cierre de la asamblea o declaratoria sin quórum: no es un retiro voluntario.
    CIERRE = "CIERRE"


class MayoriaVotacion(StrEnum):
    # Mitad más uno de lo representado en la sesión (Ley 675, art. 45).
    SIMPLE = "SIMPLE"
    # 70 % del total de la copropiedad (Ley 675, art. 46).
    CALIFICADA_70 = "CALIFICADA_70"


class EstadoVotacion(StrEnum):
    PREPARADA = "PREPARADA"
    ABIERTA = "ABIERTA"
    CERRADA = "CERRADA"


class TipoVotacion(StrEnum):
    # Una pregunta con opciones: cada unidad marca una.
    DECISION = "DECISION"
    # Elección del consejo: cada unidad marca hasta ``puestos`` postulantes.
    ELECCION_CONSEJO = "ELECCION_CONSEJO"


# -- comercio vecinal (Fase 17) -----------------------------------------------------------


class TipoDocumentoTienda(StrEnum):
    NIT = "NIT"
    CEDULA = "CEDULA"


class EstadoTienda(StrEnum):
    BORRADOR = "BORRADOR"
    VERIFICADA = "VERIFICADA"
    SUSPENDIDA = "SUSPENDIDA"


class EstadoPauta(StrEnum):
    PENDIENTE_PAGO = "PENDIENTE_PAGO"
    PAGADA = "PAGADA"
    ANULADA = "ANULADA"


class OrigenEmprendimiento(StrEnum):
    # Lo publica un residente del conjunto.
    CONJUNTO = "CONJUNTO"
    # Un residente postula a un emprendedor de fuera del conjunto que conoce.
    VECINDARIO = "VECINDARIO"


class EstadoEmprendimiento(StrEnum):
    PENDIENTE = "PENDIENTE"
    PUBLICADO = "PUBLICADO"
    RECHAZADO = "RECHAZADO"
    PAUSADO = "PAUSADO"
    RETIRADO = "RETIRADO"


class TipoPublicacion(StrEnum):
    TIENDA = "TIENDA"
    EMPRENDIMIENTO = "EMPRENDIMIENTO"


class EstadoReporte(StrEnum):
    ABIERTO = "ABIERTO"
    ATENDIDO = "ATENDIDO"
    DESCARTADO = "DESCARTADO"


# -- integración abierta de domicilios (Fase 18) ------------------------------------------


class EstadoAppDomicilios(StrEnum):
    ACTIVO = "ACTIVO"
    SUSPENDIDO = "SUSPENDIDO"


class OrigenDomicilio(StrEnum):
    # Lo anuncia una app integrada con el evento ``pedido.en_camino``.
    INTEGRACION = "INTEGRACION"
    # Lo marca el residente («Espero un domicilio»), sirve con cualquier app.
    MANUAL = "MANUAL"


class EstadoDomicilio(StrEnum):
    ESPERADO = "ESPERADO"
    INGRESO = "INGRESO"
    SALIDA = "SALIDA"
    CANCELADO = "CANCELADO"
    VENCIDO = "VENCIDO"


class DireccionEvento(StrEnum):
    ENTRANTE = "ENTRANTE"
    SALIENTE = "SALIENTE"


class EstadoEventoDomicilios(StrEnum):
    RECIBIDO = "RECIBIDO"
    PROCESADO = "PROCESADO"
    RECHAZADO = "RECHAZADO"
    PENDIENTE_ENVIO = "PENDIENTE_ENVIO"
    ENVIADO = "ENVIADO"
    FALLIDO = "FALLIDO"


class TipoEventoDomicilios(StrEnum):
    EN_CAMINO = "pedido.en_camino"
    CANCELADO = "pedido.cancelado"
    INGRESO = "domicilio.ingreso"
    SALIDA = "domicilio.salida"
