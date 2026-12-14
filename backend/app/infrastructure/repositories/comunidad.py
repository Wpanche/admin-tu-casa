"""Repositorios PostgreSQL de zonas comunes, reservas, comunicados y PQRS."""

from collections.abc import Mapping, Sequence
from datetime import date, datetime
from uuid import UUID

from psycopg.types.json import Jsonb

from app.domain.comunidad import (
    Comunicado,
    ConfiguracionZonas,
    DatosComunicado,
    DatosZona,
    DevolucionReserva,
    MensajePqrs,
    NuevaDevolucion,
    NuevaPqrs,
    NuevaReserva,
    PagoDevolucion,
    Pqrs,
    Reserva,
    ResumenPqrs,
    TramoDevolucion,
    ZonaComun,
    fecha_fin,
)
from app.domain.enums import (
    CategoriaComunicado,
    EstadoDevolucion,
    EstadoPqrs,
    EstadoReserva,
    MedioPagoEgreso,
    TipoPqrs,
)
from app.domain.reservas_externas import ESTADOS_VIVOS
from app.infrastructure.repositories.base import ETIQUETA_UNIDAD, Fila, Filtros, RepositorioBase

_ESTADOS_ACTIVOS = [
    str(EstadoReserva.PENDIENTE_PAGO),
    str(EstadoReserva.APROBADA),
    str(EstadoReserva.CONFIRMADA),
]


class RepositorioConConsecutivos(RepositorioBase):
    async def _siguiente_consecutivo(self, conjunto_id: UUID, tipo: str, anio: int) -> int:
        """Número siguiente sin colisiones bajo concurrencia (bloquea la fila del contador)."""
        fila = await self._uno_obligatorio(
            """
            INSERT INTO consecutivos (conjunto_id, tipo, anio, ultimo) VALUES (%s, %s, %s, 1)
            ON CONFLICT (conjunto_id, tipo, anio) DO UPDATE SET ultimo = consecutivos.ultimo + 1
            RETURNING ultimo
            """,
            (conjunto_id, tipo, anio),
        )
        return int(fila["ultimo"])


# -- zonas comunes ---------------------------------------------------------------------------

_CAMPOS_ZONA = """
    id, conjunto_id, nombre, descripcion, capacidad, valor_alquiler, requiere_aprobacion,
    bloquear_si_en_mora, horario_apertura, horario_cierre, max_horas, anticipacion_dias, activa,
    esencial, externos, valor_externos
"""


def _zona(f: Fila) -> ZonaComun:
    return ZonaComun(
        id=f["id"],
        conjunto_id=f["conjunto_id"],
        datos=DatosZona(
            nombre=f["nombre"],
            descripcion=f["descripcion"],
            capacidad=f["capacidad"],
            valor_alquiler=int(f["valor_alquiler"]),
            requiere_aprobacion=f["requiere_aprobacion"],
            bloquear_si_en_mora=f["bloquear_si_en_mora"],
            horario_apertura=f["horario_apertura"],
            horario_cierre=f["horario_cierre"],
            max_horas=f["max_horas"],
            anticipacion_dias=f["anticipacion_dias"],
            activa=f["activa"],
            esencial=f["esencial"],
            externos=f["externos"],
            valor_externos=int(f["valor_externos"]),
        ),
    )


def _valores_zona(d: DatosZona) -> tuple[object, ...]:
    return (
        d.nombre,
        d.descripcion,
        d.capacidad,
        d.valor_alquiler,
        d.requiere_aprobacion,
        d.bloquear_si_en_mora,
        d.horario_apertura,
        d.horario_cierre,
        d.max_horas,
        d.anticipacion_dias,
        d.activa,
        d.esencial,
        d.externos,
        d.valor_externos,
    )


