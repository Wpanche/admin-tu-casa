"""Repositorio PostgreSQL del registro de proveedores y las licitaciones."""

from collections.abc import Sequence
from datetime import datetime
from uuid import UUID

from app.domain.enums import DecisionVoto, ReglaAprobacion
from app.domain.licitaciones import (
    Adjudicacion,
    DatosLicitacion,
    DatosPropuesta,
    DatosRegistro,
    EstadoLicitacion,
    EstadoRegistro,
    Invitacion,
    Licitacion,
    Propuesta,
    RegistroProveedor,
    VotoLicitacion,
)
from app.domain.puertos_licitaciones import NuevaInvitacion
from app.infrastructure.repositories.base import Fila, RepositorioBase

_CONSULTA_LICITACIONES = """
    SELECT l.*, c.nombre AS categoria_nombre
      FROM licitaciones l
      JOIN categorias_egreso c ON c.id = l.categoria_id
"""

_CONSULTA_INVITACIONES = """
    SELECT i.*, p.nombre AS proveedor_nombre, p.nit AS proveedor_nit
      FROM invitaciones_licitacion i
      JOIN proveedores p ON p.id = i.proveedor_id
"""

_CONSULTA_PROPUESTAS = """
    SELECT pr.*, i.proveedor_id, p.nombre AS proveedor_nombre, p.nit AS proveedor_nit
      FROM propuestas_licitacion pr
      JOIN invitaciones_licitacion i ON i.id = pr.invitacion_id
      JOIN proveedores p ON p.id = i.proveedor_id
"""


def _registro(f: Fila) -> RegistroProveedor:
    return RegistroProveedor(
        id=f["id"],
        conjunto_id=f["conjunto_id"],
        datos=DatosRegistro(
            nombre=f["nombre"],
            nit=f["nit"],
            contacto_nombre=f["contacto_nombre"],
            correo=f["correo"],
            telefono=f["telefono"],
            servicios=f["servicios"],
        ),
        rut_archivo_id=f["rut_archivo_id"],
        camara_archivo_id=f["camara_archivo_id"],
        recibido_en=f["recibido_en"],
        estado=EstadoRegistro(f["estado"]),
        proveedor_id=f["proveedor_id"],
        motivo_rechazo=f["motivo_rechazo"],
        resuelto_en=f["resuelto_en"],
    )


def _licitacion(f: Fila) -> Licitacion:
    return Licitacion(
        id=f["id"],
        conjunto_id=f["conjunto_id"],
        datos=DatosLicitacion(
            titulo=f["titulo"],
            descripcion=f["descripcion"],
            categoria_id=f["categoria_id"],
            publica=f["publica"],
            cierra_en=f["cierra_en"],
        ),
        categoria_nombre=f["categoria_nombre"],
        estado=EstadoLicitacion(f["estado"]),
        abierta_en=f["abierta_en"],
        propuesta_id=f["propuesta_id"],
        motivo_eleccion=f["motivo_eleccion"],
        justificacion=f["justificacion"],
        propuestas_recibidas=f["propuestas_recibidas"],
        min_propuestas=f["min_propuestas"],
        regla_aprobacion=(
            ReglaAprobacion(f["regla_aprobacion"]) if f["regla_aprobacion"] else None
        ),
        aprobadores_requeridos=tuple(f["aprobadores_requeridos"] or ()),
        ronda=f["ronda"],
        motivo_cierre=f["motivo_cierre"],
        resuelta_en=f["resuelta_en"],
        resuelta_por_id=f["resuelta_por_id"],
        creada_por_id=f["creada_por_id"],
        creada_en=f["creada_en"],
    )


def _invitacion(f: Fila) -> Invitacion:
    return Invitacion(
        id=f["id"],
        conjunto_id=f["conjunto_id"],
        licitacion_id=f["licitacion_id"],
        proveedor_id=f["proveedor_id"],
        proveedor_nombre=f["proveedor_nombre"],
        proveedor_nit=f["proveedor_nit"],
        correo=f["correo"],
        creada_en=f["creada_en"],
    )


