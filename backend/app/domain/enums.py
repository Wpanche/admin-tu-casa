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