class RepositorioZonasPostgres(RepositorioBase):
    async def listar(self, conjunto_id: UUID, solo_activas: bool) -> Sequence[ZonaComun]:
        filtro = " AND activa" if solo_activas else ""
        filas = await self._todos(
            f"SELECT {_CAMPOS_ZONA} FROM zonas_comunes WHERE conjunto_id = %s{filtro} "
            "ORDER BY activa DESC, nombre",
            (conjunto_id,),
        )
        return [_zona(f) for f in filas]

    async def por_id(
        self, conjunto_id: UUID, zona_id: UUID, *, bloquear: bool = False
    ) -> ZonaComun | None:
        bloqueo = " FOR UPDATE" if bloquear else ""
        fila = await self._uno(
            f"SELECT {_CAMPOS_ZONA} FROM zonas_comunes WHERE conjunto_id = %s AND id = %s{bloqueo}",
            (conjunto_id, zona_id),
        )
        return _zona(fila) if fila else None

    async def crear(self, conjunto_id: UUID, datos: DatosZona) -> ZonaComun:
        fila = await self._uno_obligatorio(
            f"""
            INSERT INTO zonas_comunes (conjunto_id, nombre, descripcion, capacidad, valor_alquiler,
                requiere_aprobacion, bloquear_si_en_mora, horario_apertura, horario_cierre,
                max_horas, anticipacion_dias, activa, esencial, externos, valor_externos)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING {_CAMPOS_ZONA}
            """,
            (conjunto_id, *_valores_zona(datos)),
        )
        return _zona(fila)

    async def configuracion(self, conjunto_id: UUID) -> ConfiguracionZonas:
        fila = await self._uno_obligatorio(
            "SELECT conjunto_id, horas_vencimiento_pendiente, max_reservas_activas, "
            "horas_pago_externo FROM configuracion_zonas WHERE conjunto_id = %s",
            (conjunto_id,),
        )
        tramos = await self._todos(
            "SELECT horas_minimas, porcentaje FROM tramos_devolucion_reserva "
            "WHERE conjunto_id = %s ORDER BY horas_minimas",
            (conjunto_id,),
        )
        return ConfiguracionZonas(
            conjunto_id=fila["conjunto_id"],
            horas_vencimiento_pendiente=fila["horas_vencimiento_pendiente"],
            max_reservas_activas=fila["max_reservas_activas"],
            horas_pago_externo=fila["horas_pago_externo"],
            tramos_devolucion=tuple(
                TramoDevolucion(t["horas_minimas"], t["porcentaje"]) for t in tramos
            ),
        )

    async def guardar_configuracion(self, configuracion: ConfiguracionZonas) -> None:
        conjunto_id = configuracion.conjunto_id
        await self._ejecutar(
            "UPDATE configuracion_zonas SET horas_vencimiento_pendiente = %s, "
            "max_reservas_activas = %s, horas_pago_externo = %s WHERE conjunto_id = %s",
            (
                configuracion.horas_vencimiento_pendiente,
                configuracion.max_reservas_activas,
                configuracion.horas_pago_externo,
                conjunto_id,
            ),
        )
        # La política se reemplaza completa (la validó la sección antes de guardarla).
        await self._ejecutar(
            "DELETE FROM tramos_devolucion_reserva WHERE conjunto_id = %s", (conjunto_id,)
        )
        for tramo in sorted(configuracion.tramos_devolucion):
            await self._ejecutar(
                "INSERT INTO tramos_devolucion_reserva (conjunto_id, horas_minimas, porcentaje) "
                "VALUES (%s, %s, %s)",
                (conjunto_id, tramo.horas_minimas, tramo.porcentaje),
            )

    async def actualizar(self, conjunto_id: UUID, zona_id: UUID, datos: DatosZona) -> None:
        await self._ejecutar(
            """
            UPDATE zonas_comunes SET nombre = %s, descripcion = %s, capacidad = %s,
                   valor_alquiler = %s, requiere_aprobacion = %s, bloquear_si_en_mora = %s,
                   horario_apertura = %s, horario_cierre = %s, max_horas = %s,
                   anticipacion_dias = %s, activa = %s, esencial = %s, externos = %s,
                   valor_externos = %s
             WHERE conjunto_id = %s AND id = %s
            """,
            (*_valores_zona(datos), conjunto_id, zona_id),
        )


# -- reservas ---------------------------------------------------------------------------------

