"""Repositorios PostgreSQL de proveedores, contratos, pólizas y mantenimientos."""

from collections.abc import Sequence
from datetime import date, datetime
from uuid import UUID

from app.domain.comunidad import (
    ActivoMantenimiento,
    Contrato,
    DatosActivo,
    DatosContrato,
    DatosPlan,
    DatosPoliza,
    DatosProveedor,
    Ejecucion,
    NuevaEjecucion,
    PlanMantenimiento,
    Poliza,
    Proveedor,
)
from app.domain.enums import TipoPoliza
from app.infrastructure.repositories.base import Fila, RepositorioBase


def _proveedor(f: Fila) -> Proveedor:
    return Proveedor(
        id=f["id"],
        conjunto_id=f["conjunto_id"],
        datos=DatosProveedor(
            nombre=f["nombre"], nit=f["nit"], contacto=f["contacto"], activo=f["activo"]
        ),
    )


class RepositorioProveedoresPostgres(RepositorioBase):
    async def listar(self, conjunto_id: UUID) -> Sequence[Proveedor]:
        filas = await self._todos(
            "SELECT * FROM proveedores WHERE conjunto_id = %s ORDER BY activo DESC, nombre",
            (conjunto_id,),
        )
        return [_proveedor(f) for f in filas]

    async def por_id(self, conjunto_id: UUID, proveedor_id: UUID) -> Proveedor | None:
        fila = await self._uno(
            "SELECT * FROM proveedores WHERE conjunto_id = %s AND id = %s",
            (conjunto_id, proveedor_id),
        )
        return _proveedor(fila) if fila else None

    async def crear(self, conjunto_id: UUID, datos: DatosProveedor) -> Proveedor:
        fila = await self._uno_obligatorio(
            "INSERT INTO proveedores (conjunto_id, nombre, nit, contacto, activo) "
            "VALUES (%s, %s, %s, %s, %s) RETURNING *",
            (conjunto_id, datos.nombre, datos.nit, datos.contacto, datos.activo),
        )
        return _proveedor(fila)

    async def actualizar(
        self, conjunto_id: UUID, proveedor_id: UUID, datos: DatosProveedor
    ) -> None:
        await self._ejecutar(
            "UPDATE proveedores SET nombre = %s, nit = %s, contacto = %s, activo = %s "
            "WHERE conjunto_id = %s AND id = %s",
            (datos.nombre, datos.nit, datos.contacto, datos.activo, conjunto_id, proveedor_id),
        )


_CONSULTA_CONTRATOS = """
    SELECT c.*, p.nombre AS proveedor_nombre
      FROM contratos_proveedor c JOIN proveedores p ON p.id = c.proveedor_id
"""


def _contrato(f: Fila) -> Contrato:
    return Contrato(
        id=f["id"],
        conjunto_id=f["conjunto_id"],
        proveedor_nombre=f["proveedor_nombre"],
        datos=DatosContrato(
            proveedor_id=f["proveedor_id"],
            objeto=f["objeto"],
            valor_mensual=int(f["valor_mensual"]) if f["valor_mensual"] is not None else None,
            inicio=f["inicio"],
            fin=f["fin"],
            renovacion_automatica=f["renovacion_automatica"],
            dias_alerta=f["dias_alerta"],
            cotizaciones=f["cotizaciones"],
        ),
        documento_archivo_id=f["documento_archivo_id"],
        terminado_en=f["terminado_en"],
    )


