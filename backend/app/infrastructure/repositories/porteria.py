"""Repositorios de portería (SQL explícito, sin ORM)."""

from collections.abc import Mapping, Sequence
from datetime import date, datetime, time
from typing import Any
from uuid import UUID

from psycopg import AsyncConnection
from psycopg.types.json import Jsonb

from app.domain.entidades import Usuario
from app.domain.enums import (
    CategoriaMinuta,
    EstadoCorrespondencia,
    EstadoLlamada,
    EstadoTrasteo,
    EstadoVisita,
    MetodoValidacion,
    OrigenVisita,
    Rol,
    TipoAcceso,
    TipoCorrespondencia,
    TipoIntentoPorteria,
    TipoTrasteo,
)
from app.domain.porteria import (
    TOLERANCIA_LLEGADA_ANTICIPADA,
    AutorizacionVisita,
    ConfiguracionPorteria,
    Correspondencia,
    CorrespondenciaPorRecordar,
    DatosTrasteo,
    EntradaMinuta,
    FiltroAccesos,
    FiltroMinuta,
    LlamadaPorteria,
    NuevaAutorizacion,
    NuevoRegistroAcceso,
    PersonaTrasteo,
    RegistroAcceso,
    SuscripcionPush,
    Trasteo,
)
from app.domain.puertos import AvisoPushTomado, EstadoAvisoPush, Sala
from app.infrastructure.repositories.base import ETIQUETA_UNIDAD as _ETIQUETA
from app.infrastructure.repositories.base import Fila, RepositorioBase
from app.infrastructure.repositories.base import Filtros as _Filtros
from app.infrastructure.repositories.registros import _archivo_opcional, _columnas_archivo

_VIGENTES = (str(EstadoVisita.ESPERANDO_RESIDENTE), str(EstadoVisita.PENDIENTE))


# -- configuración ----------------------------------------------------------------------


def _configuracion(fila: Fila) -> ConfiguracionPorteria:
    return ConfiguracionPorteria(
        conjunto_id=fila["conjunto_id"],
        minutos_espera_aprobacion=int(fila["minutos_espera_aprobacion"]),
        meses_retencion_visitantes=int(fila["meses_retencion_visitantes"]),
        trasteo_requiere_aprobacion=fila["trasteo_requiere_aprobacion"],
        trasteo_dias=tuple(sorted(int(d) for d in fila["trasteo_dias"])),
        trasteo_hora_inicio=fila["trasteo_hora_inicio"],
        trasteo_hora_fin=fila["trasteo_hora_fin"],
        guarda_puede_exonerar=fila["guarda_puede_exonerar"],
        dias_recordatorio_correspondencia=int(fila["dias_recordatorio_correspondencia"]),
        horas_max_duracion_visita=int(fila["horas_max_duracion_visita"]),
        dias_max_antelacion_visita=int(fila["dias_max_antelacion_visita"]),
    )


_COLUMNAS_CONFIGURACION = (
    "conjunto_id, minutos_espera_aprobacion, meses_retencion_visitantes, "
    "trasteo_requiere_aprobacion, trasteo_dias, trasteo_hora_inicio, trasteo_hora_fin, "
    "guarda_puede_exonerar, dias_recordatorio_correspondencia, horas_max_duracion_visita, "
    "dias_max_antelacion_visita"
)


class RepositorioConfiguracionPorteriaPostgres(RepositorioBase):
    async def obtener(self, conjunto_id: UUID) -> ConfiguracionPorteria:
        fila = await self._uno_obligatorio(
            f"SELECT {_COLUMNAS_CONFIGURACION} FROM configuracion_porteria WHERE conjunto_id = %s",
            (conjunto_id,),
        )
        return _configuracion(fila)

    async def guardar(self, configuracion: ConfiguracionPorteria) -> None:
        await self._ejecutar(
            """
            UPDATE configuracion_porteria
               SET minutos_espera_aprobacion = %s, meses_retencion_visitantes = %s,
                   trasteo_requiere_aprobacion = %s, trasteo_dias = %s::smallint[],
                   trasteo_hora_inicio = %s, trasteo_hora_fin = %s,
                   guarda_puede_exonerar = %s, dias_recordatorio_correspondencia = %s,
                   horas_max_duracion_visita = %s, dias_max_antelacion_visita = %s
             WHERE conjunto_id = %s
            """,
            (
                configuracion.minutos_espera_aprobacion,
                configuracion.meses_retencion_visitantes,
                configuracion.trasteo_requiere_aprobacion,
                list(configuracion.trasteo_dias),
                configuracion.trasteo_hora_inicio,
                configuracion.trasteo_hora_fin,
                configuracion.guarda_puede_exonerar,
                configuracion.dias_recordatorio_correspondencia,
                configuracion.horas_max_duracion_visita,
                configuracion.dias_max_antelacion_visita,
                configuracion.conjunto_id,
            ),
        )

    async def todas(self) -> Sequence[ConfiguracionPorteria]:
        filas = await self._todos(f"SELECT {_COLUMNAS_CONFIGURACION} FROM configuracion_porteria")
        return [_configuracion(f) for f in filas]


# -- visitas -----------------------------------------------------------------------------

_CONSULTA_VISITAS = f"""
    SELECT v.id, v.conjunto_id, v.unidad_id, {_ETIQUETA}, v.creado_por_id,
           u.nombre_completo AS creado_por_nombre, v.nombre_visitante, v.documento_visitante,
           v.telefono_visitante, v.placa_vehiculo, v.codigo_qr, v.codigo_corto, v.fecha_inicio,
           v.fecha_fin, v.origen, v.estado, v.respondida_por_id, v.respondida_en, v.creada_en
      FROM autorizaciones_visita v
      JOIN unidades un ON un.id = v.unidad_id
      JOIN usuarios u ON u.id = v.creado_por_id
"""


def _visita(fila: Fila) -> AutorizacionVisita:
    return AutorizacionVisita(
        id=fila["id"],
        conjunto_id=fila["conjunto_id"],
        unidad_id=fila["unidad_id"],
        unidad_etiqueta=fila["unidad_etiqueta"],
        creado_por_id=fila["creado_por_id"],
        creado_por_nombre=fila["creado_por_nombre"],
        nombre_visitante=fila["nombre_visitante"],
        documento_visitante=fila["documento_visitante"],
        telefono_visitante=fila["telefono_visitante"],
        placa_vehiculo=fila["placa_vehiculo"],
        codigo_qr=fila["codigo_qr"],
        codigo_corto=fila["codigo_corto"],
        fecha_inicio=fila["fecha_inicio"],
        fecha_fin=fila["fecha_fin"],
        origen=OrigenVisita(fila["origen"]),
        estado=EstadoVisita(fila["estado"]),
        respondida_por_id=fila["respondida_por_id"],
        respondida_en=fila["respondida_en"],
        creada_en=fila["creada_en"],
    )


