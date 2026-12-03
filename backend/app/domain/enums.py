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


class TipoResidente(StrEnum):
    PROPIETARIO = "PROPIETARIO"
    ARRENDATARIO = "ARRENDATARIO"
    FAMILIAR = "FAMILIAR"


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


class SeccionConfiguracion(StrEnum):
    GENERAL = "GENERAL"
    COEFICIENTES = "COEFICIENTES"
    ADMINISTRADORES = "ADMINISTRADORES"
    PORTERIA = "PORTERIA"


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
    ENVIADO = "ENVIADO"
    FALLIDO = "FALLIDO"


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


class MetodoValidacion(StrEnum):
    QR = "QR"
    CODIGO_CORTO = "CODIGO_CORTO"
    DOCUMENTO = "DOCUMENTO"
    BUSQUEDA_UNIDAD = "BUSQUEDA_UNIDAD"
    APROBACION_RESIDENTE = "APROBACION_RESIDENTE"
    PROTOCOLO_CONJUNTO = "PROTOCOLO_CONJUNTO"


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
