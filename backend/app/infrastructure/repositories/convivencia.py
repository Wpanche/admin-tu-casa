"""Repositorio PostgreSQL de convivencia: configuración, conductas, procesos de sanción,
expediente, votos del consejo y multas en firme."""

from collections.abc import Mapping, Sequence
from datetime import date, datetime
from uuid import UUID

from app.domain.comunidad import (
    Actuacion,
    CambioProceso,
    Conducta,
    ConfiguracionConvivencia,
    DatosConducta,
    MultaPendiente,
    NuevaActuacion,
    NuevoProceso,
    ProcesoSancion,
    VotoSancion,
)
from app.domain.enums import (
    EstadoSancion,
    OrganoDecisor,
    OrigenSancion,
    RondaSancion,
    TipoActuacion,
)
from app.infrastructure.repositories.base import ETIQUETA_UNIDAD, Fila, Filtros
from app.infrastructure.repositories.comunidad import RepositorioConConsecutivos


def _conducta(f: Fila) -> Conducta:
    return Conducta(
        id=f["id"],
        conjunto_id=f["conjunto_id"],
        datos=DatosConducta(
            nombre=f["nombre"],
            articulo=f["articulo"],
            organo_decisor=OrganoDecisor(f["organo_decisor"]),
            valor_multa=int(f["valor_multa"]),
            activa=f["activa"],
            dias_restriccion=f["dias_restriccion"],
        ),
    )


_CONSULTA_PROCESOS = f"""
    SELECT p.id, p.conjunto_id, p.anio, p.numero, p.unidad_id, {ETIQUETA_UNIDAD}, p.conducta_id,
           p.conducta, p.articulo, p.organo_decisor, p.hechos, p.origen, p.pqrs_id, p.estado,
           p.plazo_descargos, p.plazo_recurso, p.ronda, p.consejeros_requeridos, p.valor_multa,
           p.en_firme_en, p.cuenta_cobro_id, p.abierto_en, p.actualizado_en,
           p.dias_restriccion, p.restriccion_desde, p.restriccion_hasta, p.multa_conducta,
           p.dias_restriccion_conducta
      FROM procesos_sancion p
      JOIN unidades un ON un.id = p.unidad_id
"""


def _proceso(f: Fila) -> ProcesoSancion:
    return ProcesoSancion(
        id=f["id"],
        conjunto_id=f["conjunto_id"],
        anio=f["anio"],
        numero=f["numero"],
        unidad_id=f["unidad_id"],
        unidad_etiqueta=f["unidad_etiqueta"],
        conducta_id=f["conducta_id"],
        conducta=f["conducta"],
        articulo=f["articulo"],
        organo_decisor=OrganoDecisor(f["organo_decisor"]),
        hechos=f["hechos"],
        origen=OrigenSancion(f["origen"]),
        pqrs_id=f["pqrs_id"],
        estado=EstadoSancion(f["estado"]),
        plazo_descargos=f["plazo_descargos"],
        plazo_recurso=f["plazo_recurso"],
        ronda=RondaSancion(f["ronda"]) if f["ronda"] else None,
        consejeros_requeridos=tuple(f["consejeros_requeridos"]),
        valor_multa=int(f["valor_multa"]) if f["valor_multa"] is not None else None,
        en_firme_en=f["en_firme_en"],
        cuenta_cobro_id=f["cuenta_cobro_id"],
        abierto_en=f["abierto_en"],
        actualizado_en=f["actualizado_en"],
        dias_restriccion=f["dias_restriccion"],
        restriccion_desde=f["restriccion_desde"],
        restriccion_hasta=f["restriccion_hasta"],
        multa_conducta=int(f["multa_conducta"]),
        dias_restriccion_conducta=f["dias_restriccion_conducta"],
    )


def _actuacion(f: Fila) -> Actuacion:
    return Actuacion(
        id=f["id"],
        proceso_id=f["proceso_id"],
        tipo=TipoActuacion(f["tipo"]),
        autor_nombre=f["autor_nombre"],
        texto=f["texto"],
        adjunto_archivo_id=f["adjunto_archivo_id"],
        acta_documento_id=f["acta_documento_id"],
        fecha=f["fecha"],
    )


_CONSULTA_ACTUACIONES = """
    SELECT a.id, a.proceso_id, a.tipo, u.nombre_completo AS autor_nombre, a.texto,
           a.adjunto_archivo_id, a.acta_documento_id, a.fecha
      FROM actuaciones_sancion a
      LEFT JOIN usuarios u ON u.id = a.autor_id
"""