class RepositorioVisitasPostgres(RepositorioBase):
    async def crear(self, nueva: NuevaAutorizacion, codigo_corto: str) -> AutorizacionVisita | None:
        fila = await self._uno(
            """
            INSERT INTO autorizaciones_visita (conjunto_id, unidad_id, creado_por_id,
                nombre_visitante, documento_visitante, telefono_visitante, placa_vehiculo,
                codigo_corto, fecha_inicio, fecha_fin, origen, estado)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (conjunto_id, codigo_corto)
                WHERE estado IN ('ESPERANDO_RESIDENTE', 'PENDIENTE') DO NOTHING
            RETURNING id
            """,
            (
                nueva.conjunto_id,
                nueva.unidad_id,
                nueva.creado_por_id,
                nueva.nombre_visitante,
                nueva.documento_visitante,
                nueva.telefono_visitante,
                nueva.placa_vehiculo,
                codigo_corto,
                nueva.fecha_inicio,
                nueva.fecha_fin,
                str(nueva.origen),
                str(nueva.estado),
            ),
        )
        if fila is None:
            return None
        return await self.por_id(nueva.conjunto_id, fila["id"])

    async def por_id(
        self, conjunto_id: UUID, autorizacion_id: UUID, *, bloquear: bool = False
    ) -> AutorizacionVisita | None:
        bloqueo = " FOR UPDATE OF v" if bloquear else ""
        fila = await self._uno(
            f"{_CONSULTA_VISITAS} WHERE v.conjunto_id = %s AND v.id = %s{bloqueo}",
            (conjunto_id, autorizacion_id),
        )
        return _visita(fila) if fila else None

    async def por_codigo_qr(self, conjunto_id: UUID, codigo: UUID) -> AutorizacionVisita | None:
        fila = await self._uno(
            f"{_CONSULTA_VISITAS} WHERE v.conjunto_id = %s AND v.codigo_qr = %s",
            (conjunto_id, codigo),
        )
        return _visita(fila) if fila else None

    async def por_codigo_corto(
        self, conjunto_id: UUID, codigo: str, recientes_desde: datetime
    ) -> AutorizacionVisita | None:
        # El código corto solo es único entre las visitas vigentes: si no hay una vigente, se
        # devuelve la más reciente que lo usó (ya usada, cancelada o vencida) para que el guarda
        # sepa por qué no sirve. Las viejas o anonimizadas no se consideran.
        fila = await self._uno(
            f"{_CONSULTA_VISITAS} WHERE v.conjunto_id = %s AND v.codigo_corto = %s "
            "AND (v.estado IN (%s, %s) OR (v.fecha_fin >= %s AND v.anonimizado_en IS NULL)) "
            "ORDER BY (v.estado IN (%s, %s)) DESC, v.creada_en DESC LIMIT 1",
            (conjunto_id, codigo, *_VIGENTES, recientes_desde, *_VIGENTES),
        )
        return _visita(fila) if fila else None

    async def vigentes_por_documento(
        self, conjunto_id: UUID, documento: str, ahora: datetime
    ) -> Sequence[AutorizacionVisita]:
        filas = await self._todos(
            f"{_CONSULTA_VISITAS} WHERE v.conjunto_id = %s AND v.documento_visitante = %s "
            "AND v.estado = 'PENDIENTE' AND v.fecha_inicio <= %s AND v.fecha_fin >= %s "
            "ORDER BY v.fecha_inicio",
            (conjunto_id, documento, ahora + TOLERANCIA_LLEGADA_ANTICIPADA, ahora),
        )
        return [_visita(f) for f in filas]

    async def de_unidades(
        self,
        conjunto_id: UUID,
        unidad_ids: frozenset[UUID],
        desde: datetime | None = None,
        hasta: datetime | None = None,
        estados: frozenset[EstadoVisita] | None = None,
        historial: Mapping[UUID, date | None] | None = None,
    ) -> Sequence[AutorizacionVisita]:
        filtros = _Filtros("v.conjunto_id = %s", conjunto_id)
        filtros.y("v.unidad_id = ANY(%s)", list(unidad_ids))
        if historial is not None:
            filtros.historial("v.unidad_id", "v.creada_en", historial)
        if desde is not None:
            filtros.y("v.fecha_fin >= %s", desde)
        if hasta is not None:
            filtros.y("v.fecha_inicio <= %s", hasta)
        if estados is not None:
            filtros.y("v.estado = ANY(%s)", [str(e) for e in estados])
        filas = await self._todos(
            f"{_CONSULTA_VISITAS} WHERE {filtros.sql} ORDER BY v.fecha_inicio DESC LIMIT 500",
            filtros.parametros,
        )
        return [_visita(f) for f in filas]

    async def cambiar_estado(
        self,
        conjunto_id: UUID,
        autorizacion_id: UUID,
        estado: EstadoVisita,
        *,
        respondida_por_id: UUID | None = None,
        cuando: datetime | None = None,
        fecha_fin: datetime | None = None,
    ) -> None:
        await self._ejecutar(
            """
            UPDATE autorizaciones_visita
               SET estado = %s,
                   respondida_por_id = COALESCE(%s, respondida_por_id),
                   respondida_en = COALESCE(%s, respondida_en),
                   fecha_fin = COALESCE(%s, fecha_fin)
             WHERE conjunto_id = %s AND id = %s
            """,
            (str(estado), respondida_por_id, cuando, fecha_fin, conjunto_id, autorizacion_id),
        )

    async def vencer(self, ahora: datetime) -> int:
        return await self._ejecutar(
            "UPDATE autorizaciones_visita SET estado = 'EXPIRADO' "
            "WHERE estado IN (%s, %s) AND fecha_fin < %s",
            (*_VIGENTES, ahora),
        )

    async def anonimizar(self, conjunto_id: UUID, antes_de: datetime, cuando: datetime) -> int:
        # Las que siguen pendientes o esperando se anonimizan cuando también su franja quedó
        # fuera de la retención; al anonimizarlas dejan de estar vigentes.
        return await self._ejecutar(
            """
            UPDATE autorizaciones_visita
               SET nombre_visitante = NULL, documento_visitante = NULL,
                   telefono_visitante = NULL, placa_vehiculo = NULL, anonimizado_en = %s,
                   estado = CASE WHEN estado IN (%s, %s) THEN 'EXPIRADO' ELSE estado END
             WHERE conjunto_id = %s AND anonimizado_en IS NULL AND creada_en < %s
               AND (estado NOT IN (%s, %s) OR fecha_fin < %s)
            """,
            (cuando, *_VIGENTES, conjunto_id, antes_de, *_VIGENTES, antes_de),
        )

    async def cancelar_de_creador(
        self, conjunto_id: UUID, unidad_id: UUID, creado_por_id: UUID
    ) -> int:
        return await self._ejecutar(
            "UPDATE autorizaciones_visita SET estado = 'CANCELADO' "
            "WHERE conjunto_id = %s AND unidad_id = %s AND creado_por_id = %s "
            "AND estado IN (%s, %s)",
            (conjunto_id, unidad_id, creado_por_id, *_VIGENTES),
        )


