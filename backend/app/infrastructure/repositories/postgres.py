"""Repositorios en PostgreSQL con SQL explícito (sin ORM).

Todas las consultas son parametrizadas. Los métodos sobre datos de un
conjunto reciben siempre ``conjunto_id`` y lo usan en el ``WHERE``.
"""

from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from psycopg import AsyncConnection
from psycopg.types.json import Jsonb

from app.application.efectos import Efecto, EfectosDiferidos
from app.domain.entidades import (
    Conjunto,
    EventoAuditoria,
    Membresia,
    MembresiaDetallada,
    MiembroConjunto,
    NuevaMembresia,
    NuevaPoliticaDatos,
    NuevaUnidad,
    NuevoConjunto,
    NuevoUsuario,
    PeriodoResidencia,
    PoliticaDatos,
    Torre,
    Unidad,
    Usuario,
)
from app.domain.enums import (
    ROLES_DE_CONTROL,
    EtapaConjunto,
    OrigenResidencia,
    Rol,
    TipoResidente,
    TipoUnidad,
)
from app.infrastructure.repositories.anuncios import RepositorioAnunciosPostgres
from app.infrastructure.repositories.asambleas import RepositorioAsambleasPostgres
from app.infrastructure.repositories.auditoria_ph import (
    RepositorioAccesosSensiblesPostgres,
    RepositorioAuditoresPostgres,
    RepositorioHallazgosPostgres,
)
from app.infrastructure.repositories.base import Fila, RepositorioBase
from app.infrastructure.repositories.cartera import (
    RepositorioCertificadosPostgres,
    RepositorioConfiguracionCarteraPostgres,
    RepositorioCuentasCobroPostgres,
    RepositorioDocumentosGeneradosPostgres,
    RepositorioExtractosPostgres,
    RepositorioFondoPostgres,
    RepositorioPagosCuotaPostgres,
    RepositorioTasasReferenciaPostgres,
)
from app.infrastructure.repositories.cobros import (
    RepositorioCobrosPostgres,
    RepositorioTurnosCajaPostgres,
)
from app.infrastructure.repositories.comercio import RepositorioComercioPostgres
from app.infrastructure.repositories.comunidad import (
    RepositorioComunicadosPostgres,
    RepositorioPqrsPostgres,
    RepositorioReservasPostgres,
    RepositorioZonasPostgres,
)
from app.infrastructure.repositories.configuracion import (
    RepositorioCorreosPostgres,
    RepositorioSolicitudesPostgres,
)
from app.infrastructure.repositories.consejo import RepositorioCambiosConsejoPostgres
from app.infrastructure.repositories.contabilidad import RepositorioContabilidadPostgres
from app.infrastructure.repositories.control import RepositorioAlertasPostgres
from app.infrastructure.repositories.convivencia import RepositorioConvivenciaPostgres
from app.infrastructure.repositories.derechos_titular import RepositorioDerechosTitularPostgres
from app.infrastructure.repositories.domicilios import RepositorioDomiciliosPostgres
from app.infrastructure.repositories.egresos import RepositorioEgresosPostgres
from app.infrastructure.repositories.fraude import RepositorioFraudePostgres
from app.infrastructure.repositories.informes import RepositorioInformesPostgres
from app.infrastructure.repositories.licitaciones import RepositorioLicitacionesPostgres
from app.infrastructure.repositories.mantenimiento import (
    RepositorioContratosPostgres,
    RepositorioMantenimientoPostgres,
    RepositorioPolizasPostgres,
    RepositorioProveedoresPostgres,
)
from app.infrastructure.repositories.notificaciones import RepositorioNotificacionesPostgres
from app.infrastructure.repositories.parqueaderos import (
    PublicadorEventosPostgres,
    RepositorioConfiguracionParqueaderosPostgres,
    RepositorioConfiguracionRecaudoPostgres,
    RepositorioOcupacionesPostgres,
    RepositorioParqueaderosPostgres,
)
from app.infrastructure.repositories.porteria import (
    RepositorioAccesosPostgres,
    RepositorioAvisosPushPostgres,
    RepositorioConfiguracionPorteriaPostgres,
    RepositorioCorrespondenciaPostgres,
    RepositorioLlamadasPostgres,
    RepositorioMinutaPostgres,
    RepositorioSuscripcionesPushPostgres,
    RepositorioTrasteosPostgres,
    RepositorioVisitasPostgres,
)
from app.infrastructure.repositories.presupuesto import RepositorioPresupuestosPostgres
from app.infrastructure.repositories.radicacion import RepositorioRadicacionPostgres
from app.infrastructure.repositories.registros import (
    RepositorioArchivosPostgres,
    RepositorioDocumentosPostgres,
    RepositorioMascotasPostgres,
    RepositorioRequisitosVehiculoPostgres,
    RepositorioVehiculosPostgres,
)
from app.infrastructure.repositories.reservas_externas import (
    RepositorioReservasExternasPostgres,
)
from app.infrastructure.repositories.retencion import RepositorioRetencionPostgres
from app.infrastructure.repositories.secretos import RepositorioReferenciasSecretosPostgres
from app.infrastructure.repositories.suscripciones import RepositorioSuscripcionesPostgres
from app.infrastructure.repositories.vitrina import RepositorioVitrinaPostgres

_COLUMNAS_USUARIO = (
    "id, cognito_sub, email::text AS email, nombre_completo, telefono, documento_identidad, activo"
)
_COLUMNAS_POLITICA = "id, version, texto, vigente_desde, publicada_en"
_COLUMNAS_CONJUNTO = (
    "id, nombre, nit, direccion, ciudad, telefono, "
    "email_administracion::text AS email_administracion, etapa, activo"
)
_COLUMNAS_UNIDAD = "id, conjunto_id, torre_bloque, numero, tipo, coeficiente, activa"
_COLUMNAS_MEMBRESIA = (
    "m.id, m.usuario_id, m.conjunto_id, m.unidad_id, m.rol, m.tipo_residente, "
    "m.reside_en_unidad, m.fecha_inicio, m.fecha_fin, m.activo, m.hogar_de_id, "
    "m.acta_documento_id, m.ve_finanzas, "
    "(SELECT t.tipo_residente FROM membresias t WHERE t.id = m.hogar_de_id) AS titular_tipo, "
    "(SELECT t.fecha_inicio FROM membresias t WHERE t.id = m.hogar_de_id) AS titular_inicio"
)


