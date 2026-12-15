"""Repositorios de parqueaderos, recaudo y eventos en tiempo real (SQL explícito)."""

import json
from collections.abc import Sequence
from datetime import date, datetime
from uuid import UUID

from psycopg.types.json import Jsonb

from app.domain.enums import (
    CanalCuotas,
    CategoriaParqueadero,
    EstadoAvisoLlegada,
    EstadoCompromisoSorteo,
    EstadoPrestamo,
    MetodoCobroParqueadero,
    ModalidadParqueadero,
    ModoInicioCobro,
    ModoWompi,
    OrigenAsignacion,
    TipoLlaveBreB,
    TipoOcupacion,
    TipoVehiculo,
    UnidadCobro,
)
from app.domain.parqueaderos import (
    Asignacion,
    AvisoLlegada,
    CompromisoSorteo,
    ConfiguracionParqueaderos,
    ConfiguracionRecaudo,
    DatosCelda,
    DatosTarifa,
    NuevaAsignacion,
    NuevaOcupacion,
    NuevoCompromisoSorteo,
    Ocupacion,
    Parqueadero,
    Prestamo,
    Sorteo,
    TarifaVisitante,
    VehiculoSorteo,
)
from app.domain.puertos import EventoTiempoReal, ExcesoTiempo, UsoCelda, UsoPorHora
from app.infrastructure.repositories.base import ETIQUETA_UNIDAD, Fila, RepositorioBase

CANAL_EVENTOS = "tucasa_eventos"

# -- configuración y tarifas ------------------------------------------------------------

_COLUMNAS_CONFIGURACION = (
    "conjunto_id, modalidad, horas_max_visitante, permite_prestamo, "
    "minutos_vigencia_aviso_llegada, cobro_activo, modo_inicio_cobro, unidad_cobro, "
    "minutos_fraccion, metodos_permitidos, valor_dia_externo, max_dias_externo, "
    "cupo_sorteo_carro, cupo_sorteo_moto, cupo_sorteo_bicicleta, excluir_morosos_sorteo"
)


def _configuracion(fila: Fila) -> ConfiguracionParqueaderos:
    return ConfiguracionParqueaderos(
        conjunto_id=fila["conjunto_id"],
        modalidad=ModalidadParqueadero(fila["modalidad"]),
        horas_max_visitante=int(fila["horas_max_visitante"]),
        permite_prestamo=fila["permite_prestamo"],
        minutos_vigencia_aviso_llegada=int(fila["minutos_vigencia_aviso_llegada"]),
        cobro_activo=fila["cobro_activo"],
        modo_inicio_cobro=ModoInicioCobro(fila["modo_inicio_cobro"]),
        unidad_cobro=UnidadCobro(fila["unidad_cobro"]),
        minutos_fraccion=fila["minutos_fraccion"],
        metodos_permitidos=tuple(
            m for m in MetodoCobroParqueadero if m.value in fila["metodos_permitidos"]
        ),
        valor_dia_externo=int(fila["valor_dia_externo"]),
        max_dias_externo=int(fila["max_dias_externo"]),
        cupo_sorteo_carro=int(fila["cupo_sorteo_carro"]),
        cupo_sorteo_moto=int(fila["cupo_sorteo_moto"]),
        cupo_sorteo_bicicleta=int(fila["cupo_sorteo_bicicleta"]),
        excluir_morosos_sorteo=fila["excluir_morosos_sorteo"],
    )


def _tarifa(fila: Fila) -> TarifaVisitante:
    return TarifaVisitante(
        id=fila["id"],
        conjunto_id=fila["conjunto_id"],
        tipo_vehiculo=TipoVehiculo(fila["tipo_vehiculo"]),
        datos=DatosTarifa(
            activa=fila["activa"],
            minutos_gratis=int(fila["minutos_gratis"]),
            valor_hora=int(fila["valor_hora"]),
            tope_diario=fila["tope_diario"],
        ),
        vigente_desde=fila["vigente_desde"],
    )


_COLUMNAS_TARIFA = (
    "id, conjunto_id, tipo_vehiculo, activa, minutos_gratis, valor_hora, tope_diario, vigente_desde"
)


class RepositorioConfiguracionParqueaderosPostgres(RepositorioBase):
    async def obtener(self, conjunto_id: UUID) -> ConfiguracionParqueaderos:
        fila = await self._uno_obligatorio(
            f"SELECT {_COLUMNAS_CONFIGURACION} FROM configuracion_parqueaderos "
            "WHERE conjunto_id = %s",
            (conjunto_id,),
        )
        return _configuracion(fila)

    async def guardar(self, configuracion: ConfiguracionParqueaderos) -> None:
        await self._ejecutar(
            """
            UPDATE configuracion_parqueaderos
               SET modalidad = %s, horas_max_visitante = %s, permite_prestamo = %s,
                   minutos_vigencia_aviso_llegada = %s, cobro_activo = %s,
                   modo_inicio_cobro = %s, unidad_cobro = %s, minutos_fraccion = %s,
                   metodos_permitidos = %s::text[], valor_dia_externo = %s,
                   max_dias_externo = %s, cupo_sorteo_carro = %s, cupo_sorteo_moto = %s,
                   cupo_sorteo_bicicleta = %s, excluir_morosos_sorteo = %s
             WHERE conjunto_id = %s
            """,
            (
                str(configuracion.modalidad),
                configuracion.horas_max_visitante,
                configuracion.permite_prestamo,
                configuracion.minutos_vigencia_aviso_llegada,
                configuracion.cobro_activo,
                str(configuracion.modo_inicio_cobro),
                str(configuracion.unidad_cobro),
                configuracion.minutos_fraccion,
                [str(m) for m in configuracion.metodos_permitidos],
                configuracion.valor_dia_externo,
                configuracion.max_dias_externo,
                configuracion.cupo_sorteo_carro,
                configuracion.cupo_sorteo_moto,
                configuracion.cupo_sorteo_bicicleta,
                configuracion.excluir_morosos_sorteo,
                configuracion.conjunto_id,
            ),
        )

    async def tarifas_vigentes(
        self, conjunto_id: UUID, cuando: datetime
    ) -> dict[TipoVehiculo, TarifaVisitante]:
        filas = await self._todos(
            f"""
            SELECT DISTINCT ON (tipo_vehiculo) {_COLUMNAS_TARIFA}
              FROM tarifas_parqueadero_visitante
             WHERE conjunto_id = %s AND vigente_desde <= %s
             ORDER BY tipo_vehiculo, vigente_desde DESC
            """,
            (conjunto_id, cuando),
        )
        return {TipoVehiculo(f["tipo_vehiculo"]): _tarifa(f) for f in filas}

    async def registrar_tarifa(
        self,
        conjunto_id: UUID,
        tipo: TipoVehiculo,
        datos: DatosTarifa,
        vigente_desde: datetime,
        registrada_por_id: UUID,
    ) -> TarifaVisitante:
        fila = await self._uno_obligatorio(
            f"""
            INSERT INTO tarifas_parqueadero_visitante (conjunto_id, tipo_vehiculo, activa,
                minutos_gratis, valor_hora, tope_diario, vigente_desde, registrada_por_id)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING {_COLUMNAS_TARIFA}
            """,
            (
                conjunto_id,
                str(tipo),
                datos.activa,
                datos.minutos_gratis,
                datos.valor_hora,
                datos.tope_diario,
                vigente_desde,
                registrada_por_id,
            ),
        )
        return _tarifa(fila)