# -- registros de acceso -----------------------------------------------------------------

_CONSULTA_ACCESOS = f"""
    SELECT r.id, r.conjunto_id, r.unidad_id, {_ETIQUETA}, r.guarda_id,
           g.nombre_completo AS guarda_nombre, r.autorizacion_id, r.tipo, r.nombre_persona,
           r.documento, r.placa, r.metodo_validacion, r.documento_verificado, r.observaciones,
           r.hora_entrada, r.hora_salida
      FROM registros_acceso r
      JOIN unidades un ON un.id = r.unidad_id
      JOIN usuarios g ON g.id = r.guarda_id
"""


def _acceso(fila: Fila) -> RegistroAcceso:
    return RegistroAcceso(
        id=fila["id"],
        conjunto_id=fila["conjunto_id"],
        unidad_id=fila["unidad_id"],
        unidad_etiqueta=fila["unidad_etiqueta"],
        guarda_id=fila["guarda_id"],
        guarda_nombre=fila["guarda_nombre"],
        autorizacion_id=fila["autorizacion_id"],
        tipo=TipoAcceso(fila["tipo"]),
        nombre_persona=fila["nombre_persona"],
        documento=fila["documento"],
        placa=fila["placa"],
        metodo_validacion=MetodoValidacion(fila["metodo_validacion"]),
        documento_verificado=fila["documento_verificado"],
        observaciones=fila["observaciones"],
        hora_entrada=fila["hora_entrada"],
        hora_salida=fila["hora_salida"],
    )


class RepositorioAccesosPostgres(RepositorioBase):
    async def crear(self, nuevo: NuevoRegistroAcceso) -> RegistroAcceso:
        fila = await self._uno_obligatorio(
            """
            INSERT INTO registros_acceso (conjunto_id, unidad_id, guarda_id, autorizacion_id,
                tipo, nombre_persona, documento, placa, metodo_validacion, documento_verificado,
                observaciones, hora_entrada)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING id
            """,
            (
                nuevo.conjunto_id,
                nuevo.unidad_id,
                nuevo.guarda_id,
                nuevo.autorizacion_id,
                str(nuevo.tipo),
                nuevo.nombre_persona,
                nuevo.documento,
                nuevo.placa,
                str(nuevo.metodo_validacion),
                nuevo.documento_verificado,
                nuevo.observaciones,
                nuevo.hora_entrada,
            ),
        )
        registro = await self.por_id(nuevo.conjunto_id, fila["id"])
        if registro is None:
            raise LookupError("No se encontró el registro recién creado")
        return registro

    async def por_id(self, conjunto_id: UUID, registro_id: UUID) -> RegistroAcceso | None:
        fila = await self._uno(
            f"{_CONSULTA_ACCESOS} WHERE r.conjunto_id = %s AND r.id = %s",
            (conjunto_id, registro_id),
        )
        return _acceso(fila) if fila else None

    async def listar(self, conjunto_id: UUID, filtro: FiltroAccesos) -> Sequence[RegistroAcceso]:
        filtros = _Filtros("r.conjunto_id = %s", conjunto_id)
        if filtro.desde is not None:
            filtros.y("r.hora_entrada >= %s", filtro.desde)
        if filtro.hasta is not None:
            filtros.y("r.hora_entrada <= %s", filtro.hasta)
        if filtro.unidad_id is not None:
            filtros.y("r.unidad_id = %s", filtro.unidad_id)
        if filtro.solo_abiertos:
            filtros.y("r.hora_salida IS NULL")
        filas = await self._todos(
            f"{_CONSULTA_ACCESOS} WHERE {filtros.sql} ORDER BY r.hora_entrada DESC LIMIT 500",
            filtros.parametros,
        )
        return [_acceso(f) for f in filas]

    async def registrar_salida(
        self, conjunto_id: UUID, registro_id: UUID, guarda_id: UUID, cuando: datetime
    ) -> bool:
        return (
            await self._ejecutar(
                "UPDATE registros_acceso SET hora_salida = %s, guarda_salida_id = %s "
                "WHERE conjunto_id = %s AND id = %s AND hora_salida IS NULL",
                (cuando, guarda_id, conjunto_id, registro_id),
            )
            == 1
        )

    async def registrar_intento_fallido(
        self,
        conjunto_id: UUID,
        guarda_id: UUID,
        cuando: datetime,
        tipo: TipoIntentoPorteria = TipoIntentoPorteria.CODIGO,
    ) -> None:
        await self._ejecutar(
            "INSERT INTO intentos_codigo (conjunto_id, guarda_id, creado_en, tipo) "
            "VALUES (%s, %s, %s, %s)",
            (conjunto_id, guarda_id, cuando, tipo.value),
        )

    async def intentos_fallidos(
        self,
        guarda_id: UUID,
        desde: datetime,
        tipo: TipoIntentoPorteria = TipoIntentoPorteria.CODIGO,
    ) -> int:
        fila = await self._uno_obligatorio(
            "SELECT count(*) AS n FROM intentos_codigo "
            "WHERE guarda_id = %s AND tipo = %s AND creado_en >= %s",
            (guarda_id, tipo.value, desde),
        )
        return int(fila["n"])

    async def contar(self, conjunto_id: UUID, desde: datetime, hasta: datetime) -> int:
        fila = await self._uno_obligatorio(
            "SELECT count(*) AS n FROM registros_acceso "
            "WHERE conjunto_id = %s AND hora_entrada >= %s AND hora_entrada < %s",
            (conjunto_id, desde, hasta),
        )
        return int(fila["n"])

    async def visitantes_dentro(self, conjunto_id: UUID, desde: datetime) -> int:
        fila = await self._uno_obligatorio(
            "SELECT count(*) AS n FROM registros_acceso "
            "WHERE conjunto_id = %s AND hora_salida IS NULL AND tipo = 'VISITANTE' "
            "AND hora_entrada >= %s",
            (conjunto_id, desde),
        )
        return int(fila["n"])

    async def anonimizar(self, conjunto_id: UUID, antes_de: datetime, cuando: datetime) -> int:
        return await self._ejecutar(
            """
            UPDATE registros_acceso
               SET nombre_persona = NULL, documento = NULL, placa = NULL,
                   observaciones = NULL, anonimizado_en = %s
             WHERE conjunto_id = %s AND anonimizado_en IS NULL AND hora_entrada < %s
            """,
            (cuando, conjunto_id, antes_de),
        )


