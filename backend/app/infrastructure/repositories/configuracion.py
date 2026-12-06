"""Repositorios de solicitudes de cambio de configuración y de la cola de correos."""

from collections.abc import Sequence
from datetime import date, datetime
from typing import Any
from uuid import UUID

from psycopg.types.json import Jsonb

from app.domain.entidades import (
    Aprobador,
    Cambio,
    CorreoSaliente,
    NuevaSolicitud,
    NuevoCorreo,
    SolicitudCambio,
)
from app.domain.enums import (
    EstadoCorreo,
    EstadoSolicitud,
    MotivoSupresion,
    SeccionConfiguracion,
    TipoSolicitud,
    Voto,
)
from app.domain.mensajeria import normalizar_correo
from app.infrastructure.repositories.base import Fila, RepositorioBase

_COLUMNAS_SOLICITUD = (
    "s.id, s.conjunto_id, s.tipo, s.propuesta_por_id, s.motivo, s.cambios, s.estado, "
    "s.creada_en, s.expira_en, s.resuelta_en, s.aplicada_en, s.motivo_resolucion, "
    "u.nombre_completo AS propuesta_por_nombre"
)
_CONSULTA_SOLICITUDES = f"""
    SELECT {_COLUMNAS_SOLICITUD}
      FROM solicitudes_cambio s
      JOIN usuarios u ON u.id = s.propuesta_por_id
"""


def _cambios_a_json(cambios: Sequence[Cambio]) -> list[dict[str, Any]]:
    return [
        {
            "seccion": str(c.seccion),
            "parametro": c.parametro,
            "etiqueta": c.etiqueta,
            "anterior": c.anterior,
            "nuevo": c.nuevo,
        }
        for c in cambios
    ]


def _cambios_desde_json(datos: list[dict[str, Any]]) -> tuple[Cambio, ...]:
    return tuple(
        Cambio(
            seccion=SeccionConfiguracion(d["seccion"]),
            parametro=d["parametro"],
            etiqueta=d["etiqueta"],
            anterior=d["anterior"],
            nuevo=d["nuevo"],
        )
        for d in datos
    )


def _solicitud(fila: Fila, aprobadores: tuple[Aprobador, ...] = ()) -> SolicitudCambio:
    return SolicitudCambio(
        id=fila["id"],
        conjunto_id=fila["conjunto_id"],
        tipo=TipoSolicitud(fila["tipo"]),
        propuesta_por_id=fila["propuesta_por_id"],
        motivo=fila["motivo"],
        cambios=_cambios_desde_json(fila["cambios"]),
        estado=EstadoSolicitud(fila["estado"]),
        creada_en=fila["creada_en"],
        expira_en=fila["expira_en"],
        resuelta_en=fila["resuelta_en"],
        aplicada_en=fila["aplicada_en"],
        aprobadores=aprobadores,
        propuesta_por_nombre=fila["propuesta_por_nombre"],
        motivo_resolucion=fila["motivo_resolucion"],
    )


