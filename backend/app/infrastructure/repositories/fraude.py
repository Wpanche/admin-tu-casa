"""Persistencia de la revisión de fraude: habilitaciones, revisiones (que son también la cola
del worker), señales de riesgo y la foto de los datos que se revisan."""

from collections.abc import Sequence
from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from psycopg.types.json import Jsonb

from app.domain.enums import (
    AccionVigilancia,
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
    AsambleaRevisada,
    AsistenciaRevisada,
    CambioRevisado,
    CobroRevisado,
    ConsumoLlamada,
    ConsumoMensual,
    ContratoRevisado,
    DatosRevision,
    EgresoRevisado,
    EntradaBitacora,
    HabilitacionIA,
    MovimientoRevisado,
    NuevaEntradaBitacora,
    NuevaHabilitacion,
    PagoRevisado,
    ParametrosRevision,
    PeriodoRevisado,
    PoderRevisado,
    PresupuestoCategoria,
    RadicadoRevisado,
    ResultadoRevision,
    RevisionIA,
    SenalDetectada,
    SenalRiesgo,
    TurnoCajaRevisado,
    VotacionRevisada,
)
from app.domain.puertos_fraude import EgresosLeidos, ResumenSenales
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
    "pct_sobrecosto",
    "min_cotizaciones",
)
# Roles cuyos documentos se comparan con los NIT de los proveedores y con los apoderados.
_ROLES_ADMINISTRACION = ["ADMIN", "GUARD", "CONSEJO"]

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
        casos_ia_sin_senal=f["casos_ia_sin_senal"],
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
        involucrados=frozenset(f["involucrados"]),
    )


def _senal_a_json(senal: SenalDetectada) -> dict[str, object]:
    return {
        "tipo": str(senal.tipo),
        "origen": str(senal.origen),
        "severidad": str(senal.severidad),
        "confianza": str(senal.confianza),
        "explicacion": senal.explicacion,
        "evidencias": _evidencias_json(senal.evidencias),
        "involucrados": sorted(str(u) for u in senal.involucrados),
    }


def _senal_de_json(d: dict[str, Any]) -> SenalDetectada:
    return SenalDetectada(
        tipo=TipoSenal(d["tipo"]),
        origen=OrigenSenal(d["origen"]),
        severidad=SeveridadSenal(d["severidad"]),
        confianza=Decimal(d["confianza"]),
        explicacion=d["explicacion"],
        evidencias=tuple(
            Evidencia(tipo=TipoEvidencia(e["tipo"]), id=UUID(e["id"])) for e in d["evidencias"]
        ),
        involucrados=frozenset(UUID(u) for u in d.get("involucrados", [])),
    )