def _usuario(fila: Fila, prefijo: str = "") -> Usuario:
    return Usuario(
        id=fila[f"{prefijo}id"],
        cognito_sub=fila[f"{prefijo}cognito_sub"],
        email=fila[f"{prefijo}email"],
        nombre_completo=fila[f"{prefijo}nombre_completo"],
        telefono=fila[f"{prefijo}telefono"],
        documento_identidad=fila[f"{prefijo}documento_identidad"],
        activo=fila[f"{prefijo}activo"],
    )


def _politica(fila: Fila) -> PoliticaDatos:
    return PoliticaDatos(
        id=fila["id"],
        version=fila["version"],
        texto=fila["texto"],
        vigente_desde=fila["vigente_desde"],
        publicada_en=fila["publicada_en"],
    )


def _conjunto(fila: Fila) -> Conjunto:
    return Conjunto(
        id=fila["id"],
        nombre=fila["nombre"],
        nit=fila["nit"],
        direccion=fila["direccion"],
        ciudad=fila["ciudad"],
        telefono=fila["telefono"],
        email_administracion=fila["email_administracion"],
        etapa=EtapaConjunto(fila["etapa"]),
        activo=fila["activo"],
    )


def _unidad(fila: Fila) -> Unidad:
    return Unidad(
        id=fila["id"],
        conjunto_id=fila["conjunto_id"],
        torre_bloque=fila["torre_bloque"],
        numero=fila["numero"],
        tipo=TipoUnidad(fila["tipo"]),
        coeficiente=fila["coeficiente"],
        activa=fila["activa"],
    )


def _membresia(fila: Fila) -> Membresia:
    tipo = fila["tipo_residente"]
    return Membresia(
        id=fila["id"],
        usuario_id=fila["usuario_id"],
        conjunto_id=fila["conjunto_id"],
        unidad_id=fila["unidad_id"],
        rol=Rol(fila["rol"]),
        tipo_residente=TipoResidente(tipo) if tipo is not None else None,
        reside_en_unidad=fila["reside_en_unidad"],
        fecha_inicio=fila["fecha_inicio"],
        fecha_fin=fila["fecha_fin"],
        activo=fila["activo"],
        hogar_de_id=fila["hogar_de_id"],
        acta_documento_id=fila["acta_documento_id"],
        ve_finanzas=fila["ve_finanzas"],
        titular_tipo=TipoResidente(fila["titular_tipo"]) if fila.get("titular_tipo") else None,
        titular_inicio=fila.get("titular_inicio"),
    )


def _etiqueta_unidad(fila: Fila) -> str | None:
    numero = fila.get("unidad_numero")
    if numero is None:
        return None
    torre = fila.get("unidad_torre") or ""
    return f"{torre} {numero}".strip()


_CONSULTA_MIEMBROS = f"""
    SELECT {_COLUMNAS_MEMBRESIA},
           us.id AS us_id, us.cognito_sub AS us_cognito_sub, us.email::text AS us_email,
           us.nombre_completo AS us_nombre_completo, us.telefono AS us_telefono,
           us.documento_identidad AS us_documento_identidad, us.activo AS us_activo,
           u.torre_bloque AS unidad_torre, u.numero AS unidad_numero
      FROM membresias m
      JOIN usuarios us ON us.id = m.usuario_id
      LEFT JOIN unidades u ON u.id = m.unidad_id AND u.conjunto_id = m.conjunto_id
"""


_CONSULTA_RESIDENCIAS = """
    SELECT r.id, r.membresia_id, r.reside, r.desde, r.hasta, r.origen, r.motivo, r.arriendo_id,
           m.usuario_id, m.tipo_residente, us.nombre_completo,
           (r.hasta IS NULL AND r.origen = 'ARRIENDO' AND m.activo
            AND NOT EXISTS (SELECT 1 FROM membresias a
                             WHERE a.id = r.arriendo_id AND a.activo)) AS por_confirmar
      FROM residencias_membresia r
      JOIN membresias m ON m.id = r.membresia_id
      JOIN usuarios us ON us.id = m.usuario_id
"""


def _periodo_residencia(fila: Fila) -> PeriodoResidencia:
    return PeriodoResidencia(
        id=fila["id"],
        membresia_id=fila["membresia_id"],
        usuario_id=fila["usuario_id"],
        nombre_completo=fila["nombre_completo"],
        tipo_residente=TipoResidente(fila["tipo_residente"]),
        reside=fila["reside"],
        desde=fila["desde"],
        hasta=fila["hasta"],
        origen=OrigenResidencia(fila["origen"]),
        motivo=fila["motivo"],
        arriendo_id=fila["arriendo_id"],
        por_confirmar=fila["por_confirmar"],
    )


def _miembro(fila: Fila) -> MiembroConjunto:
    return MiembroConjunto(
        membresia=_membresia(fila),
        usuario=_usuario(fila, prefijo="us_"),
        unidad_etiqueta=_etiqueta_unidad(fila),
    )