# -- celdas, asignaciones y sorteos -----------------------------------------------------

_CONSULTA_CELDAS = """
    SELECT p.id, p.conjunto_id, p.codigo, p.zona, p.tipo_vehiculo, p.categoria,
           p.unidad_privada_id, p.fuera_de_servicio, p.motivo_fuera_servicio, p.activo,
           p.reservable_externos,
           btrim(un.torre_bloque || ' ' || un.numero) AS unidad_privada_etiqueta
      FROM parqueaderos p
      LEFT JOIN unidades un ON un.id = p.unidad_privada_id
"""


def _celda(fila: Fila) -> Parqueadero:
    return Parqueadero(
        id=fila["id"],
        conjunto_id=fila["conjunto_id"],
        datos=DatosCelda(
            codigo=fila["codigo"],
            zona=fila["zona"],
            tipo_vehiculo=TipoVehiculo(fila["tipo_vehiculo"]),
            categoria=CategoriaParqueadero(fila["categoria"]),
            unidad_privada_id=fila["unidad_privada_id"],
            activo=fila["activo"],
            reservable_externos=fila["reservable_externos"],
        ),
        unidad_privada_etiqueta=fila["unidad_privada_etiqueta"],
        fuera_de_servicio=fila["fuera_de_servicio"],
        motivo_fuera_servicio=fila["motivo_fuera_servicio"],
    )


_CONSULTA_ASIGNACIONES = f"""
    SELECT a.id, a.conjunto_id, a.parqueadero_id, a.unidad_id, {ETIQUETA_UNIDAD},
           a.vehiculo_id, a.origen, a.sorteo_id, a.fecha_inicio, a.vigente_hasta, a.fecha_fin
      FROM asignaciones_parqueadero a
      JOIN unidades un ON un.id = a.unidad_id
"""


def _asignacion(fila: Fila) -> Asignacion:
    return Asignacion(
        id=fila["id"],
        conjunto_id=fila["conjunto_id"],
        parqueadero_id=fila["parqueadero_id"],
        unidad_id=fila["unidad_id"],
        unidad_etiqueta=fila["unidad_etiqueta"],
        vehiculo_id=fila["vehiculo_id"],
        origen=OrigenAsignacion(fila["origen"]),
        sorteo_id=fila["sorteo_id"],
        fecha_inicio=fila["fecha_inicio"],
        vigente_hasta=fila["vigente_hasta"],
        fecha_fin=fila["fecha_fin"],
    )


_COLUMNAS_SORTEO = (
    "id, conjunto_id, realizado_por_id, fecha, vigencia_hasta, algoritmo, semilla, "
    "participantes, celdas, resultado, anulado_en, anulado_por_id, motivo_anulacion, "
    "vehiculos, tipos_celdas"
)


def _vehiculos_sorteo(valor: object) -> tuple[VehiculoSorteo, ...] | None:
    if valor is None:
        return None
    return tuple(
        VehiculoSorteo(
            vehiculo_id=UUID(v["vehiculoId"]),
            unidad_id=UUID(v["unidadId"]),
            tipo=TipoVehiculo(v["tipo"]),
        )
        for v in valor  # type: ignore[attr-defined]
    )


def _tipos_celdas(valor: object) -> tuple[TipoVehiculo, ...] | None:
    return None if valor is None else tuple(TipoVehiculo(t) for t in valor)  # type: ignore[attr-defined]


def _json_vehiculos(vehiculos: Sequence[VehiculoSorteo] | None) -> Jsonb | None:
    if vehiculos is None:
        return None
    return Jsonb(
        [
            {"vehiculoId": str(v.vehiculo_id), "unidadId": str(v.unidad_id), "tipo": str(v.tipo)}
            for v in vehiculos
        ]
    )


def _json_tipos(tipos: Sequence[TipoVehiculo] | None) -> Jsonb | None:
    return None if tipos is None else Jsonb([str(t) for t in tipos])


def _sorteo(fila: Fila) -> Sorteo:
    return Sorteo(
        id=fila["id"],
        conjunto_id=fila["conjunto_id"],
        realizado_por_id=fila["realizado_por_id"],
        fecha=fila["fecha"],
        vigencia_hasta=fila["vigencia_hasta"],
        algoritmo=fila["algoritmo"],
        semilla=fila["semilla"],
        participantes=tuple(UUID(p) for p in fila["participantes"]),
        celdas=tuple(UUID(c) for c in fila["celdas"]),
        # En los sorteos por vehículo el ganador es el vehículo; en los de vivienda, la unidad.
        resultado=tuple(
            (UUID(r.get("vehiculoId") or r["unidadId"]), UUID(r["parqueaderoId"]))
            for r in fila["resultado"]
        ),
        anulado_en=fila["anulado_en"],
        anulado_por_id=fila["anulado_por_id"],
        motivo_anulacion=fila["motivo_anulacion"],
        vehiculos=_vehiculos_sorteo(fila["vehiculos"]),
        tipos_celdas=_tipos_celdas(fila["tipos_celdas"]),
    )


