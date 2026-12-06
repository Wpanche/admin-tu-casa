"""Repositorios PostgreSQL de los propietarios auditores (inscripciones, sorteos y turnos),
los hallazgos y el registro de accesos a datos sensibles."""

from collections.abc import Sequence
from datetime import date, datetime
from uuid import UUID

from psycopg.types.json import Jsonb

from app.domain.enums import (
    EstadoCompromisoSorteo,
    EstadoHallazgo,
    EstadoTurnoAuditoria,
    Rol,
    SeveridadHallazgo,
    TipoEvidencia,
)
from app.domain.transparencia import (
    AccesoSensible,
    Candidato,
    CompromisoSorteoAuditoria,
    ConfiguracionAuditoria,
    Evidencia,
    Hallazgo,
    Inscripcion,
    NuevoCompromisoAuditoria,
    NuevoHallazgo,
    NuevoTurno,
    RespuestaHallazgo,
    TurnoAuditoria,
)
from app.infrastructure.repositories.base import ETIQUETA_UNIDAD, Fila, Filtros, RepositorioBase
from app.infrastructure.repositories.comunidad import RepositorioConConsecutivos

# Los hallazgos se numeran de forma continua en el conjunto (no se reinician por año).
_CONSECUTIVO_HALLAZGO = "HALLAZGO"
_SIN_ANIO = 0

_CONSULTA_INSCRIPCIONES = f"""
    SELECT i.*, us.nombre_completo AS usuario_nombre, {ETIQUETA_UNIDAD}
      FROM inscripciones_auditoria i
      JOIN usuarios us ON us.id = i.usuario_id
      JOIN unidades un ON un.id = i.unidad_id
"""

_CONSULTA_TURNOS = """
    SELECT t.*, us.nombre_completo AS auditor_nombre
      FROM turnos_auditoria t
      JOIN usuarios us ON us.id = t.auditor_id
"""

# Sigue siendo propietario de la unidad y no tiene un rol de administración, consejo o
# revisoría. ``{alias}`` aporta conjunto_id, usuario_id y unidad_id.
_SIGUE_HABILITADO = """
    EXISTS (
        SELECT 1 FROM membresias m
         WHERE m.usuario_id = {alias}.usuario_id AND m.conjunto_id = {alias}.conjunto_id
           AND m.unidad_id = {alias}.unidad_id AND m.rol = 'RESIDENT'
           AND m.tipo_residente = 'PROPIETARIO' AND m.activo
           AND m.fecha_inicio <= %(hoy)s
           AND (m.fecha_fin IS NULL OR m.fecha_fin >= %(hoy)s))
    AND NOT EXISTS (
        SELECT 1 FROM membresias m
         WHERE m.usuario_id = {alias}.usuario_id AND m.conjunto_id = {alias}.conjunto_id
           AND m.rol IN ('ADMIN', 'CONSEJO', 'REVISOR_FISCAL') AND m.activo
           AND (m.fecha_fin IS NULL OR m.fecha_fin >= %(hoy)s))
"""

# Turnos cumplidos (aceptados) y último periodo auditado, para la rotación.
_HISTORIAL_TURNOS = """
    (SELECT count(*) FROM turnos_auditoria t
      WHERE t.conjunto_id = %(conjunto)s AND t.auditor_id = us.id
        AND t.aceptado_en IS NOT NULL) AS turnos,
    (SELECT max(t.periodo) FROM turnos_auditoria t
      WHERE t.conjunto_id = %(conjunto)s AND t.auditor_id = us.id
        AND t.aceptado_en IS NOT NULL) AS ultimo_periodo
"""

_CONSULTA_HALLAZGOS = """
    SELECT h.*, us.nombre_completo AS autor_nombre
      FROM hallazgos_auditoria h
      JOIN usuarios us ON us.id = h.autor_id
"""