# -- correspondencia ---------------------------------------------------------------------

_CONSULTA_CORRESPONDENCIA = f"""
    SELECT c.id, c.conjunto_id, c.unidad_id, {_ETIQUETA}, g.nombre_completo AS guarda_nombre,
           c.tipo, c.remitente, c.estado, c.fecha_recepcion, c.fecha_entrega,
           c.recibido_por_nombre, {_columnas_archivo("a", "foto_")}
      FROM correspondencia c
      JOIN unidades un ON un.id = c.unidad_id
      JOIN usuarios g ON g.id = c.guarda_id
      LEFT JOIN archivos a ON a.id = c.foto_archivo_id
"""


def _correspondencia(fila: Fila) -> Correspondencia:
    return Correspondencia(
        id=fila["id"],
        conjunto_id=fila["conjunto_id"],
        unidad_id=fila["unidad_id"],
        unidad_etiqueta=fila["unidad_etiqueta"],
        guarda_nombre=fila["guarda_nombre"],
        tipo=TipoCorrespondencia(fila["tipo"]),
        remitente=fila["remitente"],
        foto=_archivo_opcional(fila, "foto_"),
        estado=EstadoCorrespondencia(fila["estado"]),
        fecha_recepcion=fila["fecha_recepcion"],
        fecha_entrega=fila["fecha_entrega"],
        recibido_por_nombre=fila["recibido_por_nombre"],
    )


class RepositorioCorrespondenciaPostgres(RepositorioBase):
    async def crear(
        self,
        conjunto_id: UUID,
        unidad_id: UUID,
        guarda_id: UUID,
        tipo: TipoCorrespondencia,
        remitente: str | None,
        foto_archivo_id: UUID | None,
        cuando: datetime,
    ) -> Correspondencia:
        fila = await self._uno_obligatorio(
            "INSERT INTO correspondencia (conjunto_id, unidad_id, guarda_id, tipo, remitente, "
            "foto_archivo_id, fecha_recepcion) VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id",
            (conjunto_id, unidad_id, guarda_id, str(tipo), remitente, foto_archivo_id, cuando),
        )
        creada = await self.por_id(conjunto_id, fila["id"])
        if creada is None:
            raise LookupError("No se encontró la correspondencia recién creada")
        return creada

    async def por_id(self, conjunto_id: UUID, correspondencia_id: UUID) -> Correspondencia | None:
        fila = await self._uno(
            f"{_CONSULTA_CORRESPONDENCIA} WHERE c.conjunto_id = %s AND c.id = %s",
            (conjunto_id, correspondencia_id),
        )
        return _correspondencia(fila) if fila else None

    async def listar(
        self,
        conjunto_id: UUID,
        unidad_ids: frozenset[UUID] | None = None,
        estado: EstadoCorrespondencia | None = None,
        historial: Mapping[UUID, date | None] | None = None,
    ) -> Sequence[Correspondencia]:
        filtros = _Filtros("c.conjunto_id = %s", conjunto_id)
        if unidad_ids is not None:
            filtros.y("c.unidad_id = ANY(%s)", list(unidad_ids))
        if historial is not None:
            filtros.historial("c.unidad_id", "c.fecha_recepcion", historial)
        if estado is not None:
            filtros.y("c.estado = %s", str(estado))
        filas = await self._todos(
            f"{_CONSULTA_CORRESPONDENCIA} WHERE {filtros.sql} "
            "ORDER BY c.fecha_recepcion DESC LIMIT 500",
            filtros.parametros,
        )
        return [_correspondencia(f) for f in filas]

    async def entregar(
        self,
        conjunto_id: UUID,
        correspondencia_id: UUID,
        entregado_por_id: UUID,
        recibido_por_nombre: str,
        cuando: datetime,
    ) -> bool:
        return (
            await self._ejecutar(
                "UPDATE correspondencia SET estado = 'ENTREGADO', fecha_entrega = %s, "
                "entregado_por_id = %s, recibido_por_nombre = %s "
                "WHERE conjunto_id = %s AND id = %s AND estado = 'EN_PORTERIA'",
                (cuando, entregado_por_id, recibido_por_nombre, conjunto_id, correspondencia_id),
            )
            == 1
        )

    async def por_recordar(self, ahora: datetime) -> Sequence[CorrespondenciaPorRecordar]:
        # Unidades con al menos un envío vencido; de cada una se agrega todo lo que sigue en
        # portería, para recordarlo y marcarlo en un solo aviso.
        filas = await self._todos(
            f"""
            SELECT c.conjunto_id, c.unidad_id, {_ETIQUETA},
                   array_agg(c.id ORDER BY c.fecha_recepcion) AS ids,
                   min(c.fecha_recepcion) AS desde
              FROM correspondencia c
              JOIN configuracion_porteria cp ON cp.conjunto_id = c.conjunto_id
              JOIN unidades un ON un.id = c.unidad_id
             WHERE c.estado = 'EN_PORTERIA'
               AND cp.dias_recordatorio_correspondencia > 0
             GROUP BY c.conjunto_id, c.unidad_id, un.torre_bloque, un.numero,
                      cp.dias_recordatorio_correspondencia
            HAVING bool_or(COALESCE(c.recordado_en, c.fecha_recepcion)
                           <= %s - make_interval(days => cp.dias_recordatorio_correspondencia))
             ORDER BY c.conjunto_id, desde
            """,
            (ahora,),
        )
        return [
            CorrespondenciaPorRecordar(
                conjunto_id=f["conjunto_id"],
                unidad_id=f["unidad_id"],
                unidad_etiqueta=f["unidad_etiqueta"],
                ids=tuple(f["ids"]),
                desde=f["desde"],
            )
            for f in filas
        ]

    async def marcar_recordadas(self, ids: Sequence[UUID], cuando: datetime) -> None:
        await self._ejecutar(
            "UPDATE correspondencia SET recordado_en = %s "
            "WHERE id = ANY(%s) AND estado = 'EN_PORTERIA'",
            (cuando, list(ids)),
        )

    async def anonimizar(self, conjunto_id: UUID, antes_de: datetime, cuando: datetime) -> int:
        return await self._ejecutar(
            "UPDATE correspondencia SET recibido_por_nombre = NULL, anonimizado_en = %s "
            "WHERE conjunto_id = %s AND anonimizado_en IS NULL AND estado = 'ENTREGADO' "
            "AND fecha_entrega < %s",
            (cuando, conjunto_id, antes_de),
        )


