"""Repositorio PostgreSQL de la radicación de documentos de proveedores y sus enlaces."""

from collections.abc import Sequence
from datetime import date, datetime
from uuid import UUID

from app.domain.enums import (
    EstadoEgreso,
    EstadoRadicado,
    OrigenRadicado,
    TipoDocumentoProveedor,
)
from app.domain.radicacion import (
    DatosDocumento,
    EnlaceRadicacion,
    NuevoEnlace,
    NuevoRadicado,
    Radicado,
    RadicadoPorVencer,
)
from app.infrastructure.repositories.base import Fila, Filtros
from app.infrastructure.repositories.comunidad import RepositorioConConsecutivos

_CONSULTA_RADICADOS = """
    SELECT r.*, p.nombre AS proveedor_nombre, p.nit AS proveedor_nit,
           u.nombre_completo AS radicado_por_nombre, l.correo AS enlace_correo,
           e.numero AS egreso_numero, e.anio AS egreso_anio, e.estado AS egreso_estado
      FROM radicados_proveedor r
      JOIN proveedores p ON p.id = r.proveedor_id
      LEFT JOIN usuarios u ON u.id = r.radicado_por_id
      LEFT JOIN egresos e ON e.id = r.egreso_id
      LEFT JOIN enlaces_radicacion l ON l.id = r.enlace_id
"""

_CONSULTA_ENLACES = """
    SELECT l.*, c.nombre AS conjunto_nombre, p.nombre AS proveedor_nombre,
           p.nit AS proveedor_nit, p.activo AS proveedor_activo
      FROM enlaces_radicacion l
      JOIN conjuntos c ON c.id = l.conjunto_id
      JOIN proveedores p ON p.id = l.proveedor_id
"""


def _radicado(f: Fila) -> Radicado:
    return Radicado(
        id=f["id"],
        conjunto_id=f["conjunto_id"],
        anio=f["anio"],
        consecutivo=f["consecutivo"],
        proveedor_id=f["proveedor_id"],
        proveedor_nombre=f["proveedor_nombre"],
        proveedor_nit=f["proveedor_nit"],
        datos=DatosDocumento(
            tipo=TipoDocumentoProveedor(f["tipo"]),
            numero=f["numero_documento"],
            fecha_emision=f["fecha_emision"],
            fecha_vencimiento=f["fecha_vencimiento"],
            valor=int(f["valor"]),
            iva=int(f["iva"]),
            cufe=f["cufe"],
            concepto=f["concepto"],
        ),
        documento_archivo_id=f["documento_archivo_id"],
        xml_archivo_id=f["xml_archivo_id"],
        origen=OrigenRadicado(f["origen"]),
        radicado_por_nombre=f["radicado_por_nombre"],
        enlace_correo=f["enlace_correo"],
        radicado_en=f["radicado_en"],
        estado=EstadoRadicado(f["estado"]),
        egreso_id=f["egreso_id"],
        egreso_numero=f["egreso_numero"],
        egreso_anio=f["egreso_anio"],
        egreso_estado=EstadoEgreso(f["egreso_estado"]) if f["egreso_estado"] else None,
        motivo_devolucion=f["motivo_devolucion"],
        resuelto_en=f["resuelto_en"],
    )


def _enlace(f: Fila) -> EnlaceRadicacion:
    return EnlaceRadicacion(
        id=f["id"],
        conjunto_id=f["conjunto_id"],
        conjunto_nombre=f["conjunto_nombre"],
        proveedor_id=f["proveedor_id"],
        proveedor_nombre=f["proveedor_nombre"],
        proveedor_nit=f["proveedor_nit"],
        proveedor_activo=f["proveedor_activo"],
        correo=f["correo"],
        creado_en=f["creado_en"],
        vence_en=f["vence_en"],
        revocado_en=f["revocado_en"],
    )