class RepositorioUsuariosPostgres(RepositorioBase):
    async def por_sub(self, sub: str) -> Usuario | None:
        fila = await self._uno(
            f"SELECT {_COLUMNAS_USUARIO} FROM usuarios WHERE cognito_sub = %s", (sub,)
        )
        return _usuario(fila) if fila else None

    async def por_id(self, usuario_id: UUID) -> Usuario | None:
        fila = await self._uno(
            f"SELECT {_COLUMNAS_USUARIO} FROM usuarios WHERE id = %s", (usuario_id,)
        )
        return _usuario(fila) if fila else None

    async def por_email(self, email: str) -> Usuario | None:
        fila = await self._uno(
            f"SELECT {_COLUMNAS_USUARIO} FROM usuarios WHERE email = %s", (email,)
        )
        return _usuario(fila) if fila else None

    async def crear(self, nuevo: NuevoUsuario) -> Usuario:
        fila = await self._uno_obligatorio(
            f"""
            INSERT INTO usuarios (cognito_sub, email, nombre_completo)
            VALUES (%s, %s, %s)
            RETURNING {_COLUMNAS_USUARIO}
            """,
            (nuevo.cognito_sub, nuevo.email, nuevo.nombre_completo),
        )
        return _usuario(fila)

    async def actualizar_perfil(
        self,
        usuario_id: UUID,
        nombre_completo: str,
        telefono: str | None,
        documento_identidad: str | None,
    ) -> Usuario:
        fila = await self._uno_obligatorio(
            f"""
            UPDATE usuarios
               SET nombre_completo = %s, telefono = %s, documento_identidad = %s,
                   actualizado_en = now()
             WHERE id = %s
            RETURNING {_COLUMNAS_USUARIO}
            """,
            (nombre_completo, telefono, documento_identidad, usuario_id),
        )
        return _usuario(fila)

    async def actualizar_email(self, usuario_id: UUID, email: str) -> Usuario:
        fila = await self._uno_obligatorio(
            f"""
            UPDATE usuarios SET email = %s, actualizado_en = now()
             WHERE id = %s
            RETURNING {_COLUMNAS_USUARIO}
            """,
            (email, usuario_id),
        )
        return _usuario(fila)

    async def cambiar_activo(
        self, usuario_id: UUID, activo: bool, *, solo_titular: bool = False
    ) -> Usuario:
        fila = await self._uno_obligatorio(
            f"""
            UPDATE usuarios SET activo = %s, acceso_solo_titular = %s, actualizado_en = now()
             WHERE id = %s
            RETURNING {_COLUMNAS_USUARIO}
            """,
            (activo, solo_titular and not activo, usuario_id),
        )
        return _usuario(fila)

    async def acceso_solo_titular(self, usuario_id: UUID) -> bool:
        fila = await self._uno(
            "SELECT acceso_solo_titular FROM usuarios WHERE id = %s", (usuario_id,)
        )
        return bool(fila and fila["acceso_solo_titular"])

    async def tiene_membresia_de_control(self, usuario_id: UUID) -> bool:
        fila = await self._uno_obligatorio(
            "SELECT EXISTS (SELECT 1 FROM membresias "
            "WHERE usuario_id = %s AND activo AND rol = ANY(%s)) AS existe",
            (usuario_id, [str(rol) for rol in ROLES_DE_CONTROL]),
        )
        return bool(fila["existe"])


class RepositorioPoliticasPostgres(RepositorioBase):
    async def vigente(self, ahora: datetime) -> PoliticaDatos | None:
        fila = await self._uno(
            f"""
            SELECT {_COLUMNAS_POLITICA} FROM politicas_datos
             WHERE vigente_desde <= %s
             ORDER BY vigente_desde DESC, publicada_en DESC
             LIMIT 1
            """,
            (ahora,),
        )
        return _politica(fila) if fila else None

    async def por_id(self, politica_id: UUID) -> PoliticaDatos | None:
        fila = await self._uno(
            f"SELECT {_COLUMNAS_POLITICA} FROM politicas_datos WHERE id = %s", (politica_id,)
        )
        return _politica(fila) if fila else None

    async def listar(self) -> Sequence[PoliticaDatos]:
        filas = await self._todos(
            f"SELECT {_COLUMNAS_POLITICA} FROM politicas_datos ORDER BY vigente_desde DESC"
        )
        return [_politica(fila) for fila in filas]

    async def publicar(self, nueva: NuevaPoliticaDatos) -> PoliticaDatos:
        fila = await self._uno_obligatorio(
            f"""
            INSERT INTO politicas_datos (version, texto, vigente_desde, publicada_por_id)
            VALUES (%s, %s, %s, %s)
            RETURNING {_COLUMNAS_POLITICA}
            """,
            (nueva.version, nueva.texto, nueva.vigente_desde, nueva.publicada_por_id),
        )
        return _politica(fila)

    async def acepto(self, usuario_id: UUID, politica_id: UUID) -> bool:
        fila = await self._uno_obligatorio(
            "SELECT EXISTS (SELECT 1 FROM aceptaciones_politica "
            "WHERE usuario_id = %s AND politica_id = %s) AS existe",
            (usuario_id, politica_id),
        )
        return bool(fila["existe"])

    async def registrar_aceptacion(
        self, usuario_id: UUID, politica_id: UUID, ip: str | None, user_agent: str | None
    ) -> None:
        await self._conexion.execute(
            """
            INSERT INTO aceptaciones_politica (usuario_id, politica_id, ip, user_agent)
            VALUES (%s, %s, %s, %s)
            ON CONFLICT (usuario_id, politica_id) DO NOTHING
            """,
            (usuario_id, politica_id, ip, user_agent),
        )