# -- minuta ------------------------------------------------------------------------------

_CONSULTA_MINUTA = f"""
    SELECT m.id, m.conjunto_id, m.guarda_id, g.nombre_completo AS guarda_nombre, m.categoria,
           m.descripcion, m.creado_en, {_columnas_archivo("a", "foto_")}
      FROM minuta m
      JOIN usuarios g ON g.id = m.guarda_id
      LEFT JOIN archivos a ON a.id = m.foto_archivo_id
"""


def _entrada_minuta(fila: Fila) -> EntradaMinuta:
    return EntradaMinuta(
        id=fila["id"],
        conjunto_id=fila["conjunto_id"],
        guarda_id=fila["guarda_id"],
        guarda_nombre=fila["guarda_nombre"],
        categoria=CategoriaMinuta(fila["categoria"]),
        descripcion=fila["descripcion"],
        foto=_archivo_opcional(fila, "foto_"),
        creado_en=fila["creado_en"],
    )


class RepositorioMinutaPostgres(RepositorioBase):
    async def crear(
        self,
        conjunto_id: UUID,
        guarda_id: UUID,
        categoria: CategoriaMinuta,
        descripcion: str,
        foto_archivo_id: UUID | None,
        cuando: datetime,
    ) -> EntradaMinuta:
        fila = await self._uno_obligatorio(
            "INSERT INTO minuta (conjunto_id, guarda_id, categoria, descripcion, foto_archivo_id, "
            "creado_en) VALUES (%s, %s, %s, %s, %s, %s) RETURNING id",
            (conjunto_id, guarda_id, str(categoria), descripcion, foto_archivo_id, cuando),
        )
        entrada = await self.por_id(conjunto_id, fila["id"])
        if entrada is None:
            raise LookupError("No se encontró la entrada recién creada")
        return entrada

    async def por_id(self, conjunto_id: UUID, entrada_id: UUID) -> EntradaMinuta | None:
        fila = await self._uno(
            f"{_CONSULTA_MINUTA} WHERE m.conjunto_id = %s AND m.id = %s",
            (conjunto_id, entrada_id),
        )
        return _entrada_minuta(fila) if fila else None

    async def listar(self, conjunto_id: UUID, filtro: FiltroMinuta) -> Sequence[EntradaMinuta]:
        filtros = _Filtros("m.conjunto_id = %s", conjunto_id)
        if filtro.desde is not None:
            filtros.y("m.creado_en >= %s", filtro.desde)
        if filtro.hasta is not None:
            filtros.y("m.creado_en <= %s", filtro.hasta)
        if filtro.categoria is not None:
            filtros.y("m.categoria = %s", str(filtro.categoria))
        filas = await self._todos(
            f"{_CONSULTA_MINUTA} WHERE {filtros.sql} ORDER BY m.creado_en DESC LIMIT 500",
            filtros.parametros,
        )
        return [_entrada_minuta(f) for f in filas]


# -- trasteos ----------------------------------------------------------------------------

_CONSULTA_TRASTEOS = f"""
    SELECT t.id, t.conjunto_id, t.unidad_id, {_ETIQUETA}, t.solicitado_por_id,
           u.nombre_completo AS solicitado_por_nombre, t.tipo, t.fecha, t.hora_inicio,
           t.hora_fin, t.placa_vehiculo, t.empresa, t.personal, t.estado, t.aprobado_por_id,
           t.motivo_rechazo, t.iniciado_en, t.terminado_en, t.observaciones_porteria,
           t.novedades_danos, t.creado_en, {_columnas_archivo("a", "foto_")}
      FROM trasteos t
      JOIN unidades un ON un.id = t.unidad_id
      JOIN usuarios u ON u.id = t.solicitado_por_id
      LEFT JOIN archivos a ON a.id = t.foto_novedad_archivo_id
"""


def _personal(datos: list[dict[str, Any]]) -> tuple[PersonaTrasteo, ...]:
    return tuple(PersonaTrasteo(nombre=p["nombre"], documento=p["documento"]) for p in datos)


def _trasteo(fila: Fila) -> Trasteo:
    return Trasteo(
        id=fila["id"],
        conjunto_id=fila["conjunto_id"],
        unidad_id=fila["unidad_id"],
        unidad_etiqueta=fila["unidad_etiqueta"],
        solicitado_por_id=fila["solicitado_por_id"],
        solicitado_por_nombre=fila["solicitado_por_nombre"],
        datos=DatosTrasteo(
            tipo=TipoTrasteo(fila["tipo"]),
            fecha=fila["fecha"],
            hora_inicio=fila["hora_inicio"],
            hora_fin=fila["hora_fin"],
            placa_vehiculo=fila["placa_vehiculo"],
            empresa=fila["empresa"],
            personal=_personal(fila["personal"]),
        ),
        estado=EstadoTrasteo(fila["estado"]),
        aprobado_por_id=fila["aprobado_por_id"],
        motivo_rechazo=fila["motivo_rechazo"],
        iniciado_en=fila["iniciado_en"],
        terminado_en=fila["terminado_en"],
        observaciones_porteria=fila["observaciones_porteria"],
        novedades_danos=fila["novedades_danos"],
        foto_novedad=_archivo_opcional(fila, "foto_"),
        creado_en=fila["creado_en"],
    )