def _candidato(f: Fila) -> Candidato:
    return Candidato(
        usuario_id=f["usuario_id"],
        unidad_id=f["unidad_id"],
        turnos=int(f["turnos"]),
        ultimo_periodo=f["ultimo_periodo"],
        documento=f["documento"],
    )


def _inscripcion(f: Fila) -> Inscripcion:
    return Inscripcion(
        id=f["id"],
        conjunto_id=f["conjunto_id"],
        usuario_id=f["usuario_id"],
        usuario_nombre=f["usuario_nombre"],
        unidad_id=f["unidad_id"],
        unidad_etiqueta=f["unidad_etiqueta"],
        inscrita_en=f["inscrita_en"],
        activa=f["activa"],
        retirada_en=f["retirada_en"],
    )


def _turno(f: Fila) -> TurnoAuditoria:
    return TurnoAuditoria(
        id=f["id"],
        conjunto_id=f["conjunto_id"],
        periodo=f["periodo"],
        auditor_id=f["auditor_id"],
        auditor_nombre=f["auditor_nombre"],
        unidad_id=f["unidad_id"],
        semilla=f["sorteo_semilla"],
        candidatos=f["candidatos"],
        estado=EstadoTurnoAuditoria(f["estado"]),
        sorteado_en=f["sorteado_en"],
        acepta_antes_de=f["acepta_antes_de"],
        inicio=f["inicio"],
        fin=f["fin"],
        fin_cierre=f["fin_cierre"],
        aceptado_en=f["aceptado_en"],
        declinado_en=f["declinado_en"],
        membresia_id=f["membresia_id"],
        informe_cierre=f["informe_cierre"],
        cerrado_en=f["cerrado_en"],
        compromiso_id=f["compromiso_id"],
    )


_COLUMNAS_COMPROMISO = (
    "id, conjunto_id, periodo, publicado_en, ejecutable_desde, hash, semilla, candidatos, "
    "lista_canonica, estado, ejecutado_en, anulado_en, anulado_por_id, motivo_anulacion"
)


def _compromiso(f: Fila) -> CompromisoSorteoAuditoria:
    return CompromisoSorteoAuditoria(
        id=f["id"],
        conjunto_id=f["conjunto_id"],
        periodo=f["periodo"],
        publicado_en=f["publicado_en"],
        ejecutable_desde=f["ejecutable_desde"],
        hash=f["hash"],
        semilla=f["semilla"],
        candidatos=tuple(
            Candidato(
                usuario_id=UUID(c["usuarioId"]),
                unidad_id=UUID(c["unidadId"]),
                turnos=int(c["turnos"]),
                ultimo_periodo=c["ultimoPeriodo"],
            )
            for c in f["candidatos"]
        ),
        lista_canonica=f["lista_canonica"],
        estado=EstadoCompromisoSorteo(f["estado"]),
        ejecutado_en=f["ejecutado_en"],
        anulado_en=f["anulado_en"],
        anulado_por_id=f["anulado_por_id"],
        motivo_anulacion=f["motivo_anulacion"],
    )


def _hallazgo(f: Fila) -> Hallazgo:
    return Hallazgo(
        id=f["id"],
        conjunto_id=f["conjunto_id"],
        numero=f["numero"],
        autor_id=f["autor_id"],
        autor_nombre=f["autor_nombre"],
        rol_autor=Rol(f["rol_autor"]),
        turno_id=f["turno_id"],
        titulo=f["titulo"],
        descripcion=f["descripcion"],
        evidencias=tuple(
            Evidencia(tipo=TipoEvidencia(e["tipo"]), id=UUID(e["id"])) for e in f["evidencias"]
        ),
        severidad=SeveridadHallazgo(f["severidad"]),
        estado=EstadoHallazgo(f["estado"]),
        fecha_limite_respuesta=f["fecha_limite_respuesta"],
        respondido_en=f["respondido_en"],
        publicado=f["publicado_a_propietarios"],
        publicado_en=f["publicado_en"],
        cerrado_en=f["cerrado_en"],
        creado_en=f["creado_en"],
    )


