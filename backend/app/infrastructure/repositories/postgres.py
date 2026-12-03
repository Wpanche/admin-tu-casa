"""Repositorios en PostgreSQL con SQL explícito (sin ORM).

Todas las consultas son parametrizadas. Los métodos sobre datos de un
conjunto reciben siempre ``conjunto_id`` y lo usan en el ``WHERE``.
"""

from collections.abc import Sequence
from datetime import datetime
from uuid import UUID

from psycopg import AsyncConnection
from psycopg.rows import DictRow
from psycopg.types.json import Jsonb

from app.domain.entidades import (
    Conjunto,
    EventoAuditoria,
    Membresia,
    MembresiaDetallada,
    MiembroConjunto,
    NuevaMembresia,
    NuevaPoliticaDatos,
    NuevoConjunto,
    NuevoUsuario,
    PoliticaDatos,
    Unidad,
    Usuario,
)
from app.domain.enums import ROLES_DE_CONTROL, EtapaConjunto, Rol, TipoResidente, TipoUnidad

Fila = DictRow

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
    "m.reside_en_unidad, m.fecha_inicio, m.fecha_fin, m.activo"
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
    )


def _etiqueta_unidad(fila: Fila) -> str | None:
    numero = fila.get("unidad_numero")
    if numero is None:
        return None
    torre = fila.get("unidad_torre") or ""
    return f"{torre} {numero}".strip()


class _Repositorio:
    def __init__(self, conexion: AsyncConnection[Fila]) -> None:
        self._conexion = conexion

    async def _uno(self, sql: str, parametros: Sequence[object] = ()) -> Fila | None:
        cursor = await self._conexion.execute(sql, parametros)
        return await cursor.fetchone()

    async def _uno_obligatorio(self, sql: str, parametros: Sequence[object] = ()) -> Fila:
        fila = await self._uno(sql, parametros)
        if fila is None:
            raise LookupError("La consulta no devolvió filas")
        return fila

    async def _todos(self, sql: str, parametros: Sequence[object] = ()) -> list[Fila]:
        cursor = await self._conexion.execute(sql, parametros)
        return await cursor.fetchall()


class RepositorioUsuariosPostgres(_Repositorio):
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

    async def tiene_membresia_de_control(self, usuario_id: UUID) -> bool:
        fila = await self._uno_obligatorio(
            "SELECT EXISTS (SELECT 1 FROM membresias "
            "WHERE usuario_id = %s AND activo AND rol = ANY(%s)) AS existe",
            (usuario_id, [str(rol) for rol in ROLES_DE_CONTROL]),
        )
        return bool(fila["existe"])


class RepositorioPoliticasPostgres(_Repositorio):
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


class RepositorioConjuntosPostgres(_Repositorio):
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
        fila = await self._uno(f"SELECT {_COLUMNAS_CONJUNTO} FROM conjuntos WHERE nit = %s", (nit,))
        return _conjunto(fila) if fila else None

    async def listar(self) -> Sequence[Conjunto]:
        filas = await self._todos(f"SELECT {_COLUMNAS_CONJUNTO} FROM conjuntos ORDER BY nombre")
        return [_conjunto(fila) for fila in filas]


class RepositorioUnidadesPostgres(_Repositorio):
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


class RepositorioMembresiasPostgres(_Repositorio):
    async def crear(self, nueva: NuevaMembresia) -> Membresia:
        fila = await self._uno_obligatorio(
            """
            INSERT INTO membresias AS m (usuario_id, conjunto_id, unidad_id, rol,
                                         tipo_residente, reside_en_unidad, invitado_por_id)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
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
            ),
        )
        return _membresia(fila)

    async def activas_de_usuario(self, usuario_id: UUID) -> Sequence[MembresiaDetallada]:
        filas = await self._todos(
            f"""
            SELECT {_COLUMNAS_MEMBRESIA}, c.nombre AS conjunto_nombre,
                   u.torre_bloque AS unidad_torre, u.numero AS unidad_numero
              FROM membresias m
              JOIN conjuntos c ON c.id = m.conjunto_id AND c.activo
              LEFT JOIN unidades u ON u.id = m.unidad_id AND u.conjunto_id = m.conjunto_id
             WHERE m.usuario_id = %s AND m.activo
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

    async def por_id(self, conjunto_id: UUID, membresia_id: UUID) -> Membresia | None:
        fila = await self._uno(
            f"SELECT {_COLUMNAS_MEMBRESIA} FROM membresias m "
            "WHERE m.conjunto_id = %s AND m.id = %s",
            (conjunto_id, membresia_id),
        )
        return _membresia(fila) if fila else None

    async def miembros(self, conjunto_id: UUID) -> Sequence[MiembroConjunto]:
        filas = await self._todos(
            f"""
            SELECT {_COLUMNAS_MEMBRESIA},
                   us.id AS us_id, us.cognito_sub AS us_cognito_sub, us.email::text AS us_email,
                   us.nombre_completo AS us_nombre_completo, us.telefono AS us_telefono,
                   us.documento_identidad AS us_documento_identidad, us.activo AS us_activo,
                   u.torre_bloque AS unidad_torre, u.numero AS unidad_numero
              FROM membresias m
              JOIN usuarios us ON us.id = m.usuario_id
              LEFT JOIN unidades u ON u.id = m.unidad_id AND u.conjunto_id = m.conjunto_id
             WHERE m.conjunto_id = %s
             ORDER BY us.nombre_completo, m.rol
            """,
            (conjunto_id,),
        )
        return [
            MiembroConjunto(
                membresia=_membresia(fila),
                usuario=_usuario(fila, prefijo="us_"),
                unidad_etiqueta=_etiqueta_unidad(fila),
            )
            for fila in filas
        ]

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
            "SELECT count(*) AS total FROM membresias WHERE usuario_id = %s AND activo",
            (usuario_id,),
        )
        return int(fila["total"])


class RepositorioAuditoriaPostgres(_Repositorio):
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

    def __init__(self, conexion: AsyncConnection[Fila]) -> None:
        self.usuarios = RepositorioUsuariosPostgres(conexion)
        self.politicas = RepositorioPoliticasPostgres(conexion)
        self.conjuntos = RepositorioConjuntosPostgres(conexion)
        self.unidades = RepositorioUnidadesPostgres(conexion)
        self.membresias = RepositorioMembresiasPostgres(conexion)
        self.auditoria = RepositorioAuditoriaPostgres(conexion)