_COLUMNAS_COMPROMISO = (
    "id, conjunto_id, publicado_por_id, publicado_en, vigencia_hasta, hash, semilla, "
    "participantes, celdas, lista_canonica, estado, sorteo_id, ejecutado_en, anulado_en, "
    "anulado_por_id, motivo_anulacion, algoritmo, vehiculos, tipos_celdas"
)


def _compromiso(fila: Fila) -> CompromisoSorteo:
    return CompromisoSorteo(
        id=fila["id"],
        conjunto_id=fila["conjunto_id"],
        publicado_por_id=fila["publicado_por_id"],
        publicado_en=fila["publicado_en"],
        vigencia_hasta=fila["vigencia_hasta"],
        hash=fila["hash"],
        semilla=fila["semilla"],
        participantes=tuple(UUID(p) for p in fila["participantes"]),
        celdas=tuple(UUID(c) for c in fila["celdas"]),
        lista_canonica=fila["lista_canonica"],
        estado=EstadoCompromisoSorteo(fila["estado"]),
        sorteo_id=fila["sorteo_id"],
        ejecutado_en=fila["ejecutado_en"],
        anulado_en=fila["anulado_en"],
        anulado_por_id=fila["anulado_por_id"],
        motivo_anulacion=fila["motivo_anulacion"],
        algoritmo=fila["algoritmo"],
        vehiculos=_vehiculos_sorteo(fila["vehiculos"]),
        tipos_celdas=_tipos_celdas(fila["tipos_celdas"]),
    )