class RepositorioConvivenciaPostgres(RepositorioConConsecutivos):
    async def configuracion(self, conjunto_id: UUID) -> ConfiguracionConvivencia:
        fila = await self._uno_obligatorio(
            "SELECT conjunto_id, dias_descargos, dias_recurso FROM configuracion_convivencia "
            "WHERE conjunto_id = %s",
            (conjunto_id,),
        )
        return ConfiguracionConvivencia(
            conjunto_id=fila["conjunto_id"],
            dias_descargos=fila["dias_descargos"],
            dias_recurso=fila["dias_recurso"],
        )

    async def guardar_configuracion(self, configuracion: ConfiguracionConvivencia) -> None:
        await self._ejecutar(
            "UPDATE configuracion_convivencia SET dias_descargos = %s, dias_recurso = %s "
            "WHERE conjunto_id = %s",
            (configuracion.dias_descargos, configuracion.dias_recurso, configuracion.conjunto_id),
        )

    async def conductas(self, conjunto_id: UUID) -> Sequence[Conducta]:
        filas = await self._todos(
            "SELECT * FROM conductas_sancionables WHERE conjunto_id = %s "
            "ORDER BY activa DESC, creada_en, nombre",
            (conjunto_id,),
        )
        return [_conducta(f) for f in filas]

    async def conducta(self, conjunto_id: UUID, conducta_id: UUID) -> Conducta | None:
        fila = await self._uno(
            "SELECT * FROM conductas_sancionables WHERE conjunto_id = %s AND id = %s",
            (conjunto_id, conducta_id),
        )
        return _conducta(fila) if fila else None

    async def crear_conducta(self, conjunto_id: UUID, datos: DatosConducta) -> Conducta:
        fila = await self._uno_obligatorio(
            """
            INSERT INTO conductas_sancionables
                (conjunto_id, nombre, articulo, organo_decisor, valor_multa, activa,
                 dias_restriccion)
            VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING *
            """,
            (
                conjunto_id,
                datos.nombre,
                datos.articulo,
                str(datos.organo_decisor),
                datos.valor_multa,
                datos.activa,
                datos.dias_restriccion,
            ),
        )
        return _conducta(fila)

    async def actualizar_conducta(
        self, conjunto_id: UUID, conducta_id: UUID, datos: DatosConducta
    ) -> None:
        await self._ejecutar(
            "UPDATE conductas_sancionables SET nombre = %s, articulo = %s, organo_decisor = %s, "
            "valor_multa = %s, activa = %s, dias_restriccion = %s "
            "WHERE conjunto_id = %s AND id = %s",
            (
                datos.nombre,
                datos.articulo,
                str(datos.organo_decisor),
                datos.valor_multa,
                datos.activa,
                datos.dias_restriccion,
                conjunto_id,
                conducta_id,
            ),
        )

    async def crear_proceso(self, nuevo: NuevoProceso) -> ProcesoSancion:
        anio = nuevo.abierto_en.year
        numero = await self._siguiente_consecutivo(nuevo.conjunto_id, "CONVIVENCIA", anio)
        conducta = nuevo.conducta.datos
        fila = await self._uno_obligatorio(
            """
            INSERT INTO procesos_sancion (conjunto_id, anio, numero, unidad_id, conducta_id,
                conducta, articulo, organo_decisor, multa_conducta, dias_restriccion_conducta,
                hechos, origen, pqrs_id, estado, abierto_por_id, abierto_en, actualizado_en)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'ABIERTO', %s, %s, %s)
            RETURNING id
            """,
            (
                nuevo.conjunto_id,
                anio,
                numero,
                nuevo.unidad_id,
                nuevo.conducta.id,
                conducta.nombre,
                conducta.articulo,
                str(conducta.organo_decisor),
                conducta.valor_multa,
                conducta.dias_restriccion,
                nuevo.hechos,
                str(nuevo.origen),
                nuevo.pqrs_id,
                nuevo.abierto_por_id,
                nuevo.abierto_en,
                nuevo.abierto_en,
            ),
        )
        proceso = await self.proceso(nuevo.conjunto_id, fila["id"])
        if proceso is None:
            raise LookupError("No se encontró el proceso recién creado")
        return proceso

    async def proceso(
        self, conjunto_id: UUID, proceso_id: UUID, *, bloquear: bool = False
    ) -> ProcesoSancion | None:
        bloqueo = " FOR UPDATE OF p" if bloquear else ""
        fila = await self._uno(
            f"{_CONSULTA_PROCESOS} WHERE p.conjunto_id = %s AND p.id = %s{bloqueo}",
            (conjunto_id, proceso_id),
        )
        return _proceso(fila) if fila else None

    async def procesos(
        self,
        conjunto_id: UUID,
        historial: Mapping[UUID, date | None] | None = None,
        estados: frozenset[EstadoSancion] | None = None,
    ) -> Sequence[ProcesoSancion]:
        filtros = Filtros("p.conjunto_id = %s", conjunto_id)
        if historial is not None:
            filtros.historial("p.unidad_id", "p.abierto_en", historial)
        if estados is not None:
            filtros.y("p.estado = ANY(%s)", [str(e) for e in estados])
        filas = await self._todos(
            f"{_CONSULTA_PROCESOS} WHERE {filtros.sql} ORDER BY p.abierto_en DESC LIMIT 500",
            filtros.parametros,
        )
        return [_proceso(f) for f in filas]

    async def actualizar_proceso(
        self, conjunto_id: UUID, proceso_id: UUID, cambio: CambioProceso, cuando: datetime
    ) -> None:
        await self._ejecutar(
            """
            UPDATE procesos_sancion SET estado = %s, plazo_descargos = %s, plazo_recurso = %s,
                   ronda = %s, consejeros_requeridos = %s, valor_multa = %s, en_firme_en = %s,
                   dias_restriccion = %s, restriccion_desde = %s, restriccion_hasta = %s,
                   actualizado_en = %s
             WHERE conjunto_id = %s AND id = %s
            """,
            (
                str(cambio.estado),
                cambio.plazo_descargos,
                cambio.plazo_recurso,
                str(cambio.ronda) if cambio.ronda else None,
                list(cambio.consejeros_requeridos),
                cambio.valor_multa,
                cambio.en_firme_en,
                cambio.dias_restriccion,
                cambio.restriccion_desde,
                cambio.restriccion_hasta,
                cuando,
                conjunto_id,
                proceso_id,
            ),
        )

    async def agregar_actuacion(self, nueva: NuevaActuacion) -> Actuacion:
        fila = await self._uno_obligatorio(
            """
            INSERT INTO actuaciones_sancion (conjunto_id, proceso_id, tipo, autor_id, texto,
                adjunto_archivo_id, acta_documento_id, fecha)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s) RETURNING id
            """,
            (
                nueva.conjunto_id,
                nueva.proceso_id,
                str(nueva.tipo),
                nueva.autor_id,
                nueva.texto,
                nueva.adjunto_archivo_id,
                nueva.acta_documento_id,
                nueva.fecha,
            ),
        )
        actuacion = await self.actuacion(nueva.conjunto_id, nueva.proceso_id, fila["id"])
        if actuacion is None:
            raise LookupError("No se encontró la actuación recién creada")
        return actuacion

    async def actuacion(
        self, conjunto_id: UUID, proceso_id: UUID, actuacion_id: UUID
    ) -> Actuacion | None:
        fila = await self._uno(
            f"{_CONSULTA_ACTUACIONES} WHERE a.conjunto_id = %s AND a.proceso_id = %s AND a.id = %s",
            (conjunto_id, proceso_id, actuacion_id),
        )
        return _actuacion(fila) if fila else None

    async def actuaciones(self, conjunto_id: UUID, proceso_id: UUID) -> Sequence[Actuacion]:
        filas = await self._todos(
            f"{_CONSULTA_ACTUACIONES} WHERE a.conjunto_id = %s AND a.proceso_id = %s "
            "ORDER BY a.fecha, a.id",
            (conjunto_id, proceso_id),
        )
        return [_actuacion(f) for f in filas]

    async def votar(
        self,
        conjunto_id: UUID,
        proceso_id: UUID,
        ronda: RondaSancion,
        consejero_id: UUID,
        a_favor: bool,
        comentario: str | None,
        cuando: datetime,
    ) -> bool:
        filas = await self._ejecutar(
            """
            INSERT INTO votos_sancion (proceso_id, ronda, consejero_id, a_favor, comentario,
                votado_en)
            SELECT p.id, %s, %s, %s, %s, %s FROM procesos_sancion p
             WHERE p.conjunto_id = %s AND p.id = %s
            ON CONFLICT (proceso_id, ronda, consejero_id) DO NOTHING
            """,
            (str(ronda), consejero_id, a_favor, comentario, cuando, conjunto_id, proceso_id),
        )
        return filas == 1

    async def votos(
        self, conjunto_id: UUID, proceso_id: UUID, ronda: RondaSancion
    ) -> Sequence[VotoSancion]:
        filas = await self._todos(
            """
            SELECT v.proceso_id, v.ronda, v.consejero_id, u.nombre_completo AS consejero_nombre,
                   v.a_favor, v.comentario, v.votado_en
              FROM votos_sancion v
              JOIN procesos_sancion p ON p.id = v.proceso_id
              JOIN usuarios u ON u.id = v.consejero_id
             WHERE p.conjunto_id = %s AND v.proceso_id = %s AND v.ronda = %s
             ORDER BY v.votado_en
            """,
            (conjunto_id, proceso_id, str(ronda)),
        )
        return [
            VotoSancion(
                proceso_id=f["proceso_id"],
                ronda=RondaSancion(f["ronda"]),
                consejero_id=f["consejero_id"],
                consejero_nombre=f["consejero_nombre"],
                a_favor=f["a_favor"],
                comentario=f["comentario"],
                votado_en=f["votado_en"],
            )
            for f in filas
        ]

    async def por_firmar(self, hoy: date) -> Sequence[ProcesoSancion]:
        # Bloquea los procesos y salta los que otra transacción tiene tomados (por ejemplo,
        # un recurso que se está radicando): la tarea los toma en la siguiente corrida.
        filas = await self._todos(
            f"{_CONSULTA_PROCESOS} WHERE p.estado = 'SANCIONADO' AND p.plazo_recurso < %s "
            "ORDER BY p.plazo_recurso LIMIT 1000 FOR UPDATE OF p SKIP LOCKED",
            (hoy,),
        )
        return [_proceso(f) for f in filas]

    async def rondas_del_consejo_abiertas(self) -> Sequence[ProcesoSancion]:
        filas = await self._todos(
            f"{_CONSULTA_PROCESOS} WHERE p.organo_decisor = 'CONSEJO' AND p.ronda IS NOT NULL "
            "AND p.estado IN ('EN_DECISION', 'EN_RECURSO') ORDER BY p.actualizado_en LIMIT 1000",
        )
        return [_proceso(f) for f in filas]

    async def restricciones_vigentes(
        self, conjunto_id: UUID, unidad_ids: frozenset[UUID] | None, desde: date
    ) -> Sequence[ProcesoSancion]:
        filtros = Filtros("p.conjunto_id = %s", conjunto_id)
        filtros.y("p.restriccion_hasta >= %s", desde)
        if unidad_ids is not None:
            filtros.y("p.unidad_id = ANY(%s)", list(unidad_ids))
        filas = await self._todos(
            f"{_CONSULTA_PROCESOS} WHERE {filtros.sql} ORDER BY p.restriccion_desde, p.anio, "
            "p.numero LIMIT 500",
            filtros.parametros,
        )
        return [_proceso(f) for f in filas]

    async def multas_pendientes(self, conjunto_id: UUID) -> Sequence[MultaPendiente]:
        filas = await self._todos(
            """
            SELECT id, unidad_id, anio, numero, conducta, valor_multa FROM procesos_sancion
             WHERE conjunto_id = %s AND estado = 'EN_FIRME' AND valor_multa > 0
               AND cuenta_cobro_id IS NULL
             ORDER BY en_firme_en
            """,
            (conjunto_id,),
        )
        return [
            MultaPendiente(
                proceso_id=f["id"],
                unidad_id=f["unidad_id"],
                descripcion=(
                    f"Multa de convivencia CONV-{f['anio']}-{f['numero']:04d}: {f['conducta']}"
                )[:200],
                valor=int(f["valor_multa"]),
            )
            for f in filas
        ]

    async def incluir_multa(self, conjunto_id: UUID, proceso_id: UUID, cuenta_id: UUID) -> None:
        await self._ejecutar(
            "UPDATE procesos_sancion SET cuenta_cobro_id = %s WHERE conjunto_id = %s AND id = %s",
            (cuenta_id, conjunto_id, proceso_id),
        )

    async def liberar_multas(self, conjunto_id: UUID, cuenta_id: UUID) -> int:
        return await self._ejecutar(
            "UPDATE procesos_sancion SET cuenta_cobro_id = NULL "
            "WHERE conjunto_id = %s AND cuenta_cobro_id = %s",
            (conjunto_id, cuenta_id),
        )