_CONSULTA_RESERVAS = f"""
    SELECT r.id, r.conjunto_id, r.zona_comun_id, z.nombre AS zona_nombre, r.unidad_id,
           {ETIQUETA_UNIDAD}, r.solicitante_id, u.nombre_completo AS solicitante_nombre,
           r.fecha_reserva, r.hora_inicio, r.hora_fin, r.asistentes, r.observaciones, r.valor,
           r.estado, r.motivo, r.creada_en, r.pagada_en, r.pago_reportado_en,
           r.pago_referencia, r.pago_comprobante_id, r.pago_devuelto_motivo, r.aprobada_en,
           d.id AS d_id, d.valor_pagado AS d_valor_pagado, d.porcentaje AS d_porcentaje,
           d.valor AS d_valor, d.estado AS d_estado, d.motivo AS d_motivo,
           d.calculo AS d_calculo, d.creada_en AS d_creada_en, d.medio AS d_medio,
           d.fecha_pago AS d_fecha_pago, d.referencia AS d_referencia,
           d.soporte_archivo_id AS d_soporte_archivo_id, d.pagada_en AS d_pagada_en,
           dp.nombre_completo AS d_pagada_por_nombre, d.migrada AS d_migrada
      FROM reservas_zona r
      JOIN zonas_comunes z ON z.id = r.zona_comun_id
      JOIN unidades un ON un.id = r.unidad_id
      JOIN usuarios u ON u.id = r.solicitante_id
      LEFT JOIN devoluciones_reserva d ON d.reserva_id = r.id AND d.conjunto_id = r.conjunto_id
      LEFT JOIN usuarios dp ON dp.id = d.pagada_por_id
"""


def _devolucion(f: Fila) -> DevolucionReserva | None:
    if f["d_id"] is None:
        return None
    return DevolucionReserva(
        id=f["d_id"],
        reserva_id=f["id"],
        valor_pagado=int(f["d_valor_pagado"]),
        porcentaje=f["d_porcentaje"],
        valor=int(f["d_valor"]),
        estado=EstadoDevolucion(f["d_estado"]),
        motivo=f["d_motivo"],
        calculo=f["d_calculo"],
        creada_en=f["d_creada_en"],
        medio=MedioPagoEgreso(f["d_medio"]) if f["d_medio"] else None,
        fecha_pago=f["d_fecha_pago"],
        referencia=f["d_referencia"],
        soporte_archivo_id=f["d_soporte_archivo_id"],
        pagada_en=f["d_pagada_en"],
        pagada_por_nombre=f["d_pagada_por_nombre"],
        migrada=f["d_migrada"],
    )


def _reserva(f: Fila) -> Reserva:
    return Reserva(
        id=f["id"],
        conjunto_id=f["conjunto_id"],
        zona_id=f["zona_comun_id"],
        zona_nombre=f["zona_nombre"],
        unidad_id=f["unidad_id"],
        unidad_etiqueta=f["unidad_etiqueta"],
        solicitante_id=f["solicitante_id"],
        solicitante_nombre=f["solicitante_nombre"],
        fecha=f["fecha_reserva"],
        hora_inicio=f["hora_inicio"],
        hora_fin=f["hora_fin"],
        asistentes=f["asistentes"],
        observaciones=f["observaciones"],
        valor=int(f["valor"]),
        estado=EstadoReserva(f["estado"]),
        motivo=f["motivo"],
        creada_en=f["creada_en"],
        pagada_en=f["pagada_en"],
        devolucion=_devolucion(f),
        pago_reportado_en=f["pago_reportado_en"],
        pago_referencia=f["pago_referencia"],
        pago_comprobante_id=f["pago_comprobante_id"],
        pago_devuelto_motivo=f["pago_devuelto_motivo"],
        aprobada_en=f["aprobada_en"],
    )