class RepositorioContratosPostgres(RepositorioBase):
    async def listar(self, conjunto_id: UUID) -> Sequence[Contrato]:
        filas = await self._todos(
            f"{_CONSULTA_CONTRATOS} WHERE c.conjunto_id = %s "
            "ORDER BY c.terminado_en IS NOT NULL, c.fin",
            (conjunto_id,),
        )
        return [_contrato(f) for f in filas]

    async def por_id(self, conjunto_id: UUID, contrato_id: UUID) -> Contrato | None:
        fila = await self._uno(
            f"{_CONSULTA_CONTRATOS} WHERE c.conjunto_id = %s AND c.id = %s",
            (conjunto_id, contrato_id),
        )
        return _contrato(fila) if fila else None

    async def crear(
        self, conjunto_id: UUID, datos: DatosContrato, documento_archivo_id: UUID
    ) -> Contrato:
        fila = await self._uno_obligatorio(
            """
            INSERT INTO contratos_proveedor (conjunto_id, proveedor_id, objeto, valor_mensual,
                inicio, fin, renovacion_automatica, documento_archivo_id, dias_alerta,
                cotizaciones)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id
            """,
            (
                conjunto_id,
                datos.proveedor_id,
                datos.objeto,
                datos.valor_mensual,
                datos.inicio,
                datos.fin,
                datos.renovacion_automatica,
                documento_archivo_id,
                datos.dias_alerta,
                datos.cotizaciones,
            ),
        )
        contrato = await self.por_id(conjunto_id, fila["id"])
        if contrato is None:
            raise LookupError("No se encontró el contrato recién creado")
        return contrato

    async def terminar(self, conjunto_id: UUID, contrato_id: UUID, cuando: datetime) -> None:
        await self._ejecutar(
            "UPDATE contratos_proveedor SET terminado_en = %s "
            "WHERE conjunto_id = %s AND id = %s AND terminado_en IS NULL",
            (cuando, conjunto_id, contrato_id),
        )

    async def por_alertar(self, hoy: date) -> Sequence[Contrato]:
        filas = await self._todos(
            f"""{_CONSULTA_CONTRATOS}
             WHERE c.terminado_en IS NULL AND c.alerta_enviada_en IS NULL
               AND c.fin - c.dias_alerta <= %s
             ORDER BY c.fin LIMIT 1000
            """,
            (hoy,),
        )
        return [_contrato(f) for f in filas]

    async def marcar_alerta(self, conjunto_id: UUID, contrato_id: UUID, cuando: datetime) -> None:
        await self._ejecutar(
            "UPDATE contratos_proveedor SET alerta_enviada_en = %s "
            "WHERE conjunto_id = %s AND id = %s",
            (cuando, conjunto_id, contrato_id),
        )


def _poliza(f: Fila) -> Poliza:
    return Poliza(
        id=f["id"],
        conjunto_id=f["conjunto_id"],
        datos=DatosPoliza(
            tipo=TipoPoliza(f["tipo"]),
            aseguradora=f["aseguradora"],
            numero=f["numero"],
            valor_asegurado=int(f["valor_asegurado"]),
            inicio=f["inicio"],
            vence=f["vence"],
            reemplaza_a_id=f["reemplaza_a_id"],
        ),
        documento_archivo_id=f["documento_archivo_id"],
        ultima_alerta_dias=f["ultima_alerta_dias"],
        reemplazada_por_id=f["reemplazada_por_id"],
    )


# Una póliza está renovada cuando otra la reemplaza (``reemplaza_a_id``): la misma regla para
# el tablero, la lista y las alertas.
_CONSULTA_POLIZAS = """
    SELECT p.*, r.id AS reemplazada_por_id
      FROM polizas p
      LEFT JOIN polizas r ON r.reemplaza_a_id = p.id AND r.conjunto_id = p.conjunto_id
"""


class RepositorioPolizasPostgres(RepositorioBase):
    async def listar(self, conjunto_id: UUID) -> Sequence[Poliza]:
        filas = await self._todos(
            f"{_CONSULTA_POLIZAS} WHERE p.conjunto_id = %s ORDER BY p.vence DESC, p.inicio DESC",
            (conjunto_id,),
        )
        return [_poliza(f) for f in filas]

    async def por_id(
        self, conjunto_id: UUID, poliza_id: UUID, *, bloquear: bool = False
    ) -> Poliza | None:
        bloqueo = " FOR UPDATE OF p" if bloquear else ""
        fila = await self._uno(
            f"{_CONSULTA_POLIZAS} WHERE p.conjunto_id = %s AND p.id = %s{bloqueo}",
            (conjunto_id, poliza_id),
        )
        return _poliza(fila) if fila else None

    async def crear(
        self, conjunto_id: UUID, datos: DatosPoliza, documento_archivo_id: UUID
    ) -> Poliza:
        fila = await self._uno_obligatorio(
            """
            INSERT INTO polizas (conjunto_id, tipo, aseguradora, numero, valor_asegurado,
                inicio, vence, documento_archivo_id, reemplaza_a_id)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id
            """,
            (
                conjunto_id,
                str(datos.tipo),
                datos.aseguradora,
                datos.numero,
                datos.valor_asegurado,
                datos.inicio,
                datos.vence,
                documento_archivo_id,
                datos.reemplaza_a_id,
            ),
        )
        poliza = await self.por_id(conjunto_id, fila["id"])
        if poliza is None:
            raise LookupError("No se encontró la póliza recién registrada")
        return poliza

    async def vigentes_o_recientes(self, hoy: date) -> Sequence[Poliza]:
        # Una póliza renovada (otra la reemplaza) ya no genera avisos.
        filas = await self._todos(
            f"""{_CONSULTA_POLIZAS}
             WHERE p.vence <= %s + 60
               AND (p.ultima_alerta_dias IS NULL OR p.ultima_alerta_dias > 0)
               AND r.id IS NULL
             ORDER BY p.vence LIMIT 1000
            """,
            (hoy,),
        )
        return [_poliza(f) for f in filas]

    async def marcar_alerta(self, conjunto_id: UUID, poliza_id: UUID, dias: int) -> None:
        await self._ejecutar(
            "UPDATE polizas SET ultima_alerta_dias = %s WHERE conjunto_id = %s AND id = %s",
            (dias, conjunto_id, poliza_id),
        )