class RepositorioConjuntosPostgres(RepositorioBase):
    async def crear(self, nuevo: NuevoConjunto) -> Conjunto:
        fila = await self._uno_obligatorio(
            f"""
            INSERT INTO conjuntos (nombre, nit, direccion, ciudad, telefono,
                                   email_administracion, creado_por_id)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            RETURNING {_COLUMNAS_CONJUNTO}
            """,
            (
                nuevo.nombre,
                nuevo.nit,
                nuevo.direccion,
                nuevo.ciudad,
                nuevo.telefono,
                nuevo.email_administracion,
                nuevo.creado_por_id,
            ),
        )
        return _conjunto(fila)

    async def por_id(self, conjunto_id: UUID) -> Conjunto | None:
        fila = await self._uno(
            f"SELECT {_COLUMNAS_CONJUNTO} FROM conjuntos WHERE id = %s", (conjunto_id,)
        )
        return _conjunto(fila) if fila else None

    async def por_nit(self, nit: str) -> Conjunto | None:
        # Se compara sin dígito de verificación ni ceros a la izquierda (índice
        # conjuntos_nit_normalizado_idx de la migración 0028).
        fila = await self._uno(
            f"SELECT {_COLUMNAS_CONJUNTO} FROM conjuntos "
            "WHERE ltrim(split_part(nit, '-', 1), '0') = ltrim(split_part(%s, '-', 1), '0') "
            "ORDER BY nombre LIMIT 1",
            (nit,),
        )
        return _conjunto(fila) if fila else None

    async def listar(self) -> Sequence[Conjunto]:
        filas = await self._todos(f"SELECT {_COLUMNAS_CONJUNTO} FROM conjuntos ORDER BY nombre")
        return [_conjunto(fila) for fila in filas]

    async def activos(self) -> Sequence[Conjunto]:
        filas = await self._todos(
            f"SELECT {_COLUMNAS_CONJUNTO} FROM conjuntos WHERE activo ORDER BY nombre"
        )
        return [_conjunto(fila) for fila in filas]

    async def cambiar_activo(self, conjunto_id: UUID, activo: bool) -> None:
        await self._ejecutar(
            "UPDATE conjuntos SET activo = %s WHERE id = %s", (activo, conjunto_id)
        )

    async def bloquear(self, conjunto_id: UUID) -> Conjunto | None:
        fila = await self._uno(
            f"SELECT {_COLUMNAS_CONJUNTO} FROM conjuntos WHERE id = %s FOR UPDATE",
            (conjunto_id,),
        )
        return _conjunto(fila) if fila else None

    async def actualizar_general(
        self,
        conjunto_id: UUID,
        nombre: str,
        nit: str,
        direccion: str,
        ciudad: str,
        telefono: str | None,
        email_administracion: str | None,
    ) -> Conjunto:
        fila = await self._uno_obligatorio(
            f"""
            UPDATE conjuntos
               SET nombre = %s, nit = %s, direccion = %s, ciudad = %s, telefono = %s,
                   email_administracion = %s
             WHERE id = %s
            RETURNING {_COLUMNAS_CONJUNTO}
            """,
            (nombre, nit, direccion, ciudad, telefono, email_administracion, conjunto_id),
        )
        return _conjunto(fila)

    async def cambiar_etapa(self, conjunto_id: UUID, etapa: EtapaConjunto) -> None:
        await self._ejecutar(
            "UPDATE conjuntos SET etapa = %s WHERE id = %s", (str(etapa), conjunto_id)
        )

    async def logo(self, conjunto_id: UUID) -> UUID | None:
        fila = await self._uno(
            "SELECT archivo_id FROM logos_conjunto WHERE conjunto_id = %s", (conjunto_id,)
        )
        return fila["archivo_id"] if fila else None

    async def fijar_logo(
        self, conjunto_id: UUID, archivo_id: UUID, usuario_id: UUID, ahora: datetime
    ) -> UUID | None:
        # El anterior se lee bloqueado: dos cambios simultáneos no dejan un archivo huérfano.
        anterior = await self._uno(
            "SELECT archivo_id FROM logos_conjunto WHERE conjunto_id = %s FOR UPDATE",
            (conjunto_id,),
        )
        await self._ejecutar(
            """
            INSERT INTO logos_conjunto (conjunto_id, archivo_id, actualizado_por_id,
                                        actualizado_en)
            VALUES (%s, %s, %s, %s)
            ON CONFLICT (conjunto_id) DO UPDATE
               SET archivo_id = EXCLUDED.archivo_id,
                   actualizado_por_id = EXCLUDED.actualizado_por_id,
                   actualizado_en = EXCLUDED.actualizado_en
            """,
            (conjunto_id, archivo_id, usuario_id, ahora),
        )
        return anterior["archivo_id"] if anterior else None

    async def quitar_logo(self, conjunto_id: UUID) -> UUID | None:
        fila = await self._uno(
            "DELETE FROM logos_conjunto WHERE conjunto_id = %s RETURNING archivo_id",
            (conjunto_id,),
        )
        return fila["archivo_id"] if fila else None


class RepositorioUnidadesPostgres(RepositorioBase):
    async def listar(
        self, conjunto_id: UUID, solo_ids: frozenset[UUID] | None = None
    ) -> Sequence[Unidad]:
        if solo_ids is None:
            filas = await self._todos(
                f"SELECT {_COLUMNAS_UNIDAD} FROM unidades WHERE conjunto_id = %s "
                "ORDER BY torre_bloque, numero",
                (conjunto_id,),
            )
        else:
            filas = await self._todos(
                f"SELECT {_COLUMNAS_UNIDAD} FROM unidades "
                "WHERE conjunto_id = %s AND id = ANY(%s) ORDER BY torre_bloque, numero",
                (conjunto_id, list(solo_ids)),
            )
        return [_unidad(fila) for fila in filas]

    async def por_id(self, conjunto_id: UUID, unidad_id: UUID) -> Unidad | None:
        fila = await self._uno(
            f"SELECT {_COLUMNAS_UNIDAD} FROM unidades WHERE conjunto_id = %s AND id = %s",
            (conjunto_id, unidad_id),
        )
        return _unidad(fila) if fila else None

    async def por_ubicacion(
        self, conjunto_id: UUID, torre_bloque: str, numero: str
    ) -> Unidad | None:
        fila = await self._uno(
            f"SELECT {_COLUMNAS_UNIDAD} FROM unidades "
            "WHERE conjunto_id = %s AND torre_bloque = %s AND numero = %s",
            (conjunto_id, torre_bloque, numero),
        )
        return _unidad(fila) if fila else None

    async def crear(self, nueva: NuevaUnidad) -> Unidad:
        fila = await self._uno_obligatorio(
            f"""
            INSERT INTO unidades (conjunto_id, torre_bloque, numero, tipo, coeficiente)
            VALUES (%s, %s, %s, %s, %s)
            RETURNING {_COLUMNAS_UNIDAD}
            """,
            (
                nueva.conjunto_id,
                nueva.torre_bloque,
                nueva.numero,
                str(nueva.tipo),
                nueva.coeficiente,
            ),
        )
        return _unidad(fila)

    async def actualizar(
        self, conjunto_id: UUID, unidad_id: UUID, torre_bloque: str, numero: str, tipo: TipoUnidad
    ) -> Unidad:
        fila = await self._uno_obligatorio(
            f"""
            UPDATE unidades SET torre_bloque = %s, numero = %s, tipo = %s
             WHERE conjunto_id = %s AND id = %s
            RETURNING {_COLUMNAS_UNIDAD}
            """,
            (torre_bloque, numero, str(tipo), conjunto_id, unidad_id),
        )
        return _unidad(fila)

    async def cambiar_coeficiente(
        self, conjunto_id: UUID, unidad_id: UUID, coeficiente: Decimal
    ) -> None:
        await self._ejecutar(
            "UPDATE unidades SET coeficiente = %s WHERE conjunto_id = %s AND id = %s",
            (coeficiente, conjunto_id, unidad_id),
        )

    async def cambiar_activa(self, conjunto_id: UUID, unidad_id: UUID, activa: bool) -> None:
        await self._ejecutar(
            "UPDATE unidades SET activa = %s WHERE conjunto_id = %s AND id = %s",
            (activa, conjunto_id, unidad_id),
        )

    async def torres(self, conjunto_id: UUID) -> Sequence[Torre]:
        filas = await self._todos(
            "SELECT torre_bloque, count(*) FILTER (WHERE activa) AS unidades FROM unidades "
            "WHERE conjunto_id = %s GROUP BY torre_bloque ORDER BY torre_bloque",
            (conjunto_id,),
        )
        return [Torre(nombre=f["torre_bloque"], unidades=int(f["unidades"])) for f in filas]

    async def renombrar_torre(self, conjunto_id: UUID, actual: str, nueva: str) -> int:
        return await self._ejecutar(
            "UPDATE unidades SET torre_bloque = %s WHERE conjunto_id = %s AND torre_bloque = %s",
            (nueva, conjunto_id, actual),
        )