def _evidencias_json(evidencias: Sequence[Evidencia]) -> list[dict[str, str]]:
    return [{"tipo": str(e.tipo), "id": str(e.id)} for e in evidencias]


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

    # -- bitácora y consumo ------------------------------------------------------------

    async def registrar_bitacora(self, nueva: NuevaEntradaBitacora) -> bool:
        f = await self._uno(
            """
            INSERT INTO bitacora_vigilancia_ia (conjunto_id, accion, motivo, limite_mensual_usd,
                frecuencia, mes, costo_mes_usd, registrada_por_id, registrada_en)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT DO NOTHING
            RETURNING id
            """,
            (
                nueva.conjunto_id,
                str(nueva.accion),
                nueva.motivo,
                nueva.limite_mensual_usd,
                str(nueva.frecuencia) if nueva.frecuencia else None,
                nueva.mes,
                nueva.costo_mes_usd,
                nueva.registrada_por_id,
                nueva.registrada_en,
            ),
        )
        return f is not None

    async def bitacora(self, conjunto_id: UUID, limite: int) -> Sequence[EntradaBitacora]:
        filas = await self._todos(
            """
            SELECT b.*, u.nombre_completo AS registrada_por_nombre
              FROM bitacora_vigilancia_ia b LEFT JOIN usuarios u ON u.id = b.registrada_por_id
             WHERE b.conjunto_id = %s
             ORDER BY b.registrada_en DESC, b.id DESC
             LIMIT %s
            """,
            (conjunto_id, limite),
        )
        return [
            EntradaBitacora(
                id=f["id"],
                conjunto_id=f["conjunto_id"],
                accion=AccionVigilancia(f["accion"]),
                motivo=f["motivo"],
                limite_mensual_usd=f["limite_mensual_usd"],
                frecuencia=FrecuenciaRevision(f["frecuencia"]) if f["frecuencia"] else None,
                mes=f["mes"],
                costo_mes_usd=f["costo_mes_usd"],
                registrada_por_nombre=f["registrada_por_nombre"],
                registrada_en=f["registrada_en"],
            )
            for f in filas
        ]

    async def consumo(self, desde: date, hasta: date, zona: str) -> Sequence[ConsumoMensual]:
        filas = await self._todos(
            """
            SELECT r.conjunto_id, c.nombre AS conjunto_nombre,
                   to_char(r.iniciada_en AT TIME ZONE %(zona)s, 'YYYY-MM') AS mes,
                   count(*) AS revisiones,
                   coalesce(sum(r.documentos_leidos), 0) AS documentos_leidos,
                   coalesce(sum(r.tokens_entrada), 0) AS tokens_entrada,
                   coalesce(sum(r.tokens_salida), 0) AS tokens_salida,
                   coalesce(sum(r.costo_estimado_usd), 0) AS costo_usd
              FROM revisiones_ia r JOIN conjuntos c ON c.id = r.conjunto_id
             WHERE r.iniciada_en IS NOT NULL
               AND (r.iniciada_en AT TIME ZONE %(zona)s)::date BETWEEN %(desde)s AND %(hasta)s
             GROUP BY r.conjunto_id, c.nombre, 3
             ORDER BY 3 DESC, c.nombre
            """,
            {"zona": zona, "desde": desde, "hasta": hasta},
        )
        return [
            ConsumoMensual(
                conjunto_id=f["conjunto_id"],
                conjunto_nombre=f["conjunto_nombre"],
                mes=f["mes"],
                revisiones=int(f["revisiones"]),
                documentos_leidos=int(f["documentos_leidos"]),
                tokens_entrada=int(f["tokens_entrada"]),
                tokens_salida=int(f["tokens_salida"]),
                costo_usd=Decimal(f["costo_usd"]),
            )
            for f in filas
        ]

    # -- revisiones --------------------------------------------------------------------

    async def encolar(
        self,
        conjunto_id: UUID,
        desde: date,
        hasta: date,
        ahora: datetime,
        solicitada_por_id: UUID | None,
        *,
        reintento: bool = False,
    ) -> RevisionIA | None:
        # El calendario encola un periodo nuevo solo si no tiene ninguna revisión (salvo
        # canceladas); los reintentos los decide quien llama y los acota el índice del periodo.
        nuevo_del_calendario = solicitada_por_id is None and not reintento
        f = await self._uno(
            """
            INSERT INTO revisiones_ia (conjunto_id, periodo_desde, periodo_hasta, estado, manual,
                solicitada_por_id, encolada_en)
            SELECT %(c)s, %(desde)s, %(hasta)s, 'EN_COLA', %(manual)s, %(por)s, %(ahora)s
             WHERE NOT %(nuevo)s OR NOT EXISTS (
                SELECT 1 FROM revisiones_ia
                 WHERE conjunto_id = %(c)s AND periodo_desde = %(desde)s
                   AND periodo_hasta = %(hasta)s AND NOT manual AND estado <> 'CANCELADA')
            ON CONFLICT DO NOTHING
            RETURNING id
            """,
            {
                "c": conjunto_id,
                "desde": desde,
                "hasta": hasta,
                "manual": solicitada_por_id is not None,
                "por": solicitada_por_id,
                "ahora": ahora,
                "nuevo": nuevo_del_calendario,
            },
        )
        return await self.revision(f["id"]) if f else None

    async def periodos_por_reintentar(self, conjunto_id: UUID) -> Sequence[PeriodoRevisado]:
        filas = await self._todos(
            """
            WITH ultimas AS (
                SELECT DISTINCT ON (periodo_desde, periodo_hasta)
                       periodo_desde, periodo_hasta, estado, limite_alcanzado, terminada_en
                  FROM revisiones_ia
                 WHERE conjunto_id = %(c)s AND NOT manual AND estado <> 'CANCELADA'
                 ORDER BY periodo_desde, periodo_hasta, encolada_en DESC
            ), fallos AS (
                SELECT periodo_desde, periodo_hasta, count(*) AS fallidas
                  FROM revisiones_ia
                 WHERE conjunto_id = %(c)s AND NOT manual AND estado = 'FALLIDA'
                 GROUP BY periodo_desde, periodo_hasta
            )
            SELECT u.periodo_desde, u.periodo_hasta, u.estado, u.limite_alcanzado,
                   u.terminada_en, coalesce(f.fallidas, 0) AS fallidas
              FROM ultimas u LEFT JOIN fallos f USING (periodo_desde, periodo_hasta)
             WHERE u.estado = 'FALLIDA' OR (u.estado = 'COMPLETADA' AND u.limite_alcanzado)
             ORDER BY u.periodo_desde, u.periodo_hasta
            """,
            {"c": conjunto_id},
        )
        return [
            PeriodoRevisado(
                desde=f["periodo_desde"],
                hasta=f["periodo_hasta"],
                fallida=f["estado"] == str(EstadoRevisionIA.FALLIDA),
                limite_alcanzado=f["limite_alcanzado"],
                terminada_en=f["terminada_en"],
                fallidas=int(f["fallidas"]),
            )
            for f in filas
        ]

    async def tomar(
        self, ahora: datetime, abandonada_antes: datetime, max_intentos: int
    ) -> RevisionIA | None:
        f = await self._uno(
            """
            UPDATE revisiones_ia SET estado = 'EN_PROCESO', iniciada_en = %s, latido_en = %s,
                   intentos = intentos + 1
             WHERE id = (
                SELECT id FROM revisiones_ia
                 WHERE estado = 'EN_COLA'
                    OR (estado = 'EN_PROCESO' AND coalesce(latido_en, iniciada_en) < %s
                        AND intentos < %s)
                 ORDER BY encolada_en
                 LIMIT 1
                 FOR UPDATE SKIP LOCKED)
            RETURNING id
            """,
            (ahora, ahora, abandonada_antes, max_intentos),
        )
        return await self.revision(f["id"]) if f else None

    async def agotadas(self, abandonada_antes: datetime, max_intentos: int) -> Sequence[RevisionIA]:
        filas = await self._todos(
            """
            SELECT id FROM revisiones_ia
             WHERE estado = 'EN_PROCESO' AND coalesce(latido_en, iniciada_en) < %s
               AND intentos >= %s
             ORDER BY encolada_en
             FOR UPDATE SKIP LOCKED
            """,
            (abandonada_antes, max_intentos),
        )
        revisiones = []
        for f in filas:
            revision = await self.revision(f["id"])
            if revision is not None:
                revisiones.append(revision)
        return revisiones

    async def latir(self, revision_id: UUID, intento: int, ahora: datetime) -> bool:
        f = await self._uno(
            """
            UPDATE revisiones_ia SET latido_en = %s
             WHERE id = %s AND estado = 'EN_PROCESO' AND intentos = %s
            RETURNING id
            """,
            (ahora, revision_id, intento),
        )
        return f is not None

    async def registrar_consumo(
        self, revision_id: UUID, intento: int, consumo: ConsumoLlamada, ahora: datetime
    ) -> None:
        """Suma lo gastado sin importar el estado de la revisión (el gasto ya ocurrió)."""
        await self._ejecutar(
            """
            UPDATE revisiones_ia
               SET tokens_entrada = tokens_entrada + %(entrada)s,
                   tokens_salida = tokens_salida + %(salida)s,
                   costo_estimado_usd = costo_estimado_usd + %(costo)s,
                   documentos_leidos = documentos_leidos + %(documentos)s,
                   casos_ia_sin_senal = casos_ia_sin_senal + %(sin_senal)s,
                   egresos_leidos = CASE WHEN %(egreso)s = ANY (egresos_leidos)
                       THEN egresos_leidos ELSE array_append(egresos_leidos, %(egreso)s) END,
                   senales_ia = senales_ia || %(senales)s,
                   modelo = coalesce(modelo, %(modelo)s),
                   latido_en = CASE WHEN estado = 'EN_PROCESO' AND intentos = %(intento)s
                       THEN %(ahora)s ELSE latido_en END
             WHERE id = %(id)s
            """,
            {
                "entrada": consumo.tokens_entrada,
                "salida": consumo.tokens_salida,
                "costo": consumo.costo_usd,
                "documentos": consumo.documentos,
                "sin_senal": int(consumo.sin_senal),
                "egreso": consumo.egreso_id,
                "senales": Jsonb([_senal_a_json(x) for x in consumo.senales]),
                "modelo": consumo.modelo,
                "intento": intento,
                "ahora": ahora,
                "id": revision_id,
            },
        )

    async def senales_ia_pendientes(self, revision_id: UUID) -> Sequence[SenalDetectada]:
        f = await self._uno("SELECT senales_ia FROM revisiones_ia WHERE id = %s", (revision_id,))
        return [_senal_de_json(x) for x in f["senales_ia"]] if f else []

    async def egresos_leidos(self, revision: RevisionIA) -> EgresosLeidos:
        f = await self._uno_obligatorio(
            """
            SELECT coalesce((SELECT egresos_leidos FROM revisiones_ia WHERE id = %(id)s),
                            '{}') AS propios,
                   coalesce((SELECT array_agg(DISTINCT e) FROM revisiones_ia r,
                                    unnest(r.egresos_leidos) e
                              WHERE r.conjunto_id = %(c)s AND r.id <> %(id)s
                                AND NOT r.manual AND NOT %(manual)s
                                AND r.periodo_desde = %(desde)s AND r.periodo_hasta = %(hasta)s),
                            '{}') AS del_periodo
            """,
            {
                "id": revision.id,
                "c": revision.conjunto_id,
                "manual": revision.manual,
                "desde": revision.periodo_desde,
                "hasta": revision.periodo_hasta,
            },
        )
        return EgresosLeidos(
            propios=frozenset(f["propios"]), del_periodo=frozenset(f["del_periodo"])
        )

    async def cancelar_pendientes(self, conjunto_id: UUID, motivo: str, ahora: datetime) -> int:
        filas = await self._todos(
            """
            UPDATE revisiones_ia SET estado = 'CANCELADA', error = %s, terminada_en = %s
             WHERE conjunto_id = %s AND estado IN ('EN_COLA', 'EN_PROCESO')
            RETURNING id
            """,
            (motivo, ahora, conjunto_id),
        )
        return len(filas)

    async def terminar(
        self,
        revision_id: UUID,
        intento: int,
        estado: EstadoRevisionIA,
        resultado: ResultadoRevision,
        ahora: datetime,
    ) -> RevisionIA | None:
        """Los tokens, el costo y los documentos leídos ya se sumaron llamada por llamada
        (``registrar_consumo``); aquí no se tocan. Las señales de un reintento del calendario
        que ya existen en otra revisión del mismo periodo no se repiten."""
        fila = await self._uno(
            """
            UPDATE revisiones_ia SET estado = %s, registros_revisados = %s,
                   version_reglas = %s, version_prompt = %s,
                   modelo = coalesce(%s, modelo), limite_alcanzado = %s, error = %s,
                   terminada_en = %s, senales_ia = '[]'::jsonb
             WHERE id = %s AND estado = 'EN_PROCESO' AND intentos = %s
            RETURNING conjunto_id, manual, periodo_desde, periodo_hasta
            """,
            (
                str(estado),
                resultado.registros_revisados,
                resultado.version_reglas,
                resultado.version_prompt,
                resultado.modelo,
                resultado.limite_alcanzado,
                resultado.error,
                ahora,
                revision_id,
                intento,
            ),
        )
        if fila is None:
            return None
        conjunto_id: UUID = fila["conjunto_id"]
        for senal in resultado.senales:
            evidencias = Jsonb(_evidencias_json(senal.evidencias))
            if not fila["manual"] and await self._uno(
                """
                SELECT 1 FROM senales_riesgo s JOIN revisiones_ia r ON r.id = s.revision_id
                 WHERE s.conjunto_id = %s AND NOT r.manual AND r.id <> %s
                   AND r.periodo_desde = %s AND r.periodo_hasta = %s
                   AND s.tipo = %s AND s.evidencias @> %s AND s.evidencias <@ %s
                 LIMIT 1
                """,
                (
                    conjunto_id,
                    revision_id,
                    fila["periodo_desde"],
                    fila["periodo_hasta"],
                    str(senal.tipo),
                    evidencias,
                    evidencias,
                ),
            ):
                continue
            numero = await self._siguiente_consecutivo(conjunto_id, _CONSECUTIVO_SENAL, _SIN_ANIO)
            await self._ejecutar(
                """
                INSERT INTO senales_riesgo (revision_id, conjunto_id, numero, tipo, origen,
                    severidad, confianza, explicacion, evidencias, estado, creada_en,
                    involucrados)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, 'NUEVA', %s, %s)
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
                    evidencias,
                    ahora,
                    list(senal.involucrados),
                ),
            )
        return await self.revision(revision_id)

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
        """Incluye lo gastado por revisiones que aún no terminan (o que quedaron a medias)."""
        f = await self._uno_obligatorio(
            """
            SELECT coalesce(sum(costo_estimado_usd), 0) AS costo FROM revisiones_ia
             WHERE conjunto_id = %s AND iniciada_en >= %s AND iniciada_en < %s
            """,
            (conjunto_id, desde, hasta),
        )
        return Decimal(f["costo"])

    async def datos(
        self,
        conjunto_id: UUID,
        desde: date,
        hasta: date,
        historial_desde: date,
        consignaciones_hasta: date,
        pagos_desde: date,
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
                   resuelto_en::date AS resuelto_en, anulado_por_id, anulado_en::date AS anulado_en
              FROM pagos_cuota
             WHERE conjunto_id = %s
               AND (fecha_pago BETWEEN %s AND %s OR resuelto_en::date BETWEEN %s AND %s
                    OR anulado_en::date BETWEEN %s AND %s)
            """,
            (conjunto_id, pagos_desde, hasta, desde, hasta, desde, hasta),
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
            SELECT id, guarda_id, cierre::date AS cierre, diferencia, efectivo_entregado
              FROM turnos_caja
             WHERE conjunto_id = %s AND cierre IS NOT NULL AND diferencia IS NOT NULL
               AND cierre::date BETWEEN %s AND %s
            """,
            (conjunto_id, desde, hasta),
        )
        vinculados = await self._proveedores_vinculados(conjunto_id, desde)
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
            radicados=await self._radicados(conjunto_id, desde, hasta, historial_desde),
            contratos=await self._contratos(conjunto_id, hasta),
            presupuesto=await self._presupuesto(conjunto_id, hasta),
            creditos_sin_conciliar=tuple(
                MovimientoRevisado(**f)
                for f in await self._todos(
                    """
                    SELECT id, fecha, valor FROM movimientos_bancarios
                     WHERE conjunto_id = %s AND naturaleza = 'CREDITO' AND NOT conciliado
                       AND fecha BETWEEN %s AND %s
                    """,
                    (conjunto_id, desde, consignaciones_hasta),
                )
            ),
            cambios=await self._cambios(conjunto_id, desde, hasta),
            proveedores_vinculados=frozenset(vinculados),
            personas_vinculadas=vinculados,
            asambleas=await self._asambleas(conjunto_id, desde, hasta),
        )

    async def _radicados(
        self, conjunto_id: UUID, desde: date, hasta: date, historial_desde: date
    ) -> tuple[RadicadoRevisado, ...]:
        filas = await self._todos(
            """
            SELECT r.id, r.proveedor_id, r.tipo, r.numero_documento AS numero, r.fecha_emision,
                   r.valor, r.concepto, r.estado, r.egreso_id,
                   d.id AS documento_id, d.llave AS documento_llave,
                   d.tipo_contenido AS documento_tipo, d.hash_sha256 AS documento_hash,
                   x.id AS xml_id, x.llave AS xml_llave, x.tipo_contenido AS xml_tipo,
                   x.hash_sha256 AS xml_hash
              FROM radicados_proveedor r
              JOIN archivos d ON d.id = r.documento_archivo_id
              LEFT JOIN archivos x ON x.id = r.xml_archivo_id
             WHERE r.conjunto_id = %s
               AND (r.fecha_emision BETWEEN %s AND %s OR r.radicado_en::date BETWEEN %s AND %s)
            """,
            (conjunto_id, historial_desde, hasta, desde, hasta),
        )
        radicados = []
        for f in filas:
            documento = _archivo(f, "documento")
            if documento is None:
                raise LookupError("Radicado sin documento")
            radicados.append(
                RadicadoRevisado(
                    id=f["id"],
                    proveedor_id=f["proveedor_id"],
                    tipo=f["tipo"],
                    numero=f["numero"],
                    fecha_emision=f["fecha_emision"],
                    valor=f["valor"],
                    concepto=f["concepto"],
                    estado=f["estado"],
                    egreso_id=f["egreso_id"],
                    documento=documento,
                    xml=_archivo(f, "xml"),
                )
            )
        return tuple(radicados)

    async def _contratos(self, conjunto_id: UUID, hasta: date) -> tuple[ContratoRevisado, ...]:
        filas = await self._todos(
            """
            SELECT c.id, c.proveedor_id, p.nit AS proveedor_nit, c.valor_mensual, c.inicio, c.fin,
                   c.cotizaciones, c.creado_en::date AS creado_en
              FROM contratos_proveedor c JOIN proveedores p ON p.id = c.proveedor_id
             WHERE c.conjunto_id = %s AND c.inicio <= %s
            """,
            (conjunto_id, hasta),
        )
        return tuple(ContratoRevisado(**f) for f in filas)

    async def _presupuesto(
        self, conjunto_id: UUID, hasta: date
    ) -> tuple[PresupuestoCategoria, ...]:
        """Última versión aprobada del año y lo pagado en cada categoría hasta el periodo."""
        filas = await self._todos(
            """
            WITH aprobado AS (
                SELECT gastos FROM presupuestos_aprobados
                 WHERE conjunto_id = %(c)s AND anio = %(anio)s
                 ORDER BY version DESC LIMIT 1
            ), gastos AS (
                SELECT (g ->> 'categoriaId')::uuid AS categoria_id, g ->> 'nombre' AS categoria,
                       (g ->> 'valor')::bigint AS valor_anual
                  FROM aprobado, jsonb_array_elements(aprobado.gastos) g
                 WHERE g ? 'categoriaId'
            )
            SELECT g.categoria_id, g.categoria, g.valor_anual,
                   coalesce((SELECT sum(e.valor) FROM egresos e
                              WHERE e.conjunto_id = %(c)s AND e.categoria_id = g.categoria_id
                                AND e.estado NOT IN ('ANULADO', 'RECHAZADO', 'NO_RATIFICADO')
                                AND e.fecha BETWEEN make_date(%(anio)s, 1, 1) AND %(hasta)s),
                            0) AS ejecutado
              FROM gastos g
            """,
            {"c": conjunto_id, "anio": hasta.year, "hasta": hasta},
        )
        return tuple(
            PresupuestoCategoria(
                categoria_id=f["categoria_id"],
                categoria=f["categoria"],
                valor_anual=int(f["valor_anual"]),
                ejecutado=int(f["ejecutado"]),
            )
            for f in filas
        )

    async def _cambios(
        self, conjunto_id: UUID, desde: date, hasta: date
    ) -> tuple[CambioRevisado, ...]:
        """Cambios aprobados y aplicados en el periodo. Si tocan el recaudo, compara el NIT del
        titular de la llave Bre-B con el del conjunto (sin dígito de verificación)."""
        filas = await self._todos(
            r"""
            SELECT s.id, s.aplicada_en::date AS aplicado_en, s.secciones, s.parametros,
                   ('RECAUDO' = ANY (s.secciones) AND cr.breb_activo
                    AND cr.breb_nit_titular IS NOT NULL
                    AND regexp_replace(split_part(cr.breb_nit_titular, '-', 1), '\D', '', 'g')
                        <> regexp_replace(split_part(c.nit, '-', 1), '\D', '', 'g'))
                   AS titular_recaudo_distinto
              FROM solicitudes_cambio s
              JOIN conjuntos c ON c.id = s.conjunto_id
              LEFT JOIN configuracion_recaudo cr ON cr.conjunto_id = s.conjunto_id
             WHERE s.conjunto_id = %s AND s.estado = 'APROBADA' AND s.tipo = 'APROBACION'
               AND s.aplicada_en::date BETWEEN %s AND %s
            """,
            (conjunto_id, desde, hasta),
        )
        return tuple(
            CambioRevisado(
                id=f["id"],
                aplicado_en=f["aplicado_en"],
                secciones=tuple(f["secciones"]),
                parametros=tuple(f["parametros"]),
                titular_recaudo_distinto=bool(f["titular_recaudo_distinto"]),
            )
            for f in filas
        )

    async def _proveedores_vinculados(
        self, conjunto_id: UUID, desde: date
    ) -> dict[UUID, frozenset[UUID]]:
        """Proveedor -> usuarios cuyo documento coincide con su NIT. La comparación se hace
        aquí: ningún documento de persona sale de la base."""
        filas = await self._todos(
            r"""
            SELECT p.id, array_agg(DISTINCT u.id) AS usuarios
              FROM proveedores p
              JOIN usuarios u
                ON regexp_replace(u.documento_identidad, '\D', '', 'g')
                   = regexp_replace(split_part(p.nit, '-', 1), '\D', '', 'g')
              JOIN membresias m ON m.usuario_id = u.id AND m.conjunto_id = p.conjunto_id
             WHERE p.conjunto_id = %(c)s AND m.rol = ANY (%(roles)s)
               AND u.documento_identidad IS NOT NULL
               AND (m.fecha_fin IS NULL OR m.fecha_fin >= %(desde)s)
             GROUP BY p.id
            """,
            {"c": conjunto_id, "roles": _ROLES_ADMINISTRACION, "desde": desde},
        )
        return {f["id"]: frozenset(f["usuarios"]) for f in filas}

    async def _asambleas(
        self, conjunto_id: UUID, desde: date, hasta: date
    ) -> tuple[AsambleaRevisada, ...]:
        """Asambleas del periodo con sus poderes vigentes (el apoderado como una clave opaca),
        las asistencias y el resumen de cada votación."""
        asambleas = await self._todos(
            """
            SELECT id, fecha_hora::date AS fecha, titulo FROM asambleas
             WHERE conjunto_id = %s AND estado IN ('EN_CURSO', 'CERRADA', 'SIN_QUORUM')
               AND fecha_hora::date BETWEEN %s AND %s
            """,
            (conjunto_id, desde, hasta),
        )
        resultado = []
        for a in asambleas:
            poderes = await self._todos(
                r"""
                WITH administracion AS (
                    SELECT u.id, regexp_replace(u.documento_identidad, '\D', '', 'g') AS documento
                      FROM membresias m JOIN usuarios u ON u.id = m.usuario_id
                     WHERE m.conjunto_id = %(c)s AND m.rol = ANY (%(roles)s)
                       AND (m.fecha_fin IS NULL OR m.fecha_fin >= %(desde)s)
                )
                SELECT md5(p.asamblea_id::text
                           || coalesce(upper(regexp_replace(p.apoderado_documento,
                                                            '[^0-9A-Za-z]', '', 'g')),
                                       p.id::text))
                           AS apoderado,
                       ARRAY(SELECT a.id FROM administracion a
                              WHERE a.id = p.apoderado_usuario_id
                                 OR (a.documento <> '' AND a.documento
                                     = regexp_replace(p.apoderado_documento, '\D', '', 'g')))
                           AS involucrados,
                       (p.apoderado_usuario_id IN (SELECT id FROM administracion)
                        OR regexp_replace(p.apoderado_documento, '\D', '', 'g') IN (
                               SELECT documento FROM administracion WHERE documento <> '')
                        OR regexp_replace(p.apoderado_documento, '\D', '', 'g') IN (
                               SELECT regexp_replace(split_part(nit, '-', 1), '\D', '', 'g')
                                 FROM proveedores WHERE conjunto_id = %(c)s))
                           AS allegado
                  FROM poderes_asamblea p
                 WHERE p.asamblea_id = %(a)s AND p.revocado_en IS NULL
                """,
                {"c": conjunto_id, "a": a["id"], "roles": _ROLES_ADMINISTRACION, "desde": desde},
            )
            asistencias = await self._todos(
                "SELECT llegada_en, retiro_en, coalesce(retirada_por = 'CIERRE', false) "
                "AS por_cierre FROM asistencias_asamblea WHERE asamblea_id = %s",
                (a["id"],),
            )
            votaciones = await self._todos(
                """
                SELECT v.abierta_en, v.cerrada_en,
                       (SELECT count(*) FROM votos_asamblea x WHERE x.votacion_id = v.id) AS votos,
                       (SELECT count(*) FROM votos_asamblea x
                         WHERE x.votacion_id = v.id
                           AND x.registrado_por_id IS DISTINCT FROM x.usuario_id) AS votos_mesa,
                       coalesce(t.n, 0) AS votos_mesa_una_persona,
                       t.registrado_por_id AS registrador_principal
                  FROM votaciones_asamblea v
                  LEFT JOIN LATERAL (
                      SELECT x.registrado_por_id, count(*) AS n FROM votos_asamblea x
                       WHERE x.votacion_id = v.id
                         AND x.registrado_por_id IS DISTINCT FROM x.usuario_id
                       GROUP BY x.registrado_por_id
                       ORDER BY count(*) DESC, x.registrado_por_id
                       LIMIT 1) t ON true
                 WHERE v.asamblea_id = %s AND v.abierta_en IS NOT NULL
                """,
                (a["id"],),
            )
            resultado.append(
                AsambleaRevisada(
                    id=a["id"],
                    fecha=a["fecha"],
                    titulo=a["titulo"],
                    poderes=tuple(
                        PoderRevisado(
                            a["id"],
                            f["apoderado"],
                            bool(f["allegado"]),
                            frozenset(f["involucrados"]),
                        )
                        for f in poderes
                    ),
                    asistencias=tuple(
                        AsistenciaRevisada(
                            a["id"], f["llegada_en"], f["retiro_en"], f["por_cierre"]
                        )
                        for f in asistencias
                    ),
                    votaciones=tuple(
                        VotacionRevisada(
                            a["id"],
                            f["abierta_en"],
                            f["cerrada_en"],
                            int(f["votos"]),
                            int(f["votos_mesa"]),
                            int(f["votos_mesa_una_persona"]),
                            f["registrador_principal"],
                        )
                        for f in votaciones
                    ),
                )
            )
        return tuple(resultado)

    # -- señales -----------------------------------------------------------------------

    async def senales(
        self,
        conjunto_id: UUID,
        estado: EstadoSenal | None,
        limite: int,
        excluir_involucrado: UUID | None = None,
    ) -> Sequence[SenalRiesgo]:
        filtros = Filtros("s.conjunto_id = %s", conjunto_id)
        if excluir_involucrado is not None:
            filtros.y("NOT (%s = ANY (s.involucrados))", excluir_involucrado)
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