class RepositorioParqueaderosPostgres(RepositorioBase):
    async def listar(
        self, conjunto_id: UUID, *, solo_activos: bool = True
    ) -> Sequence[Parqueadero]:
        filtro = " AND p.activo" if solo_activos else ""
        filas = await self._todos(
            f"{_CONSULTA_CELDAS} WHERE p.conjunto_id = %s{filtro} ORDER BY p.codigo",
            (conjunto_id,),
        )
        return [_celda(f) for f in filas]

    async def por_id(
        self, conjunto_id: UUID, parqueadero_id: UUID, *, bloquear: bool = False
    ) -> Parqueadero | None:
        bloqueo = " FOR UPDATE OF p" if bloquear else ""
        fila = await self._uno(
            f"{_CONSULTA_CELDAS} WHERE p.conjunto_id = %s AND p.id = %s{bloqueo}",
            (conjunto_id, parqueadero_id),
        )
        return _celda(fila) if fila else None

    async def por_codigo(self, conjunto_id: UUID, codigo: str) -> Parqueadero | None:
        fila = await self._uno(
            f"{_CONSULTA_CELDAS} WHERE p.conjunto_id = %s AND p.codigo = %s",
            (conjunto_id, codigo),
        )
        return _celda(fila) if fila else None

    async def crear(self, conjunto_id: UUID, datos: DatosCelda) -> Parqueadero:
        fila = await self._uno_obligatorio(
            """
            INSERT INTO parqueaderos (conjunto_id, codigo, zona, tipo_vehiculo, categoria,
                unidad_privada_id, activo, reservable_externos)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING id
            """,
            (
                conjunto_id,
                datos.codigo,
                datos.zona,
                str(datos.tipo_vehiculo),
                str(datos.categoria),
                datos.unidad_privada_id,
                datos.activo,
                datos.reservable_externos,
            ),
        )
        celda = await self.por_id(conjunto_id, fila["id"])
        if celda is None:
            raise LookupError("No se encontró la celda recién creada")
        return celda

    async def actualizar(self, conjunto_id: UUID, parqueadero_id: UUID, datos: DatosCelda) -> None:
        await self._ejecutar(
            """
            UPDATE parqueaderos
               SET codigo = %s, zona = %s, tipo_vehiculo = %s, categoria = %s,
                   unidad_privada_id = %s, activo = %s, reservable_externos = %s
             WHERE conjunto_id = %s AND id = %s
            """,
            (
                datos.codigo,
                datos.zona,
                str(datos.tipo_vehiculo),
                str(datos.categoria),
                datos.unidad_privada_id,
                datos.activo,
                datos.reservable_externos,
                conjunto_id,
                parqueadero_id,
            ),
        )

    async def cambiar_servicio(
        self, conjunto_id: UUID, parqueadero_id: UUID, fuera: bool, motivo: str | None
    ) -> None:
        await self._ejecutar(
            "UPDATE parqueaderos SET fuera_de_servicio = %s, motivo_fuera_servicio = %s "
            "WHERE conjunto_id = %s AND id = %s",
            (fuera, motivo if fuera else None, conjunto_id, parqueadero_id),
        )

    async def asignaciones_vigentes(self, conjunto_id: UUID) -> Sequence[Asignacion]:
        filas = await self._todos(
            f"{_CONSULTA_ASIGNACIONES} WHERE a.conjunto_id = %s AND a.fecha_fin IS NULL",
            (conjunto_id,),
        )
        return [_asignacion(f) for f in filas]

    async def asignacion_vigente(
        self, conjunto_id: UUID, parqueadero_id: UUID
    ) -> Asignacion | None:
        fila = await self._uno(
            f"{_CONSULTA_ASIGNACIONES} WHERE a.conjunto_id = %s AND a.parqueadero_id = %s "
            "AND a.fecha_fin IS NULL",
            (conjunto_id, parqueadero_id),
        )
        return _asignacion(fila) if fila else None

    async def asignaciones_de_unidades(
        self, conjunto_id: UUID, unidad_ids: Sequence[UUID]
    ) -> Sequence[Asignacion]:
        filas = await self._todos(
            f"{_CONSULTA_ASIGNACIONES} WHERE a.conjunto_id = %s AND a.unidad_id = ANY(%s) "
            "AND a.fecha_fin IS NULL",
            (conjunto_id, list(unidad_ids)),
        )
        return [_asignacion(f) for f in filas]

    async def asignar(self, nueva: NuevaAsignacion) -> Asignacion:
        fila = await self._uno_obligatorio(
            """
            INSERT INTO asignaciones_parqueadero (conjunto_id, parqueadero_id, unidad_id,
                vehiculo_id, origen, sorteo_id, fecha_inicio, vigente_hasta, creada_por_id)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING id
            """,
            (
                nueva.conjunto_id,
                nueva.parqueadero_id,
                nueva.unidad_id,
                nueva.vehiculo_id,
                str(nueva.origen),
                nueva.sorteo_id,
                nueva.fecha_inicio,
                nueva.vigente_hasta,
                nueva.creada_por_id,
            ),
        )
        creada = await self._uno_obligatorio(
            f"{_CONSULTA_ASIGNACIONES} WHERE a.id = %s", (fila["id"],)
        )
        return _asignacion(creada)

    async def terminar_asignacion(
        self, conjunto_id: UUID, asignacion_id: UUID, cuando: datetime
    ) -> None:
        await self._ejecutar(
            "UPDATE asignaciones_parqueadero SET fecha_fin = greatest(%s, fecha_inicio) "
            "WHERE conjunto_id = %s AND id = %s AND fecha_fin IS NULL",
            (cuando, conjunto_id, asignacion_id),
        )

    async def asignaciones_de_vehiculos(
        self, conjunto_id: UUID, vehiculo_ids: Sequence[UUID]
    ) -> Sequence[Asignacion]:
        filas = await self._todos(
            f"{_CONSULTA_ASIGNACIONES} WHERE a.conjunto_id = %s AND a.vehiculo_id = ANY(%s) "
            "AND a.fecha_fin IS NULL",
            (conjunto_id, list(vehiculo_ids)),
        )
        return [_asignacion(f) for f in filas]

    async def asignaciones_vencidas(self, hoy: date) -> Sequence[Asignacion]:
        filas = await self._todos(
            f"{_CONSULTA_ASIGNACIONES} WHERE a.fecha_fin IS NULL AND a.vigente_hasta < %s",
            (hoy,),
        )
        return [_asignacion(f) for f in filas]

    async def registrar_sorteo(
        self,
        conjunto_id: UUID,
        realizado_por_id: UUID,
        fecha: datetime,
        vigencia_hasta: date,
        algoritmo: str,
        semilla: str,
        participantes: Sequence[UUID],
        celdas: Sequence[UUID],
        resultado: Sequence[tuple[UUID, UUID]],
        vehiculos: Sequence[VehiculoSorteo] | None = None,
        tipos_celdas: Sequence[TipoVehiculo] | None = None,
    ) -> Sorteo:
        clave = "unidadId" if vehiculos is None else "vehiculoId"
        fila = await self._uno_obligatorio(
            f"""
            INSERT INTO sorteos_parqueaderos (conjunto_id, realizado_por_id, fecha,
                vigencia_hasta, algoritmo, semilla, participantes, celdas, resultado,
                vehiculos, tipos_celdas)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING {_COLUMNAS_SORTEO}
            """,
            (
                conjunto_id,
                realizado_por_id,
                fecha,
                vigencia_hasta,
                algoritmo,
                semilla,
                Jsonb([str(p) for p in participantes]),
                Jsonb([str(c) for c in celdas]),
                Jsonb([{clave: str(u), "parqueaderoId": str(p)} for u, p in resultado]),
                _json_vehiculos(vehiculos),
                _json_tipos(tipos_celdas),
            ),
        )
        return _sorteo(fila)

    async def sorteo(self, conjunto_id: UUID, sorteo_id: UUID) -> Sorteo | None:
        fila = await self._uno(
            f"SELECT {_COLUMNAS_SORTEO} FROM sorteos_parqueaderos "
            "WHERE conjunto_id = %s AND id = %s",
            (conjunto_id, sorteo_id),
        )
        return _sorteo(fila) if fila else None

    async def anular_sorteo(
        self, conjunto_id: UUID, sorteo_id: UUID, usuario_id: UUID, motivo: str, cuando: datetime
    ) -> bool:
        return (
            await self._ejecutar(
                """
                UPDATE sorteos_parqueaderos
                   SET anulado_en = %s, anulado_por_id = %s, motivo_anulacion = %s
                 WHERE conjunto_id = %s AND id = %s AND anulado_en IS NULL
                """,
                (cuando, usuario_id, motivo, conjunto_id, sorteo_id),
            )
            == 1
        )

    async def sorteos(self, conjunto_id: UUID) -> Sequence[Sorteo]:
        filas = await self._todos(
            f"SELECT {_COLUMNAS_SORTEO} FROM sorteos_parqueaderos WHERE conjunto_id = %s "
            "ORDER BY fecha DESC LIMIT 50",
            (conjunto_id,),
        )
        return [_sorteo(f) for f in filas]

    async def publicar_compromiso(self, nuevo: NuevoCompromisoSorteo) -> CompromisoSorteo | None:
        fila = await self._uno(
            f"""
            INSERT INTO compromisos_sorteo_parqueaderos (conjunto_id, publicado_por_id,
                publicado_en, vigencia_hasta, hash, semilla, participantes, celdas,
                lista_canonica, algoritmo, vehiculos, tipos_celdas)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (conjunto_id) WHERE estado = 'PUBLICADO' DO NOTHING
            RETURNING {_COLUMNAS_COMPROMISO}
            """,
            (
                nuevo.conjunto_id,
                nuevo.publicado_por_id,
                nuevo.publicado_en,
                nuevo.vigencia_hasta,
                nuevo.hash,
                nuevo.semilla,
                Jsonb([str(p) for p in nuevo.participantes]),
                Jsonb([str(c) for c in nuevo.celdas]),
                nuevo.lista_canonica,
                nuevo.algoritmo,
                _json_vehiculos(nuevo.vehiculos),
                _json_tipos(nuevo.tipos_celdas),
            ),
        )
        return _compromiso(fila) if fila else None

    async def compromiso(
        self, conjunto_id: UUID, compromiso_id: UUID, *, bloquear: bool = False
    ) -> CompromisoSorteo | None:
        fila = await self._uno(
            f"SELECT {_COLUMNAS_COMPROMISO} FROM compromisos_sorteo_parqueaderos "
            f"WHERE conjunto_id = %s AND id = %s{' FOR UPDATE' if bloquear else ''}",
            (conjunto_id, compromiso_id),
        )
        return _compromiso(fila) if fila else None

    async def compromiso_de_sorteo(
        self, conjunto_id: UUID, sorteo_id: UUID
    ) -> CompromisoSorteo | None:
        fila = await self._uno(
            f"SELECT {_COLUMNAS_COMPROMISO} FROM compromisos_sorteo_parqueaderos "
            "WHERE conjunto_id = %s AND sorteo_id = %s",
            (conjunto_id, sorteo_id),
        )
        return _compromiso(fila) if fila else None

    async def compromisos(self, conjunto_id: UUID) -> Sequence[CompromisoSorteo]:
        filas = await self._todos(
            f"SELECT {_COLUMNAS_COMPROMISO} FROM compromisos_sorteo_parqueaderos "
            "WHERE conjunto_id = %s ORDER BY publicado_en DESC LIMIT 50",
            (conjunto_id,),
        )
        return [_compromiso(f) for f in filas]

    async def marcar_compromiso_ejecutado(
        self, conjunto_id: UUID, compromiso_id: UUID, sorteo_id: UUID, cuando: datetime
    ) -> bool:
        return (
            await self._ejecutar(
                """
                UPDATE compromisos_sorteo_parqueaderos
                   SET estado = 'EJECUTADO', sorteo_id = %s, ejecutado_en = %s
                 WHERE conjunto_id = %s AND id = %s AND estado = 'PUBLICADO'
                """,
                (sorteo_id, cuando, conjunto_id, compromiso_id),
            )
            == 1
        )

    async def anular_compromiso(
        self,
        conjunto_id: UUID,
        compromiso_id: UUID,
        usuario_id: UUID,
        motivo: str,
        cuando: datetime,
    ) -> bool:
        return (
            await self._ejecutar(
                """
                UPDATE compromisos_sorteo_parqueaderos
                   SET estado = 'ANULADO', anulado_en = %s, anulado_por_id = %s,
                       motivo_anulacion = %s
                 WHERE conjunto_id = %s AND id = %s AND estado = 'PUBLICADO'
                """,
                (cuando, usuario_id, motivo, conjunto_id, compromiso_id),
            )
            == 1
        )


