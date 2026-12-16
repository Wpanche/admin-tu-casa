"""Repositorio PostgreSQL de las asambleas: poderes, asistencia, votaciones y votos."""

from collections.abc import Sequence
from datetime import datetime, timedelta
from decimal import Decimal
from uuid import UUID

from app.domain.asambleas import (
    Asamblea,
    AsambleaPorDepurar,
    Asistencia,
    ConteoOpcion,
    DatosAsamblea,
    NuevaAsamblea,
    NuevaAsistencia,
    NuevaPostulacion,
    NuevaVotacion,
    NuevoPoder,
    NuevoVoto,
    Poder,
    Postulacion,
    Quorum,
    ReglamentoAsambleas,
    ReglasAsamblea,
    UnidadAsamblea,
    Votacion,
    Voto,
)
from app.domain.enums import (
    Convocatoria,
    EstadoAsamblea,
    EstadoVotacion,
    MayoriaVotacion,
    ModalidadAsamblea,
    OrigenAsistencia,
    Representacion,
    RetiroAsistencia,
    SistemaVotacion,
    TipoAsamblea,
    TipoVotacion,
)
from app.infrastructure.repositories.base import ETIQUETA_UNIDAD, Fila, RepositorioBase

_CONSULTA_ASAMBLEAS = """
    SELECT a.*, u.nombre_completo AS convocada_por_nombre
      FROM asambleas a
      JOIN usuarios u ON u.id = a.convocada_por_id
"""

_CONSULTA_PODERES = f"""
    SELECT p.*, {ETIQUETA_UNIDAD}, o.nombre_completo AS otorgado_por_nombre
      FROM poderes_asamblea p
      JOIN unidades un ON un.id = p.unidad_id
      LEFT JOIN usuarios o ON o.id = p.otorgado_por_id
"""

# Documento solo con letras y números, en mayúsculas (igual que la vigilancia antifraude).
_DOCUMENTO = "nullif(upper(regexp_replace({}, '[^0-9A-Za-z]', '', 'g')), '')"

# ``representante`` identifica a la persona que representa la unidad: quien se conectó desde
# la app (por su documento si lo tiene, o su cuenta) o, en el salón, el documento del
# apoderado o del asistente. Así la segunda convocatoria cuenta personas, no unidades.
_CONSULTA_ASISTENCIAS = f"""
    SELECT s.*, {ETIQUETA_UNIDAD},
           coalesce(u.nombre_completo, p.apoderado_nombre) AS asistente_nombre,
           CASE
               WHEN s.origen = 'APP' AND s.usuario_id IS NOT NULL
                   THEN coalesce('D:' || {_DOCUMENTO.format("u.documento_identidad")},
                                 'U:' || s.usuario_id::text)
               WHEN s.poder_id IS NOT NULL
                   THEN coalesce('D:' || {_DOCUMENTO.format("p.apoderado_documento")},
                                 'P:' || p.id::text)
               WHEN s.asistente_documento IS NOT NULL THEN 'D:' || s.asistente_documento
               WHEN s.usuario_id IS NOT NULL THEN 'U:' || s.usuario_id::text
               ELSE 'A:' || s.id::text
           END AS representante
      FROM asistencias_asamblea s
      JOIN unidades un ON un.id = s.unidad_id
      LEFT JOIN usuarios u ON u.id = s.usuario_id
      LEFT JOIN poderes_asamblea p ON p.id = s.poder_id
"""

# Conteo por opción como arreglos paralelos (índice = opción) para no hacer N consultas.
_CONSULTA_VOTACIONES = """
    SELECT v.*,
           array(SELECT count(o.id) FROM generate_subscripts(v.opciones, 1) AS i
                   LEFT JOIN votos_asamblea o ON o.votacion_id = v.id AND o.opcion = i - 1
                  GROUP BY i ORDER BY i) AS conteo_unidades,
           array(SELECT coalesce(sum(o.peso), 0) FROM generate_subscripts(v.opciones, 1) AS i
                   LEFT JOIN votos_asamblea o ON o.votacion_id = v.id AND o.opcion = i - 1
                  GROUP BY i ORDER BY i) AS conteo_peso,
           (SELECT count(DISTINCT o.unidad_id) FROM votos_asamblea o
             WHERE o.votacion_id = v.id) AS unidades_votantes
      FROM votaciones_asamblea v
"""