class RepositorioSolicitudesPostgres(RepositorioBase):
    async def crear(self, nueva: NuevaSolicitud) -> UUID:
        fila = await self._uno_obligatorio(
            """
            INSERT INTO solicitudes_cambio (conjunto_id, tipo, propuesta_por_id, motivo,
                                            secciones, parametros, cambios, estado, expira_en,
                                            resuelta_en, aplicada_en)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING id
            """,
            (
                nueva.conjunto_id,
                str(nueva.tipo),
                nueva.propuesta_por_id,
                nueva.motivo,
                sorted({str(c.seccion) for c in nueva.cambios}),
                [c.parametro for c in nueva.cambios],
                Jsonb(_cambios_a_json(nueva.cambios)),
                str(nueva.estado),
                nueva.expira_en,
                nueva.aplicada_en,
                nueva.aplicada_en,
            ),
        )
        return UUID(str(fila["id"]))

    async def agregar_aprobador(
        self, solicitud_id: UUID, usuario_id: UUID, membresia_id: UUID
    ) -> None:
        await self._ejecutar(
            "INSERT INTO solicitud_aprobadores (solicitud_id, usuario_id, membresia_id) "
            "VALUES (%s, %s, %s)",
            (solicitud_id, usuario_id, membresia_id),
        )

    async def _aprobadores(self, solicitud_id: UUID) -> tuple[Aprobador, ...]:
        filas = await self._todos(
            """
            SELECT a.usuario_id, a.membresia_id, u.nombre_completo, a.voto, a.comentario,
                   a.votado_en
              FROM solicitud_aprobadores a
              JOIN usuarios u ON u.id = a.usuario_id
             WHERE a.solicitud_id = %s
             ORDER BY u.nombre_completo
            """,
            (solicitud_id,),
        )
        return tuple(
            Aprobador(
                usuario_id=f["usuario_id"],
                membresia_id=f["membresia_id"],
                nombre=f["nombre_completo"],
                voto=Voto(f["voto"]) if f["voto"] else None,
                comentario=f["comentario"],
                votado_en=f["votado_en"],
            )
            for f in filas
        )

    async def por_id(
        self, conjunto_id: UUID, solicitud_id: UUID, *, bloquear: bool = False
    ) -> SolicitudCambio | None:
        bloqueo = " FOR UPDATE OF s" if bloquear else ""
        fila = await self._uno(
            f"{_CONSULTA_SOLICITUDES} WHERE s.conjunto_id = %s AND s.id = %s{bloqueo}",
            (conjunto_id, solicitud_id),
        )
        if fila is None:
            return None
        return _solicitud(fila, await self._aprobadores(fila["id"]))

    async def listar(
        self, conjunto_id: UUID, estado: EstadoSolicitud | None = None
    ) -> Sequence[SolicitudCambio]:
        if estado is None:
            filas = await self._todos(
                f"{_CONSULTA_SOLICITUDES} WHERE s.conjunto_id = %s ORDER BY s.creada_en DESC",
                (conjunto_id,),
            )
        else:
            filas = await self._todos(
                f"{_CONSULTA_SOLICITUDES} WHERE s.conjunto_id = %s AND s.estado = %s "
                "ORDER BY s.creada_en DESC",
                (conjunto_id, str(estado)),
            )
        return [_solicitud(fila, await self._aprobadores(fila["id"])) for fila in filas]

    async def parametros_pendientes(self, conjunto_id: UUID) -> frozenset[str]:
        filas = await self._todos(
            "SELECT DISTINCT unnest(parametros) AS parametro FROM solicitudes_cambio "
            "WHERE conjunto_id = %s AND estado = 'PENDIENTE'",
            (conjunto_id,),
        )
        return frozenset(f["parametro"] for f in filas)

    async def pendiente_de_tipo(
        self, conjunto_id: UUID, tipo: TipoSolicitud
    ) -> SolicitudCambio | None:
        fila = await self._uno(
            f"{_CONSULTA_SOLICITUDES} WHERE s.conjunto_id = %s AND s.tipo = %s "
            "AND s.estado = 'PENDIENTE' ORDER BY s.creada_en DESC LIMIT 1",
            (conjunto_id, str(tipo)),
        )
        return _solicitud(fila, await self._aprobadores(fila["id"])) if fila else None

    async def registrar_voto(
        self,
        solicitud_id: UUID,
        usuario_id: UUID,
        voto: Voto,
        comentario: str | None,
        cuando: datetime,
    ) -> None:
        await self._ejecutar(
            "UPDATE solicitud_aprobadores SET voto = %s, comentario = %s, votado_en = %s "
            "WHERE solicitud_id = %s AND usuario_id = %s AND voto IS NULL",
            (str(voto), comentario, cuando, solicitud_id, usuario_id),
        )

    async def resolver(
        self,
        solicitud_id: UUID,
        estado: EstadoSolicitud,
        cuando: datetime,
        aplicada: bool,
        motivo_resolucion: str | None = None,
    ) -> None:
        await self._ejecutar(
            "UPDATE solicitudes_cambio SET estado = %s, resuelta_en = %s, aplicada_en = %s, "
            "motivo_resolucion = %s WHERE id = %s AND estado = 'PENDIENTE'",
            (str(estado), cuando, cuando if aplicada else None, motivo_resolucion, solicitud_id),
        )

    async def conjuntos_con_vencidas(self, ahora: datetime) -> Sequence[UUID]:
        filas = await self._todos(
            "SELECT DISTINCT conjunto_id FROM solicitudes_cambio "
            "WHERE estado = 'PENDIENTE' AND expira_en <= %s",
            (ahora,),
        )
        return [f["conjunto_id"] for f in filas]

    async def vencidas(self, conjunto_id: UUID, ahora: datetime) -> Sequence[SolicitudCambio]:
        filas = await self._todos(
            f"{_CONSULTA_SOLICITUDES} WHERE s.conjunto_id = %s AND s.estado = 'PENDIENTE' "
            "AND s.expira_en <= %s ORDER BY s.creada_en FOR UPDATE OF s",
            (conjunto_id, ahora),
        )
        return [_solicitud(fila, await self._aprobadores(fila["id"])) for fila in filas]

    async def por_recordar(self, limite_creacion: datetime) -> Sequence[SolicitudCambio]:
        filas = await self._todos(
            f"{_CONSULTA_SOLICITUDES} WHERE s.estado = 'PENDIENTE' AND s.recordatorio_en IS NULL "
            "AND s.creada_en <= %s FOR UPDATE OF s SKIP LOCKED",
            (limite_creacion,),
        )
        return [_solicitud(fila, await self._aprobadores(fila["id"])) for fila in filas]

    async def marcar_recordatorio(self, solicitud_id: UUID, cuando: datetime) -> None:
        await self._ejecutar(
            "UPDATE solicitudes_cambio SET recordatorio_en = %s WHERE id = %s",
            (cuando, solicitud_id),
        )

    async def pendientes_con_aprobador(self, conjunto_id: UUID, usuario_id: UUID) -> Sequence[UUID]:
        filas = await self._todos(
            """
            SELECT s.id FROM solicitudes_cambio s
              JOIN solicitud_aprobadores a ON a.solicitud_id = s.id
             WHERE s.conjunto_id = %s AND s.estado = 'PENDIENTE' AND a.usuario_id = %s
            """,
            (conjunto_id, usuario_id),
        )
        return [f["id"] for f in filas]