class RepositorioTrasteosPostgres(RepositorioBase):
    async def crear(
        self,
        conjunto_id: UUID,
        unidad_id: UUID,
        solicitado_por_id: UUID,
        datos: DatosTrasteo,
        estado: EstadoTrasteo,
        aprobado_por_id: UUID | None,
    ) -> Trasteo:
        fila = await self._uno_obligatorio(
            """
            INSERT INTO trasteos (conjunto_id, unidad_id, solicitado_por_id, tipo, fecha,
                hora_inicio, hora_fin, placa_vehiculo, empresa, personal, estado,
                aprobado_por_id)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING id
            """,
            (
                conjunto_id,
                unidad_id,
                solicitado_por_id,
                str(datos.tipo),
                datos.fecha,
                datos.hora_inicio,
                datos.hora_fin,
                datos.placa_vehiculo,
                datos.empresa,
                Jsonb([{"nombre": p.nombre, "documento": p.documento} for p in datos.personal]),
                str(estado),
                aprobado_por_id,
            ),
        )
        trasteo = await self.por_id(conjunto_id, fila["id"])
        if trasteo is None:
            raise LookupError("No se encontró el trasteo recién creado")
        return trasteo

    async def por_id(
        self, conjunto_id: UUID, trasteo_id: UUID, *, bloquear: bool = False
    ) -> Trasteo | None:
        bloqueo = " FOR UPDATE OF t" if bloquear else ""
        fila = await self._uno(
            f"{_CONSULTA_TRASTEOS} WHERE t.conjunto_id = %s AND t.id = %s{bloqueo}",
            (conjunto_id, trasteo_id),
        )
        return _trasteo(fila) if fila else None

    async def listar(
        self,
        conjunto_id: UUID,
        unidad_ids: frozenset[UUID] | None = None,
        fecha: date | None = None,
        estados: frozenset[EstadoTrasteo] | None = None,
        historial: Mapping[UUID, date | None] | None = None,
        solicitante_id: UUID | None = None,
    ) -> Sequence[Trasteo]:
        filtros = _Filtros("t.conjunto_id = %s", conjunto_id)
        if unidad_ids is not None:
            filtros.y("t.unidad_id = ANY(%s)", list(unidad_ids))
        if historial is not None:
            propias = ("t.solicitado_por_id", solicitante_id) if solicitante_id else None
            filtros.historial("t.unidad_id", "t.creado_en", historial, propias=propias)
        if fecha is not None:
            filtros.y("t.fecha = %s", fecha)
        if estados is not None:
            filtros.y("t.estado = ANY(%s)", [str(e) for e in estados])
        filas = await self._todos(
            f"{_CONSULTA_TRASTEOS} WHERE {filtros.sql} "
            "ORDER BY t.fecha DESC, t.hora_inicio LIMIT 500",
            filtros.parametros,
        )
        return [_trasteo(f) for f in filas]

    async def resolver(
        self,
        conjunto_id: UUID,
        trasteo_id: UUID,
        estado: EstadoTrasteo,
        aprobado_por_id: UUID | None,
        motivo_rechazo: str | None,
    ) -> None:
        await self._ejecutar(
            "UPDATE trasteos SET estado = %s, aprobado_por_id = %s, motivo_rechazo = %s "
            "WHERE conjunto_id = %s AND id = %s",
            (str(estado), aprobado_por_id, motivo_rechazo, conjunto_id, trasteo_id),
        )

    async def iniciar(
        self,
        conjunto_id: UUID,
        trasteo_id: UUID,
        guarda_id: UUID,
        observaciones: str | None,
        cuando: datetime,
    ) -> None:
        await self._ejecutar(
            "UPDATE trasteos SET estado = 'EN_CURSO', iniciado_en = %s, guarda_id = %s, "
            "observaciones_porteria = %s WHERE conjunto_id = %s AND id = %s",
            (cuando, guarda_id, observaciones, conjunto_id, trasteo_id),
        )

    async def terminar(
        self,
        conjunto_id: UUID,
        trasteo_id: UUID,
        guarda_id: UUID,
        observaciones: str | None,
        novedades_danos: str | None,
        foto_archivo_id: UUID | None,
        cuando: datetime,
    ) -> None:
        await self._ejecutar(
            """
            UPDATE trasteos
               SET estado = 'TERMINADO', terminado_en = %s, guarda_id = %s,
                   observaciones_porteria = COALESCE(%s, observaciones_porteria),
                   novedades_danos = %s, foto_novedad_archivo_id = %s
             WHERE conjunto_id = %s AND id = %s
            """,
            (
                cuando,
                guarda_id,
                observaciones,
                novedades_danos,
                foto_archivo_id,
                conjunto_id,
                trasteo_id,
            ),
        )

    async def anonimizar(self, conjunto_id: UUID, antes_de: date, cuando: datetime) -> int:
        # La foto de la novedad queda sin referencia; el archivo sigue el ciclo de los archivos.
        return await self._ejecutar(
            """
            UPDATE trasteos
               SET personal = '[]'::jsonb, placa_vehiculo = NULL, empresa = NULL,
                   observaciones_porteria = NULL, novedades_danos = NULL,
                   foto_novedad_archivo_id = NULL, anonimizado_en = %s
             WHERE conjunto_id = %s AND anonimizado_en IS NULL AND fecha < %s
            """,
            (cuando, conjunto_id, antes_de),
        )

    async def bloquear_dia(self, conjunto_id: UUID, fecha: date) -> None:
        # Serializa las solicitudes y aprobaciones del mismo día del conjunto hasta el fin de la
        # transacción, para que dos franjas cruzadas no entren a la vez.
        await self._uno_obligatorio(
            "SELECT pg_advisory_xact_lock(hashtextextended(%s, 0)) IS NULL AS bloqueado",
            (f"trasteos:{conjunto_id}:{fecha.isoformat()}",),
        )

    async def cruzado(
        self,
        conjunto_id: UUID,
        fecha: date,
        hora_inicio: time,
        hora_fin: time,
        excluir_id: UUID | None = None,
    ) -> bool:
        fila = await self._uno_obligatorio(
            """
            SELECT EXISTS (
                SELECT 1 FROM trasteos
                 WHERE conjunto_id = %s AND fecha = %s
                   AND estado IN ('SOLICITADO', 'APROBADO', 'EN_CURSO')
                   AND hora_inicio < %s AND hora_fin > %s
                   AND id IS DISTINCT FROM %s
            ) AS cruzado
            """,
            (conjunto_id, fecha, hora_fin, hora_inicio, excluir_id),
        )
        return bool(fila["cruzado"])

    async def cancelar_de_solicitante(
        self, conjunto_id: UUID, unidad_id: UUID, solicitado_por_id: UUID
    ) -> int:
        return await self._ejecutar(
            "UPDATE trasteos SET estado = 'CANCELADO' "
            "WHERE conjunto_id = %s AND unidad_id = %s AND solicitado_por_id = %s "
            "AND estado IN ('SOLICITADO', 'APROBADO') AND tipo <> 'SALIDA'",
            (conjunto_id, unidad_id, solicitado_por_id),
        )


