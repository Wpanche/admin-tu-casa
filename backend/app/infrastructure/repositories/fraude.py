"""Persistencia de la revisión de fraude: habilitaciones, revisiones (que son también la cola
del worker), señales de riesgo y la foto de los datos que se revisan."""

from collections.abc import Sequence
from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from psycopg.types.json import Jsonb

from app.domain.enums import (
    EstadoRevisionIA,
    EstadoSenal,
    FrecuenciaRevision,
    OrigenSenal,
    SeveridadSenal,
    TipoEvidencia,
    TipoSenal,
)
from app.domain.fraude import (
    ArchivoRevisado,
    CobroRevisado,
    DatosRevision,
    EgresoRevisado,
    HabilitacionIA,
    NuevaHabilitacion,
    PagoRevisado,
    ParametrosRevision,
    ResultadoRevision,
    RevisionIA,
    SenalRiesgo,
    TurnoCajaRevisado,
)
from app.domain.puertos_fraude import ResumenSenales
from app.domain.transparencia import Evidencia
from app.infrastructure.repositories.base import Fila, Filtros
from app.infrastructure.repositories.comunidad import RepositorioConConsecutivos

_CONSECUTIVO_SENAL = "SENAL_RIESGO"
_SIN_ANIO = 0
_PARAMETROS = (
    "dias_historial",
    "factor_desviacion",
    "pct_bajo_umbral",
    "dias_proveedor_nuevo",
    "min_repeticiones",
    "pct_concentracion",
    "dias_sin_movimiento",
    "max_documentos_ia",
)

_CONSULTA_HABILITACIONES = """
    SELECT h.*, c.nombre AS conjunto_nombre
      FROM habilitaciones_ia h JOIN conjuntos c ON c.id = h.conjunto_id
"""

_CONSULTA_REVISIONES = """
    SELECT r.*, c.nombre AS conjunto_nombre,
           (SELECT count(*) FROM senales_riesgo s WHERE s.revision_id = r.id) AS senales
      FROM revisiones_ia r JOIN conjuntos c ON c.id = r.conjunto_id
"""

_CONSULTA_SENALES = """
    SELECT s.*, r.periodo_desde, r.periodo_hasta, u.nombre_completo AS revisada_por_nombre
      FROM senales_riesgo s
      JOIN revisiones_ia r ON r.id = s.revision_id
      LEFT JOIN usuarios u ON u.id = s.revisada_por_id
"""


def _habilitacion(f: Fila) -> HabilitacionIA:
    return HabilitacionIA(
        conjunto_id=f["conjunto_id"],
        conjunto_nombre=f["conjunto_nombre"],
        habilitada=f["habilitada"],
        habilitada_por_id=f["habilitada_por_id"],
        habilitada_en=f["habilitada_en"],
        motivo=f["motivo"],
        limite_mensual_usd=f["limite_mensual_usd"],
        frecuencia=FrecuenciaRevision(f["frecuencia"]),
        parametros=ParametrosRevision(**{p: f[p] for p in _PARAMETROS}),
        deshabilitada_en=f["deshabilitada_en"],
        motivo_deshabilitacion=f["motivo_deshabilitacion"],
    )


def _revision(f: Fila) -> RevisionIA:
    return RevisionIA(
        id=f["id"],
        conjunto_id=f["conjunto_id"],
        conjunto_nombre=f["conjunto_nombre"],
        periodo_desde=f["periodo_desde"],
        periodo_hasta=f["periodo_hasta"],
        estado=EstadoRevisionIA(f["estado"]),
        manual=f["manual"],
        registros_revisados=f["registros_revisados"],
        documentos_leidos=f["documentos_leidos"],
        tokens_entrada=f["tokens_entrada"],
        tokens_salida=f["tokens_salida"],
        costo_estimado_usd=f["costo_estimado_usd"],
        version_reglas=f["version_reglas"],
        version_prompt=f["version_prompt"],
        modelo=f["modelo"],
        limite_alcanzado=f["limite_alcanzado"],
        error=f["error"],
        intentos=f["intentos"],
        senales=int(f["senales"]),
        encolada_en=f["encolada_en"],
        iniciada_en=f["iniciada_en"],
        terminada_en=f["terminada_en"],
    )