class RepositorioAuditoresPostgres(RepositorioBase):
    # -- configuración --------------------------------------------------------------------

    async def configuracion(self, conjunto_id: UUID) -> ConfiguracionAuditoria:
        f = await self._uno_obligatorio(
            "SELECT * FROM configuracion_auditoria WHERE conjunto_id = %s", (conjunto_id,)
        )
        return ConfiguracionAuditoria(
            conjunto_id=f["conjunto_id"],
            auditores_por_mes=f["auditores_por_mes"],
            dias_aceptar=f["dias_aceptar"],
            dias_cierre=f["dias_cierre"],
            dias_respuesta_hallazgo=f["dias_respuesta_hallazgo"],
            excluir_en_mora=f["excluir_en_mora"],
            umbral_exoneracion=(
                int(f["umbral_exoneracion"]) if f["umbral_exoneracion"] is not None else None
            ),
            dias_respaldo_pagos=f["dias_respaldo_pagos"],
            dias_ligar_debitos=f["dias_ligar_debitos"],
            horas_compromiso_sorteo=f["horas_compromiso_sorteo"],
        )

    async def guardar_configuracion(self, c: ConfiguracionAuditoria) -> None:
        await self._ejecutar(
            """
            UPDATE configuracion_auditoria
               SET auditores_por_mes = %s, dias_aceptar = %s, dias_cierre = %s,
                   dias_respuesta_hallazgo = %s, excluir_en_mora = %s, umbral_exoneracion = %s,
                   dias_respaldo_pagos = %s, dias_ligar_debitos = %s,
                   horas_compromiso_sorteo = %s
             WHERE conjunto_id = %s
            """,
            (
                c.auditores_por_mes,
                c.dias_aceptar,
                c.dias_cierre,
                c.dias_respuesta_hallazgo,
                c.excluir_en_mora,
                c.umbral_exoneracion,
                c.dias_respaldo_pagos,
                c.dias_ligar_debitos,
                c.horas_compromiso_sorteo,
                c.conjunto_id,
            ),
        )

    # -- inscripciones --------------------------------------------------------------------

    async def inscribir(
        self, conjunto_id: UUID, usuario_id: UUID, unidad_id: UUID, cuando: datetime
    ) -> Inscripcion | None:
        f = await self._uno(
            """
            INSERT INTO inscripciones_auditoria (conjunto_id, usuario_id, unidad_id, inscrita_en)
            VALUES (%s, %s, %s, %s)
            ON CONFLICT (conjunto_id, usuario_id) WHERE activa DO NOTHING
            RETURNING id
            """,
            (conjunto_id, usuario_id, unidad_id, cuando),
        )
        if f is None:
            return None
        fila = await self._uno_obligatorio(f"{_CONSULTA_INSCRIPCIONES} WHERE i.id = %s", (f["id"],))
        return _inscripcion(fila)

    async def retirar(self, conjunto_id: UUID, usuario_id: UUID, cuando: datetime) -> bool:
        filas = await self._ejecutar(
            "UPDATE inscripciones_auditoria SET activa = false, retirada_en = %s "
            "WHERE conjunto_id = %s AND usuario_id = %s AND activa",
            (cuando, conjunto_id, usuario_id),
        )
        return filas > 0

    async def inscripciones(
        self, conjunto_id: UUID, *, usuario_id: UUID | None = None
    ) -> Sequence[Inscripcion]:
        filtros = Filtros("i.conjunto_id = %s AND i.activa", conjunto_id)
        if usuario_id is not None:
            filtros.y("i.usuario_id = %s", usuario_id)
        filas = await self._todos(
            f"{_CONSULTA_INSCRIPCIONES} WHERE {filtros.sql} ORDER BY i.inscrita_en",
            filtros.parametros,
        )
        return [_inscripcion(f) for f in filas]

    async def candidatos(self, conjunto_id: UUID, hoy: date) -> Sequence[Candidato]:
        filas = await self._todos(
            f"""
            SELECT i.usuario_id, i.unidad_id, us.documento_identidad AS documento,
                   {_HISTORIAL_TURNOS}
              FROM inscripciones_auditoria i
              JOIN usuarios us ON us.id = i.usuario_id AND us.activo
             WHERE i.conjunto_id = %(conjunto)s AND i.activa
               AND {_SIGUE_HABILITADO.format(alias="i")}
            """,
            {"conjunto": conjunto_id, "hoy": hoy},
        )
        return [_candidato(f) for f in filas]

    async def situacion(
        self, conjunto_id: UUID, usuario_id: UUID, unidad_id: UUID, hoy: date
    ) -> Candidato | None:
        fila = await self._uno(
            f"""
            SELECT x.usuario_id, x.unidad_id, us.documento_identidad AS documento,
                   {_HISTORIAL_TURNOS}
              FROM (SELECT %(conjunto)s::uuid AS conjunto_id, %(usuario)s::uuid AS usuario_id,
                           %(unidad)s::uuid AS unidad_id) x
              JOIN usuarios us ON us.id = x.usuario_id AND us.activo
             WHERE {_SIGUE_HABILITADO.format(alias="x")}
            """,
            {"conjunto": conjunto_id, "usuario": usuario_id, "unidad": unidad_id, "hoy": hoy},
        )
        return _candidato(fila) if fila else None

    async def compromiso_vigente(self, usuario_id: UUID) -> bool:
        fila = await self._uno(
            """
            SELECT EXISTS (SELECT 1 FROM inscripciones_auditoria
                            WHERE usuario_id = %(u)s AND activa)
                OR EXISTS (SELECT 1 FROM turnos_auditoria
                            WHERE auditor_id = %(u)s AND estado IN ('ASIGNADO', 'ACEPTADO'))
                   AS vigente
            """,
            {"u": usuario_id},
        )
        return bool(fila and fila["vigente"])

    async def documentos_proveedores(self, conjunto_id: UUID, desde: date) -> set[str]:
        filas = await self._todos(
            """
            SELECT DISTINCT split_part(p.nit, '-', 1) AS documento
              FROM egresos e JOIN proveedores p ON p.id = e.proveedor_id
             WHERE e.conjunto_id = %s AND e.fecha >= %s AND e.estado <> 'ANULADO'
            """,
            (conjunto_id, desde),
        )
        return {str(f["documento"]) for f in filas}

    # -- turnos ---------------------------------------------------------------------------

    async def crear_turno(self, nuevo: NuevoTurno) -> TurnoAuditoria:
        f = await self._uno_obligatorio(
            """
            INSERT INTO turnos_auditoria (conjunto_id, periodo, auditor_id, unidad_id,
                sorteo_semilla, candidatos, estado, sorteado_en, acepta_antes_de, inicio, fin,
                fin_cierre, compromiso_id)
            VALUES (%s, %s, %s, %s, %s, %s, 'ASIGNADO', %s, %s, %s, %s, %s, %s)
            RETURNING id
            """,
            (
                nuevo.conjunto_id,
                nuevo.periodo,
                nuevo.auditor_id,
                nuevo.unidad_id,
                nuevo.semilla,
                Jsonb([dict(c) for c in nuevo.candidatos]),
                nuevo.sorteado_en,
                nuevo.acepta_antes_de,
                nuevo.inicio,
                nuevo.fin,
                nuevo.fin_cierre,
                nuevo.compromiso_id,
            ),
        )
        turno = await self.turno(nuevo.conjunto_id, f["id"])
        if turno is None:
            raise LookupError("El turno recién creado no existe")
        return turno

    async def turno(
        self, conjunto_id: UUID, turno_id: UUID, *, bloquear: bool = False
    ) -> TurnoAuditoria | None:
        bloqueo = " FOR UPDATE OF t" if bloquear else ""
        f = await self._uno(
            f"{_CONSULTA_TURNOS} WHERE t.id = %s AND t.conjunto_id = %s{bloqueo}",
            (turno_id, conjunto_id),
        )
        return _turno(f) if f else None

    async def turnos(
        self,
        conjunto_id: UUID,
        *,
        periodo: str | None = None,
        auditor_id: UUID | None = None,
    ) -> Sequence[TurnoAuditoria]:
        filtros = Filtros("t.conjunto_id = %s", conjunto_id)
        if periodo is not None:
            filtros.y("t.periodo = %s", periodo)
        if auditor_id is not None:
            filtros.y("t.auditor_id = %s", auditor_id)
        filas = await self._todos(
            f"{_CONSULTA_TURNOS} WHERE {filtros.sql} "
            "ORDER BY t.periodo DESC, t.sorteado_en DESC LIMIT 500",
            filtros.parametros,
        )
        return [_turno(f) for f in filas]

    async def aceptar(self, turno_id: UUID, membresia_id: UUID, cuando: datetime) -> None:
        await self._ejecutar(
            "UPDATE turnos_auditoria SET estado = 'ACEPTADO', aceptado_en = %s, "
            "membresia_id = %s WHERE id = %s",
            (cuando, membresia_id, turno_id),
        )

    async def declinar(self, turno_id: UUID, cuando: datetime) -> bool:
        # Solo un turno que sigue ASIGNADO: si el sorteado lo aceptó mientras tanto, no se toca.
        return (
            await self._ejecutar(
                "UPDATE turnos_auditoria SET estado = 'DECLINADO', declinado_en = %s "
                "WHERE id = %s AND estado = 'ASIGNADO'",
                (cuando, turno_id),
            )
            == 1
        )

    async def cerrar(self, turno_id: UUID, informe: str, cuando: datetime) -> None:
        await self._ejecutar(
            "UPDATE turnos_auditoria SET estado = 'CERRADO', informe_cierre = %s, "
            "cerrado_en = %s WHERE id = %s",
            (informe, cuando, turno_id),
        )

    async def marcar_sin_cierre(self, turno_id: UUID) -> bool:
        # Solo un turno que sigue ACEPTADO: si el auditor lo cerró mientras tanto, no se toca.
        return (
            await self._ejecutar(
                "UPDATE turnos_auditoria SET estado = 'SIN_CIERRE' "
                "WHERE id = %s AND estado = 'ACEPTADO'",
                (turno_id,),
            )
            == 1
        )

    async def asignados_vencidos(self, ahora: datetime) -> Sequence[TurnoAuditoria]:
        filas = await self._todos(
            f"{_CONSULTA_TURNOS} WHERE t.estado = 'ASIGNADO' AND t.acepta_antes_de < %s "
            "ORDER BY t.acepta_antes_de LIMIT 1000",
            (ahora,),
        )
        return [_turno(f) for f in filas]

    async def vigentes(self, hoy: date) -> Sequence[TurnoAuditoria]:
        filas = await self._todos(
            f"{_CONSULTA_TURNOS} WHERE t.estado IN ('ASIGNADO', 'ACEPTADO') "
            "AND t.fin_cierre >= %s ORDER BY t.conjunto_id, t.periodo LIMIT 5000",
            (hoy,),
        )
        return [_turno(f) for f in filas]

    async def revocar(self, turno_id: UUID) -> bool:
        # Solo un turno que sigue ACEPTADO: si el auditor lo cerró mientras tanto, no se toca.
        return (
            await self._ejecutar(
                "UPDATE turnos_auditoria SET estado = 'REVOCADO' "
                "WHERE id = %s AND estado = 'ACEPTADO'",
                (turno_id,),
            )
            == 1
        )

    async def aceptados_sin_cierre(self, hoy: date) -> Sequence[TurnoAuditoria]:
        filas = await self._todos(
            f"{_CONSULTA_TURNOS} WHERE t.estado = 'ACEPTADO' AND t.fin_cierre < %s "
            "ORDER BY t.fin_cierre LIMIT 1000",
            (hoy,),
        )
        return [_turno(f) for f in filas]

    async def extender_membresia(self, membresia_id: UUID, fecha_fin: date) -> None:
        await self._ejecutar(
            "UPDATE membresias SET fecha_fin = greatest(fecha_fin, %s) WHERE id = %s",
            (fecha_fin, membresia_id),
        )

    # -- compromisos de sorteo ------------------------------------------------------------

    async def publicar_compromiso(
        self, nuevo: NuevoCompromisoAuditoria
    ) -> CompromisoSorteoAuditoria | None:
        f = await self._uno(
            f"""
            INSERT INTO compromisos_sorteo_auditoria (conjunto_id, periodo, publicado_en,
                ejecutable_desde, hash, semilla, candidatos, lista_canonica)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (conjunto_id, periodo) WHERE estado = 'PUBLICADO' DO NOTHING
            RETURNING {_COLUMNAS_COMPROMISO}
            """,
            (
                nuevo.conjunto_id,
                nuevo.periodo,
                nuevo.publicado_en,
                nuevo.ejecutable_desde,
                nuevo.hash,
                nuevo.semilla,
                Jsonb(
                    [
                        {
                            "usuarioId": str(c.usuario_id),
                            "unidadId": str(c.unidad_id),
                            "turnos": c.turnos,
                            "ultimoPeriodo": c.ultimo_periodo,
                        }
                        for c in sorted(nuevo.candidatos, key=lambda c: str(c.usuario_id))
                    ]
                ),
                nuevo.lista_canonica,
            ),
        )
        return _compromiso(f) if f else None

    async def compromiso_publicado(
        self, conjunto_id: UUID, periodo: str, *, bloquear: bool = False
    ) -> CompromisoSorteoAuditoria | None:
        f = await self._uno(
            f"SELECT {_COLUMNAS_COMPROMISO} FROM compromisos_sorteo_auditoria "
            "WHERE conjunto_id = %s AND periodo = %s AND estado = 'PUBLICADO'"
            f"{' FOR UPDATE' if bloquear else ''}",
            (conjunto_id, periodo),
        )
        return _compromiso(f) if f else None

    async def compromiso(
        self, conjunto_id: UUID, compromiso_id: UUID, *, bloquear: bool = False
    ) -> CompromisoSorteoAuditoria | None:
        f = await self._uno(
            f"SELECT {_COLUMNAS_COMPROMISO} FROM compromisos_sorteo_auditoria "
            f"WHERE conjunto_id = %s AND id = %s{' FOR UPDATE' if bloquear else ''}",
            (conjunto_id, compromiso_id),
        )
        return _compromiso(f) if f else None

    async def compromisos(
        self, conjunto_id: UUID, periodo: str | None = None
    ) -> Sequence[CompromisoSorteoAuditoria]:
        filtros = Filtros("conjunto_id = %s", conjunto_id)
        if periodo is not None:
            filtros.y("periodo = %s", periodo)
        filas = await self._todos(
            f"SELECT {_COLUMNAS_COMPROMISO} FROM compromisos_sorteo_auditoria "
            f"WHERE {filtros.sql} ORDER BY periodo DESC, publicado_en DESC LIMIT 100",
            filtros.parametros,
        )
        return [_compromiso(f) for f in filas]

    async def compromisos_con_usuario(
        self, conjunto_id: UUID, usuario_id: UUID
    ) -> Sequence[CompromisoSorteoAuditoria]:
        filas = await self._todos(
            f"SELECT {_COLUMNAS_COMPROMISO} FROM compromisos_sorteo_auditoria "
            "WHERE conjunto_id = %s AND estado = 'PUBLICADO' AND candidatos @> %s",
            (conjunto_id, Jsonb([{"usuarioId": str(usuario_id)}])),
        )
        return [_compromiso(f) for f in filas]

    async def marcar_compromiso_ejecutado(self, compromiso_id: UUID, cuando: datetime) -> bool:
        return (
            await self._ejecutar(
                "UPDATE compromisos_sorteo_auditoria SET estado = 'EJECUTADO', ejecutado_en = %s "
                "WHERE id = %s AND estado = 'PUBLICADO'",
                (cuando, compromiso_id),
            )
            == 1
        )

    async def anular_compromiso(
        self,
        conjunto_id: UUID,
        compromiso_id: UUID,
        usuario_id: UUID | None,
        motivo: str,
        cuando: datetime,
    ) -> bool:
        return (
            await self._ejecutar(
                """
                UPDATE compromisos_sorteo_auditoria
                   SET estado = 'ANULADO', anulado_en = %s, anulado_por_id = %s,
                       motivo_anulacion = %s
                 WHERE conjunto_id = %s AND id = %s AND estado = 'PUBLICADO'
                """,
                (cuando, usuario_id, motivo, conjunto_id, compromiso_id),
            )
            == 1
        )