def _asamblea(f: Fila) -> Asamblea:
    return Asamblea(
        id=f["id"],
        conjunto_id=f["conjunto_id"],
        datos=DatosAsamblea(
            tipo=TipoAsamblea(f["tipo"]),
            modalidad=ModalidadAsamblea(f["modalidad"]),
            titulo=f["titulo"],
            orden_del_dia=tuple(f["orden_del_dia"]),
            fecha_hora=f["fecha_hora"],
            lugar=f["lugar"],
            enlace_reunion=f["enlace_reunion"],
            sistema_votacion=SistemaVotacion(f["sistema_votacion"]),
            max_poderes=f["max_poderes"],
        ),
        convocatoria=Convocatoria(f["convocatoria"]),
        asamblea_previa_id=f["asamblea_previa_id"],
        estado=EstadoAsamblea(f["estado"]),
        convocada_por_nombre=f["convocada_por_nombre"],
        convocada_en=f["convocada_en"],
        iniciada_en=f["iniciada_en"],
        cerrada_en=f["cerrada_en"],
        motivo_cancelacion=f["motivo_cancelacion"],
        recordada_en=f["recordada_en"],
        acta_archivo_id=f["acta_archivo_id"],
        reglas=ReglasAsamblea(
            minutos_tolerancia_quorum=f["minutos_tolerancia_quorum"],
            anios_retencion_poderes=f["anios_retencion_poderes"],
        ),
        acta_adjuntada_en=f["acta_adjuntada_en"],
        poderes_depurados_en=f["poderes_depurados_en"],
        elige_consejo=f["elige_consejo"],
    )


def _poder(f: Fila) -> Poder:
    return Poder(
        id=f["id"],
        asamblea_id=f["asamblea_id"],
        unidad_id=f["unidad_id"],
        unidad_etiqueta=f["unidad_etiqueta"],
        otorgado_por_id=f["otorgado_por_id"],
        otorgado_por_nombre=f["otorgado_por_nombre"],
        apoderado_usuario_id=f["apoderado_usuario_id"],
        apoderado_nombre=f["apoderado_nombre"],
        apoderado_documento=f["apoderado_documento"],
        documento_archivo_id=f["documento_archivo_id"],
        registrado_en=f["registrado_en"],
        revocado_en=f["revocado_en"],
        depurado_en=f["depurado_en"],
    )


def _asistencia(f: Fila) -> Asistencia:
    return Asistencia(
        id=f["id"],
        asamblea_id=f["asamblea_id"],
        unidad_id=f["unidad_id"],
        unidad_etiqueta=f["unidad_etiqueta"],
        representacion=Representacion(f["representacion"]),
        poder_id=f["poder_id"],
        usuario_id=f["usuario_id"],
        asistente_nombre=f["asistente_nombre"],
        coeficiente=Decimal(f["coeficiente"]),
        llegada_en=f["llegada_en"],
        retiro_en=f["retiro_en"],
        origen=OrigenAsistencia(f["origen"]),
        representante=f["representante"],
        retirada_por=RetiroAsistencia(f["retirada_por"]) if f["retirada_por"] else None,
        motivo_retiro=f["motivo_retiro"],
    )


def _decimal(valor: object) -> Decimal | None:
    return None if valor is None else Decimal(str(valor))