# -- ocupaciones, préstamos y avisos ----------------------------------------------------

_CONSULTA_OCUPACIONES = f"""
    SELECT o.id, o.conjunto_id, o.parqueadero_id, o.tipo, o.unidad_id, {ETIQUETA_UNIDAD},
           o.registro_acceso_id, o.vehiculo_id, o.placa, o.tipo_vehiculo, o.inicio,
           o.fin_previsto, o.fin, o.alerta_excedido_en
      FROM ocupaciones_parqueadero o
      JOIN unidades un ON un.id = o.unidad_id
"""


def _ocupacion(fila: Fila) -> Ocupacion:
    return Ocupacion(
        id=fila["id"],
        conjunto_id=fila["conjunto_id"],
        parqueadero_id=fila["parqueadero_id"],
        tipo=TipoOcupacion(fila["tipo"]),
        unidad_id=fila["unidad_id"],
        unidad_etiqueta=fila["unidad_etiqueta"],
        registro_acceso_id=fila["registro_acceso_id"],
        vehiculo_id=fila["vehiculo_id"],
        placa=fila["placa"],
        tipo_vehiculo=TipoVehiculo(fila["tipo_vehiculo"]),
        inicio=fila["inicio"],
        fin_previsto=fila["fin_previsto"],
        fin=fila["fin"],
        alerta_excedido_en=fila["alerta_excedido_en"],
    )


_COLUMNAS_PRESTAMO = (
    "id, conjunto_id, parqueadero_id, unidad_id, creada_por_id, desde, hasta, estado"
)


def _prestamo(fila: Fila) -> Prestamo:
    return Prestamo(
        id=fila["id"],
        conjunto_id=fila["conjunto_id"],
        parqueadero_id=fila["parqueadero_id"],
        unidad_id=fila["unidad_id"],
        creada_por_id=fila["creada_por_id"],
        desde=fila["desde"],
        hasta=fila["hasta"],
        estado=EstadoPrestamo(fila["estado"]),
    )


_CONSULTA_AVISOS = f"""
    SELECT a.id, a.conjunto_id, a.parqueadero_id, a.unidad_id, {ETIQUETA_UNIDAD},
           a.creado_por_id, a.hora_estimada, a.vence_en, a.estado, a.celda_ocupada, a.creado_en
      FROM avisos_llegada a
      JOIN unidades un ON un.id = a.unidad_id
"""
_AVISO_VIGENTE = "a.estado IN ('ACTIVO', 'CELDA_LIBERADA') AND a.vence_en > %s"


def _aviso(fila: Fila) -> AvisoLlegada:
    return AvisoLlegada(
        id=fila["id"],
        conjunto_id=fila["conjunto_id"],
        parqueadero_id=fila["parqueadero_id"],
        unidad_id=fila["unidad_id"],
        unidad_etiqueta=fila["unidad_etiqueta"],
        creado_por_id=fila["creado_por_id"],
        hora_estimada=fila["hora_estimada"],
        vence_en=fila["vence_en"],
        estado=EstadoAvisoLlegada(fila["estado"]),
        celda_ocupada=fila["celda_ocupada"],
        creado_en=fila["creado_en"],
    )