# -- llamadas ----------------------------------------------------------------------------

_CONSULTA_LLAMADAS = f"""
    SELECT l.id, l.conjunto_id, l.unidad_id, {_ETIQUETA}, l.guarda_id,
           g.nombre_completo AS guarda_nombre, l.autorizacion_id, l.sala_id,
           l.sala_datos, l.contestada_por_id, l.inicio, l.contestada_en, l.fin, l.estado
      FROM llamadas_porteria l
      JOIN unidades un ON un.id = l.unidad_id
      JOIN usuarios g ON g.id = l.guarda_id
"""


def _llamada(fila: Fila) -> LlamadaPorteria:
    return LlamadaPorteria(
        id=fila["id"],
        conjunto_id=fila["conjunto_id"],
        unidad_id=fila["unidad_id"],
        unidad_etiqueta=fila["unidad_etiqueta"],
        guarda_id=fila["guarda_id"],
        guarda_nombre=fila["guarda_nombre"],
        autorizacion_id=fila["autorizacion_id"],
        sala_id=fila["sala_id"],
        sala_datos=fila["sala_datos"],
        contestada_por_id=fila["contestada_por_id"],
        inicio=fila["inicio"],
        contestada_en=fila["contestada_en"],
        fin=fila["fin"],
        estado=EstadoLlamada(fila["estado"]),
    )


class RepositorioLlamadasPostgres(RepositorioBase):
    async def crear(
        self,
        conjunto_id: UUID,
        unidad_id: UUID,
        guarda_id: UUID,
        autorizacion_id: UUID | None,
        sala: Sala,
        cuando: datetime,
    ) -> LlamadaPorteria:
        fila = await self._uno_obligatorio(
            "INSERT INTO llamadas_porteria (conjunto_id, unidad_id, guarda_id, autorizacion_id, "
            "sala_id, sala_datos, inicio) VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id",
            (
                conjunto_id,
                unidad_id,
                guarda_id,
                autorizacion_id,
                sala.id,
                Jsonb(sala.datos),
                cuando,
            ),
        )
        llamada = await self.por_id(conjunto_id, fila["id"])
        if llamada is None:
            raise LookupError("No se encontró la llamada recién creada")
        return llamada

    async def por_id(
        self, conjunto_id: UUID, llamada_id: UUID, *, bloquear: bool = False
    ) -> LlamadaPorteria | None:
        bloqueo = " FOR UPDATE OF l" if bloquear else ""
        fila = await self._uno(
            f"{_CONSULTA_LLAMADAS} WHERE l.conjunto_id = %s AND l.id = %s{bloqueo}",
            (conjunto_id, llamada_id),
        )
        return _llamada(fila) if fila else None

    async def timbrando(
        self, conjunto_id: UUID, unidad_ids: frozenset[UUID], desde: datetime
    ) -> Sequence[LlamadaPorteria]:
        filas = await self._todos(
            f"{_CONSULTA_LLAMADAS} WHERE l.conjunto_id = %s AND l.unidad_id = ANY(%s) "
            "AND l.estado = 'TIMBRANDO' AND l.inicio >= %s ORDER BY l.inicio",
            (conjunto_id, list(unidad_ids), desde),
        )
        return [_llamada(f) for f in filas]

    async def timbrando_desde_antes(self, antes_de: datetime) -> Sequence[LlamadaPorteria]:
        """Llamadas de todos los conjuntos que siguen timbrando desde antes de ``antes_de``,
        bloqueadas; las que otra transacción tiene tomadas se dejan para la próxima ronda."""
        filas = await self._todos(
            f"{_CONSULTA_LLAMADAS} WHERE l.estado = 'TIMBRANDO' AND l.inicio < %s "
            "ORDER BY l.inicio LIMIT 500 FOR UPDATE OF l SKIP LOCKED",
            (antes_de,),
        )
        return [_llamada(f) for f in filas]

    async def listar(
        self, conjunto_id: UUID, unidad_id: UUID | None = None, limite: int = 50
    ) -> Sequence[LlamadaPorteria]:
        filtros = _Filtros("l.conjunto_id = %s", conjunto_id)
        if unidad_id is not None:
            filtros.y("l.unidad_id = %s", unidad_id)
        filas = await self._todos(
            f"{_CONSULTA_LLAMADAS} WHERE {filtros.sql} ORDER BY l.inicio DESC LIMIT %s",
            [*filtros.parametros, limite],
        )
        return [_llamada(f) for f in filas]

    async def cambiar_estado(
        self,
        conjunto_id: UUID,
        llamada_id: UUID,
        estado: EstadoLlamada,
        cuando: datetime,
        contestada_por_id: UUID | None = None,
    ) -> None:
        contestada = estado == EstadoLlamada.CONTESTADA
        await self._ejecutar(
            """
            UPDATE llamadas_porteria
               SET estado = %s,
                   contestada_por_id = COALESCE(%s, contestada_por_id),
                   contestada_en = CASE WHEN %s THEN %s ELSE contestada_en END,
                   fin = CASE WHEN %s THEN fin ELSE %s END
             WHERE conjunto_id = %s AND id = %s
            """,
            (
                str(estado),
                contestada_por_id,
                contestada,
                cuando,
                contestada,
                cuando,
                conjunto_id,
                llamada_id,
            ),
        )


# -- suscripciones push ------------------------------------------------------------------