class RepositorioMembresiasPostgres(RepositorioBase):
    async def crear(self, nueva: NuevaMembresia) -> Membresia:
        fila = await self._uno_obligatorio(
            """
            INSERT INTO membresias AS m (usuario_id, conjunto_id, unidad_id, rol,
                                         tipo_residente, reside_en_unidad, invitado_por_id,
                                         hogar_de_id, fecha_inicio, fecha_fin, acta_documento_id)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, coalesce(%s, current_date), %s, %s)
            RETURNING """
            + _COLUMNAS_MEMBRESIA,
            (
                nueva.usuario_id,
                nueva.conjunto_id,
                nueva.unidad_id,
                str(nueva.rol),
                str(nueva.tipo_residente) if nueva.tipo_residente else None,
                nueva.reside_en_unidad,
                nueva.invitado_por_id,
                nueva.hogar_de_id,
                nueva.fecha_inicio,
                nueva.fecha_fin,
                nueva.acta_documento_id,
            ),
        )
        membresia = _membresia(fila)
        if membresia.rol == Rol.RESIDENT and membresia.unidad_id is not None:
            # El historial de residencia arranca con el estado con el que se registró.
            await self._ejecutar(
                """
                INSERT INTO residencias_membresia (conjunto_id, unidad_id, membresia_id, reside,
                                                   desde, origen, registrado_por_id)
                VALUES (%s, %s, %s, %s, %s, 'REGISTRO', %s)
                """,
                (
                    membresia.conjunto_id,
                    membresia.unidad_id,
                    membresia.id,
                    membresia.reside_en_unidad,
                    membresia.fecha_inicio,
                    nueva.invitado_por_id,
                ),
            )
        return membresia

    async def activas_de_usuario(self, usuario_id: UUID) -> Sequence[MembresiaDetallada]:
        filas = await self._todos(
            f"""
            SELECT {_COLUMNAS_MEMBRESIA}, c.nombre AS conjunto_nombre,
                   u.torre_bloque AS unidad_torre, u.numero AS unidad_numero
              FROM membresias m
              JOIN conjuntos c ON c.id = m.conjunto_id AND c.activo
              LEFT JOIN unidades u ON u.id = m.unidad_id AND u.conjunto_id = m.conjunto_id
             WHERE m.usuario_id = %s AND m.activo
               AND m.fecha_inicio <= current_date
               AND (m.fecha_fin IS NULL OR m.fecha_fin >= current_date)
             ORDER BY c.nombre, m.rol
            """,
            (usuario_id,),
        )
        return [
            MembresiaDetallada(
                membresia=_membresia(fila),
                conjunto_nombre=fila["conjunto_nombre"],
                unidad_etiqueta=_etiqueta_unidad(fila),
            )
            for fila in filas
        ]

    async def activas_en_conjunto(self, usuario_id: UUID, conjunto_id: UUID) -> Sequence[Membresia]:
        filas = await self._todos(
            f"""
            SELECT {_COLUMNAS_MEMBRESIA}
              FROM membresias m
              JOIN conjuntos c ON c.id = m.conjunto_id AND c.activo
             WHERE m.usuario_id = %s AND m.conjunto_id = %s AND m.activo
               AND m.fecha_inicio <= current_date
               AND (m.fecha_fin IS NULL OR m.fecha_fin >= current_date)
            """,
            (usuario_id, conjunto_id),
        )
        return [_membresia(fila) for fila in filas]

    async def vigente_en_conjunto_inactivo(self, usuario_id: UUID, conjunto_id: UUID) -> bool:
        fila = await self._uno_obligatorio(
            """
            SELECT EXISTS (
                SELECT 1 FROM membresias m
                  JOIN conjuntos c ON c.id = m.conjunto_id AND NOT c.activo
                 WHERE m.usuario_id = %s AND m.conjunto_id = %s AND m.activo
                   AND m.fecha_inicio <= current_date
                   AND (m.fecha_fin IS NULL OR m.fecha_fin >= current_date)
            ) AS existe
            """,
            (usuario_id, conjunto_id),
        )
        return bool(fila["existe"])

    async def fin_de_arriendo_terminado(
        self, usuario_id: UUID, conjunto_id: UUID | None = None
    ) -> date | None:
        # Terminado: su fecha de fin ya pasó, o se cerró hoy mismo (un retiro anticipado). Una
        # membresía solo desactivada (reactivable) no cuenta.
        fila = await self._uno(
            """
            SELECT max(m.fecha_fin) AS fin
              FROM membresias m
              JOIN conjuntos c ON c.id = m.conjunto_id AND c.activo
              LEFT JOIN membresias t ON t.id = m.hogar_de_id
             WHERE m.usuario_id = %s AND (%s::uuid IS NULL OR m.conjunto_id = %s::uuid)
               AND m.rol = 'RESIDENT'
               AND (m.tipo_residente = 'ARRENDATARIO'
                    OR (m.tipo_residente = 'FAMILIAR' AND t.tipo_residente = 'ARRENDATARIO'))
               AND (m.fecha_fin < current_date
                    OR (m.terminada_en IS NOT NULL AND m.fecha_fin <= current_date))
            """,
            (usuario_id, conjunto_id, conjunto_id),
        )
        return fila["fin"] if fila else None

    async def por_id(self, conjunto_id: UUID, membresia_id: UUID) -> Membresia | None:
        fila = await self._uno(
            f"SELECT {_COLUMNAS_MEMBRESIA} FROM membresias m "
            "WHERE m.conjunto_id = %s AND m.id = %s",
            (conjunto_id, membresia_id),
        )
        return _membresia(fila) if fila else None

    async def miembros(self, conjunto_id: UUID) -> Sequence[MiembroConjunto]:
        filas = await self._todos(
            f"{_CONSULTA_MIEMBROS} WHERE m.conjunto_id = %s ORDER BY us.nombre_completo, m.rol",
            (conjunto_id,),
        )
        return [_miembro(fila) for fila in filas]

    async def cambiar_estado(
        self, conjunto_id: UUID, membresia_id: UUID, activo: bool
    ) -> Membresia:
        fila = await self._uno_obligatorio(
            "UPDATE membresias AS m SET activo = %s "
            "WHERE m.conjunto_id = %s AND m.id = %s RETURNING " + _COLUMNAS_MEMBRESIA,
            (activo, conjunto_id, membresia_id),
        )
        return _membresia(fila)

    async def existe_activa(self, usuario_id: UUID, conjunto_id: UUID, rol: Rol) -> bool:
        fila = await self._uno_obligatorio(
            "SELECT EXISTS (SELECT 1 FROM membresias WHERE usuario_id = %s "
            "AND conjunto_id = %s AND rol = %s AND activo) AS existe",
            (usuario_id, conjunto_id, str(rol)),
        )
        return bool(fila["existe"])

    async def contar_activas_de_usuario(self, usuario_id: UUID) -> int:
        fila = await self._uno_obligatorio(
            """
            SELECT count(*) AS total
              FROM membresias m
              JOIN conjuntos c ON c.id = m.conjunto_id AND c.activo
             WHERE m.usuario_id = %s AND m.activo
               AND (m.fecha_fin IS NULL OR m.fecha_fin >= current_date)
            """,
            (usuario_id,),
        )
        return int(fila["total"])

    async def buscar(
        self,
        conjunto_id: UUID,
        *,
        rol: Rol | None = None,
        unidad_id: UUID | None = None,
        tipo_residente: TipoResidente | None = None,
        hogar_de_id: UUID | None = None,
        solo_activas: bool = True,
        incluir_fuera_de_vigencia: bool = False,
    ) -> Sequence[MiembroConjunto]:
        # Cada filtro es un fragmento fijo; los valores van siempre como parámetros.
        condiciones = ["m.conjunto_id = %s"]
        parametros: list[object] = [conjunto_id]
        if rol is not None:
            condiciones.append("m.rol = %s")
            parametros.append(str(rol))
        if unidad_id is not None:
            condiciones.append("m.unidad_id = %s")
            parametros.append(unidad_id)
        if tipo_residente is not None:
            condiciones.append("m.tipo_residente = %s")
            parametros.append(str(tipo_residente))
        if hogar_de_id is not None:
            condiciones.append("m.hogar_de_id = %s")
            parametros.append(hogar_de_id)
        if solo_activas:
            condiciones.append("m.activo")
            if not incluir_fuera_de_vigencia:
                # Igual que ``activas_en_conjunto``: la membresía ya empezó y no ha terminado.
                condiciones.append("m.fecha_inicio <= current_date")
                condiciones.append("(m.fecha_fin IS NULL OR m.fecha_fin >= current_date)")
        filas = await self._todos(
            f"{_CONSULTA_MIEMBROS} WHERE {' AND '.join(condiciones)} "
            "ORDER BY us.nombre_completo, m.rol",
            parametros,
        )
        return [_miembro(fila) for fila in filas]

    async def miembro(self, conjunto_id: UUID, membresia_id: UUID) -> MiembroConjunto | None:
        fila = await self._uno(
            f"{_CONSULTA_MIEMBROS} WHERE m.conjunto_id = %s AND m.id = %s",
            (conjunto_id, membresia_id),
        )
        return _miembro(fila) if fila else None

    async def terminar(
        self, conjunto_id: UUID, membresia_id: UUID, fecha_fin: date, cuando: datetime
    ) -> None:
        await self._ejecutar(
            """
            UPDATE membresias
               SET activo = false, terminada_en = %s,
                   fecha_fin = greatest(fecha_inicio, least(coalesce(fecha_fin, %s), %s))
             WHERE conjunto_id = %s AND id = %s
            """,
            (cuando, fecha_fin, fecha_fin, conjunto_id, membresia_id),
        )
        # Su periodo de residencia se cierra en la misma fecha de fin.
        await self._ejecutar(
            """
            UPDATE residencias_membresia r
               SET hasta = greatest(r.desde, m.fecha_fin)
              FROM membresias m
             WHERE m.id = r.membresia_id AND r.conjunto_id = %s AND r.membresia_id = %s
               AND r.hasta IS NULL
            """,
            (conjunto_id, membresia_id),
        )

    async def cambiar_ve_finanzas(
        self, conjunto_id: UUID, membresia_id: UUID, ve_finanzas: bool
    ) -> None:
        await self._ejecutar(
            "UPDATE membresias SET ve_finanzas = %s WHERE conjunto_id = %s AND id = %s",
            (ve_finanzas, conjunto_id, membresia_id),
        )

    async def arriendos_vencidos(self, hoy: date) -> Sequence[Membresia]:
        filas = await self._todos(
            f"SELECT {_COLUMNAS_MEMBRESIA} FROM membresias m "
            "WHERE m.activo AND m.tipo_residente = 'ARRENDATARIO' AND m.fecha_fin < %s",
            (hoy,),
        )
        return [_membresia(fila) for fila in filas]

    async def cambiar_fin_arriendo(
        self, conjunto_id: UUID, membresia_id: UUID, fecha_fin: date
    ) -> None:
        # Los familiares del hogar heredaron la fecha del titular: la siguen, salvo el que
        # tenga una propia más corta que la nueva.
        await self._ejecutar(
            """
            UPDATE membresias f
               SET fecha_fin = %s
              FROM membresias t
             WHERE t.conjunto_id = %s AND t.id = %s
               AND f.conjunto_id = t.conjunto_id AND f.activo
               AND (f.id = t.id
                    OR (f.hogar_de_id = t.id
                        AND (f.fecha_fin IS NULL OR f.fecha_fin = t.fecha_fin
                             OR f.fecha_fin > %s)))
            """,
            (fecha_fin, conjunto_id, membresia_id, fecha_fin),
        )

    async def arriendos_por_vencer(self, hoy: date, hasta: date) -> Sequence[Membresia]:
        filas = await self._todos(
            f"SELECT {_COLUMNAS_MEMBRESIA} FROM membresias m "
            "WHERE m.activo AND m.tipo_residente = 'ARRENDATARIO' "
            "AND m.fecha_inicio <= %s AND m.fecha_fin BETWEEN %s AND %s "
            "AND m.aviso_vencimiento_para IS DISTINCT FROM m.fecha_fin "
            "ORDER BY m.fecha_fin",
            (hoy, hoy, hasta),
        )
        return [_membresia(fila) for fila in filas]

    async def marcar_aviso_vencimiento(
        self, conjunto_id: UUID, membresia_id: UUID, fecha_fin: date
    ) -> None:
        await self._ejecutar(
            "UPDATE membresias SET aviso_vencimiento_para = %s WHERE conjunto_id = %s AND id = %s",
            (fecha_fin, conjunto_id, membresia_id),
        )

    async def arriendos_por_aplicar(self, hoy: date) -> Sequence[Membresia]:
        filas = await self._todos(
            f"""
            SELECT {_COLUMNAS_MEMBRESIA}
              FROM membresias m
             WHERE m.activo AND m.tipo_residente = 'ARRENDATARIO'
               AND m.fecha_inicio <= %s AND m.fecha_fin >= %s
               AND EXISTS (
                   SELECT 1 FROM membresias p
                    WHERE p.conjunto_id = m.conjunto_id AND p.unidad_id = m.unidad_id
                      AND p.activo AND p.tipo_residente = 'PROPIETARIO' AND p.reside_en_unidad
                      AND NOT EXISTS (SELECT 1 FROM residencias_membresia r
                                       WHERE r.membresia_id = p.id AND r.arriendo_id = m.id))
             ORDER BY m.fecha_inicio, m.id
            """,
            (hoy, hoy),
        )
        return [_membresia(fila) for fila in filas]

    async def historial_residencia(
        self, conjunto_id: UUID, unidad_id: UUID
    ) -> Sequence[PeriodoResidencia]:
        filas = await self._todos(
            f"{_CONSULTA_RESIDENCIAS} WHERE r.conjunto_id = %s AND r.unidad_id = %s "
            "ORDER BY r.desde DESC, r.registrado_en DESC, us.nombre_completo",
            (conjunto_id, unidad_id),
        )
        return [_periodo_residencia(fila) for fila in filas]

    async def residencia_abierta(
        self, conjunto_id: UUID, membresia_id: UUID
    ) -> PeriodoResidencia | None:
        fila = await self._uno(
            f"{_CONSULTA_RESIDENCIAS} WHERE r.conjunto_id = %s AND r.membresia_id = %s "
            "AND r.hasta IS NULL",
            (conjunto_id, membresia_id),
        )
        return _periodo_residencia(fila) if fila else None

    async def residencias_por_arriendo(
        self, conjunto_id: UUID, arriendo_id: UUID
    ) -> Sequence[PeriodoResidencia]:
        filas = await self._todos(
            f"{_CONSULTA_RESIDENCIAS} WHERE r.conjunto_id = %s AND r.arriendo_id = %s "
            "ORDER BY us.nombre_completo",
            (conjunto_id, arriendo_id),
        )
        return [_periodo_residencia(fila) for fila in filas]

    async def cambiar_residencia(
        self,
        conjunto_id: UUID,
        membresia_id: UUID,
        reside: bool,
        desde: date,
        origen: OrigenResidencia,
        motivo: str | None,
        arriendo_id: UUID | None,
        registrado_por_id: UUID | None,
    ) -> None:
        await self._ejecutar(
            "UPDATE membresias SET reside_en_unidad = %s WHERE conjunto_id = %s AND id = %s",
            (reside, conjunto_id, membresia_id),
        )
        await self._ejecutar(
            """
            UPDATE residencias_membresia SET hasta = greatest(desde, %s)
             WHERE conjunto_id = %s AND membresia_id = %s AND hasta IS NULL
            """,
            (desde, conjunto_id, membresia_id),
        )
        await self._ejecutar(
            """
            INSERT INTO residencias_membresia (conjunto_id, unidad_id, membresia_id, reside,
                                               desde, origen, motivo, arriendo_id,
                                               registrado_por_id)
            SELECT m.conjunto_id, m.unidad_id, m.id, %s, %s, %s, %s, %s, %s
              FROM membresias m
             WHERE m.conjunto_id = %s AND m.id = %s
            """,
            (
                reside,
                desde,
                str(origen),
                motivo,
                arriendo_id,
                registrado_por_id,
                conjunto_id,
                membresia_id,
            ),
        )