class RepositorioOcupacionesPostgres(RepositorioBase):
    async def abiertas(self, conjunto_id: UUID) -> Sequence[Ocupacion]:
        filas = await self._todos(
            f"{_CONSULTA_OCUPACIONES} WHERE o.conjunto_id = %s AND o.fin IS NULL",
            (conjunto_id,),
        )
        return [_ocupacion(f) for f in filas]

    async def por_id(
        self, conjunto_id: UUID, ocupacion_id: UUID, *, bloquear: bool = False
    ) -> Ocupacion | None:
        bloqueo = " FOR UPDATE OF o" if bloquear else ""
        fila = await self._uno(
            f"{_CONSULTA_OCUPACIONES} WHERE o.conjunto_id = %s AND o.id = %s{bloqueo}",
            (conjunto_id, ocupacion_id),
        )
        return _ocupacion(fila) if fila else None

    async def _abierta(self, condicion: str, conjunto_id: UUID, valor: object) -> Ocupacion | None:
        fila = await self._uno(
            f"{_CONSULTA_OCUPACIONES} WHERE o.conjunto_id = %s AND {condicion} = %s "
            "AND o.fin IS NULL",
            (conjunto_id, valor),
        )
        return _ocupacion(fila) if fila else None

    async def abierta_de_celda(self, conjunto_id: UUID, parqueadero_id: UUID) -> Ocupacion | None:
        return await self._abierta("o.parqueadero_id", conjunto_id, parqueadero_id)

    async def abierta_de_acceso(
        self, conjunto_id: UUID, registro_acceso_id: UUID
    ) -> Ocupacion | None:
        return await self._abierta("o.registro_acceso_id", conjunto_id, registro_acceso_id)

    async def abierta_de_vehiculo(self, conjunto_id: UUID, vehiculo_id: UUID) -> Ocupacion | None:
        return await self._abierta("o.vehiculo_id", conjunto_id, vehiculo_id)

    async def de_visitantes_de_unidades(
        self, conjunto_id: UUID, unidad_ids: Sequence[UUID]
    ) -> Sequence[Ocupacion]:
        filas = await self._todos(
            f"{_CONSULTA_OCUPACIONES} WHERE o.conjunto_id = %s AND o.unidad_id = ANY(%s) "
            "AND o.tipo = 'VISITANTE' AND o.fin IS NULL ORDER BY o.inicio",
            (conjunto_id, list(unidad_ids)),
        )
        return [_ocupacion(f) for f in filas]

    async def crear(self, nueva: NuevaOcupacion) -> Ocupacion:
        fila = await self._uno_obligatorio(
            """
            INSERT INTO ocupaciones_parqueadero (conjunto_id, parqueadero_id, tipo, unidad_id,
                registro_acceso_id, vehiculo_id, placa, tipo_vehiculo, inicio, fin_previsto,
                registrada_por_id)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING id
            """,
            (
                nueva.conjunto_id,
                nueva.parqueadero_id,
                str(nueva.tipo),
                nueva.unidad_id,
                nueva.registro_acceso_id,
                nueva.vehiculo_id,
                nueva.placa,
                str(nueva.tipo_vehiculo),
                nueva.inicio,
                nueva.fin_previsto,
                nueva.registrada_por_id,
            ),
        )
        creada = await self.por_id(nueva.conjunto_id, fila["id"])
        if creada is None:
            raise LookupError("No se encontró la ocupación recién creada")
        return creada

    async def cerrar(
        self, conjunto_id: UUID, ocupacion_id: UUID, cuando: datetime, cerrada_por_id: UUID
    ) -> bool:
        return (
            await self._ejecutar(
                "UPDATE ocupaciones_parqueadero SET fin = greatest(%s, inicio), "
                "cerrada_por_id = %s WHERE conjunto_id = %s AND id = %s AND fin IS NULL",
                (cuando, cerrada_por_id, conjunto_id, ocupacion_id),
            )
            == 1
        )

    async def mover(
        self,
        conjunto_id: UUID,
        ocupacion_id: UUID,
        parqueadero_id: UUID,
        fin_previsto: datetime | None,
    ) -> None:
        await self._ejecutar(
            "UPDATE ocupaciones_parqueadero SET parqueadero_id = %s, fin_previsto = %s, "
            "alerta_excedido_en = NULL WHERE conjunto_id = %s AND id = %s AND fin IS NULL",
            (parqueadero_id, fin_previsto, conjunto_id, ocupacion_id),
        )

    async def excedidas_sin_alerta(self, ahora: datetime) -> Sequence[Ocupacion]:
        filas = await self._todos(
            f"{_CONSULTA_OCUPACIONES} WHERE o.fin IS NULL AND o.fin_previsto < %s "
            "AND o.alerta_excedido_en IS NULL",
            (ahora,),
        )
        return [_ocupacion(f) for f in filas]

    async def marcar_alerta(self, ocupacion_id: UUID, cuando: datetime) -> None:
        await self._ejecutar(
            "UPDATE ocupaciones_parqueadero SET alerta_excedido_en = %s WHERE id = %s",
            (cuando, ocupacion_id),
        )

    async def anonimizar(self, conjunto_id: UUID, antes_de: datetime, cuando: datetime) -> int:
        return await self._ejecutar(
            "UPDATE ocupaciones_parqueadero SET placa = NULL, anonimizado_en = %s "
            "WHERE conjunto_id = %s AND tipo = 'VISITANTE' AND inicio < %s "
            "AND fin IS NOT NULL AND anonimizado_en IS NULL",
            (cuando, conjunto_id, antes_de),
        )

    async def prestamos_activos(self, conjunto_id: UUID) -> Sequence[Prestamo]:
        filas = await self._todos(
            f"SELECT {_COLUMNAS_PRESTAMO} FROM disponibilidades_prestamo "
            "WHERE conjunto_id = %s AND estado = 'ACTIVA'",
            (conjunto_id,),
        )
        return [_prestamo(f) for f in filas]

    async def prestamo_activo(self, conjunto_id: UUID, parqueadero_id: UUID) -> Prestamo | None:
        fila = await self._uno(
            f"SELECT {_COLUMNAS_PRESTAMO} FROM disponibilidades_prestamo "
            "WHERE conjunto_id = %s AND parqueadero_id = %s AND estado = 'ACTIVA'",
            (conjunto_id, parqueadero_id),
        )
        return _prestamo(fila) if fila else None

    async def prestar(
        self,
        conjunto_id: UUID,
        parqueadero_id: UUID,
        unidad_id: UUID,
        creada_por_id: UUID,
        desde: datetime,
        hasta: datetime,
    ) -> Prestamo:
        fila = await self._uno_obligatorio(
            f"""
            INSERT INTO disponibilidades_prestamo (conjunto_id, parqueadero_id, unidad_id,
                creada_por_id, desde, hasta)
            VALUES (%s, %s, %s, %s, %s, %s)
            RETURNING {_COLUMNAS_PRESTAMO}
            """,
            (conjunto_id, parqueadero_id, unidad_id, creada_por_id, desde, hasta),
        )
        return _prestamo(fila)

    async def terminar_prestamo(
        self, conjunto_id: UUID, prestamo_id: UUID, estado: EstadoPrestamo, cuando: datetime
    ) -> None:
        await self._ejecutar(
            "UPDATE disponibilidades_prestamo SET estado = %s, terminada_en = %s "
            "WHERE conjunto_id = %s AND id = %s AND estado = 'ACTIVA'",
            (str(estado), cuando, conjunto_id, prestamo_id),
        )

    async def finalizar_prestamos_vencidos(self, ahora: datetime) -> int:
        return await self._ejecutar(
            "UPDATE disponibilidades_prestamo SET estado = 'FINALIZADA', terminada_en = hasta "
            "WHERE estado = 'ACTIVA' AND hasta <= %s",
            (ahora,),
        )

    async def avisos_vigentes(self, conjunto_id: UUID, ahora: datetime) -> Sequence[AvisoLlegada]:
        filas = await self._todos(
            f"{_CONSULTA_AVISOS} WHERE a.conjunto_id = %s AND {_AVISO_VIGENTE}",
            (conjunto_id, ahora),
        )
        return [_aviso(f) for f in filas]

    async def aviso_vigente(
        self, conjunto_id: UUID, parqueadero_id: UUID, ahora: datetime
    ) -> AvisoLlegada | None:
        fila = await self._uno(
            f"{_CONSULTA_AVISOS} WHERE a.conjunto_id = %s AND a.parqueadero_id = %s "
            f"AND {_AVISO_VIGENTE}",
            (conjunto_id, parqueadero_id, ahora),
        )
        return _aviso(fila) if fila else None

    async def crear_aviso(
        self,
        conjunto_id: UUID,
        parqueadero_id: UUID,
        unidad_id: UUID,
        creado_por_id: UUID,
        hora_estimada: datetime,
        vence_en: datetime,
        celda_ocupada: bool,
        creado_en: datetime,
    ) -> AvisoLlegada:
        # Un aviso vencido que nadie cerró todavía no debe bloquear el nuevo.
        await self._ejecutar(
            "UPDATE avisos_llegada SET estado = 'VENCIDO' WHERE parqueadero_id = %s "
            "AND estado IN ('ACTIVO', 'CELDA_LIBERADA') AND vence_en <= %s",
            (parqueadero_id, creado_en),
        )
        fila = await self._uno_obligatorio(
            """
            INSERT INTO avisos_llegada (conjunto_id, parqueadero_id, unidad_id, creado_por_id,
                hora_estimada, vence_en, celda_ocupada, creado_en)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING id
            """,
            (
                conjunto_id,
                parqueadero_id,
                unidad_id,
                creado_por_id,
                hora_estimada,
                vence_en,
                celda_ocupada,
                creado_en,
            ),
        )
        creado = await self._uno_obligatorio(f"{_CONSULTA_AVISOS} WHERE a.id = %s", (fila["id"],))
        return _aviso(creado)

    async def cambiar_estado_aviso(
        self,
        conjunto_id: UUID,
        aviso_id: UUID,
        estado: EstadoAvisoLlegada,
        atendido_por_id: UUID | None,
        cuando: datetime,
    ) -> None:
        await self._ejecutar(
            "UPDATE avisos_llegada SET estado = %s, "
            "atendido_por_id = coalesce(%s, atendido_por_id), atendido_en = %s "
            "WHERE conjunto_id = %s AND id = %s",
            (str(estado), atendido_por_id, cuando, conjunto_id, aviso_id),
        )

    async def vencer_avisos(self, ahora: datetime) -> Sequence[AvisoLlegada]:
        filas = await self._todos(
            """
            UPDATE avisos_llegada SET estado = 'VENCIDO'
             WHERE estado IN ('ACTIVO', 'CELDA_LIBERADA') AND vence_en <= %s
            RETURNING id
            """,
            (ahora,),
        )
        if not filas:
            return []
        vencidos = await self._todos(
            f"{_CONSULTA_AVISOS} WHERE a.id = ANY(%s)", ([f["id"] for f in filas],)
        )
        return [_aviso(f) for f in vencidos]

    async def uso_por_hora(
        self, conjunto_id: UUID, desde: datetime, hasta: datetime, zona_horaria: str
    ) -> Sequence[UsoPorHora]:
        filas = await self._todos(
            """
            WITH horas AS (
                SELECT o.tipo,
                       generate_series(
                           date_trunc('hour', greatest(o.inicio, %(desde)s), %(zona)s),
                           least(coalesce(o.fin, %(hasta)s), %(hasta)s),
                           interval '1 hour') AS hora
                  FROM ocupaciones_parqueadero o
                 WHERE o.conjunto_id = %(conjunto)s AND o.inicio < %(hasta)s
                   AND coalesce(o.fin, 'infinity') > %(desde)s
            )
            SELECT extract(hour FROM hora AT TIME ZONE %(zona)s)::int AS hora,
                   count(*) FILTER (WHERE tipo = 'RESIDENTE') AS residentes,
                   count(*) FILTER (WHERE tipo = 'VISITANTE') AS visitantes
              FROM horas GROUP BY 1 ORDER BY 1
            """,
            {"conjunto": conjunto_id, "desde": desde, "hasta": hasta, "zona": zona_horaria},
        )
        por_hora = {int(f["hora"]): f for f in filas}
        return [
            UsoPorHora(
                hora=h,
                residentes=int(por_hora[h]["residentes"]) if h in por_hora else 0,
                visitantes=int(por_hora[h]["visitantes"]) if h in por_hora else 0,
            )
            for h in range(24)
        ]

    async def celdas_mas_usadas(
        self, conjunto_id: UUID, desde: datetime, hasta: datetime, limite: int
    ) -> Sequence[UsoCelda]:
        filas = await self._todos(
            """
            SELECT p.id, p.codigo, count(*) AS ocupaciones,
                   coalesce(sum(extract(epoch FROM
                       least(coalesce(o.fin, %(hasta)s), %(hasta)s) - greatest(o.inicio, %(desde)s)
                   ) / 60), 0)::int AS minutos
              FROM ocupaciones_parqueadero o
              JOIN parqueaderos p ON p.id = o.parqueadero_id
             WHERE o.conjunto_id = %(conjunto)s AND o.inicio < %(hasta)s
               AND coalesce(o.fin, 'infinity') > %(desde)s
             GROUP BY p.id, p.codigo
             ORDER BY minutos DESC, ocupaciones DESC, p.codigo
             LIMIT %(limite)s
            """,
            {"conjunto": conjunto_id, "desde": desde, "hasta": hasta, "limite": limite},
        )
        return [
            UsoCelda(
                parqueadero_id=f["id"],
                codigo=f["codigo"],
                ocupaciones=int(f["ocupaciones"]),
                minutos=int(f["minutos"]),
            )
            for f in filas
        ]

    async def excesos(
        self, conjunto_id: UUID, desde: datetime, hasta: datetime
    ) -> Sequence[ExcesoTiempo]:
        filas = await self._todos(
            f"""
            SELECT o.id, p.codigo, {ETIQUETA_UNIDAD}, o.placa, o.inicio, o.fin_previsto, o.fin
              FROM ocupaciones_parqueadero o
              JOIN parqueaderos p ON p.id = o.parqueadero_id
              JOIN unidades un ON un.id = o.unidad_id
             WHERE o.conjunto_id = %s AND o.tipo = 'VISITANTE' AND o.fin_previsto IS NOT NULL
               AND o.inicio >= %s AND o.inicio < %s
               AND coalesce(o.fin, %s) > o.fin_previsto
             ORDER BY o.inicio DESC
             LIMIT 500
            """,
            (conjunto_id, desde, hasta, hasta),
        )
        return [
            ExcesoTiempo(
                ocupacion_id=f["id"],
                codigo=f["codigo"],
                unidad_etiqueta=f["unidad_etiqueta"],
                placa=f["placa"],
                inicio=f["inicio"],
                fin_previsto=f["fin_previsto"],
                fin=f["fin"],
            )
            for f in filas
        ]