def _activo(f: Fila) -> ActivoMantenimiento:
    return ActivoMantenimiento(
        id=f["id"],
        conjunto_id=f["conjunto_id"],
        datos=DatosActivo(
            nombre=f["nombre"],
            tipo=f["tipo"],
            ubicacion=f["ubicacion"],
            requiere_certificacion=f["requiere_certificacion"],
            activo=f["activo"],
        ),
    )


_CONSULTA_PLANES = """
    SELECT pl.*, a.nombre AS activo_nombre, pr.nombre AS proveedor_nombre
      FROM planes_mantenimiento pl
      JOIN activos_mantenimiento a ON a.id = pl.activo_id
      LEFT JOIN proveedores pr ON pr.id = pl.proveedor_id
"""


def _plan(f: Fila) -> PlanMantenimiento:
    return PlanMantenimiento(
        id=f["id"],
        conjunto_id=f["conjunto_id"],
        activo_nombre=f["activo_nombre"],
        proveedor_nombre=f["proveedor_nombre"],
        datos=DatosPlan(
            activo_id=f["activo_id"],
            actividad=f["actividad"],
            frecuencia_dias=f["frecuencia_dias"],
            proveedor_id=f["proveedor_id"],
            proxima_fecha=f["proxima_fecha"],
            dias_alerta=f["dias_alerta"],
            activo=f["activo"],
        ),
        alerta_admin_para=f["alerta_admin_para"],
        alerta_consejo_para=f["alerta_consejo_para"],
    )


def _valores_plan(d: DatosPlan) -> tuple[object, ...]:
    return (
        d.activo_id,
        d.actividad,
        d.frecuencia_dias,
        d.proveedor_id,
        d.proxima_fecha,
        d.dias_alerta,
        d.activo,
    )


