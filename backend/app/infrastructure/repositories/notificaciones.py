"""Bandeja de notificaciones de la web y conteo de trámites pendientes."""

from collections.abc import Sequence
from datetime import datetime
from uuid import UUID

from app.domain.puertos import AvisoInmediato, ConteosPendientes, Notificacion
from app.infrastructure.repositories.base import Fila, RepositorioBase

_COLUMNAS = "id, tipo, titulo, cuerpo, ruta, creada_en, leida_en"
# Las del conjunto activo y las de la plataforma (sin conjunto). Sin conjunto activo, todas.
_DEL_CONJUNTO = (
    "usuario_id = %(usuario)s AND "
    "(%(conjunto)s::uuid IS NULL OR conjunto_id IS NULL OR conjunto_id = %(conjunto)s)"
)


def _notificacion(fila: Fila) -> Notificacion:
    return Notificacion(
        id=fila["id"],
        tipo=fila["tipo"],
        titulo=fila["titulo"],
        cuerpo=fila["cuerpo"],
        ruta=fila["ruta"],
        creada_en=fila["creada_en"],
        leida_en=fila["leida_en"],
    )


class RepositorioNotificacionesPostgres(RepositorioBase):
    async def registrar(
        self, usuario_id: UUID, conjunto_id: UUID | None, aviso: AvisoInmediato, cuando: datetime
    ) -> None:
        # Solo rutas internas del frontend: la campana nunca lleva a otro sitio.
        ruta = (
            aviso.ruta
            if aviso.ruta.startswith("/") and not aviso.ruta.startswith("//")
            else "/inicio"
        )
        await self._ejecutar(
            "INSERT INTO notificaciones (usuario_id, conjunto_id, tipo, titulo, cuerpo, ruta, "
            "creada_en) VALUES (%s, %s, %s, %s, %s, %s, %s)",
            (usuario_id, conjunto_id, aviso.tipo, aviso.titulo, aviso.cuerpo, ruta, cuando),
        )

    async def recientes(
        self, usuario_id: UUID, conjunto_id: UUID | None, limite: int
    ) -> Sequence[Notificacion]:
        filas = await self._todos(
            f"SELECT {_COLUMNAS} FROM notificaciones WHERE {_DEL_CONJUNTO} "
            "ORDER BY creada_en DESC, id LIMIT %(limite)s",
            {"usuario": usuario_id, "conjunto": conjunto_id, "limite": limite},
        )
        return [_notificacion(f) for f in filas]

    async def sin_leer(self, usuario_id: UUID, conjunto_id: UUID | None) -> int:
        fila = await self._uno_obligatorio(
            f"SELECT count(*) AS total FROM notificaciones WHERE {_DEL_CONJUNTO} "
            "AND leida_en IS NULL",
            {"usuario": usuario_id, "conjunto": conjunto_id},
        )
        return int(fila["total"])

    async def recibio_desde(
        self, usuario_id: UUID, conjunto_id: UUID | None, tipo: str, desde: datetime
    ) -> bool:
        fila = await self._uno_obligatorio(
            "SELECT EXISTS (SELECT 1 FROM notificaciones WHERE usuario_id = %s "
            "AND conjunto_id IS NOT DISTINCT FROM %s AND tipo = %s AND creada_en >= %s) AS hay",
            (usuario_id, conjunto_id, tipo, desde),
        )
        return bool(fila["hay"])

    async def marcar_leida(self, notificacion_id: UUID, usuario_id: UUID, cuando: datetime) -> bool:
        fila = await self._uno(
            "UPDATE notificaciones SET leida_en = COALESCE(leida_en, %s) "
            "WHERE id = %s AND usuario_id = %s RETURNING id",
            (cuando, notificacion_id, usuario_id),
        )
        return fila is not None

    async def marcar_todas(
        self, usuario_id: UUID, conjunto_id: UUID | None, cuando: datetime
    ) -> int:
        return await self._ejecutar(
            f"UPDATE notificaciones SET leida_en = %(cuando)s WHERE {_DEL_CONJUNTO} "
            "AND leida_en IS NULL",
            {"usuario": usuario_id, "conjunto": conjunto_id, "cuando": cuando},
        )

    async def purgar(self, antes_de: datetime) -> int:
        return await self._ejecutar("DELETE FROM notificaciones WHERE creada_en < %s", (antes_de,))

    async def pendientes(self, conjunto_id: UUID, usuario_id: UUID) -> ConteosPendientes:
        fila = await self._uno_obligatorio(
            """
            SELECT
              (SELECT count(*) FROM pqrs
                WHERE conjunto_id = %(c)s AND estado IN ('ABIERTO', 'EN_PROCESO'))
                AS pqrs_por_responder,
              (SELECT count(*) FROM reservas_zona
                WHERE conjunto_id = %(c)s AND fecha_reserva >= current_date
                  AND (estado = 'PENDIENTE_PAGO'
                       OR (estado = 'APROBADA' AND pago_reportado_en IS NOT NULL)))
                AS reservas_por_aprobar,
              (SELECT count(*) FROM trasteos
                WHERE conjunto_id = %(c)s AND estado = 'SOLICITADO')
                AS trasteos_por_aprobar,
              (SELECT count(*) FROM hallazgos_auditoria
                WHERE conjunto_id = %(c)s AND estado = 'ABIERTO')
                AS hallazgos_por_responder,
              (SELECT count(*) FROM vehiculos
                WHERE conjunto_id = %(c)s AND activo AND estado = 'PENDIENTE')
                AS vehiculos_por_revisar,
              (SELECT count(*) FROM anuncios_unidad
                WHERE conjunto_id = %(c)s AND estado = 'PENDIENTE')
                AS anuncios_por_revisar,
              (SELECT count(*) FROM pagos_cuota
                WHERE conjunto_id = %(c)s AND estado = 'EN_REVISION')
                AS pagos_por_revisar,
              (SELECT count(*) FROM certificados_cartera
                WHERE conjunto_id = %(c)s AND estado = 'SOLICITADO')
                AS certificados_por_emitir,
              (SELECT count(*) FROM solicitudes_cambio s
                 JOIN solicitud_aprobadores a ON a.solicitud_id = s.id
                WHERE s.conjunto_id = %(c)s AND s.estado = 'PENDIENTE'
                  AND a.usuario_id = %(u)s AND a.voto IS NULL)
                AS solicitudes_por_votar,
              (SELECT count(*) FROM cambios_consejo cc
                WHERE cc.conjunto_id = %(c)s AND cc.estado = 'PENDIENTE'
                  AND cc.revisa = 'CONSEJO'
                  AND EXISTS (SELECT 1 FROM membresias m
                               WHERE m.conjunto_id = cc.conjunto_id AND m.usuario_id = %(u)s
                                 AND m.rol = 'CONSEJO' AND m.activo)
                  AND NOT EXISTS (SELECT 1 FROM votos_cambio_consejo v
                                   WHERE v.cambio_id = cc.id AND v.usuario_id = %(u)s))
                AS cambios_consejo_por_votar
            """,
            {"c": conjunto_id, "u": usuario_id},
        )
        return ConteosPendientes(**{k: int(v) for k, v in fila.items()})