# -- recaudo ----------------------------------------------------------------------------

_COLUMNAS_RECAUDO = (
    "conjunto_id, version, canales_cuotas, wompi_activo, wompi_modo, wompi_llave_publica, "
    "wompi_secreto_ref, wompi_secreto_pista, breb_activo, breb_llave, breb_tipo_llave, "
    "breb_banco, breb_titular, breb_nit_titular, aprobada_en"
)


def _recaudo(fila: Fila) -> ConfiguracionRecaudo:
    return ConfiguracionRecaudo(
        conjunto_id=fila["conjunto_id"],
        version=int(fila["version"]),
        canales_cuotas=tuple(c for c in CanalCuotas if c.value in fila["canales_cuotas"]),
        wompi_activo=fila["wompi_activo"],
        wompi_modo=ModoWompi(fila["wompi_modo"]),
        wompi_llave_publica=fila["wompi_llave_publica"],
        wompi_secreto_ref=fila["wompi_secreto_ref"],
        wompi_secreto_pista=fila["wompi_secreto_pista"],
        breb_activo=fila["breb_activo"],
        breb_llave=fila["breb_llave"],
        breb_tipo_llave=TipoLlaveBreB(fila["breb_tipo_llave"]) if fila["breb_tipo_llave"] else None,
        breb_banco=fila["breb_banco"],
        breb_titular=fila["breb_titular"],
        breb_nit_titular=fila["breb_nit_titular"],
        aprobada_en=fila["aprobada_en"],
    )