class RepositorioSuscripcionesPushPostgres(RepositorioBase):
    async def guardar(
        self, usuario_id: UUID, endpoint: str, p256dh: str, auth: str, user_agent: str | None
    ) -> None:
        await self._ejecutar(
            """
            INSERT INTO suscripciones_push (usuario_id, endpoint, p256dh, auth, user_agent)
            VALUES (%s, %s, %s, %s, %s)
            ON CONFLICT (endpoint) DO UPDATE
               SET usuario_id = EXCLUDED.usuario_id, p256dh = EXCLUDED.p256dh,
                   auth = EXCLUDED.auth, user_agent = EXCLUDED.user_agent, creada_en = now()
            """,
            (usuario_id, endpoint, p256dh, auth, user_agent),
        )

    async def eliminar(self, usuario_id: UUID, endpoint: str) -> None:
        await self._ejecutar(
            "DELETE FROM suscripciones_push WHERE usuario_id = %s AND endpoint = %s",
            (usuario_id, endpoint),
        )

    async def eliminar_por_id(self, suscripcion_id: UUID) -> None:
        await self._ejecutar("DELETE FROM suscripciones_push WHERE id = %s", (suscripcion_id,))

    async def de_usuario(self, usuario_id: UUID) -> Sequence[SuscripcionPush]:
        filas = await self._todos(
            "SELECT id, usuario_id, endpoint, p256dh, auth FROM suscripciones_push "
            "WHERE usuario_id = %s ORDER BY creada_en DESC",
            (usuario_id,),
        )
        return [
            SuscripcionPush(
                id=f["id"],
                usuario_id=f["usuario_id"],
                endpoint=f["endpoint"],
                p256dh=f["p256dh"],
                auth=f["auth"],
            )
            for f in filas
        ]

    async def marcar_usada(self, suscripcion_id: UUID, cuando: datetime) -> None:
        await self._ejecutar(
            "UPDATE suscripciones_push SET usada_en = %s WHERE id = %s", (cuando, suscripcion_id)
        )

    async def eliminar_de_usuario(self, usuario_id: UUID) -> int:
        return await self._ejecutar(
            "DELETE FROM suscripciones_push WHERE usuario_id = %s", (usuario_id,)
        )

    async def eliminar_de_inactivos(self) -> int:
        return await self._ejecutar(
            "DELETE FROM suscripciones_push s USING usuarios u "
            "WHERE u.id = s.usuario_id AND NOT u.activo"
        )

    async def cobertura(self, conjunto_id: UUID, rol: Rol) -> tuple[int, int]:
        fila = await self._uno_obligatorio(
            """
            SELECT count(DISTINCT m.usuario_id) FILTER (
                       WHERE EXISTS (SELECT 1 FROM suscripciones_push s
                                      WHERE s.usuario_id = m.usuario_id)) AS con_push,
                   count(DISTINCT m.usuario_id) AS total
              FROM membresias m
             WHERE m.conjunto_id = %s AND m.rol = %s AND m.activo
            """,
            (conjunto_id, str(rol)),
        )
        return int(fila["con_push"]), int(fila["total"])


def _suscripcion(f: Fila) -> SuscripcionPush:
    return SuscripcionPush(
        id=f["id"],
        usuario_id=f["usuario_id"],
        endpoint=f["endpoint"],
        p256dh=f["p256dh"],
        auth=f["auth"],
    )


class RepositorioAvisosPushPostgres(RepositorioBase):
    """Bandeja de salida de avisos push. ``encolados`` cuenta los de esta transacción: la API
    despierta al despachador cuando la confirma."""

    def __init__(self, conexion: AsyncConnection[Fila]) -> None:
        super().__init__(conexion)
        self.encolados = 0

    async def encolar(
        self,
        usuario_id: UUID,
        conjunto_id: UUID | None,
        tipo: str,
        aviso: dict[str, object],
        cuando: datetime,
    ) -> None:
        await self._ejecutar(
            "INSERT INTO avisos_push (usuario_id, conjunto_id, tipo, aviso, siguiente_intento_en, "
            "creado_en) VALUES (%s, %s, %s, %s, %s, %s)",
            (usuario_id, conjunto_id, tipo, Jsonb(aviso), cuando, cuando),
        )
        self.encolados += 1

    async def tomar(
        self, limite: int, ahora: datetime, abandonados_antes_de: datetime
    ) -> Sequence[AvisoPushTomado]:
        filas = await self._todos(
            """
            UPDATE avisos_push a SET tomado_en = %(ahora)s
              FROM usuarios u
             WHERE a.id IN (
                   SELECT p.id FROM avisos_push p
                    WHERE p.estado = 'PENDIENTE' AND p.siguiente_intento_en <= %(ahora)s
                      AND (p.tomado_en IS NULL OR p.tomado_en < %(abandono)s)
                    ORDER BY p.siguiente_intento_en
                    LIMIT %(limite)s
                      FOR UPDATE SKIP LOCKED)
               AND u.id = a.usuario_id
            RETURNING a.id, a.conjunto_id, a.aviso, a.intentos, a.siguiente_intento_en,
                      u.id AS usuario_id, u.cognito_sub, u.email::text AS email,
                      u.nombre_completo, u.telefono, u.documento_identidad, u.activo
            """,
            {"ahora": ahora, "abandono": abandonados_antes_de, "limite": limite},
        )
        if not filas:
            return []
        suscripciones = await self._todos(
            "SELECT id, usuario_id, endpoint, p256dh, auth FROM suscripciones_push "
            "WHERE usuario_id = ANY(%s) ORDER BY creada_en DESC",
            (sorted({f["usuario_id"] for f in filas}),),
        )
        por_usuario: dict[UUID, list[SuscripcionPush]] = {}
        for fila in suscripciones:
            por_usuario.setdefault(fila["usuario_id"], []).append(_suscripcion(fila))
        return [
            AvisoPushTomado(
                id=f["id"],
                usuario=Usuario(
                    id=f["usuario_id"],
                    cognito_sub=f["cognito_sub"],
                    email=f["email"],
                    nombre_completo=f["nombre_completo"],
                    telefono=f["telefono"],
                    documento_identidad=f["documento_identidad"],
                    activo=f["activo"],
                ),
                conjunto_id=f["conjunto_id"],
                aviso=dict(f["aviso"]),
                intentos=int(f["intentos"]),
                suscripciones=tuple(por_usuario.get(f["usuario_id"], ())),
            )
            for f in sorted(filas, key=lambda f: f["siguiente_intento_en"])
        ]

    async def cerrar(
        self, aviso_id: UUID, estado: EstadoAvisoPush, error: str | None, cuando: datetime
    ) -> None:
        await self._ejecutar(
            "UPDATE avisos_push SET estado = %s, ultimo_error = %s, intentos = intentos + 1, "
            "tomado_en = NULL, cerrado_en = %s WHERE id = %s AND estado = 'PENDIENTE'",
            (str(estado), error[:500] if error else None, cuando, aviso_id),
        )

    async def reprogramar(self, aviso_id: UUID, error: str, siguiente_intento: datetime) -> None:
        await self._ejecutar(
            "UPDATE avisos_push SET ultimo_error = %s, intentos = intentos + 1, tomado_en = NULL, "
            "siguiente_intento_en = %s WHERE id = %s AND estado = 'PENDIENTE'",
            (error[:500], siguiente_intento, aviso_id),
        )

    async def purgar(self, antes_de: datetime) -> int:
        return await self._ejecutar(
            "DELETE FROM avisos_push WHERE estado <> 'PENDIENTE' AND cerrado_en < %s", (antes_de,)
        )