class RepositorioMantenimientoPostgres(RepositorioBase):
    async def activos(self, conjunto_id: UUID) -> Sequence[ActivoMantenimiento]:
        filas = await self._todos(
            "SELECT * FROM activos_mantenimiento WHERE conjunto_id = %s "
            "ORDER BY activo DESC, nombre",
            (conjunto_id,),
        )
        return [_activo(f) for f in filas]

    async def activo(self, conjunto_id: UUID, activo_id: UUID) -> ActivoMantenimiento | None:
        fila = await self._uno(
            "SELECT * FROM activos_mantenimiento WHERE conjunto_id = %s AND id = %s",
            (conjunto_id, activo_id),
        )
        return _activo(fila) if fila else None

    async def crear_activo(self, conjunto_id: UUID, datos: DatosActivo) -> ActivoMantenimiento:
        fila = await self._uno_obligatorio(
            """
            INSERT INTO activos_mantenimiento (conjunto_id, nombre, tipo, ubicacion,
                requiere_certificacion, activo)
            VALUES (%s, %s, %s, %s, %s, %s) RETURNING *
            """,
            (
                conjunto_id,
                datos.nombre,
                datos.tipo,
                datos.ubicacion,
                datos.requiere_certificacion,
                datos.activo,
            ),
        )
        return _activo(fila)

    async def actualizar_activo(
        self, conjunto_id: UUID, activo_id: UUID, datos: DatosActivo
    ) -> None:
        await self._ejecutar(
            """
            UPDATE activos_mantenimiento SET nombre = %s, tipo = %s, ubicacion = %s,
                   requiere_certificacion = %s, activo = %s
             WHERE conjunto_id = %s AND id = %s
            """,
            (
                datos.nombre,
                datos.tipo,
                datos.ubicacion,
                datos.requiere_certificacion,
                datos.activo,
                conjunto_id,
                activo_id,
            ),
        )

    async def planes(self, conjunto_id: UUID) -> Sequence[PlanMantenimiento]:
        filas = await self._todos(
            f"{_CONSULTA_PLANES} WHERE pl.conjunto_id = %s "
            "ORDER BY pl.activo DESC, pl.proxima_fecha",
            (conjunto_id,),
        )
        return [_plan(f) for f in filas]

    async def plan(
        self, conjunto_id: UUID, plan_id: UUID, *, bloquear: bool = False
    ) -> PlanMantenimiento | None:
        bloqueo = " FOR UPDATE OF pl" if bloquear else ""
        fila = await self._uno(
            f"{_CONSULTA_PLANES} WHERE pl.conjunto_id = %s AND pl.id = %s{bloqueo}",
            (conjunto_id, plan_id),
        )
        return _plan(fila) if fila else None

    async def crear_plan(self, conjunto_id: UUID, datos: DatosPlan) -> PlanMantenimiento:
        fila = await self._uno_obligatorio(
            """
            INSERT INTO planes_mantenimiento (conjunto_id, activo_id, actividad,
                frecuencia_dias, proveedor_id, proxima_fecha, dias_alerta, activo)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s) RETURNING id
            """,
            (conjunto_id, *_valores_plan(datos)),
        )
        plan = await self.plan(conjunto_id, fila["id"])
        if plan is None:
            raise LookupError("No se encontró el plan recién creado")
        return plan

    async def actualizar_plan(self, conjunto_id: UUID, plan_id: UUID, datos: DatosPlan) -> None:
        await self._ejecutar(
            """
            UPDATE planes_mantenimiento SET activo_id = %s, actividad = %s,
                   frecuencia_dias = %s, proveedor_id = %s, proxima_fecha = %s,
                   dias_alerta = %s, activo = %s
             WHERE conjunto_id = %s AND id = %s
            """,
            (*_valores_plan(datos), conjunto_id, plan_id),
        )

    async def registrar_ejecucion(self, nueva: NuevaEjecucion) -> Ejecucion:
        fila = await self._uno_obligatorio(
            """
            INSERT INTO ejecuciones_mantenimiento (conjunto_id, plan_id, fecha, proveedor_id,
                observaciones, soporte_archivo_id, certificado_archivo_id, certificado_vence,
                registrado_por_id, registrado_en)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id
            """,
            (
                nueva.conjunto_id,
                nueva.plan_id,
                nueva.fecha,
                nueva.proveedor_id,
                nueva.observaciones,
                nueva.soporte_archivo_id,
                nueva.certificado_archivo_id,
                nueva.certificado_vence,
                nueva.registrado_por_id,
                nueva.registrado_en,
            ),
        )
        filas = await self._consultar_ejecuciones(
            "e.conjunto_id = %s AND e.id = %s", nueva.conjunto_id, fila["id"]
        )
        return filas[0]

    async def ejecuciones(self, conjunto_id: UUID, plan_id: UUID) -> Sequence[Ejecucion]:
        return await self._consultar_ejecuciones(
            "e.conjunto_id = %s AND e.plan_id = %s", conjunto_id, plan_id
        )

    async def _consultar_ejecuciones(self, condicion: str, *parametros: object) -> list[Ejecucion]:
        filas = await self._todos(
            f"""
            SELECT e.*, pr.nombre AS proveedor_nombre, u.nombre_completo AS registrado_por_nombre
              FROM ejecuciones_mantenimiento e
              JOIN usuarios u ON u.id = e.registrado_por_id
              LEFT JOIN proveedores pr ON pr.id = e.proveedor_id
             WHERE {condicion}
             ORDER BY e.fecha DESC, e.registrado_en DESC LIMIT 200
            """,
            parametros,
        )
        return [
            Ejecucion(
                id=f["id"],
                plan_id=f["plan_id"],
                fecha=f["fecha"],
                proveedor_nombre=f["proveedor_nombre"],
                observaciones=f["observaciones"],
                soporte_archivo_id=f["soporte_archivo_id"],
                certificado_archivo_id=f["certificado_archivo_id"],
                certificado_vence=f["certificado_vence"],
                registrado_por_nombre=f["registrado_por_nombre"],
                registrado_en=f["registrado_en"],
            )
            for f in filas
        ]

    async def por_alertar(self, hoy: date) -> Sequence[PlanMantenimiento]:
        filas = await self._todos(
            f"""{_CONSULTA_PLANES}
             WHERE pl.activo AND (
                   (pl.proxima_fecha - pl.dias_alerta <= %s
                    AND pl.alerta_admin_para IS DISTINCT FROM pl.proxima_fecha)
                OR (pl.proxima_fecha < %s
                    AND pl.alerta_consejo_para IS DISTINCT FROM pl.proxima_fecha))
             ORDER BY pl.proxima_fecha LIMIT 1000
            """,
            (hoy, hoy),
        )
        return [_plan(f) for f in filas]

    async def marcar_alerta(
        self, conjunto_id: UUID, plan_id: UUID, admin_para: date | None, consejo_para: date | None
    ) -> None:
        await self._ejecutar(
            "UPDATE planes_mantenimiento SET alerta_admin_para = %s, alerta_consejo_para = %s "
            "WHERE conjunto_id = %s AND id = %s",
            (admin_para, consejo_para, conjunto_id, plan_id),
        )