class RepositorioConfiguracionRecaudoPostgres(RepositorioBase):
    async def obtener(self, conjunto_id: UUID) -> ConfiguracionRecaudo:
        fila = await self._uno_obligatorio(
            f"SELECT {_COLUMNAS_RECAUDO} FROM configuracion_recaudo WHERE conjunto_id = %s",
            (conjunto_id,),
        )
        return _recaudo(fila)

    async def guardar(self, configuracion: ConfiguracionRecaudo) -> None:
        await self._ejecutar(
            """
            UPDATE configuracion_recaudo
               SET version = version + 1, canales_cuotas = %s::text[], wompi_activo = %s,
                   wompi_modo = %s, wompi_llave_publica = %s, wompi_secreto_ref = %s,
                   wompi_secreto_pista = %s, breb_activo = %s, breb_llave = %s,
                   breb_tipo_llave = %s, breb_banco = %s, breb_titular = %s,
                   breb_nit_titular = %s, aprobada_en = %s
             WHERE conjunto_id = %s
            """,
            (
                [str(c) for c in configuracion.canales_cuotas],
                configuracion.wompi_activo,
                str(configuracion.wompi_modo),
                configuracion.wompi_llave_publica,
                configuracion.wompi_secreto_ref,
                configuracion.wompi_secreto_pista,
                configuracion.breb_activo,
                configuracion.breb_llave,
                str(configuracion.breb_tipo_llave) if configuracion.breb_tipo_llave else None,
                configuracion.breb_banco,
                configuracion.breb_titular,
                configuracion.breb_nit_titular,
                configuracion.aprobada_en,
                configuracion.conjunto_id,
            ),
        )


# -- eventos en tiempo real -------------------------------------------------------------


def carga_evento(evento: EventoTiempoReal) -> str:
    return json.dumps(
        {
            "conjuntoId": str(evento.conjunto_id),
            "tipo": evento.tipo,
            "roles": sorted(evento.roles),
            "unidadIds": sorted(str(u) for u in evento.unidad_ids),
            "usuarioIds": sorted(str(u) for u in evento.usuario_ids),
            "datos": evento.datos or {},
        },
        separators=(",", ":"),
    )


class PublicadorEventosPostgres(RepositorioBase):
    """``pg_notify`` dentro de la transacción: PostgreSQL lo entrega solo si se confirma."""

    async def publicar(self, evento: EventoTiempoReal) -> None:
        await self._ejecutar("SELECT pg_notify(%s, %s)", (CANAL_EVENTOS, carga_evento(evento)))