def _senal(f: Fila) -> SenalRiesgo:
    return SenalRiesgo(
        id=f["id"],
        revision_id=f["revision_id"],
        conjunto_id=f["conjunto_id"],
        numero=f["numero"],
        tipo=TipoSenal(f["tipo"]),
        origen=OrigenSenal(f["origen"]),
        severidad=SeveridadSenal(f["severidad"]),
        confianza=f["confianza"],
        explicacion=f["explicacion"],
        evidencias=tuple(
            Evidencia(tipo=TipoEvidencia(e["tipo"]), id=UUID(e["id"])) for e in f["evidencias"]
        ),
        estado=EstadoSenal(f["estado"]),
        periodo_desde=f["periodo_desde"],
        periodo_hasta=f["periodo_hasta"],
        creada_en=f["creada_en"],
        revisada_por_id=f["revisada_por_id"],
        revisada_por_nombre=f["revisada_por_nombre"],
        revisada_en=f["revisada_en"],
        motivo_descarte=f["motivo_descarte"],
        hallazgo_id=f["hallazgo_id"],
    )


def _archivo(f: Fila, prefijo: str) -> ArchivoRevisado | None:
    if f[f"{prefijo}_id"] is None:
        return None
    return ArchivoRevisado(
        id=f[f"{prefijo}_id"],
        llave=f[f"{prefijo}_llave"],
        tipo_contenido=f[f"{prefijo}_tipo"],
        hash_sha256=f[f"{prefijo}_hash"],
    )


def _egreso(f: Fila) -> EgresoRevisado:
    soporte = _archivo(f, "soporte")
    if soporte is None:
        raise LookupError("Egreso sin soporte")
    return EgresoRevisado(
        id=f["id"],
        anio=f["anio"],
        numero=f["numero"],
        fecha=f["fecha"],
        categoria_id=f["categoria_id"],
        categoria=f["categoria"],
        proveedor_id=f["proveedor_id"],
        proveedor_nit=f["proveedor_nit"],
        proveedor_creado_en=f["proveedor_creado_en"],
        descripcion=f["descripcion"],
        valor=f["valor"],
        medio_pago=f["medio_pago"],
        estado=f["estado"],
        urgente=f["urgente"],
        fecha_pago=f["fecha_pago"],
        soporte=soporte,
        comprobante=_archivo(f, "comprobante"),
        anulado_por_id=f["anulado_por_id"],
        anulado_en=f["anulado_en"],
    )