def _votacion(f: Fila) -> Votacion:
    return Votacion(
        id=f["id"],
        asamblea_id=f["asamblea_id"],
        orden=f["orden"],
        enunciado=f["enunciado"],
        opciones=tuple(f["opciones"]),
        mayoria=MayoriaVotacion(f["mayoria"]),
        estado=EstadoVotacion(f["estado"]),
        abierta_en=f["abierta_en"],
        cerrada_en=f["cerrada_en"],
        presentes_apertura=f["presentes_apertura"],
        peso_apertura=_decimal(f["peso_apertura"]),
        presentes_cierre=f["presentes_cierre"],
        peso_cierre=_decimal(f["peso_cierre"]),
        conteo=tuple(
            ConteoOpcion(unidades=int(u), peso=Decimal(str(p)))
            for u, p in zip(f["conteo_unidades"], f["conteo_peso"], strict=True)
        ),
        unidades_total_apertura=f["unidades_total_apertura"],
        coeficiente_total_apertura=_decimal(f["coeficiente_total_apertura"]),
        unidades_total_cierre=f["unidades_total_cierre"],
        coeficiente_total_cierre=_decimal(f["coeficiente_total_cierre"]),
        sin_quorum_al_cierre=f["sin_quorum_al_cierre"],
        tipo=TipoVotacion(f["tipo"]),
        puestos=f["puestos"],
        candidatos=tuple(f["candidatos"] or ()),
        unidades_votantes=f["unidades_votantes"],
    )