class RepositorioHallazgosPostgres(RepositorioConConsecutivos):
    async def crear(self, nuevo: NuevoHallazgo) -> Hallazgo:
        numero = await self._siguiente_consecutivo(
            nuevo.conjunto_id, _CONSECUTIVO_HALLAZGO, _SIN_ANIO
        )
        f = await self._uno_obligatorio(
            """
            INSERT INTO hallazgos_auditoria (conjunto_id, numero, autor_id, rol_autor, turno_id,
                titulo, descripcion, evidencias, severidad, estado, fecha_limite_respuesta,
                creado_en)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, 'ABIERTO', %s, %s)
            RETURNING id
            """,
            (
                nuevo.conjunto_id,
                numero,
                nuevo.autor_id,
                str(nuevo.rol_autor),
                nuevo.turno_id,
                nuevo.titulo,
                nuevo.descripcion,
                Jsonb([{"tipo": str(e.tipo), "id": str(e.id)} for e in nuevo.evidencias]),
                str(nuevo.severidad),
                nuevo.fecha_limite_respuesta,
                nuevo.creado_en,
            ),
        )
        hallazgo = await self.por_id(nuevo.conjunto_id, f["id"])
        if hallazgo is None:
            raise LookupError("El hallazgo recién creado no existe")
        return hallazgo

    async def por_id(
        self, conjunto_id: UUID, hallazgo_id: UUID, *, bloquear: bool = False
    ) -> Hallazgo | None:
        bloqueo = " FOR UPDATE OF h" if bloquear else ""
        f = await self._uno(
            f"{_CONSULTA_HALLAZGOS} WHERE h.id = %s AND h.conjunto_id = %s{bloqueo}",
            (hallazgo_id, conjunto_id),
        )
        return _hallazgo(f) if f else None

    async def listar(
        self,
        conjunto_id: UUID,
        *,
        autor_id: UUID | None = None,
        solo_publicados: bool = False,
        desde: date | None = None,
        hasta: date | None = None,
    ) -> Sequence[Hallazgo]:
        filtros = Filtros("h.conjunto_id = %s", conjunto_id)
        if autor_id is not None:
            filtros.y("h.autor_id = %s", autor_id)
        if solo_publicados:
            filtros.y("h.publicado_a_propietarios")
        if desde is not None:
            filtros.y("h.creado_en::date >= %s", desde)
        if hasta is not None:
            filtros.y("h.creado_en::date <= %s", hasta)
        filas = await self._todos(
            f"{_CONSULTA_HALLAZGOS} WHERE {filtros.sql} ORDER BY h.numero DESC LIMIT 1000",
            filtros.parametros,
        )
        return [_hallazgo(f) for f in filas]

    async def responder(
        self,
        conjunto_id: UUID,
        hallazgo_id: UUID,
        autor_id: UUID,
        rol: Rol,
        mensaje: str,
        adjunto_archivo_id: UUID | None,
        cuando: datetime,
        estado: EstadoHallazgo,
    ) -> None:
        await self._ejecutar(
            """
            INSERT INTO respuestas_hallazgo (hallazgo_id, conjunto_id, autor_id, rol_autor,
                mensaje, adjunto_archivo_id, fecha)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            """,
            (hallazgo_id, conjunto_id, autor_id, str(rol), mensaje, adjunto_archivo_id, cuando),
        )
        # La primera respuesta de la administración fija la fecha de respuesta.
        await self._ejecutar(
            """
            UPDATE hallazgos_auditoria
               SET estado = %s,
                   respondido_en = CASE WHEN %s = 'ADMIN' THEN coalesce(respondido_en, %s)
                                        ELSE respondido_en END
             WHERE id = %s AND conjunto_id = %s
            """,
            (str(estado), str(rol), cuando, hallazgo_id, conjunto_id),
        )

    async def respuestas(self, hallazgo_id: UUID) -> Sequence[RespuestaHallazgo]:
        filas = await self._todos(
            """
            SELECT r.*, us.nombre_completo AS autor_nombre
              FROM respuestas_hallazgo r JOIN usuarios us ON us.id = r.autor_id
             WHERE r.hallazgo_id = %s ORDER BY r.fecha
            """,
            (hallazgo_id,),
        )
        return [
            RespuestaHallazgo(
                id=f["id"],
                hallazgo_id=f["hallazgo_id"],
                autor_id=f["autor_id"],
                autor_nombre=f["autor_nombre"],
                rol_autor=Rol(f["rol_autor"]),
                mensaje=f["mensaje"],
                adjunto_archivo_id=f["adjunto_archivo_id"],
                fecha=f["fecha"],
            )
            for f in filas
        ]

    async def publicar(self, conjunto_id: UUID, hallazgo_id: UUID, cuando: datetime) -> None:
        await self._ejecutar(
            "UPDATE hallazgos_auditoria SET publicado_a_propietarios = true, publicado_en = %s "
            "WHERE id = %s AND conjunto_id = %s",
            (cuando, hallazgo_id, conjunto_id),
        )

    async def cerrar(self, conjunto_id: UUID, hallazgo_id: UUID, cuando: datetime) -> None:
        await self._ejecutar(
            "UPDATE hallazgos_auditoria SET estado = 'CERRADO', cerrado_en = %s "
            "WHERE id = %s AND conjunto_id = %s",
            (cuando, hallazgo_id, conjunto_id),
        )