class RepositorioAuditoriaPostgres(RepositorioBase):
    async def registrar(self, evento: EventoAuditoria) -> None:
        await self._conexion.execute(
            """
            INSERT INTO audit_log (conjunto_id, usuario_id, accion, entidad, entidad_id, datos)
            VALUES (%s, %s, %s, %s, %s, %s)
            """,
            (
                evento.conjunto_id,
                evento.usuario_id,
                evento.accion,
                evento.entidad,
                evento.entidad_id,
                Jsonb(evento.datos),
            ),
        )


class UnidadDeTrabajoPostgres:
    """Repositorios que comparten la conexión y la transacción de la petición."""

    def __init__(self, conexion: AsyncConnection[Fila]) -> None:  # noqa: PLR0915 - un repositorio por línea
        self.usuarios = RepositorioUsuariosPostgres(conexion)
        self.politicas = RepositorioPoliticasPostgres(conexion)
        self.conjuntos = RepositorioConjuntosPostgres(conexion)
        self.unidades = RepositorioUnidadesPostgres(conexion)
        self.membresias = RepositorioMembresiasPostgres(conexion)
        self.auditoria = RepositorioAuditoriaPostgres(conexion)
        self.archivos = RepositorioArchivosPostgres(conexion)
        self.documentos = RepositorioDocumentosPostgres(conexion)
        self.vehiculos = RepositorioVehiculosPostgres(conexion)
        self.requisitos_vehiculo = RepositorioRequisitosVehiculoPostgres(conexion)
        self.mascotas = RepositorioMascotasPostgres(conexion)
        self.solicitudes = RepositorioSolicitudesPostgres(conexion)
        self.correos = RepositorioCorreosPostgres(conexion)
        self.configuracion_porteria = RepositorioConfiguracionPorteriaPostgres(conexion)
        self.visitas = RepositorioVisitasPostgres(conexion)
        self.accesos = RepositorioAccesosPostgres(conexion)
        self.correspondencia = RepositorioCorrespondenciaPostgres(conexion)
        self.minuta = RepositorioMinutaPostgres(conexion)
        self.trasteos = RepositorioTrasteosPostgres(conexion)
        self.llamadas = RepositorioLlamadasPostgres(conexion)
        self.suscripciones_push = RepositorioSuscripcionesPushPostgres(conexion)
        self.configuracion_parqueaderos = RepositorioConfiguracionParqueaderosPostgres(conexion)
        self.parqueaderos = RepositorioParqueaderosPostgres(conexion)
        self.ocupaciones = RepositorioOcupacionesPostgres(conexion)
        self.configuracion_recaudo = RepositorioConfiguracionRecaudoPostgres(conexion)
        self.cobros = RepositorioCobrosPostgres(conexion)
        self.turnos_caja = RepositorioTurnosCajaPostgres(conexion)
        self.configuracion_cartera = RepositorioConfiguracionCarteraPostgres(conexion)
        self.tasas_referencia = RepositorioTasasReferenciaPostgres(conexion)
        self.cuentas_cobro = RepositorioCuentasCobroPostgres(conexion)
        self.pagos_cuota = RepositorioPagosCuotaPostgres(conexion)
        self.fondo = RepositorioFondoPostgres(conexion)
        self.extractos = RepositorioExtractosPostgres(conexion)
        self.certificados = RepositorioCertificadosPostgres(conexion)
        self.documentos_generados = RepositorioDocumentosGeneradosPostgres(conexion)
        self.eventos = PublicadorEventosPostgres(conexion)
        self.zonas = RepositorioZonasPostgres(conexion)
        self.reservas = RepositorioReservasPostgres(conexion)
        self.comunicados = RepositorioComunicadosPostgres(conexion)
        self.pqrs = RepositorioPqrsPostgres(conexion)
        self.convivencia = RepositorioConvivenciaPostgres(conexion)
        self.proveedores = RepositorioProveedoresPostgres(conexion)
        self.contratos = RepositorioContratosPostgres(conexion)
        self.polizas = RepositorioPolizasPostgres(conexion)
        self.mantenimiento = RepositorioMantenimientoPostgres(conexion)
        self.egresos = RepositorioEgresosPostgres(conexion)
        self.presupuestos = RepositorioPresupuestosPostgres(conexion)
        self.radicacion = RepositorioRadicacionPostgres(conexion)
        self.asambleas = RepositorioAsambleasPostgres(conexion)
        self.comercio = RepositorioComercioPostgres(conexion)
        self.domicilios = RepositorioDomiciliosPostgres(conexion)
        self.referencias_secretos = RepositorioReferenciasSecretosPostgres(conexion)
        self.alertas = RepositorioAlertasPostgres(conexion)
        self.auditores = RepositorioAuditoresPostgres(conexion)
        self.hallazgos = RepositorioHallazgosPostgres(conexion)
        self.accesos_sensibles = RepositorioAccesosSensiblesPostgres(conexion)
        self.contabilidad = RepositorioContabilidadPostgres(conexion)
        self.informes = RepositorioInformesPostgres(conexion)
        self.suscripciones = RepositorioSuscripcionesPostgres(conexion)
        self.fraude = RepositorioFraudePostgres(conexion)
        self.avisos_push = RepositorioAvisosPushPostgres(conexion)
        self.notificaciones = RepositorioNotificacionesPostgres(conexion)
        self.retencion = RepositorioRetencionPostgres(conexion)
        self.derechos_titular = RepositorioDerechosTitularPostgres(conexion)
        self.vitrina = RepositorioVitrinaPostgres(conexion)
        self.cambios_consejo = RepositorioCambiosConsejoPostgres(conexion)
        self.licitaciones = RepositorioLicitacionesPostgres(conexion)
        self.anuncios = RepositorioAnunciosPostgres(conexion)
        self.reservas_externas = RepositorioReservasExternasPostgres(conexion)
        self._conexion = conexion
        self._efectos = EfectosDiferidos()

    @asynccontextmanager
    async def punto_de_guardado(self) -> AsyncIterator[None]:
        marca = self._efectos.marca()
        try:
            async with self._conexion.transaction():
                yield
        except BaseException:
            await self._efectos.revertir_desde(marca)
            raise

    def al_confirmar(self, efecto: Efecto) -> None:
        self._efectos.al_confirmar(efecto)

    def al_revertir(self, compensacion: Efecto) -> None:
        self._efectos.al_revertir(compensacion)

    async def revertir_efectos(self) -> None:
        """Ejecuta las compensaciones pendientes: la transacción se revirtió."""
        await self._efectos.revertir()

    async def confirmar_efectos(self) -> None:
        """La transacción se confirmó: las compensaciones ya no aplican."""
        await self._efectos.confirmar()


@asynccontextmanager
async def transaccion(conexion: AsyncConnection[Fila]) -> AsyncIterator[UnidadDeTrabajoPostgres]:
    """Unidad de trabajo en una transacción: si se revierte, compensa los efectos externos que
    registró (por ejemplo, borra del almacenamiento los archivos que alcanzó a subir)."""
    uow = UnidadDeTrabajoPostgres(conexion)
    try:
        async with conexion.transaction():
            yield uow
    except BaseException:
        await uow.revertir_efectos()
        raise
    await uow.confirmar_efectos()