def _propuesta(f: Fila) -> Propuesta:
    return Propuesta(
        id=f["id"],
        conjunto_id=f["conjunto_id"],
        licitacion_id=f["licitacion_id"],
        invitacion_id=f["invitacion_id"],
        proveedor_id=f["proveedor_id"],
        proveedor_nombre=f["proveedor_nombre"],
        proveedor_nit=f["proveedor_nit"],
        datos=DatosPropuesta(
            valor=int(f["valor"]), plazo_dias=f["plazo_dias"], descripcion=f["descripcion"]
        ),
        archivo_id=f["archivo_id"],
        versiones=f["versiones"],
        enviada_en=f["enviada_en"],
        actualizada_en=f["actualizada_en"],
    )


class RepositorioLicitacionesPostgres(RepositorioBase):
    # -- registro de proveedores ----------------------------------------------------------

    async def crear_registro(
        self,
        conjunto_id: UUID,
        datos: DatosRegistro,
        rut_archivo_id: UUID,
        camara_archivo_id: UUID | None,
        ahora: datetime,
    ) -> RegistroProveedor:
        fila = await self._uno_obligatorio(
            """
            INSERT INTO registros_proveedor (conjunto_id, nombre, nit, contacto_nombre, correo,
                                             telefono, servicios, rut_archivo_id,
                                             camara_archivo_id, autorizado_en, recibido_en)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING *
            """,
            (
                conjunto_id,
                datos.nombre,
                datos.nit,
                datos.contacto_nombre,
                datos.correo,
                datos.telefono,
                datos.servicios,
                rut_archivo_id,
                camara_archivo_id,
                ahora,
                ahora,
            ),
        )
        return _registro(fila)

    async def contar_pendientes(self, conjunto_id: UUID) -> int:
        fila = await self._uno_obligatorio(
            "SELECT count(*) AS n FROM registros_proveedor "
            "WHERE conjunto_id = %s AND estado = 'PENDIENTE'",
            (conjunto_id,),
        )
        return int(fila["n"])

    async def hay_pendiente(self, conjunto_id: UUID, nit_base: str) -> bool:
        fila = await self._uno(
            """
            SELECT 1 FROM registros_proveedor
             WHERE conjunto_id = %s AND estado = 'PENDIENTE'
               AND ltrim(split_part(nit, '-', 1), '0') = %s
            """,
            (conjunto_id, nit_base),
        )
        return fila is not None

    async def registros(self, conjunto_id: UUID) -> Sequence[RegistroProveedor]:
        filas = await self._todos(
            """
            SELECT * FROM registros_proveedor WHERE conjunto_id = %s
             ORDER BY estado <> 'PENDIENTE', recibido_en DESC
            """,
            (conjunto_id,),
        )
        return [_registro(f) for f in filas]

    async def registro(
        self, conjunto_id: UUID, registro_id: UUID, bloquear: bool = False
    ) -> RegistroProveedor | None:
        bloqueo = " FOR UPDATE" if bloquear else ""
        fila = await self._uno(
            f"SELECT * FROM registros_proveedor WHERE conjunto_id = %s AND id = %s{bloqueo}",
            (conjunto_id, registro_id),
        )
        return _registro(fila) if fila else None

    async def resolver_registro(
        self,
        conjunto_id: UUID,
        registro_id: UUID,
        estado: EstadoRegistro,
        proveedor_id: UUID | None,
        motivo: str | None,
        usuario_id: UUID,
        ahora: datetime,
    ) -> None:
        await self._ejecutar(
            """
            UPDATE registros_proveedor
               SET estado = %s, proveedor_id = %s, motivo_rechazo = %s, resuelto_por_id = %s,
                   resuelto_en = %s
             WHERE conjunto_id = %s AND id = %s AND estado = 'PENDIENTE'
            """,
            (str(estado), proveedor_id, motivo, usuario_id, ahora, conjunto_id, registro_id),
        )

    # -- licitaciones ---------------------------------------------------------------------

    async def crear(
        self, conjunto_id: UUID, datos: DatosLicitacion, usuario_id: UUID, ahora: datetime
    ) -> UUID:
        fila = await self._uno_obligatorio(
            """
            INSERT INTO licitaciones (conjunto_id, titulo, descripcion, categoria_id, publica,
                                      cierra_en, creada_por_id, creada_en, actualizada_en)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING id
            """,
            (
                conjunto_id,
                datos.titulo,
                datos.descripcion,
                datos.categoria_id,
                datos.publica,
                datos.cierra_en,
                usuario_id,
                ahora,
                ahora,
            ),
        )
        identificador: UUID = fila["id"]
        return identificador

    async def licitacion(
        self, conjunto_id: UUID, licitacion_id: UUID, bloquear: bool = False
    ) -> Licitacion | None:
        bloqueo = " FOR UPDATE OF l" if bloquear else ""
        fila = await self._uno(
            f"{_CONSULTA_LICITACIONES} WHERE l.conjunto_id = %s AND l.id = %s{bloqueo}",
            (conjunto_id, licitacion_id),
        )
        return _licitacion(fila) if fila else None

    async def listar(self, conjunto_id: UUID) -> Sequence[Licitacion]:
        filas = await self._todos(
            f"{_CONSULTA_LICITACIONES} WHERE l.conjunto_id = %s ORDER BY l.creada_en DESC",
            (conjunto_id,),
        )
        return [_licitacion(f) for f in filas]

    async def publicas(self, conjunto_id: UUID) -> Sequence[Licitacion]:
        filas = await self._todos(
            f"""
            {_CONSULTA_LICITACIONES}
             WHERE l.conjunto_id = %s AND l.publica
               AND l.estado IN ('ABIERTA', 'EN_JUSTIFICACION', 'ADJUDICADA', 'DESIERTA')
             ORDER BY l.abierta_en DESC
            """,
            (conjunto_id,),
        )
        return [_licitacion(f) for f in filas]

    async def actualizar(
        self, conjunto_id: UUID, licitacion_id: UUID, datos: DatosLicitacion, ahora: datetime
    ) -> None:
        await self._ejecutar(
            """
            UPDATE licitaciones
               SET titulo = %s, descripcion = %s, categoria_id = %s, publica = %s,
                   cierra_en = %s, actualizada_en = %s
             WHERE conjunto_id = %s AND id = %s
            """,
            (
                datos.titulo,
                datos.descripcion,
                datos.categoria_id,
                datos.publica,
                datos.cierra_en,
                ahora,
                conjunto_id,
                licitacion_id,
            ),
        )

    async def abrir(self, conjunto_id: UUID, licitacion_id: UUID, ahora: datetime) -> None:
        await self._ejecutar(
            """
            UPDATE licitaciones SET estado = 'ABIERTA', abierta_en = %s, actualizada_en = %s
             WHERE conjunto_id = %s AND id = %s AND estado = 'BORRADOR'
            """,
            (ahora, ahora, conjunto_id, licitacion_id),
        )

    async def ampliar(
        self, conjunto_id: UUID, licitacion_id: UUID, cierra_en: datetime, ahora: datetime
    ) -> None:
        await self._ejecutar(
            "UPDATE licitaciones SET cierra_en = %s, actualizada_en = %s "
            "WHERE conjunto_id = %s AND id = %s",
            (cierra_en, ahora, conjunto_id, licitacion_id),
        )

    async def terminar(
        self,
        conjunto_id: UUID,
        licitacion_id: UUID,
        estado: EstadoLicitacion,
        motivo: str,
        usuario_id: UUID,
        ahora: datetime,
    ) -> None:
        await self._ejecutar(
            """
            UPDATE licitaciones
               SET estado = %s, motivo_cierre = %s, resuelta_por_id = %s, resuelta_en = %s,
                   actualizada_en = %s
             WHERE conjunto_id = %s AND id = %s
            """,
            (str(estado), motivo, usuario_id, ahora, ahora, conjunto_id, licitacion_id),
        )

    async def adjudicar(
        self, conjunto_id: UUID, licitacion_id: UUID, adjudicacion: Adjudicacion
    ) -> None:
        a = adjudicacion
        votacion = a.estado == EstadoLicitacion.EN_JUSTIFICACION
        await self._ejecutar(
            """
            UPDATE licitaciones
               SET estado = %s, propuesta_id = %s, motivo_eleccion = %s, justificacion = %s,
                   propuestas_recibidas = %s, min_propuestas = %s, regla_aprobacion = %s,
                   aprobadores_requeridos = %s, ronda = ronda + %s,
                   resuelta_por_id = %s, resuelta_en = %s, actualizada_en = %s
             WHERE conjunto_id = %s AND id = %s
            """,
            (
                str(a.estado),
                a.propuesta_id,
                a.motivo_eleccion,
                a.justificacion,
                a.propuestas_recibidas,
                a.min_propuestas,
                str(a.regla) if a.regla else None,
                list(a.aprobadores) if votacion else None,
                1 if votacion else 0,
                a.usuario_id,
                None if votacion else a.cuando,
                a.cuando,
                conjunto_id,
                licitacion_id,
            ),
        )

    async def resolver_justificacion(
        self, conjunto_id: UUID, licitacion_id: UUID, aprobada: bool, ahora: datetime
    ) -> None:
        if aprobada:
            await self._ejecutar(
                """
                UPDATE licitaciones
                   SET estado = 'ADJUDICADA', resuelta_en = %s, actualizada_en = %s
                 WHERE conjunto_id = %s AND id = %s AND estado = 'EN_JUSTIFICACION'
                """,
                (ahora, ahora, conjunto_id, licitacion_id),
            )
            return
        await self._ejecutar(
            """
            UPDATE licitaciones
               SET estado = 'ABIERTA', propuesta_id = NULL, motivo_eleccion = NULL,
                   justificacion = NULL, regla_aprobacion = NULL,
                   aprobadores_requeridos = NULL, resuelta_por_id = NULL, actualizada_en = %s
             WHERE conjunto_id = %s AND id = %s AND estado = 'EN_JUSTIFICACION'
            """,
            (ahora, conjunto_id, licitacion_id),
        )

    # -- invitaciones y propuestas --------------------------------------------------------

    async def invitar(self, invitacion: NuevaInvitacion) -> Invitacion | None:
        fila = await self._uno(
            """
            INSERT INTO invitaciones_licitacion (conjunto_id, licitacion_id, proveedor_id,
                                                 correo, token_hash, creada_por_id, creada_en)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (licitacion_id, proveedor_id) DO NOTHING
            RETURNING id
            """,
            (
                invitacion.conjunto_id,
                invitacion.licitacion_id,
                invitacion.proveedor_id,
                invitacion.correo,
                invitacion.token_hash,
                invitacion.creada_por_id,
                invitacion.creada_en,
            ),
        )
        if fila is None:
            return None
        creada = await self._uno_obligatorio(
            f"{_CONSULTA_INVITACIONES} WHERE i.id = %s", (fila["id"],)
        )
        return _invitacion(creada)

    async def invitaciones(self, conjunto_id: UUID, licitacion_id: UUID) -> Sequence[Invitacion]:
        filas = await self._todos(
            f"{_CONSULTA_INVITACIONES} WHERE i.conjunto_id = %s AND i.licitacion_id = %s "
            "ORDER BY p.nombre",
            (conjunto_id, licitacion_id),
        )
        return [_invitacion(f) for f in filas]

    async def invitacion_por_token(self, token_hash: str) -> Invitacion | None:
        fila = await self._uno(f"{_CONSULTA_INVITACIONES} WHERE i.token_hash = %s", (token_hash,))
        return _invitacion(fila) if fila else None

    async def contar_propuestas(self, conjunto_id: UUID, licitacion_id: UUID) -> int:
        fila = await self._uno_obligatorio(
            "SELECT count(*) AS n FROM propuestas_licitacion "
            "WHERE conjunto_id = %s AND licitacion_id = %s",
            (conjunto_id, licitacion_id),
        )
        return int(fila["n"])

    async def propuestas(self, conjunto_id: UUID, licitacion_id: UUID) -> Sequence[Propuesta]:
        filas = await self._todos(
            f"{_CONSULTA_PROPUESTAS} WHERE pr.conjunto_id = %s AND pr.licitacion_id = %s "
            "ORDER BY pr.valor, pr.enviada_en",
            (conjunto_id, licitacion_id),
        )
        return [_propuesta(f) for f in filas]

    async def propuesta_de(self, invitacion_id: UUID) -> Propuesta | None:
        fila = await self._uno(
            f"{_CONSULTA_PROPUESTAS} WHERE pr.invitacion_id = %s", (invitacion_id,)
        )
        return _propuesta(fila) if fila else None

    async def guardar_propuesta(
        self,
        invitacion: Invitacion,
        datos: DatosPropuesta,
        archivo_id: UUID,
        ahora: datetime,
    ) -> Propuesta:
        await self._ejecutar(
            """
            INSERT INTO propuestas_licitacion (conjunto_id, licitacion_id, invitacion_id, valor,
                                               plazo_dias, descripcion, archivo_id, enviada_en,
                                               actualizada_en)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (invitacion_id) DO UPDATE SET
                valor = EXCLUDED.valor,
                plazo_dias = EXCLUDED.plazo_dias,
                descripcion = EXCLUDED.descripcion,
                archivo_id = EXCLUDED.archivo_id,
                versiones = propuestas_licitacion.versiones + 1,
                actualizada_en = EXCLUDED.actualizada_en
            """,
            (
                invitacion.conjunto_id,
                invitacion.licitacion_id,
                invitacion.id,
                datos.valor,
                datos.plazo_dias,
                datos.descripcion,
                archivo_id,
                ahora,
                ahora,
            ),
        )
        fila = await self._uno_obligatorio(
            f"{_CONSULTA_PROPUESTAS} WHERE pr.invitacion_id = %s", (invitacion.id,)
        )
        return _propuesta(fila)

    # -- votación de la justificación -----------------------------------------------------

    async def votos(self, licitacion_id: UUID, ronda: int) -> Sequence[VotoLicitacion]:
        filas = await self._todos(
            """
            SELECT v.*, u.nombre_completo AS consejero_nombre
              FROM votos_licitacion v JOIN usuarios u ON u.id = v.consejero_id
             WHERE v.licitacion_id = %s AND v.ronda = %s
             ORDER BY v.fecha
            """,
            (licitacion_id, ronda),
        )
        return [
            VotoLicitacion(
                licitacion_id=f["licitacion_id"],
                ronda=f["ronda"],
                consejero_id=f["consejero_id"],
                consejero_nombre=f["consejero_nombre"],
                decision=DecisionVoto(f["decision"]),
                comentario=f["comentario"],
                fecha=f["fecha"],
            )
            for f in filas
        ]

    async def votar(
        self,
        conjunto_id: UUID,
        licitacion_id: UUID,
        ronda: int,
        consejero_id: UUID,
        decision: DecisionVoto,
        comentario: str | None,
        ahora: datetime,
    ) -> bool:
        filas = await self._ejecutar(
            """
            INSERT INTO votos_licitacion (licitacion_id, conjunto_id, ronda, consejero_id,
                                          decision, comentario, fecha)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT DO NOTHING
            """,
            (licitacion_id, conjunto_id, ronda, consejero_id, str(decision), comentario, ahora),
        )
        return filas == 1