class RepositorioReservasPostgres(RepositorioBase):
    async def crear(self, nueva: NuevaReserva) -> Reserva:
        fila = await self._uno_obligatorio(
            """
            INSERT INTO reservas_zona (conjunto_id, zona_comun_id, unidad_id, solicitante_id,
                fecha_reserva, hora_inicio, hora_fin, asistentes, observaciones, valor, estado,
                acepto_reglamento, aprobada_en)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, true,
                    CASE WHEN %s = 'APROBADA' THEN now() END)
            RETURNING id
            """,
            (
                nueva.conjunto_id,
                nueva.zona_id,
                nueva.unidad_id,
                nueva.solicitante_id,
                nueva.fecha,
                nueva.hora_inicio,
                nueva.hora_fin,
                nueva.asistentes,
                nueva.observaciones,
                nueva.valor,
                str(nueva.estado),
                str(nueva.estado),
            ),
        )
        reserva = await self.por_id(nueva.conjunto_id, fila["id"])
        if reserva is None:
            raise LookupError("No se encontró la reserva recién creada")
        return reserva

    async def cruces(self, nueva: NuevaReserva) -> int:
        # También cuentan las reservas vivas de externos (README, 6.31), guardadas como
        # instantes: la sesión usa la zona horaria del conjunto para ``fecha + hora``. Una
        # reserva que pasa la medianoche cruza con las del día siguiente (``fin_franja``).
        inicio = datetime.combine(nueva.fecha, nueva.hora_inicio)
        fin = datetime.combine(
            fecha_fin(nueva.fecha, nueva.hora_inicio, nueva.hora_fin), nueva.hora_fin
        )
        fila = await self._uno_obligatorio(
            """
            SELECT (SELECT count(*) FROM reservas_zona
                     WHERE zona_comun_id = %s AND estado = ANY(%s)
                       AND fecha_reserva BETWEEN %s::date - 1 AND %s::date + 1
                       AND fecha_reserva + hora_inicio < %s
                       AND fin_franja(fecha_reserva, hora_inicio, hora_fin) > %s)
                 + (SELECT count(*) FROM reservas_externas
                     WHERE zona_comun_id = %s AND estado = ANY(%s)
                       AND desde < %s::timestamp::timestamptz
                       AND hasta > %s::timestamp::timestamptz) AS total
            """,
            (
                nueva.zona_id,
                _ESTADOS_ACTIVOS,
                nueva.fecha,
                nueva.fecha,
                fin,
                inicio,
                nueva.zona_id,
                [str(e) for e in ESTADOS_VIVOS],
                fin,
                inicio,
            ),
        )
        return int(fila["total"])

    async def por_id(
        self, conjunto_id: UUID, reserva_id: UUID, *, bloquear: bool = False
    ) -> Reserva | None:
        bloqueo = " FOR UPDATE OF r" if bloquear else ""
        fila = await self._uno(
            f"{_CONSULTA_RESERVAS} WHERE r.conjunto_id = %s AND r.id = %s{bloqueo}",
            (conjunto_id, reserva_id),
        )
        return _reserva(fila) if fila else None

    async def listar(
        self,
        conjunto_id: UUID,
        desde: date,
        hasta: date,
        zona_id: UUID | None = None,
        unidad_ids: frozenset[UUID] | None = None,
        estados: frozenset[EstadoReserva] | None = None,
        historial: Mapping[UUID, date | None] | None = None,
    ) -> Sequence[Reserva]:
        filtros = Filtros("r.conjunto_id = %s", conjunto_id)
        filtros.y("r.fecha_reserva BETWEEN %s AND %s", desde, hasta)
        if zona_id is not None:
            filtros.y("r.zona_comun_id = %s", zona_id)
        if unidad_ids is not None:
            filtros.y("r.unidad_id = ANY(%s)", list(unidad_ids))
        if historial is not None:
            filtros.historial("r.unidad_id", "r.creada_en", historial)
        if estados is not None:
            filtros.y("r.estado = ANY(%s)", [str(e) for e in estados])
        filas = await self._todos(
            f"{_CONSULTA_RESERVAS} WHERE {filtros.sql} "
            "ORDER BY r.fecha_reserva, r.hora_inicio LIMIT 1000",
            filtros.parametros,
        )
        return [_reserva(f) for f in filas]

    async def cancelar_futuras_sin_pago(
        self,
        conjunto_id: UUID,
        unidad_id: UUID,
        solicitante_id: UUID,
        resuelta_por_id: UUID | None,
        motivo: str,
        cuando: datetime,
    ) -> Sequence[UUID]:
        # La franja es hora local: ``cuando`` se pasa a la zona horaria de la sesión, que es la
        # del conjunto.
        filas = await self._todos(
            """
            UPDATE reservas_zona
               SET estado = 'CANCELADA', resuelta_por_id = %s, motivo = %s, actualizada_en = %s
             WHERE conjunto_id = %s AND unidad_id = %s AND solicitante_id = %s
               AND estado IN ('PENDIENTE_PAGO', 'APROBADA', 'CONFIRMADA')
               AND pagada_en IS NULL AND pago_reportado_en IS NULL
               AND fecha_reserva + hora_inicio > %s::timestamptz::timestamp
            RETURNING id
            """,
            (resuelta_por_id, motivo, cuando, conjunto_id, unidad_id, solicitante_id, cuando),
        )
        return [f["id"] for f in filas]

    async def resolver(
        self,
        conjunto_id: UUID,
        reserva_id: UUID,
        estado: EstadoReserva,
        resuelta_por_id: UUID | None,
        motivo: str | None,
        cuando: datetime,
        pagada_en: datetime | None = None,
        *,
        aprobada_en: datetime | None = None,
    ) -> None:
        await self._ejecutar(
            "UPDATE reservas_zona SET estado = %s, resuelta_por_id = %s, motivo = %s, "
            "actualizada_en = %s, pagada_en = COALESCE(%s, pagada_en), "
            "aprobada_en = COALESCE(%s, aprobada_en) "
            "WHERE conjunto_id = %s AND id = %s",
            (
                str(estado),
                resuelta_por_id,
                motivo,
                cuando,
                pagada_en,
                aprobada_en,
                conjunto_id,
                reserva_id,
            ),
        )

    async def registrar_devolucion(self, nueva: NuevaDevolucion) -> None:
        calculo = nueva.calculo
        await self._ejecutar(
            """
            INSERT INTO devoluciones_reserva (conjunto_id, reserva_id, valor_pagado, porcentaje,
                valor, estado, motivo, calculo, creada_por_id, creada_en)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                nueva.conjunto_id,
                nueva.reserva_id,
                calculo.valor_pagado,
                calculo.tramo.porcentaje,
                calculo.valor,
                str(calculo.estado),
                nueva.motivo,
                Jsonb(dict(nueva.detalle)),
                nueva.creada_por_id,
                nueva.creada_en,
            ),
        )

    async def reportar_pago(
        self,
        conjunto_id: UUID,
        reserva_id: UUID,
        referencia: str | None,
        comprobante_id: UUID,
        cuando: datetime,
    ) -> None:
        await self._ejecutar(
            "UPDATE reservas_zona SET pago_reportado_en = %s, pago_referencia = %s, "
            "pago_comprobante_id = %s, pago_devuelto_motivo = NULL, actualizada_en = %s "
            "WHERE conjunto_id = %s AND id = %s",
            (cuando, referencia, comprobante_id, cuando, conjunto_id, reserva_id),
        )

    async def devolver_pago(self, conjunto_id: UUID, reserva_id: UUID, motivo: str) -> None:
        # El comprobante queda en ``archivos`` (soporte contable); la reserva ya no lo señala.
        await self._ejecutar(
            "UPDATE reservas_zona SET pago_reportado_en = NULL, pago_referencia = NULL, "
            "pago_comprobante_id = NULL, pago_devuelto_motivo = %s, actualizada_en = now() "
            "WHERE conjunto_id = %s AND id = %s",
            (motivo, conjunto_id, reserva_id),
        )

    async def pagar_devolucion(
        self, conjunto_id: UUID, reserva_id: UUID, pago: PagoDevolucion
    ) -> None:
        await self._ejecutar(
            """
            UPDATE devoluciones_reserva
               SET estado = 'PAGADA', medio = %s, fecha_pago = %s, referencia = %s,
                   soporte_archivo_id = %s, pagada_por_id = %s, pagada_en = %s
             WHERE conjunto_id = %s AND reserva_id = %s AND estado = 'PENDIENTE'
            """,
            (
                str(pago.medio),
                pago.fecha_pago,
                pago.referencia,
                pago.soporte_archivo_id,
                pago.pagada_por_id,
                pago.pagada_en,
                conjunto_id,
                reserva_id,
            ),
        )

    async def con_devolucion(
        self, conjunto_id: UUID, estado: EstadoDevolucion | None
    ) -> Sequence[Reserva]:
        filtros = Filtros("r.conjunto_id = %s", conjunto_id)
        filtros.y("d.id IS NOT NULL")
        if estado is not None:
            filtros.y("d.estado = %s", str(estado))
        filas = await self._todos(
            f"{_CONSULTA_RESERVAS} WHERE {filtros.sql} ORDER BY d.creada_en LIMIT 1000",
            filtros.parametros,
        )
        return [_reserva(f) for f in filas]

    async def activas_de_unidad(
        self, conjunto_id: UUID, zona_id: UUID, unidad_id: UUID, hoy: date
    ) -> int:
        fila = await self._uno_obligatorio(
            "SELECT count(*) AS total FROM reservas_zona "
            "WHERE conjunto_id = %s AND zona_comun_id = %s AND unidad_id = %s "
            "AND estado = ANY(%s) AND fecha_reserva >= %s",
            (conjunto_id, zona_id, unidad_id, _ESTADOS_ACTIVOS, hoy),
        )
        return int(fila["total"])

    async def pendientes_vencidas(self, ahora_local: datetime) -> Sequence[Reserva]:
        # Las que superaron las horas de espera del conjunto (para aprobar, desde la solicitud;
        # para pagar, desde la aprobación; si ya reportaron el pago, la espera es de la
        # administración) o cuya franja ya empezó. Las
        # bloquea (y salta las que otra transacción está resolviendo).
        filas = await self._todos(
            f"""{_CONSULTA_RESERVAS}
              JOIN configuracion_zonas cz ON cz.conjunto_id = r.conjunto_id
             WHERE r.estado IN ('PENDIENTE_PAGO', 'APROBADA')
               AND ((r.pago_reportado_en IS NULL
                     AND COALESCE(r.aprobada_en, r.creada_en)
                         + make_interval(hours => cz.horas_vencimiento_pendiente) <= %s)
                    OR r.fecha_reserva + r.hora_inicio <= %s)
             ORDER BY r.creada_en LIMIT 1000
             FOR UPDATE OF r SKIP LOCKED
            """,
            (ahora_local, ahora_local.replace(tzinfo=None)),
        )
        return [_reserva(f) for f in filas]

    async def del_dia(self, conjunto_id: UUID, fecha: date) -> int:
        fila = await self._uno_obligatorio(
            "SELECT count(*) AS total FROM reservas_zona "
            "WHERE conjunto_id = %s AND fecha_reserva = %s AND estado = 'CONFIRMADA'",
            (conjunto_id, fecha),
        )
        return int(fila["total"])

    async def pendientes(self, conjunto_id: UUID) -> int:
        fila = await self._uno_obligatorio(
            "SELECT count(*) AS total FROM reservas_zona "
            "WHERE conjunto_id = %s AND (estado = 'PENDIENTE_PAGO' "
            "OR (estado = 'APROBADA' AND pago_reportado_en IS NOT NULL)) "
            "AND fecha_reserva >= current_date",
            (conjunto_id,),
        )
        return int(fila["total"])


# -- comunicados ------------------------------------------------------------------------------

_CONSULTA_COMUNICADOS = """
    SELECT c.id, c.conjunto_id, u.nombre_completo AS autor_nombre, c.titulo, c.contenido,
           c.categoria, c.fijado, c.adjunto_archivo_id, a.nombre AS adjunto_nombre,
           c.publicado_en, c.editado_en
      FROM comunicados c
      JOIN usuarios u ON u.id = c.autor_id
      LEFT JOIN archivos a ON a.id = c.adjunto_archivo_id
"""


def _comunicado(f: Fila) -> Comunicado:
    return Comunicado(
        id=f["id"],
        conjunto_id=f["conjunto_id"],
        autor_nombre=f["autor_nombre"],
        datos=DatosComunicado(
            titulo=f["titulo"],
            contenido=f["contenido"],
            categoria=CategoriaComunicado(f["categoria"]),
            fijado=f["fijado"],
        ),
        adjunto_archivo_id=f["adjunto_archivo_id"],
        adjunto_nombre=f["adjunto_nombre"],
        publicado_en=f["publicado_en"],
        editado_en=f["editado_en"],
    )


class RepositorioComunicadosPostgres(RepositorioBase):
    async def crear(
        self,
        conjunto_id: UUID,
        autor_id: UUID,
        datos: DatosComunicado,
        adjunto_archivo_id: UUID | None,
        cuando: datetime,
    ) -> Comunicado:
        fila = await self._uno_obligatorio(
            """
            INSERT INTO comunicados (conjunto_id, autor_id, titulo, contenido, categoria, fijado,
                adjunto_archivo_id, publicado_en)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING id
            """,
            (
                conjunto_id,
                autor_id,
                datos.titulo,
                datos.contenido,
                str(datos.categoria),
                datos.fijado,
                adjunto_archivo_id,
                cuando,
            ),
        )
        comunicado = await self.por_id(conjunto_id, fila["id"])
        if comunicado is None:
            raise LookupError("No se encontró el comunicado recién creado")
        return comunicado

    async def actualizar(
        self, conjunto_id: UUID, comunicado_id: UUID, datos: DatosComunicado, cuando: datetime
    ) -> None:
        await self._ejecutar(
            "UPDATE comunicados SET titulo = %s, contenido = %s, categoria = %s, fijado = %s, "
            "editado_en = %s WHERE conjunto_id = %s AND id = %s AND retirado_en IS NULL",
            (
                datos.titulo,
                datos.contenido,
                str(datos.categoria),
                datos.fijado,
                cuando,
                conjunto_id,
                comunicado_id,
            ),
        )

    async def retirar(self, conjunto_id: UUID, comunicado_id: UUID, cuando: datetime) -> None:
        await self._ejecutar(
            "UPDATE comunicados SET retirado_en = %s "
            "WHERE conjunto_id = %s AND id = %s AND retirado_en IS NULL",
            (cuando, conjunto_id, comunicado_id),
        )

    async def por_id(self, conjunto_id: UUID, comunicado_id: UUID) -> Comunicado | None:
        fila = await self._uno(
            f"{_CONSULTA_COMUNICADOS} "
            "WHERE c.conjunto_id = %s AND c.id = %s AND c.retirado_en IS NULL",
            (conjunto_id, comunicado_id),
        )
        return _comunicado(fila) if fila else None

    async def listar(
        self, conjunto_id: UUID, categoria: CategoriaComunicado | None, limite: int
    ) -> Sequence[Comunicado]:
        filtros = Filtros("c.conjunto_id = %s AND c.retirado_en IS NULL", conjunto_id)
        if categoria is not None:
            filtros.y("c.categoria = %s", str(categoria))
        filas = await self._todos(
            f"{_CONSULTA_COMUNICADOS} WHERE {filtros.sql} "
            "ORDER BY c.fijado DESC, c.publicado_en DESC LIMIT %s",
            [*filtros.parametros, limite],
        )
        return [_comunicado(f) for f in filas]


# -- PQRS -------------------------------------------------------------------------------------

_CONSULTA_PQRS = f"""
    SELECT p.id, p.conjunto_id, p.unidad_id, {ETIQUETA_UNIDAD}, p.creado_por_id,
           u.nombre_completo AS creado_por_nombre, p.anio, p.numero, p.tipo, p.asunto,
           p.descripcion, p.evidencia_archivo_id, p.estado, p.creado_en, p.actualizado_en,
           p.resuelto_en, p.cerrado_en
      FROM pqrs p
      JOIN unidades un ON un.id = p.unidad_id
      JOIN usuarios u ON u.id = p.creado_por_id
"""


def _pqrs(f: Fila) -> Pqrs:
    return Pqrs(
        id=f["id"],
        conjunto_id=f["conjunto_id"],
        unidad_id=f["unidad_id"],
        unidad_etiqueta=f["unidad_etiqueta"],
        creado_por_id=f["creado_por_id"],
        creado_por_nombre=f["creado_por_nombre"],
        anio=f["anio"],
        numero=f["numero"],
        tipo=TipoPqrs(f["tipo"]),
        asunto=f["asunto"],
        descripcion=f["descripcion"],
        evidencia_archivo_id=f["evidencia_archivo_id"],
        estado=EstadoPqrs(f["estado"]),
        creado_en=f["creado_en"],
        actualizado_en=f["actualizado_en"],
        resuelto_en=f["resuelto_en"],
        cerrado_en=f["cerrado_en"],
    )


def _mensaje(f: Fila) -> MensajePqrs:
    return MensajePqrs(
        id=f["id"],
        pqrs_id=f["pqrs_id"],
        autor_id=f["autor_id"],
        autor_nombre=f["autor_nombre"],
        mensaje=f["mensaje"],
        adjunto_archivo_id=f["adjunto_archivo_id"],
        de_administracion=f["de_administracion"],
        es_respuesta_oficial=f["es_respuesta_oficial"],
        creado_en=f["creado_en"],
    )


class RepositorioPqrsPostgres(RepositorioConConsecutivos):
    async def crear(self, nueva: NuevaPqrs) -> Pqrs:
        anio = nueva.creado_en.year
        numero = await self._siguiente_consecutivo(nueva.conjunto_id, "PQRS", anio)
        fila = await self._uno_obligatorio(
            """
            INSERT INTO pqrs (conjunto_id, unidad_id, creado_por_id, anio, numero, tipo, asunto,
                descripcion, evidencia_archivo_id, estado, creado_en, actualizado_en)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, 'ABIERTO', %s, %s)
            RETURNING id
            """,
            (
                nueva.conjunto_id,
                nueva.unidad_id,
                nueva.creado_por_id,
                anio,
                numero,
                str(nueva.tipo),
                nueva.asunto,
                nueva.descripcion,
                nueva.evidencia_archivo_id,
                nueva.creado_en,
                nueva.creado_en,
            ),
        )
        pqrs = await self.por_id(nueva.conjunto_id, fila["id"])
        if pqrs is None:
            raise LookupError("No se encontró la PQRS recién creada")
        return pqrs

    async def por_id(
        self, conjunto_id: UUID, pqrs_id: UUID, *, bloquear: bool = False
    ) -> Pqrs | None:
        bloqueo = " FOR UPDATE OF p" if bloquear else ""
        fila = await self._uno(
            f"{_CONSULTA_PQRS} WHERE p.conjunto_id = %s AND p.id = %s{bloqueo}",
            (conjunto_id, pqrs_id),
        )
        return _pqrs(fila) if fila else None

    async def listar(
        self,
        conjunto_id: UUID,
        historial: Mapping[UUID, date | None] | None = None,
        estados: frozenset[EstadoPqrs] | None = None,
    ) -> Sequence[Pqrs]:
        filtros = Filtros("p.conjunto_id = %s", conjunto_id)
        if historial is not None:
            filtros.historial("p.unidad_id", "p.creado_en", historial)
        if estados is not None:
            filtros.y("p.estado = ANY(%s)", [str(e) for e in estados])
        filas = await self._todos(
            f"{_CONSULTA_PQRS} WHERE {filtros.sql} ORDER BY p.creado_en DESC LIMIT 500",
            filtros.parametros,
        )
        return [_pqrs(f) for f in filas]

    async def cambiar_estado(
        self, conjunto_id: UUID, pqrs_id: UUID, estado: EstadoPqrs, cuando: datetime
    ) -> None:
        await self._ejecutar(
            """
            UPDATE pqrs SET estado = %(estado)s, actualizado_en = %(cuando)s,
                   resuelto_en = CASE WHEN %(estado)s = 'RESUELTO' THEN %(cuando)s
                                      WHEN %(estado)s IN ('ABIERTO', 'EN_PROCESO') THEN NULL
                                      ELSE resuelto_en END,
                   cerrado_en = CASE WHEN %(estado)s = 'CERRADO' THEN %(cuando)s ELSE NULL END
             WHERE conjunto_id = %(conjunto)s AND id = %(id)s
            """,
            {"estado": str(estado), "cuando": cuando, "conjunto": conjunto_id, "id": pqrs_id},
        )

    async def agregar_mensaje(
        self,
        conjunto_id: UUID,
        pqrs_id: UUID,
        autor_id: UUID,
        mensaje: str,
        adjunto_archivo_id: UUID | None,
        de_administracion: bool,
        es_respuesta_oficial: bool,
        cuando: datetime,
    ) -> MensajePqrs:
        fila = await self._uno_obligatorio(
            """
            WITH nuevo AS (
                INSERT INTO pqrs_mensajes (conjunto_id, pqrs_id, autor_id, mensaje,
                    adjunto_archivo_id, de_administracion, es_respuesta_oficial, creado_en)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                RETURNING *
            )
            SELECT n.*, u.nombre_completo AS autor_nombre
              FROM nuevo n JOIN usuarios u ON u.id = n.autor_id
            """,
            (
                conjunto_id,
                pqrs_id,
                autor_id,
                mensaje,
                adjunto_archivo_id,
                de_administracion,
                es_respuesta_oficial,
                cuando,
            ),
        )
        return _mensaje(fila)

    async def mensajes(self, conjunto_id: UUID, pqrs_id: UUID) -> Sequence[MensajePqrs]:
        filas = await self._todos(
            """
            SELECT m.*, u.nombre_completo AS autor_nombre
              FROM pqrs_mensajes m JOIN usuarios u ON u.id = m.autor_id
             WHERE m.conjunto_id = %s AND m.pqrs_id = %s ORDER BY m.creado_en
            """,
            (conjunto_id, pqrs_id),
        )
        return [_mensaje(f) for f in filas]

    async def resumen(self, conjunto_id: UUID) -> ResumenPqrs:
        fila = await self._uno_obligatorio(
            """
            SELECT count(*) FILTER (WHERE estado = 'ABIERTO') AS abiertas,
                   count(*) FILTER (WHERE estado = 'EN_PROCESO') AS en_proceso,
                   count(*) FILTER (WHERE estado = 'RESUELTO') AS resueltas,
                   count(*) FILTER (WHERE estado = 'CERRADO') AS cerradas,
                   avg(extract(epoch FROM resuelto_en - creado_en) / 3600)
                       FILTER (WHERE resuelto_en IS NOT NULL) AS horas
              FROM pqrs WHERE conjunto_id = %s
            """,
            (conjunto_id,),
        )
        horas = fila["horas"]
        return ResumenPqrs(
            abiertas=int(fila["abiertas"]),
            en_proceso=int(fila["en_proceso"]),
            resueltas=int(fila["resueltas"]),
            cerradas=int(fila["cerradas"]),
            horas_promedio_respuesta=round(float(horas), 1) if horas is not None else None,
        )