class RepositorioAsambleasPostgres(RepositorioBase):
    # -- asambleas ------------------------------------------------------------------------

    async def crear(self, nueva: NuevaAsamblea) -> Asamblea:
        d = nueva.datos
        f = await self._uno_obligatorio(
            """
            INSERT INTO asambleas (conjunto_id, tipo, convocatoria, modalidad, titulo,
                orden_del_dia, fecha_hora, lugar, enlace_reunion, sistema_votacion,
                max_poderes, asamblea_previa_id, convocada_por_id, convocada_en,
                minutos_tolerancia_quorum, anios_retencion_poderes)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING id
            """,
            (
                nueva.conjunto_id,
                str(d.tipo),
                str(nueva.convocatoria),
                str(d.modalidad),
                d.titulo,
                list(d.orden_del_dia),
                d.fecha_hora,
                d.lugar,
                d.enlace_reunion,
                str(d.sistema_votacion),
                d.max_poderes,
                nueva.asamblea_previa_id,
                nueva.convocada_por_id,
                nueva.convocada_en,
                nueva.reglas.minutos_tolerancia_quorum,
                nueva.reglas.anios_retencion_poderes,
            ),
        )
        creada = await self.por_id(nueva.conjunto_id, f["id"])
        if creada is None:
            raise LookupError("La asamblea recién creada no aparece")
        return creada

    async def por_id(
        self, conjunto_id: UUID, asamblea_id: UUID, *, bloquear: bool = False
    ) -> Asamblea | None:
        if bloquear:
            tomada = await self._uno(
                "SELECT 1 FROM asambleas WHERE id = %s AND conjunto_id = %s FOR UPDATE",
                (asamblea_id, conjunto_id),
            )
            if tomada is None:
                return None
        f = await self._uno(
            f"{_CONSULTA_ASAMBLEAS} WHERE a.id = %s AND a.conjunto_id = %s",
            (asamblea_id, conjunto_id),
        )
        return _asamblea(f) if f else None

    async def listar(self, conjunto_id: UUID) -> Sequence[Asamblea]:
        filas = await self._todos(
            f"{_CONSULTA_ASAMBLEAS} WHERE a.conjunto_id = %s ORDER BY a.fecha_hora DESC",
            (conjunto_id,),
        )
        return [_asamblea(f) for f in filas]

    async def segunda_de(self, conjunto_id: UUID, asamblea_id: UUID) -> Asamblea | None:
        f = await self._uno(
            f"{_CONSULTA_ASAMBLEAS} WHERE a.conjunto_id = %s AND a.asamblea_previa_id = %s "
            "AND a.estado <> 'CANCELADA'",
            (conjunto_id, asamblea_id),
        )
        return _asamblea(f) if f else None

    async def iniciar(self, asamblea_id: UUID, cuando: datetime) -> None:
        await self._ejecutar(
            "UPDATE asambleas SET estado = 'EN_CURSO', iniciada_en = %s WHERE id = %s",
            (cuando, asamblea_id),
        )

    async def terminar(
        self,
        asamblea_id: UUID,
        estado: EstadoAsamblea,
        cuando: datetime,
        motivo: str | None = None,
    ) -> None:
        await self._ejecutar(
            "UPDATE asambleas SET estado = %s, cerrada_en = %s, motivo_cancelacion = %s "
            "WHERE id = %s",
            (str(estado), cuando, motivo, asamblea_id),
        )

    async def adjuntar_acta(self, asamblea_id: UUID, archivo_id: UUID, ahora: datetime) -> bool:
        f = await self._uno(
            "UPDATE asambleas SET acta_archivo_id = %s, acta_adjuntada_en = %s "
            "WHERE id = %s AND acta_archivo_id IS NULL RETURNING id",
            (archivo_id, ahora, asamblea_id),
        )
        return f is not None

    async def por_recordar(
        self, desde: datetime, hasta: datetime, antelacion_minima: timedelta
    ) -> Sequence[Asamblea]:
        filas = await self._todos(
            f"{_CONSULTA_ASAMBLEAS} WHERE a.estado = 'CONVOCADA' AND a.recordada_en IS NULL "
            "AND a.fecha_hora > %s AND a.fecha_hora <= %s "
            "AND a.fecha_hora - a.convocada_en >= %s "
            "ORDER BY a.fecha_hora FOR UPDATE OF a SKIP LOCKED",
            (desde, hasta, antelacion_minima),
        )
        return [_asamblea(f) for f in filas]

    async def marcar_recordada(self, asamblea_id: UUID, cuando: datetime) -> bool:
        f = await self._uno(
            "UPDATE asambleas SET recordada_en = %s "
            "WHERE id = %s AND recordada_en IS NULL AND estado = 'CONVOCADA' RETURNING id",
            (cuando, asamblea_id),
        )
        return f is not None

    async def unidades(self, conjunto_id: UUID) -> Sequence[UnidadAsamblea]:
        filas = await self._todos(
            f"SELECT un.id, un.coeficiente, {ETIQUETA_UNIDAD} FROM unidades un "
            "WHERE un.conjunto_id = %s AND un.activa ORDER BY un.torre_bloque, un.numero",
            (conjunto_id,),
        )
        return [
            UnidadAsamblea(
                id=f["id"], etiqueta=f["unidad_etiqueta"], coeficiente=Decimal(f["coeficiente"])
            )
            for f in filas
        ]

    # -- reglamento -----------------------------------------------------------------------

    async def reglamento(self, conjunto_id: UUID) -> ReglamentoAsambleas:
        f = await self._uno_obligatorio(
            "SELECT conjunto_id, minutos_tolerancia_quorum, sistema_votacion, max_poderes, "
            "anios_retencion_poderes FROM configuracion_reglamento WHERE conjunto_id = %s",
            (conjunto_id,),
        )
        return ReglamentoAsambleas(
            conjunto_id=f["conjunto_id"],
            minutos_tolerancia_quorum=f["minutos_tolerancia_quorum"],
            sistema_votacion=SistemaVotacion(f["sistema_votacion"]),
            max_poderes=f["max_poderes"],
            anios_retencion_poderes=f["anios_retencion_poderes"],
        )

    async def guardar_reglamento(self, reglamento: ReglamentoAsambleas) -> None:
        await self._ejecutar(
            "UPDATE configuracion_reglamento SET minutos_tolerancia_quorum = %s, "
            "sistema_votacion = %s, max_poderes = %s, anios_retencion_poderes = %s "
            "WHERE conjunto_id = %s",
            (
                reglamento.minutos_tolerancia_quorum,
                str(reglamento.sistema_votacion),
                reglamento.max_poderes,
                reglamento.anios_retencion_poderes,
                reglamento.conjunto_id,
            ),
        )

    # -- retención de los poderes escaneados ----------------------------------------------

    async def por_depurar(self, ahora: datetime) -> Sequence[AsambleaPorDepurar]:
        filas = await self._todos(
            """
            SELECT a.id, a.conjunto_id
              FROM asambleas a
             WHERE a.poderes_depurados_en IS NULL AND a.cerrada_en IS NOT NULL
               AND a.fecha_hora + make_interval(years => a.anios_retencion_poderes) <= %s
             ORDER BY a.conjunto_id, a.fecha_hora
            """,
            (ahora,),
        )
        return [AsambleaPorDepurar(id=f["id"], conjunto_id=f["conjunto_id"]) for f in filas]

    async def depurar_poderes(
        self, conjunto_id: UUID, asamblea_id: UUID, ahora: datetime
    ) -> Sequence[UUID] | None:
        tomada = await self._uno(
            "SELECT 1 FROM asambleas WHERE id = %s AND conjunto_id = %s "
            "AND poderes_depurados_en IS NULL FOR UPDATE SKIP LOCKED",
            (asamblea_id, conjunto_id),
        )
        if tomada is None:
            return None
        archivos = await self._todos(
            "SELECT documento_archivo_id FROM poderes_asamblea "
            "WHERE asamblea_id = %s AND documento_archivo_id IS NOT NULL",
            (asamblea_id,),
        )
        await self._ejecutar(
            "UPDATE poderes_asamblea SET apoderado_documento = NULL, "
            "documento_archivo_id = NULL, depurado_en = %s "
            "WHERE asamblea_id = %s AND depurado_en IS NULL",
            (ahora, asamblea_id),
        )
        await self._ejecutar(
            "UPDATE asambleas SET poderes_depurados_en = %s WHERE id = %s",
            (ahora, asamblea_id),
        )
        return [f["documento_archivo_id"] for f in archivos]

    # -- poderes --------------------------------------------------------------------------

    async def crear_poder(self, nuevo: NuevoPoder) -> Poder:
        f = await self._uno_obligatorio(
            """
            INSERT INTO poderes_asamblea (conjunto_id, asamblea_id, unidad_id, otorgado_por_id,
                apoderado_usuario_id, apoderado_nombre, apoderado_documento,
                documento_archivo_id, registrado_por_id, registrado_en)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING id
            """,
            (
                nuevo.conjunto_id,
                nuevo.asamblea_id,
                nuevo.unidad_id,
                nuevo.otorgado_por_id,
                nuevo.apoderado_usuario_id,
                nuevo.apoderado_nombre,
                nuevo.apoderado_documento,
                nuevo.documento_archivo_id,
                nuevo.registrado_por_id,
                nuevo.registrado_en,
            ),
        )
        poder = await self.poder_por_id(nuevo.asamblea_id, f["id"])
        if poder is None:
            raise LookupError("El poder recién creado no aparece")
        return poder

    async def poderes(self, asamblea_id: UUID, *, vigentes: bool = True) -> Sequence[Poder]:
        condicion = " AND p.revocado_en IS NULL" if vigentes else ""
        filas = await self._todos(
            f"{_CONSULTA_PODERES} WHERE p.asamblea_id = %s{condicion} "
            "ORDER BY un.torre_bloque, un.numero, p.registrado_en",
            (asamblea_id,),
        )
        return [_poder(f) for f in filas]

    async def poder_vigente(self, asamblea_id: UUID, unidad_id: UUID) -> Poder | None:
        f = await self._uno(
            f"{_CONSULTA_PODERES} WHERE p.asamblea_id = %s AND p.unidad_id = %s "
            "AND p.revocado_en IS NULL",
            (asamblea_id, unidad_id),
        )
        return _poder(f) if f else None

    async def poder_por_id(self, asamblea_id: UUID, poder_id: UUID) -> Poder | None:
        f = await self._uno(
            f"{_CONSULTA_PODERES} WHERE p.asamblea_id = %s AND p.id = %s",
            (asamblea_id, poder_id),
        )
        return _poder(f) if f else None

    async def revocar_poder(self, poder_id: UUID, cuando: datetime) -> None:
        await self._ejecutar(
            "UPDATE poderes_asamblea SET revocado_en = %s WHERE id = %s AND revocado_en IS NULL",
            (cuando, poder_id),
        )

    async def revocar_poderes_de_saliente(
        self,
        conjunto_id: UUID,
        unidad_id: UUID,
        usuario_id: UUID,
        *,
        como_apoderado_en_todo_el_conjunto: bool,
        cuando: datetime,
    ) -> Sequence[tuple[UUID, UUID]]:
        filas = await self._todos(
            """
            UPDATE poderes_asamblea p
               SET revocado_en = %s
              FROM asambleas a
             WHERE a.id = p.asamblea_id AND a.conjunto_id = p.conjunto_id
               AND p.conjunto_id = %s AND a.estado = 'CONVOCADA' AND p.revocado_en IS NULL
               AND ((p.unidad_id = %s
                     AND (p.otorgado_por_id = %s OR p.apoderado_usuario_id = %s))
                    OR (%s AND p.apoderado_usuario_id = %s))
            RETURNING p.id, p.asamblea_id
            """,
            (
                cuando,
                conjunto_id,
                unidad_id,
                usuario_id,
                usuario_id,
                como_apoderado_en_todo_el_conjunto,
                usuario_id,
            ),
        )
        return [(f["id"], f["asamblea_id"]) for f in filas]

    async def conjuntos_con_poder_de(self, usuario_id: UUID) -> frozenset[UUID]:
        filas = await self._todos(
            "SELECT DISTINCT conjunto_id FROM poderes_asamblea "
            "WHERE apoderado_usuario_id = %s AND revocado_en IS NULL",
            (usuario_id,),
        )
        return frozenset(f["conjunto_id"] for f in filas)

    async def contar_poderes_de(
        self, asamblea_id: UUID, usuario_id: UUID | None, documento: str
    ) -> int:
        f = await self._uno_obligatorio(
            """
            SELECT count(*) AS total FROM poderes_asamblea
             WHERE asamblea_id = %s AND revocado_en IS NULL
               AND (upper(regexp_replace(apoderado_documento, '[^0-9A-Za-z]', '', 'g'))
                        = upper(regexp_replace(%s, '[^0-9A-Za-z]', '', 'g'))
                    OR (%s::uuid IS NOT NULL AND apoderado_usuario_id = %s::uuid))
            """,
            (asamblea_id, documento, usuario_id, usuario_id),
        )
        return int(f["total"])

    # -- asistencia -----------------------------------------------------------------------

    async def registrar_asistencia(self, nueva: NuevaAsistencia) -> Asistencia:
        f = await self._uno_obligatorio(
            """
            INSERT INTO asistencias_asamblea (conjunto_id, asamblea_id, unidad_id,
                representacion, poder_id, usuario_id, coeficiente, registrada_por_id,
                llegada_en, origen, asistente_documento)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING id
            """,
            (
                nueva.conjunto_id,
                nueva.asamblea_id,
                nueva.unidad_id,
                str(nueva.representacion),
                nueva.poder_id,
                nueva.usuario_id,
                nueva.coeficiente,
                nueva.registrada_por_id,
                nueva.llegada_en,
                str(nueva.origen),
                nueva.asistente_documento,
            ),
        )
        fila = await self._uno_obligatorio(f"{_CONSULTA_ASISTENCIAS} WHERE s.id = %s", (f["id"],))
        return _asistencia(fila)

    async def asistencias(self, asamblea_id: UUID) -> Sequence[Asistencia]:
        filas = await self._todos(
            f"{_CONSULTA_ASISTENCIAS} WHERE s.asamblea_id = %s ORDER BY s.llegada_en, s.id",
            (asamblea_id,),
        )
        return [_asistencia(f) for f in filas]

    async def presentes(self, asamblea_id: UUID) -> Sequence[Asistencia]:
        filas = await self._todos(
            f"{_CONSULTA_ASISTENCIAS} WHERE s.asamblea_id = %s AND s.retiro_en IS NULL "
            "ORDER BY un.torre_bloque, un.numero",
            (asamblea_id,),
        )
        return [_asistencia(f) for f in filas]

    async def retirar(
        self,
        asistencia_id: UUID,
        cuando: datetime,
        retirada_por: RetiroAsistencia,
        motivo: str | None = None,
    ) -> None:
        await self._ejecutar(
            "UPDATE asistencias_asamblea SET retiro_en = %s, retirada_por = %s, "
            "motivo_retiro = %s WHERE id = %s AND retiro_en IS NULL",
            (cuando, str(retirada_por), motivo, asistencia_id),
        )

    async def retirar_todas(self, asamblea_id: UUID, cuando: datetime) -> None:
        await self._ejecutar(
            "UPDATE asistencias_asamblea SET retiro_en = %s, retirada_por = 'CIERRE' "
            "WHERE asamblea_id = %s AND retiro_en IS NULL",
            (cuando, asamblea_id),
        )

    # -- votaciones -----------------------------------------------------------------------

    async def crear_votacion(self, nueva: NuevaVotacion) -> Votacion:
        f = await self._uno_obligatorio(
            """
            INSERT INTO votaciones_asamblea (conjunto_id, asamblea_id, orden, enunciado,
                opciones, mayoria, creada_por_id, creada_en, tipo, puestos, candidatos)
            SELECT %s, %s, coalesce(max(orden), 0) + 1, %s, %s, %s, %s, %s, %s, %s, %s
              FROM votaciones_asamblea WHERE asamblea_id = %s
            RETURNING id
            """,
            (
                nueva.conjunto_id,
                nueva.asamblea_id,
                nueva.enunciado,
                list(nueva.opciones),
                str(nueva.mayoria),
                nueva.creada_por_id,
                nueva.creada_en,
                str(nueva.tipo),
                nueva.puestos,
                list(nueva.candidatos) if nueva.candidatos else None,
                nueva.asamblea_id,
            ),
        )
        votacion = await self.votacion(nueva.asamblea_id, f["id"])
        if votacion is None:
            raise LookupError("La votación recién creada no aparece")
        return votacion

    async def votaciones(self, asamblea_id: UUID) -> Sequence[Votacion]:
        filas = await self._todos(
            f"{_CONSULTA_VOTACIONES} WHERE v.asamblea_id = %s ORDER BY v.orden", (asamblea_id,)
        )
        return [_votacion(f) for f in filas]

    async def votacion(self, asamblea_id: UUID, votacion_id: UUID) -> Votacion | None:
        f = await self._uno(
            f"{_CONSULTA_VOTACIONES} WHERE v.asamblea_id = %s AND v.id = %s",
            (asamblea_id, votacion_id),
        )
        return _votacion(f) if f else None

    async def abrir_votacion(self, votacion_id: UUID, cuando: datetime, quorum: Quorum) -> None:
        await self._ejecutar(
            "UPDATE votaciones_asamblea SET estado = 'ABIERTA', abierta_en = %s, "
            "presentes_apertura = %s, peso_apertura = %s, unidades_total_apertura = %s, "
            "coeficiente_total_apertura = %s WHERE id = %s AND estado = 'PREPARADA'",
            (
                cuando,
                quorum.unidades_presentes,
                quorum.coeficiente_presente,
                quorum.unidades_total,
                quorum.coeficiente_total,
                votacion_id,
            ),
        )

    async def cerrar_votacion(
        self, votacion_id: UUID, cuando: datetime, quorum: Quorum, sin_quorum: bool
    ) -> None:
        await self._ejecutar(
            "UPDATE votaciones_asamblea SET estado = 'CERRADA', cerrada_en = %s, "
            "presentes_cierre = %s, peso_cierre = %s, unidades_total_cierre = %s, "
            "coeficiente_total_cierre = %s, sin_quorum_al_cierre = %s "
            "WHERE id = %s AND estado = 'ABIERTA'",
            (
                cuando,
                quorum.unidades_presentes,
                quorum.coeficiente_presente,
                quorum.unidades_total,
                quorum.coeficiente_total,
                sin_quorum,
                votacion_id,
            ),
        )

    async def votar(self, nuevo: NuevoVoto) -> None:
        await self._ejecutar(
            """
            INSERT INTO votos_asamblea (conjunto_id, asamblea_id, votacion_id, unidad_id,
                opcion, peso, asistencia_id, usuario_id, registrado_por_id, emitido_en)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                nuevo.conjunto_id,
                nuevo.asamblea_id,
                nuevo.votacion_id,
                nuevo.unidad_id,
                nuevo.opcion,
                nuevo.peso,
                nuevo.asistencia_id,
                nuevo.usuario_id,
                nuevo.registrado_por_id,
                nuevo.emitido_en,
            ),
        )

    async def votos(self, asamblea_id: UUID) -> Sequence[Voto]:
        filas = await self._todos(
            f"""
            SELECT o.votacion_id, o.unidad_id, o.opcion, o.peso, o.emitido_en,
                   {ETIQUETA_UNIDAD},
                   coalesce(u.nombre_completo, p.apoderado_nombre) AS votante_nombre,
                   r.nombre_completo AS registrado_por_nombre
              FROM votos_asamblea o
              JOIN unidades un ON un.id = o.unidad_id
              JOIN asistencias_asamblea s ON s.id = o.asistencia_id
              LEFT JOIN poderes_asamblea p ON p.id = s.poder_id
              LEFT JOIN usuarios u ON u.id = o.usuario_id
              JOIN usuarios r ON r.id = o.registrado_por_id
             WHERE o.asamblea_id = %s
             ORDER BY o.votacion_id, un.torre_bloque, un.numero
            """,
            (asamblea_id,),
        )
        return [
            Voto(
                votacion_id=f["votacion_id"],
                unidad_id=f["unidad_id"],
                unidad_etiqueta=f["unidad_etiqueta"],
                opcion=f["opcion"],
                peso=Decimal(f["peso"]),
                votante_nombre=f["votante_nombre"],
                registrado_por_nombre=f["registrado_por_nombre"],
                emitido_en=f["emitido_en"],
            )
            for f in filas
        ]

    async def unidades_que_votaron(self, votacion_id: UUID) -> frozenset[UUID]:
        filas = await self._todos(
            "SELECT unidad_id FROM votos_asamblea WHERE votacion_id = %s", (votacion_id,)
        )
        return frozenset(f["unidad_id"] for f in filas)

    # -- elección del consejo -------------------------------------------------------------

    async def marcar_elige_consejo(self, asamblea_id: UUID) -> None:
        await self._ejecutar(
            "UPDATE asambleas SET elige_consejo = true WHERE id = %s", (asamblea_id,)
        )

    async def postular(self, nueva: NuevaPostulacion) -> Postulacion:
        f = await self._uno_obligatorio(
            """
            INSERT INTO postulaciones_consejo (conjunto_id, asamblea_id, usuario_id,
                presentacion, postulada_en, registrada_por_id)
            VALUES (%s, %s, %s, %s, %s, %s)
            RETURNING id
            """,
            (
                nueva.conjunto_id,
                nueva.asamblea_id,
                nueva.usuario_id,
                nueva.presentacion,
                nueva.postulada_en,
                nueva.registrada_por_id,
            ),
        )
        creada = next(
            (p for p in await self.postulaciones(nueva.asamblea_id) if p.id == f["id"]), None
        )
        if creada is None:
            raise LookupError("La postulación recién creada no aparece")
        return creada

    async def postulaciones(self, asamblea_id: UUID) -> Sequence[Postulacion]:
        filas = await self._todos(
            """
            SELECT p.*, u.nombre_completo
              FROM postulaciones_consejo p
              JOIN usuarios u ON u.id = p.usuario_id
             WHERE p.asamblea_id = %s AND p.retirada_en IS NULL
             ORDER BY p.postulada_en, u.nombre_completo
            """,
            (asamblea_id,),
        )
        return [
            Postulacion(
                id=f["id"],
                asamblea_id=f["asamblea_id"],
                usuario_id=f["usuario_id"],
                nombre_completo=f["nombre_completo"],
                presentacion=f["presentacion"],
                postulada_en=f["postulada_en"],
                por_la_mesa=f["registrada_por_id"] != f["usuario_id"],
            )
            for f in filas
        ]

    async def asamblea_de_votacion(self, conjunto_id: UUID, votacion_id: UUID) -> UUID | None:
        f = await self._uno(
            "SELECT asamblea_id FROM votaciones_asamblea WHERE id = %s AND conjunto_id = %s",
            (votacion_id, conjunto_id),
        )
        return f["asamblea_id"] if f else None

    async def retirar_postulacion(self, postulacion_id: UUID, cuando: datetime) -> None:
        await self._ejecutar(
            "UPDATE postulaciones_consejo SET retirada_en = %s "
            "WHERE id = %s AND retirada_en IS NULL",
            (cuando, postulacion_id),
        )