class RepositorioRadicacionPostgres(RepositorioConConsecutivos):
    # -- enlaces ------------------------------------------------------------------------

    async def crear_enlace(self, nuevo: NuevoEnlace) -> EnlaceRadicacion:
        await self._ejecutar(
            "UPDATE enlaces_radicacion SET revocado_en = %s "
            "WHERE proveedor_id = %s AND conjunto_id = %s AND revocado_en IS NULL",
            (nuevo.creado_en, nuevo.proveedor_id, nuevo.conjunto_id),
        )
        f = await self._uno_obligatorio(
            """
            INSERT INTO enlaces_radicacion (conjunto_id, proveedor_id, token_hash, correo,
                creado_por_id, creado_en, vence_en)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            RETURNING id
            """,
            (
                nuevo.conjunto_id,
                nuevo.proveedor_id,
                nuevo.token_hash,
                nuevo.correo,
                nuevo.creado_por_id,
                nuevo.creado_en,
                nuevo.vence_en,
            ),
        )
        return _enlace(
            await self._uno_obligatorio(f"{_CONSULTA_ENLACES} WHERE l.id = %s", (f["id"],))
        )

    async def enlaces(self, conjunto_id: UUID, ahora: datetime) -> Sequence[EnlaceRadicacion]:
        filas = await self._todos(
            f"""{_CONSULTA_ENLACES}
             WHERE l.conjunto_id = %s AND l.revocado_en IS NULL AND l.vence_en > %s
             ORDER BY lower(p.nombre)""",
            (conjunto_id, ahora),
        )
        return [_enlace(f) for f in filas]

    async def enlace_por_token(self, token_hash: str) -> EnlaceRadicacion | None:
        f = await self._uno(f"{_CONSULTA_ENLACES} WHERE l.token_hash = %s", (token_hash,))
        return _enlace(f) if f else None

    async def revocar_enlace(self, conjunto_id: UUID, enlace_id: UUID, ahora: datetime) -> bool:
        f = await self._uno(
            "UPDATE enlaces_radicacion SET revocado_en = %s "
            "WHERE id = %s AND conjunto_id = %s AND revocado_en IS NULL RETURNING id",
            (ahora, enlace_id, conjunto_id),
        )
        return f is not None

    # -- radicados ----------------------------------------------------------------------

    async def crear(self, nuevo: NuevoRadicado) -> Radicado:
        anio = nuevo.radicado_en.year
        consecutivo = await self._siguiente_consecutivo(nuevo.conjunto_id, "RADICADO", anio)
        datos = nuevo.datos
        f = await self._uno_obligatorio(
            """
            INSERT INTO radicados_proveedor (conjunto_id, anio, consecutivo, proveedor_id, tipo,
                numero_documento, fecha_emision, fecha_vencimiento, valor, iva, cufe, concepto,
                documento_archivo_id, xml_archivo_id, origen, radicado_por_id, enlace_id,
                radicado_en)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING id
            """,
            (
                nuevo.conjunto_id,
                anio,
                consecutivo,
                nuevo.proveedor_id,
                datos.tipo.value,
                datos.numero,
                datos.fecha_emision,
                datos.fecha_vencimiento,
                datos.valor,
                datos.iva,
                datos.cufe,
                datos.concepto,
                nuevo.documento_archivo_id,
                nuevo.xml_archivo_id,
                nuevo.origen.value,
                nuevo.radicado_por_id,
                nuevo.enlace_id,
                nuevo.radicado_en,
            ),
        )
        return _radicado(
            await self._uno_obligatorio(f"{_CONSULTA_RADICADOS} WHERE r.id = %s", (f["id"],))
        )

    async def por_id(
        self, conjunto_id: UUID, radicado_id: UUID, bloquear: bool = False
    ) -> Radicado | None:
        if bloquear:
            await self._uno(
                "SELECT 1 FROM radicados_proveedor WHERE id = %s AND conjunto_id = %s FOR UPDATE",
                (radicado_id, conjunto_id),
            )
        f = await self._uno(
            f"{_CONSULTA_RADICADOS} WHERE r.id = %s AND r.conjunto_id = %s",
            (radicado_id, conjunto_id),
        )
        return _radicado(f) if f else None

    async def listar(
        self, conjunto_id: UUID, estados: frozenset[EstadoRadicado] | None
    ) -> Sequence[Radicado]:
        filtros = Filtros("r.conjunto_id = %s", conjunto_id)
        if estados:
            filtros.y("r.estado = ANY(%s)", [e.value for e in estados])
        filas = await self._todos(
            f"{_CONSULTA_RADICADOS} WHERE {filtros.sql} "
            "ORDER BY r.radicado_en DESC, r.consecutivo DESC",
            filtros.parametros,
        )
        return [_radicado(f) for f in filas]

    async def de_enlace(self, enlace_id: UUID, limite: int) -> Sequence[Radicado]:
        filas = await self._todos(
            f"{_CONSULTA_RADICADOS} WHERE r.enlace_id = %s "
            "ORDER BY r.radicado_en DESC, r.consecutivo DESC LIMIT %s",
            (enlace_id, limite),
        )
        return [_radicado(f) for f in filas]

    async def vigente_igual(
        self, conjunto_id: UUID, proveedor_id: UUID, numero: str, cufe: str | None
    ) -> Radicado | None:
        f = await self._uno(
            f"""{_CONSULTA_RADICADOS}
             WHERE r.conjunto_id = %s AND r.estado <> 'DEVUELTO'
               AND ((r.proveedor_id = %s AND upper(r.numero_documento) = upper(%s))
                    OR (%s::text IS NOT NULL AND r.cufe = %s))
             LIMIT 1""",
            (conjunto_id, proveedor_id, numero, cufe, cufe),
        )
        return _radicado(f) if f else None

    async def contar_de_enlace(self, enlace_id: UUID, desde: datetime) -> int:
        # El enlace queda bloqueado hasta el fin de la transacción: las radicaciones simultáneas
        # con el mismo enlace se cuentan en orden y no pasan juntas el límite diario.
        await self._uno_obligatorio(
            "SELECT id FROM enlaces_radicacion WHERE id = %s FOR UPDATE", (enlace_id,)
        )
        f = await self._uno_obligatorio(
            "SELECT count(*) AS n FROM radicados_proveedor "
            "WHERE enlace_id = %s AND radicado_en >= %s",
            (enlace_id, desde),
        )
        return int(f["n"])

    async def marcar_en_egreso(
        self, conjunto_id: UUID, radicado_id: UUID, egreso_id: UUID, por_id: UUID, ahora: datetime
    ) -> None:
        await self._ejecutar(
            "UPDATE radicados_proveedor SET estado = 'EN_EGRESO', egreso_id = %s, "
            "resuelto_por_id = %s, resuelto_en = %s WHERE id = %s AND conjunto_id = %s",
            (egreso_id, por_id, ahora, radicado_id, conjunto_id),
        )

    async def devolver(
        self, conjunto_id: UUID, radicado_id: UUID, motivo: str, por_id: UUID, ahora: datetime
    ) -> None:
        await self._ejecutar(
            "UPDATE radicados_proveedor SET estado = 'DEVUELTO', motivo_devolucion = %s, "
            "resuelto_por_id = %s, resuelto_en = %s WHERE id = %s AND conjunto_id = %s",
            (motivo, por_id, ahora, radicado_id, conjunto_id),
        )

    async def liberar_egreso(self, conjunto_id: UUID, egreso_id: UUID) -> None:
        await self._ejecutar(
            "UPDATE radicados_proveedor SET estado = 'RADICADO', egreso_id = NULL, "
            "resuelto_por_id = NULL, resuelto_en = NULL "
            "WHERE conjunto_id = %s AND egreso_id = %s",
            (conjunto_id, egreso_id),
        )

    async def por_vencer(self, hoy: date) -> Sequence[RadicadoPorVencer]:
        filas = await self._todos(
            """
            SELECT r.id, r.conjunto_id, r.anio, r.consecutivo, r.numero_documento, r.valor,
                   r.fecha_vencimiento, p.nombre AS proveedor_nombre
              FROM radicados_proveedor r
              JOIN proveedores p ON p.id = r.proveedor_id
              JOIN configuracion_egresos ce ON ce.conjunto_id = r.conjunto_id
             WHERE r.estado = 'RADICADO'
               AND r.avisado_vencimiento_en IS NULL
               AND r.fecha_vencimiento IS NOT NULL
               AND ce.dias_aviso_vencimiento > 0
               AND r.fecha_vencimiento - ce.dias_aviso_vencimiento <= %s
             ORDER BY r.conjunto_id, r.fecha_vencimiento, r.consecutivo
            """,
            (hoy,),
        )
        return [
            RadicadoPorVencer(
                conjunto_id=f["conjunto_id"],
                radicado_id=f["id"],
                rotulo=f"R-{f['anio']}-{f['consecutivo']:04d}",
                proveedor_nombre=f["proveedor_nombre"],
                numero_documento=f["numero_documento"],
                valor=int(f["valor"]),
                fecha_vencimiento=f["fecha_vencimiento"],
            )
            for f in filas
        ]

    async def marcar_avisados(self, ids: Sequence[UUID], ahora: datetime) -> None:
        if ids:
            await self._ejecutar(
                "UPDATE radicados_proveedor SET avisado_vencimiento_en = %s WHERE id = ANY(%s)",
                (ahora, list(ids)),
            )