# Destinatario en la lista de supresión (``e`` es el alias de envios_correo).
_SUPRIMIDO = (
    "EXISTS (SELECT 1 FROM correos_suprimidos s "
    "WHERE s.destinatario = lower(btrim(e.destinatario::text))::citext)"
)
# Un conjunto inactivo (suscripción cancelada) no recibe correos, salvo las facturas de
# suscripción que tuCasa aún le cobra.
_CONJUNTO_RECIBE = (
    "(e.conjunto_id IS NULL OR e.tipo = 'FACTURA_SUSCRIPCION' "
    "OR EXISTS (SELECT 1 FROM conjuntos c WHERE c.id = e.conjunto_id AND c.activo))"
)
_DESPACHADOS = ("ENVIADO", "ENTREGADO", "REBOTADO", "QUEJA", "FALLIDO", "SUPRIMIDO", "DESCARTADO")


class RepositorioCorreosPostgres(RepositorioBase):
    async def encolar(self, nuevo: NuevoCorreo) -> None:
        # A una dirección en la lista de supresión no se le escribe: queda SUPRIMIDO.
        await self._ejecutar(
            """
            INSERT INTO envios_correo (conjunto_id, tipo, destinatario, asunto, cuerpo,
                                       documento_id, adjunto_llave, adjunto_nombre, estado)
            VALUES (%(conjunto)s, %(tipo)s, %(destinatario)s, %(asunto)s, %(cuerpo)s,
                    %(documento)s, %(llave)s, %(nombre)s,
                    CASE WHEN EXISTS (
                             SELECT 1 FROM correos_suprimidos s
                              WHERE s.destinatario = %(normalizado)s::citext)
                         THEN 'SUPRIMIDO' ELSE 'EN_COLA' END)
            """,
            {
                "conjunto": nuevo.conjunto_id,
                "tipo": nuevo.tipo,
                "destinatario": nuevo.destinatario,
                "normalizado": normalizar_correo(nuevo.destinatario),
                "asunto": nuevo.asunto,
                "cuerpo": nuevo.cuerpo,
                "documento": nuevo.documento_id,
                "llave": nuevo.adjunto_llave,
                "nombre": nuevo.adjunto_nombre,
            },
        )

    async def purgar(self, conjunto_id: UUID, tipos: frozenset[str], antes_de: datetime) -> int:
        # Los que siguen en cola los toma el despachador; se purgan en una ronda posterior.
        return await self._ejecutar(
            "DELETE FROM envios_correo WHERE conjunto_id = %s AND tipo = ANY(%s) "
            "AND creado_en < %s AND estado <> ALL(%s)",
            (conjunto_id, sorted(tipos), antes_de, ["EN_COLA", "ENVIANDO"]),
        )

    async def encolado_desde(self, tipo: str, fecha: date) -> bool:
        fila = await self._uno(
            "SELECT 1 FROM envios_correo WHERE tipo = %s AND creado_en >= %s LIMIT 1",
            (tipo, fecha),
        )
        return fila is not None

    async def tomar_pendientes(
        self, limite: int, ahora: datetime, abandonados_antes_de: datetime
    ) -> Sequence[CorreoSaliente]:
        await self._ejecutar(
            f"""
            UPDATE envios_correo e
               SET estado = 'SUPRIMIDO', tomado_en = NULL, actualizado_en = %s
             WHERE e.estado = 'EN_COLA' AND {_SUPRIMIDO}
            """,
            (ahora,),
        )
        filas = await self._todos(
            f"""
            UPDATE envios_correo t
               SET estado = 'ENVIANDO', tomado_en = %(ahora)s, actualizado_en = %(ahora)s
             WHERE t.id IN (
                   SELECT e.id FROM envios_correo e
                    WHERE ((e.estado = 'EN_COLA'
                            AND (e.siguiente_intento_en IS NULL
                                 OR e.siguiente_intento_en <= %(ahora)s))
                           OR (e.estado = 'ENVIANDO' AND e.tomado_en < %(abandono)s))
                      AND {_CONJUNTO_RECIBE}
                    ORDER BY e.creado_en
                    LIMIT %(limite)s
                      FOR UPDATE SKIP LOCKED)
            RETURNING t.id, t.destinatario::text AS destinatario, t.asunto, t.cuerpo, t.intentos,
                      t.adjunto_llave, t.adjunto_nombre, t.creado_en
            """,
            {"ahora": ahora, "abandono": abandonados_antes_de, "limite": limite},
        )
        return [
            CorreoSaliente(
                id=f["id"],
                destinatario=f["destinatario"],
                asunto=f["asunto"],
                cuerpo=f["cuerpo"],
                intentos=int(f["intentos"]),
                adjunto_llave=f["adjunto_llave"],
                adjunto_nombre=f["adjunto_nombre"],
            )
            for f in sorted(filas, key=lambda f: f["creado_en"])
        ]

    async def marcar_enviado(self, correo_id: UUID, mensaje_id: str, cuando: datetime) -> None:
        await self._ejecutar(
            "UPDATE envios_correo SET estado = %s, ses_message_id = %s, enviado_en = %s, "
            "intentos = intentos + 1, tomado_en = NULL, siguiente_intento_en = NULL, "
            "actualizado_en = %s WHERE id = %s AND estado = 'ENVIANDO'",
            (str(EstadoCorreo.ENVIADO), mensaje_id, cuando, cuando, correo_id),
        )

    async def marcar_fallo(
        self, correo_id: UUID, error: str, siguiente_intento: datetime | None, cuando: datetime
    ) -> None:
        estado = EstadoCorreo.FALLIDO if siguiente_intento is None else EstadoCorreo.EN_COLA
        await self._ejecutar(
            "UPDATE envios_correo SET estado = %s, ultimo_error = %s, intentos = intentos + 1, "
            "tomado_en = NULL, siguiente_intento_en = %s, actualizado_en = %s "
            "WHERE id = %s AND estado = 'ENVIANDO'",
            (str(estado), error[:500], siguiente_intento, cuando, correo_id),
        )

    async def descartar_de_inactivos(self, cuando: datetime) -> int:
        return await self._ejecutar(
            f"""
            UPDATE envios_correo e
               SET estado = 'DESCARTADO', ultimo_error = 'Conjunto inactivo',
                   siguiente_intento_en = NULL, actualizado_en = %s
             WHERE e.estado = 'EN_COLA' AND NOT {_CONJUNTO_RECIBE}
            """,
            (cuando,),
        )

    async def depurar(self, antes_de: datetime, cuando: datetime) -> int:
        return await self._ejecutar(
            """
            UPDATE envios_correo
               SET asunto = '', cuerpo = '', depurado_en = %s
             WHERE depurado_en IS NULL AND creado_en < %s AND estado = ANY(%s)
            """,
            (cuando, antes_de, list(_DESPACHADOS)),
        )

    async def destinatario_de_mensaje(self, mensaje_id: str) -> str | None:
        fila = await self._uno(
            "SELECT destinatario::text AS destinatario FROM envios_correo "
            "WHERE ses_message_id = %s",
            (mensaje_id,),
        )
        return fila["destinatario"] if fila else None

    async def suprimir(
        self, destinatario: str, motivo: MotivoSupresion, detalle: str | None, cuando: datetime
    ) -> None:
        await self._ejecutar(
            "INSERT INTO correos_suprimidos (destinatario, motivo, detalle, suprimido_en) "
            "VALUES (%s, %s, %s, %s) ON CONFLICT (destinatario) DO NOTHING",
            (normalizar_correo(destinatario), str(motivo), detalle, cuando),
        )

    async def quitar_supresion(self, destinatario: str) -> bool:
        return (
            await self._ejecutar(
                "DELETE FROM correos_suprimidos WHERE destinatario = %s::citext",
                (normalizar_correo(destinatario),),
            )
            > 0
        )

    async def suprimidos(self, destinatarios: Sequence[str]) -> frozenset[str]:
        if not destinatarios:
            return frozenset()
        filas = await self._todos(
            "SELECT destinatario::text AS destinatario FROM correos_suprimidos "
            "WHERE destinatario = ANY(%s::citext[])",
            (sorted({normalizar_correo(d) for d in destinatarios}),),
        )
        return frozenset(f["destinatario"] for f in filas)