class RepositorioAccesosSensiblesPostgres(RepositorioBase):
    async def registrar(
        self,
        conjunto_id: UUID,
        usuario_id: UUID,
        rol: Rol,
        recurso: str,
        entidad_id: UUID,
        cuando: datetime,
    ) -> None:
        await self._ejecutar(
            "INSERT INTO accesos_datos_sensibles (conjunto_id, usuario_id, rol, recurso, "
            "entidad_id, fecha) VALUES (%s, %s, %s, %s, %s, %s)",
            (conjunto_id, usuario_id, str(rol), recurso, entidad_id, cuando),
        )

    async def listar(
        self, conjunto_id: UUID, desde: datetime, hasta: datetime
    ) -> Sequence[AccesoSensible]:
        filas = await self._todos(
            """
            SELECT a.*, us.nombre_completo AS usuario_nombre
              FROM accesos_datos_sensibles a JOIN usuarios us ON us.id = a.usuario_id
             WHERE a.conjunto_id = %s AND a.fecha >= %s AND a.fecha < %s
             ORDER BY a.fecha DESC LIMIT 5000
            """,
            (conjunto_id, desde, hasta),
        )
        return [
            AccesoSensible(
                id=f["id"],
                usuario_id=f["usuario_id"],
                usuario_nombre=f["usuario_nombre"],
                rol=Rol(f["rol"]),
                recurso=f["recurso"],
                entidad_id=f["entidad_id"],
                fecha=f["fecha"],
            )
            for f in filas
        ]