class RepositorioFraudePostgres(RepositorioConConsecutivos):
    # -- habilitación ------------------------------------------------------------------

    async def habilitacion(self, conjunto_id: UUID) -> HabilitacionIA | None:
        f = await self._uno(f"{_CONSULTA_HABILITACIONES} WHERE h.conjunto_id = %s", (conjunto_id,))
        return _habilitacion(f) if f else None

    async def habilitaciones(self) -> Sequence[HabilitacionIA]:
        filas = await self._todos(f"{_CONSULTA_HABILITACIONES} ORDER BY c.nombre")
        return [_habilitacion(f) for f in filas]

    async def habilitar(self, nueva: NuevaHabilitacion) -> HabilitacionIA:
        """Sin parámetros, una habilitación nueva toma los valores iniciales de la tabla y una
        existente conserva los suyos."""
        await self._ejecutar(
            """
            INSERT INTO habilitaciones_ia (conjunto_id, habilitada, habilitada_por_id,
                habilitada_en, motivo, limite_mensual_usd, frecuencia, actualizado_en)
            VALUES (%(conjunto)s, true, %(por)s, %(en)s, %(motivo)s, %(limite)s, %(frecuencia)s,
                %(en)s)
            ON CONFLICT (conjunto_id) DO UPDATE SET
                habilitada = true,
                habilitada_por_id = CASE WHEN habilitaciones_ia.habilitada
                    THEN habilitaciones_ia.habilitada_por_id ELSE EXCLUDED.habilitada_por_id END,
                habilitada_en = CASE WHEN habilitaciones_ia.habilitada
                    THEN habilitaciones_ia.habilitada_en ELSE EXCLUDED.habilitada_en END,
                motivo = EXCLUDED.motivo,
                limite_mensual_usd = EXCLUDED.limite_mensual_usd,
                frecuencia = EXCLUDED.frecuencia,
                deshabilitada_en = NULL,
                deshabilitada_por_id = NULL,
                motivo_deshabilitacion = NULL,
                actualizado_en = EXCLUDED.actualizado_en
            """,
            {
                "conjunto": nueva.conjunto_id,
                "por": nueva.habilitada_por_id,
                "en": nueva.habilitada_en,
                "motivo": nueva.motivo,
                "limite": nueva.limite_mensual_usd,
                "frecuencia": str(nueva.frecuencia),
            },
        )
        if nueva.parametros is not None:
            p = nueva.parametros
            asignaciones = ", ".join(f"{nombre} = %({nombre})s" for nombre in _PARAMETROS)
            await self._ejecutar(
                f"UPDATE habilitaciones_ia SET {asignaciones} WHERE conjunto_id = %(conjunto)s",
                {"conjunto": nueva.conjunto_id, **{n: getattr(p, n) for n in _PARAMETROS}},
            )
        return await self._habilitacion_obligatoria(nueva.conjunto_id)

    async def _habilitacion_obligatoria(self, conjunto_id: UUID) -> HabilitacionIA:
        habilitacion = await self.habilitacion(conjunto_id)
        if habilitacion is None:
            raise LookupError("La habilitación no existe")
        return habilitacion

    async def deshabilitar(
        self, conjunto_id: UUID, por_id: UUID, motivo: str, ahora: datetime
    ) -> HabilitacionIA:
        await self._ejecutar(
            """
            UPDATE habilitaciones_ia
               SET habilitada = false, deshabilitada_en = %s, deshabilitada_por_id = %s,
                   motivo_deshabilitacion = %s, actualizado_en = %s
             WHERE conjunto_id = %s AND habilitada
            """,
            (ahora, por_id, motivo, ahora, conjunto_id),
        )
        return await self._habilitacion_obligatoria(conjunto_id)

    # -- revisiones --------------------------------------------------------------------

    async def encolar(
        self,
        conjunto_id: UUID,
        desde: date,
        hasta: date,
        ahora: datetime,
        solicitada_por_id: UUID | None,
    ) -> RevisionIA | None:
        f = await self._uno(
            """
            INSERT INTO revisiones_ia (conjunto_id, periodo_desde, periodo_hasta, estado, manual,
                solicitada_por_id, encolada_en)
            VALUES (%s, %s, %s, 'EN_COLA', %s, %s, %s)
            ON CONFLICT DO NOTHING
            RETURNING id
            """,
            (conjunto_id, desde, hasta, solicitada_por_id is not None, solicitada_por_id, ahora),
        )
        return await self.revision(f["id"]) if f else None

    async def tomar(self, ahora: datetime, abandonada_antes: datetime) -> RevisionIA | None:
        f = await self._uno(
            """
            UPDATE revisiones_ia SET estado = 'EN_PROCESO', iniciada_en = %s,
                   intentos = intentos + 1
             WHERE id = (
                SELECT id FROM revisiones_ia
                 WHERE estado = 'EN_COLA'
                    OR (estado = 'EN_PROCESO' AND iniciada_en < %s)
                 ORDER BY encolada_en
                 LIMIT 1
                 FOR UPDATE SKIP LOCKED)
            RETURNING id
            """,
            (ahora, abandonada_antes),
        )
        return await self.revision(f["id"]) if f else None

    async def terminar(
        self,
        revision_id: UUID,
        estado: EstadoRevisionIA,
        resultado: ResultadoRevision,
        ahora: datetime,
    ) -> RevisionIA:
        fila = await self._uno_obligatorio(
            """
            UPDATE revisiones_ia SET estado = %s, registros_revisados = %s,
                   documentos_leidos = %s, tokens_entrada = %s, tokens_salida = %s,
                   costo_estimado_usd = %s, version_reglas = %s, version_prompt = %s,
                   modelo = %s, limite_alcanzado = %s, error = %s, terminada_en = %s
             WHERE id = %s AND estado = 'EN_PROCESO'
            RETURNING conjunto_id
            """,
            (
                str(estado),
                resultado.registros_revisados,
                resultado.documentos_leidos,
                resultado.tokens_entrada,
                resultado.tokens_salida,
                resultado.costo_estimado_usd,
                resultado.version_reglas,
                resultado.version_prompt,
                resultado.modelo,
                resultado.limite_alcanzado,
                resultado.error,
                ahora,
                revision_id,
            ),
        )
        conjunto_id: UUID = fila["conjunto_id"]
        for senal in resultado.senales:
            numero = await self._siguiente_consecutivo(conjunto_id, _CONSECUTIVO_SENAL, _SIN_ANIO)
            await self._ejecutar(
                """
                INSERT INTO senales_riesgo (revision_id, conjunto_id, numero, tipo, origen,
                    severidad, confianza, explicacion, evidencias, estado, creada_en)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, 'NUEVA', %s)
                """,
                (
                    revision_id,
                    conjunto_id,
                    numero,
                    str(senal.tipo),
                    str(senal.origen),
                    str(senal.severidad),
                    senal.confianza,
                    senal.explicacion,
                    Jsonb([{"tipo": str(e.tipo), "id": str(e.id)} for e in senal.evidencias]),
                    ahora,
                ),
            )
        revision = await self.revision(revision_id)
        if revision is None:
            raise LookupError("La revisión no existe")
        return revision

    async def revision(self, revision_id: UUID) -> RevisionIA | None:
        f = await self._uno(f"{_CONSULTA_REVISIONES} WHERE r.id = %s", (revision_id,))
        return _revision(f) if f else None

    async def revisiones(self, conjunto_id: UUID, limite: int) -> Sequence[RevisionIA]:
        filas = await self._todos(
            f"{_CONSULTA_REVISIONES} WHERE r.conjunto_id = %s ORDER BY r.encolada_en DESC LIMIT %s",
            (conjunto_id, limite),
        )
        return [_revision(f) for f in filas]

    async def costo_entre(self, conjunto_id: UUID, desde: datetime, hasta: datetime) -> Decimal:
        f = await self._uno_obligatorio(
            """
            SELECT coalesce(sum(costo_estimado_usd), 0) AS costo FROM revisiones_ia
             WHERE conjunto_id = %s AND iniciada_en >= %s AND iniciada_en < %s
            """,
            (conjunto_id, desde, hasta),
        )
        return Decimal(f["costo"])

    async def datos(
        self, conjunto_id: UUID, desde: date, hasta: date, historial_desde: date
    ) -> DatosRevision:
        egresos = await self._todos(
            """
            SELECT e.id, e.anio, e.numero, e.fecha, e.categoria_id, ce.nombre AS categoria,
                   e.proveedor_id, p.nit AS proveedor_nit, p.creado_en::date AS proveedor_creado_en,
                   e.descripcion, e.valor, e.medio_pago, e.estado, e.urgente, e.fecha_pago,
                   e.anulado_por_id, e.anulado_en::date AS anulado_en,
                   s.id AS soporte_id, s.llave AS soporte_llave,
                   s.tipo_contenido AS soporte_tipo, s.hash_sha256 AS soporte_hash,
                   co.id AS comprobante_id, co.llave AS comprobante_llave,
                   co.tipo_contenido AS comprobante_tipo, co.hash_sha256 AS comprobante_hash
              FROM egresos e
              JOIN categorias_egreso ce ON ce.id = e.categoria_id
              JOIN proveedores p ON p.id = e.proveedor_id
              JOIN archivos s ON s.id = e.soporte_archivo_id
              LEFT JOIN archivos co ON co.id = e.comprobante_archivo_id
             WHERE e.conjunto_id = %s AND e.fecha BETWEEN %s AND %s
             ORDER BY e.fecha, e.anio, e.numero
            """,
            (conjunto_id, historial_desde, hasta),
        )
        pagos = await self._todos(
            """
            SELECT id, fecha_pago, monto, canal, estado, movimiento_bancario_id, resuelto_por_id,
                   resuelto_en::date AS resuelto_en
              FROM pagos_cuota
             WHERE conjunto_id = %s
               AND (fecha_pago BETWEEN %s AND %s OR resuelto_en::date BETWEEN %s AND %s)
            """,
            (conjunto_id, historial_desde, hasta, desde, hasta),
        )
        cobros = await self._todos(
            """
            SELECT id, salida::date AS fecha, valor_calculado, estado, placa, resuelto_por_id
              FROM cobros_parqueadero
             WHERE conjunto_id = %s AND salida::date BETWEEN %s AND %s
            """,
            (conjunto_id, desde, hasta),
        )
        turnos = await self._todos(
            """
            SELECT id, guarda_id, cierre::date AS cierre, diferencia FROM turnos_caja
             WHERE conjunto_id = %s AND cierre IS NOT NULL AND diferencia IS NOT NULL
               AND cierre::date BETWEEN %s AND %s
            """,
            (conjunto_id, desde, hasta),
        )
        configuracion = await self._uno_obligatorio(
            "SELECT umbral_unanimidad FROM configuracion_egresos WHERE conjunto_id = %s",
            (conjunto_id,),
        )
        return DatosRevision(
            desde=desde,
            hasta=hasta,
            egresos=tuple(_egreso(f) for f in egresos),
            pagos=tuple(PagoRevisado(**f) for f in pagos),
            cobros=tuple(CobroRevisado(**f) for f in cobros),
            turnos=tuple(TurnoCajaRevisado(**f) for f in turnos),
            umbral_unanimidad=configuracion["umbral_unanimidad"],
        )

    # -- señales -----------------------------------------------------------------------

    async def senales(
        self, conjunto_id: UUID, estado: EstadoSenal | None, limite: int
    ) -> Sequence[SenalRiesgo]:
        filtros = Filtros("s.conjunto_id = %s", conjunto_id)
        if estado is not None:
            filtros.y("s.estado = %s", str(estado))
        filas = await self._todos(
            f"{_CONSULTA_SENALES} WHERE {filtros.sql} ORDER BY s.numero DESC LIMIT %s",
            (*filtros.parametros, limite),
        )
        return [_senal(f) for f in filas]

    async def senal(
        self, conjunto_id: UUID, senal_id: UUID, *, bloquear: bool = False
    ) -> SenalRiesgo | None:
        bloqueo = " FOR UPDATE OF s" if bloquear else ""
        f = await self._uno(
            f"{_CONSULTA_SENALES} WHERE s.id = %s AND s.conjunto_id = %s{bloqueo}",
            (senal_id, conjunto_id),
        )
        return _senal(f) if f else None

    async def revisar(
        self,
        senal_id: UUID,
        estado: EstadoSenal,
        usuario_id: UUID,
        ahora: datetime,
        motivo_descarte: str | None = None,
        hallazgo_id: UUID | None = None,
    ) -> None:
        await self._ejecutar(
            """
            UPDATE senales_riesgo SET estado = %s, revisada_por_id = %s, revisada_en = %s,
                   motivo_descarte = %s, hallazgo_id = %s
             WHERE id = %s
            """,
            (str(estado), usuario_id, ahora, motivo_descarte, hallazgo_id, senal_id),
        )

    async def resumen(self, conjunto_id: UUID, desde: date, hasta: date) -> ResumenSenales:
        f = await self._uno_obligatorio(
            """
            SELECT count(*) FILTER (WHERE estado IN ('DESCARTADA', 'CONVERTIDA_EN_HALLAZGO'))
                       AS revisadas,
                   count(*) FILTER (WHERE estado = 'CONVERTIDA_EN_HALLAZGO') AS convertidas
              FROM senales_riesgo
             WHERE conjunto_id = %s AND revisada_en::date BETWEEN %s AND %s
            """,
            (conjunto_id, desde, hasta),
        )
        return ResumenSenales(revisadas=int(f["revisadas"]), convertidas=int(f["convertidas"]))
