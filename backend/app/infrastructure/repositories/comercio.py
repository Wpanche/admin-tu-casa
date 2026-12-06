"""Repositorio PostgreSQL del comercio vecinal (Fase 17).

La distancia entre la tienda y el conjunto se calcula en SQL con la fórmula de haversine sobre
la latitud y la longitud; no hace falta PostGIS para radios de pocos kilómetros.
"""

from collections.abc import Sequence
from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from app.domain.comercio import (
    Categoria,
    ConfiguracionComercio,
    Contacto,
    Coordenadas,
    DatosEmprendimiento,
    DatosPlan,
    DatosTienda,
    Emprendimiento,
    EstadisticaMensual,
    NuevaPauta,
    NuevoEmprendimiento,
    NuevoReporte,
    Pauta,
    PlanPublicidad,
    Reporte,
    Tienda,
    TiendaCercana,
    TiendaEnConjunto,
    UbicacionConjunto,
)
from app.domain.enums import (
    EstadoEmprendimiento,
    EstadoPauta,
    EstadoReporte,
    EstadoTienda,
    OrigenEmprendimiento,
    Periodicidad,
    TipoDocumentoTienda,
    TipoPublicacion,
)
from app.infrastructure.repositories.base import ETIQUETA_UNIDAD, Fila, Filtros, RepositorioBase

_RADIO_TIERRA_KM = 6371

# Distancia en km entre la tienda ``t`` y la ubicación del conjunto ``u``.
_DISTANCIA = f"""
    (2 * {_RADIO_TIERRA_KM} * asin(sqrt(
        power(sin(radians(t.latitud - u.latitud) / 2), 2)
        + cos(radians(u.latitud)) * cos(radians(t.latitud))
          * power(sin(radians(t.longitud - u.longitud) / 2), 2))))
"""

# Tiendas con pauta pagada vigente cuyo radio alcanza al conjunto. Parámetros con nombre:
# ``conjunto`` y ``hoy``.
_ALCANCE = f"""
    SELECT t.*, c.nombre AS categoria_nombre, p.id AS pauta_id,
           round(({_DISTANCIA})::numeric, 2) AS distancia_km,
           EXISTS (SELECT 1 FROM tiendas_bloqueadas b
                    WHERE b.conjunto_id = u.conjunto_id AND b.tienda_id = t.id) AS bloqueada
      FROM ubicaciones_conjunto u
      JOIN tiendas t ON t.estado = 'VERIFICADA'
      JOIN categorias_comercio c ON c.id = t.categoria_id
      JOIN pautas_tienda p ON p.tienda_id = t.id AND p.estado = 'PAGADA'
                          AND p.desde <= %(hoy)s AND %(hoy)s < p.hasta
     WHERE u.conjunto_id = %(conjunto)s
       AND {_DISTANCIA} <= p.radio_km
"""

# Las que ve el residente: además, con la publicidad encendida en el conjunto y sin bloqueo ni
# pausa por reportes (``umbral``). Los casos de uso también revisan el interruptor; este filtro
# es el respaldo para que ninguna consulta sobre las visibles muestre tiendas apagadas.
_VISIBLES = f"""
    SELECT * FROM ({_ALCANCE}) a
     WHERE NOT a.bloqueada
       AND EXISTS (SELECT 1 FROM configuracion_comercio cc
                    WHERE cc.conjunto_id = %(conjunto)s AND cc.tiendas_habilitadas)
       AND (SELECT count(DISTINCT r.usuario_id) FROM reportes_publicacion r
             WHERE r.conjunto_id = %(conjunto)s AND r.tipo_publicacion = 'TIENDA'
               AND r.publicacion_id = a.id AND r.estado = 'ABIERTO') < %(umbral)s
"""

_CONSULTA_TIENDAS = """
    SELECT t.*, c.nombre AS categoria_nombre
      FROM tiendas t
      JOIN categorias_comercio c ON c.id = t.categoria_id
"""

_CONSULTA_PAUTAS = """
    SELECT p.*, pl.nombre AS plan_nombre
      FROM pautas_tienda p
      JOIN planes_publicidad pl ON pl.id = p.plan_id
"""

_CONSULTA_EMPRENDIMIENTOS = f"""
    SELECT e.*, c.nombre AS categoria_nombre, us.nombre_completo AS usuario_nombre,
           {ETIQUETA_UNIDAD}
      FROM emprendimientos e
      JOIN categorias_comercio c ON c.id = e.categoria_id
      JOIN usuarios us ON us.id = e.usuario_id
      LEFT JOIN unidades un ON un.id = e.unidad_id
"""

_CONSULTA_REPORTES = """
    SELECT r.*, cj.nombre AS conjunto_nombre,
           COALESCE(t.nombre_comercial, e.nombre) AS publicacion_nombre
      FROM reportes_publicacion r
      JOIN conjuntos cj ON cj.id = r.conjunto_id
      LEFT JOIN tiendas t ON r.tipo_publicacion = 'TIENDA' AND t.id = r.publicacion_id
      LEFT JOIN emprendimientos e
             ON r.tipo_publicacion = 'EMPRENDIMIENTO' AND e.id = r.publicacion_id
"""


def _contacto(f: Fila) -> Contacto:
    return Contacto(whatsapp=f["whatsapp"], telefono=f["telefono"], sitio_web=f["sitio_web"])


def _datos_tienda(f: Fila) -> DatosTienda:
    return DatosTienda(
        razon_social=f["razon_social"],
        nombre_comercial=f["nombre_comercial"],
        tipo_documento=TipoDocumentoTienda(f["tipo_documento"]),
        documento=f["documento"],
        direccion=f["direccion"],
        coordenadas=Coordenadas(latitud=f["latitud"], longitud=f["longitud"]),
        categoria_id=f["categoria_id"],
        descripcion=f["descripcion"],
        horario=f["horario"],
        contacto=_contacto(f),
    )


def _tienda(f: Fila) -> Tienda:
    return Tienda(
        id=f["id"],
        datos=_datos_tienda(f),
        categoria_nombre=f["categoria_nombre"],
        estado=EstadoTienda(f["estado"]),
        verificada_en=f["verificada_en"],
        motivo_suspension=f["motivo_suspension"],
        creada_en=f["creada_en"],
    )


def _cercana(f: Fila) -> TiendaCercana:
    return TiendaCercana(
        id=f["id"],
        nombre_comercial=f["nombre_comercial"],
        razon_social=f["razon_social"],
        tipo_documento=TipoDocumentoTienda(f["tipo_documento"]),
        documento=f["documento"],
        direccion=f["direccion"],
        categoria_id=f["categoria_id"],
        categoria_nombre=f["categoria_nombre"],
        descripcion=f["descripcion"],
        horario=f["horario"],
        contacto=_contacto(f),
        distancia_km=Decimal(f["distancia_km"]),
        pauta_id=f["pauta_id"],
    )


def _plan(f: Fila) -> PlanPublicidad:
    return PlanPublicidad(
        id=f["id"],
        datos=DatosPlan(
            nombre=f["nombre"],
            radio_km=f["radio_km"],
            valor_mensual=int(f["valor_mensual"]),
            descuento_anual_pct=f["descuento_anual_pct"],
            vigente_desde=f["vigente_desde"],
        ),
        vigente_hasta=f["vigente_hasta"],
        creado_en=f["creado_en"],
    )


def _pauta(f: Fila) -> Pauta:
    return Pauta(
        id=f["id"],
        tienda_id=f["tienda_id"],
        plan_id=f["plan_id"],
        plan_nombre=f["plan_nombre"],
        periodicidad=Periodicidad(f["periodicidad"]),
        desde=f["desde"],
        hasta=f["hasta"],
        radio_km=f["radio_km"],
        valor=int(f["valor"]),
        estado=EstadoPauta(f["estado"]),
        referencia_pago=f["referencia_pago"],
        pagada_en=f["pagada_en"],
        motivo_anulacion=f["motivo_anulacion"],
        creada_en=f["creada_en"],
    )


def _emprendimiento(f: Fila) -> Emprendimiento:
    return Emprendimiento(
        id=f["id"],
        conjunto_id=f["conjunto_id"],
        usuario_id=f["usuario_id"],
        usuario_nombre=f["usuario_nombre"],
        datos=DatosEmprendimiento(
            origen=OrigenEmprendimiento(f["origen"]),
            unidad_id=f["unidad_id"],
            nombre=f["nombre"],
            responsable_nombre=f["responsable_nombre"],
            categoria_id=f["categoria_id"],
            descripcion=f["descripcion"],
            horario=f["horario"],
            contacto=_contacto(f),
            mostrar_unidad=f["mostrar_unidad"],
        ),
        unidad_etiqueta=f["unidad_etiqueta"] if f["unidad_id"] else None,
        categoria_nombre=f["categoria_nombre"],
        foto_ids=tuple(f["foto_ids"]),
        estado=EstadoEmprendimiento(f["estado"]),
        motivo=f["motivo"],
        revisado_en=f["revisado_en"],
        creado_en=f["creado_en"],
    )


def _reporte(f: Fila) -> Reporte:
    return Reporte(
        id=f["id"],
        conjunto_id=f["conjunto_id"],
        conjunto_nombre=f["conjunto_nombre"],
        tipo=TipoPublicacion(f["tipo_publicacion"]),
        publicacion_id=f["publicacion_id"],
        publicacion_nombre=f["publicacion_nombre"] or "",
        motivo=f["motivo"],
        estado=EstadoReporte(f["estado"]),
        respuesta=f["respuesta"],
        creado_en=f["creado_en"],
        atendido_en=f["atendido_en"],
    )


def _valores_tienda(datos: DatosTienda) -> tuple[object, ...]:
    return (
        datos.razon_social,
        datos.nombre_comercial,
        datos.tipo_documento,
        datos.documento,
        datos.direccion,
        datos.coordenadas.latitud,
        datos.coordenadas.longitud,
        datos.categoria_id,
        datos.descripcion,
        datos.horario,
        datos.contacto.whatsapp,
        datos.contacto.telefono,
        datos.contacto.sitio_web,
    )


class RepositorioComercioPostgres(RepositorioBase):
    # -- configuración del conjunto ---------------------------------------------------------

    async def configuracion(self, conjunto_id: UUID) -> ConfiguracionComercio:
        f = await self._uno_obligatorio(
            """
            SELECT c.*, COALESCE(
                       (SELECT array_agg(b.tienda_id ORDER BY b.bloqueada_en, b.tienda_id)
                          FROM tiendas_bloqueadas b WHERE b.conjunto_id = c.conjunto_id),
                       '{}') AS bloqueadas
              FROM configuracion_comercio c
             WHERE c.conjunto_id = %s
            """,
            (conjunto_id,),
        )
        return ConfiguracionComercio(
            conjunto_id=f["conjunto_id"],
            emprendimientos_habilitados=f["emprendimientos_habilitados"],
            reportes_para_pausar=f["reportes_para_pausar"],
            tiendas_bloqueadas=tuple(f["bloqueadas"]),
            tiendas_habilitadas=f["tiendas_habilitadas"],
        )

    async def guardar_configuracion(self, c: ConfiguracionComercio, ahora: datetime) -> None:
        await self._ejecutar(
            """
            UPDATE configuracion_comercio
               SET emprendimientos_habilitados = %s, reportes_para_pausar = %s,
                   tiendas_habilitadas = %s
             WHERE conjunto_id = %s
            """,
            (
                c.emprendimientos_habilitados,
                c.reportes_para_pausar,
                c.tiendas_habilitadas,
                c.conjunto_id,
            ),
        )
        bloqueadas = list(c.tiendas_bloqueadas)
        await self._ejecutar(
            "DELETE FROM tiendas_bloqueadas WHERE conjunto_id = %s AND NOT tienda_id = ANY(%s)",
            (c.conjunto_id, bloqueadas),
        )
        await self._ejecutar(
            """
            INSERT INTO tiendas_bloqueadas (conjunto_id, tienda_id, bloqueada_en)
            SELECT %s, unnest(%s::uuid[]), %s
            ON CONFLICT (conjunto_id, tienda_id) DO NOTHING
            """,
            (c.conjunto_id, bloqueadas, ahora),
        )

    async def tiendas_existentes(self, ids: Sequence[UUID]) -> frozenset[UUID]:
        filas = await self._todos("SELECT id FROM tiendas WHERE id = ANY(%s)", (list(ids),))
        return frozenset(f["id"] for f in filas)

    # -- ubicación de los conjuntos ---------------------------------------------------------

    async def ubicaciones(self) -> Sequence[UbicacionConjunto]:
        filas = await self._todos(
            """
            SELECT c.id, c.nombre, c.ciudad, u.latitud, u.longitud
              FROM conjuntos c
              LEFT JOIN ubicaciones_conjunto u ON u.conjunto_id = c.id
             WHERE c.activo
             ORDER BY c.nombre, c.id
            """
        )
        return [
            UbicacionConjunto(
                conjunto_id=f["id"],
                conjunto_nombre=f["nombre"],
                ciudad=f["ciudad"],
                coordenadas=(
                    Coordenadas(latitud=f["latitud"], longitud=f["longitud"])
                    if f["latitud"] is not None
                    else None
                ),
            )
            for f in filas
        ]

    async def coordenadas(self, conjunto_id: UUID) -> Coordenadas | None:
        f = await self._uno(
            "SELECT latitud, longitud FROM ubicaciones_conjunto WHERE conjunto_id = %s",
            (conjunto_id,),
        )
        return Coordenadas(latitud=f["latitud"], longitud=f["longitud"]) if f else None

    async def guardar_ubicacion(
        self, conjunto_id: UUID, coordenadas: Coordenadas, usuario_id: UUID, ahora: datetime
    ) -> None:
        await self._ejecutar(
            """
            INSERT INTO ubicaciones_conjunto (
                conjunto_id, latitud, longitud, actualizada_por_id, actualizada_en)
            VALUES (%s, %s, %s, %s, %s)
            ON CONFLICT (conjunto_id) DO UPDATE
               SET latitud = EXCLUDED.latitud, longitud = EXCLUDED.longitud,
                   actualizada_por_id = EXCLUDED.actualizada_por_id,
                   actualizada_en = EXCLUDED.actualizada_en
            """,
            (conjunto_id, coordenadas.latitud, coordenadas.longitud, usuario_id, ahora),
        )

    # -- categorías -------------------------------------------------------------------------

    async def categorias(self, solo_activas: bool) -> Sequence[Categoria]:
        filas = await self._todos(
            "SELECT * FROM categorias_comercio WHERE activa OR NOT %s ORDER BY lower(nombre)",
            (solo_activas,),
        )
        return [Categoria(id=f["id"], nombre=f["nombre"], activa=f["activa"]) for f in filas]

    async def categoria(self, categoria_id: UUID) -> Categoria | None:
        f = await self._uno("SELECT * FROM categorias_comercio WHERE id = %s", (categoria_id,))
        return Categoria(id=f["id"], nombre=f["nombre"], activa=f["activa"]) if f else None

    async def crear_categoria(self, nombre: str, ahora: datetime) -> Categoria:
        f = await self._uno_obligatorio(
            "INSERT INTO categorias_comercio (nombre, creada_en) VALUES (%s, %s) RETURNING *",
            (nombre, ahora),
        )
        return Categoria(id=f["id"], nombre=f["nombre"], activa=f["activa"])

    async def actualizar_categoria(self, categoria_id: UUID, nombre: str, activa: bool) -> bool:
        return (
            await self._ejecutar(
                "UPDATE categorias_comercio SET nombre = %s, activa = %s WHERE id = %s",
                (nombre, activa, categoria_id),
            )
            == 1
        )

    # -- tiendas ----------------------------------------------------------------------------

    async def crear_tienda(self, datos: DatosTienda, usuario_id: UUID, ahora: datetime) -> UUID:
        f = await self._uno_obligatorio(
            """
            INSERT INTO tiendas (
                razon_social, nombre_comercial, tipo_documento, documento, direccion, latitud,
                longitud, categoria_id, descripcion, horario, whatsapp, telefono, sitio_web,
                creada_por_id, creada_en, actualizada_en)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING id
            """,
            (*_valores_tienda(datos), usuario_id, ahora, ahora),
        )
        return UUID(str(f["id"]))

    async def actualizar_tienda(self, tienda_id: UUID, datos: DatosTienda, ahora: datetime) -> bool:
        return (
            await self._ejecutar(
                """
                UPDATE tiendas
                   SET razon_social = %s, nombre_comercial = %s, tipo_documento = %s,
                       documento = %s, direccion = %s, latitud = %s, longitud = %s,
                       categoria_id = %s, descripcion = %s, horario = %s, whatsapp = %s,
                       telefono = %s, sitio_web = %s, actualizada_en = %s
                 WHERE id = %s
                """,
                (*_valores_tienda(datos), ahora, tienda_id),
            )
            == 1
        )

    async def tienda(self, tienda_id: UUID, bloquear: bool = False) -> Tienda | None:
        bloqueo = " FOR UPDATE OF t" if bloquear else ""
        f = await self._uno(f"{_CONSULTA_TIENDAS} WHERE t.id = %s{bloqueo}", (tienda_id,))
        return _tienda(f) if f else None

    async def tiendas(self) -> Sequence[Tienda]:
        filas = await self._todos(f"{_CONSULTA_TIENDAS} ORDER BY lower(t.nombre_comercial), t.id")
        return [_tienda(f) for f in filas]

    async def cambiar_estado_tienda(
        self,
        tienda_id: UUID,
        estado: EstadoTienda,
        usuario_id: UUID,
        motivo: str | None,
        ahora: datetime,
    ) -> None:
        await self._ejecutar(
            """
            UPDATE tiendas
               SET estado = %(estado)s,
                   motivo_suspension = %(motivo)s,
                   verificada_por_id = COALESCE(verificada_por_id, %(usuario)s),
                   verificada_en = COALESCE(verificada_en, %(ahora)s),
                   actualizada_en = %(ahora)s
             WHERE id = %(tienda)s
            """,
            {
                "estado": estado,
                "motivo": motivo,
                "usuario": usuario_id,
                "ahora": ahora,
                "tienda": tienda_id,
            },
        )

    # -- planes y pautas --------------------------------------------------------------------

    async def crear_plan(self, datos: DatosPlan, usuario_id: UUID, ahora: datetime) -> UUID:
        f = await self._uno_obligatorio(
            """
            INSERT INTO planes_publicidad (
                nombre, radio_km, valor_mensual, descuento_anual_pct, vigente_desde,
                creado_por_id, creado_en)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            RETURNING id
            """,
            (
                datos.nombre,
                datos.radio_km,
                datos.valor_mensual,
                datos.descuento_anual_pct,
                datos.vigente_desde,
                usuario_id,
                ahora,
            ),
        )
        return UUID(str(f["id"]))

    async def planes(self) -> Sequence[PlanPublicidad]:
        filas = await self._todos(
            "SELECT * FROM planes_publicidad ORDER BY vigente_desde DESC, radio_km, id"
        )
        return [_plan(f) for f in filas]

    async def plan(self, plan_id: UUID) -> PlanPublicidad | None:
        f = await self._uno("SELECT * FROM planes_publicidad WHERE id = %s", (plan_id,))
        return _plan(f) if f else None

    async def retirar_plan(self, plan_id: UUID, hasta: date) -> None:
        await self._ejecutar(
            "UPDATE planes_publicidad SET vigente_hasta = %s WHERE id = %s", (hasta, plan_id)
        )

    async def crear_pauta(self, nueva: NuevaPauta) -> UUID:
        f = await self._uno_obligatorio(
            """
            INSERT INTO pautas_tienda (
                tienda_id, plan_id, periodicidad, desde, hasta, radio_km, valor,
                creada_por_id, creada_en)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING id
            """,
            (
                nueva.tienda_id,
                nueva.plan_id,
                nueva.periodicidad,
                nueva.desde,
                nueva.hasta,
                nueva.radio_km,
                nueva.valor,
                nueva.creada_por_id,
                nueva.creada_en,
            ),
        )
        return UUID(str(f["id"]))

    async def pautas(self, tienda_id: UUID) -> Sequence[Pauta]:
        filas = await self._todos(
            f"{_CONSULTA_PAUTAS} WHERE p.tienda_id = %s ORDER BY p.desde DESC, p.creada_en DESC",
            (tienda_id,),
        )
        return [_pauta(f) for f in filas]

    async def pauta(self, pauta_id: UUID, bloquear: bool = False) -> Pauta | None:
        bloqueo = " FOR UPDATE OF p" if bloquear else ""
        f = await self._uno(f"{_CONSULTA_PAUTAS} WHERE p.id = %s{bloqueo}", (pauta_id,))
        return _pauta(f) if f else None

    async def registrar_pago(
        self, pauta_id: UUID, referencia: str, usuario_id: UUID, ahora: datetime
    ) -> None:
        await self._ejecutar(
            """
            UPDATE pautas_tienda
               SET estado = 'PAGADA', referencia_pago = %s, pago_registrado_por_id = %s,
                   pagada_en = %s
             WHERE id = %s
            """,
            (referencia, usuario_id, ahora, pauta_id),
        )

    async def anular_pauta(self, pauta_id: UUID, motivo: str, ahora: datetime) -> None:
        await self._ejecutar(
            """
            UPDATE pautas_tienda
               SET estado = 'ANULADA', motivo_anulacion = %s, anulada_en = %s
             WHERE id = %s
            """,
            (motivo, ahora, pauta_id),
        )

    # -- lo que ve el residente -------------------------------------------------------------

    async def cercanas(
        self,
        conjunto_id: UUID,
        hoy: date,
        reportes_para_pausar: int,
        categoria_id: UUID | None = None,
    ) -> Sequence[TiendaCercana]:
        filas = await self._todos(
            f"""
            SELECT * FROM ({_VISIBLES}) v
             WHERE %(categoria)s::uuid IS NULL OR v.categoria_id = %(categoria)s
             ORDER BY v.distancia_km, lower(v.nombre_comercial), v.id
            """,
            {
                "conjunto": conjunto_id,
                "hoy": hoy,
                "umbral": reportes_para_pausar,
                "categoria": categoria_id,
            },
        )
        return [_cercana(f) for f in filas]

    async def rotacion(
        self, conjunto_id: UUID, hoy: date, reportes_para_pausar: int, limite: int
    ) -> Sequence[TiendaCercana]:
        filas = await self._todos(
            f"""
            SELECT * FROM ({_VISIBLES}) v
             ORDER BY md5(v.id::text || %(hoy)s::text), v.id
             LIMIT %(limite)s
            """,
            {"conjunto": conjunto_id, "hoy": hoy, "umbral": reportes_para_pausar, "limite": limite},
        )
        return [_cercana(f) for f in filas]

    async def tiendas_en_conjunto(self, conjunto_id: UUID, hoy: date) -> Sequence[TiendaEnConjunto]:
        filas = await self._todos(
            f"SELECT * FROM ({_ALCANCE}) a ORDER BY a.distancia_km, lower(a.nombre_comercial)",
            {"conjunto": conjunto_id, "hoy": hoy},
        )
        return [
            TiendaEnConjunto(
                id=f["id"],
                nombre_comercial=f["nombre_comercial"],
                categoria_nombre=f["categoria_nombre"],
                distancia_km=Decimal(f["distancia_km"]),
                bloqueada=f["bloqueada"],
            )
            for f in filas
        ]

    async def sumar_impresiones(
        self, pauta_ids: Sequence[UUID], conjunto_id: UUID, fecha: date
    ) -> None:
        if not pauta_ids:
            return
        await self._ejecutar(
            """
            INSERT INTO estadisticas_pauta (pauta_id, conjunto_id, fecha, impresiones)
            SELECT unnest(%s::uuid[]), %s, %s, 1
            ON CONFLICT (pauta_id, conjunto_id, fecha)
            DO UPDATE SET impresiones = estadisticas_pauta.impresiones + 1
            """,
            (list(pauta_ids), conjunto_id, fecha),
        )

    async def sumar_clic(self, pauta_id: UUID, conjunto_id: UUID, fecha: date) -> None:
        await self._ejecutar(
            """
            INSERT INTO estadisticas_pauta (pauta_id, conjunto_id, fecha, clics_contacto)
            VALUES (%s, %s, %s, 1)
            ON CONFLICT (pauta_id, conjunto_id, fecha)
            DO UPDATE SET clics_contacto = estadisticas_pauta.clics_contacto + 1
            """,
            (pauta_id, conjunto_id, fecha),
        )

    async def estadisticas(self, tienda_id: UUID, desde: date) -> Sequence[EstadisticaMensual]:
        filas = await self._todos(
            """
            SELECT to_char(e.fecha, 'YYYY-MM') AS mes, e.conjunto_id, c.nombre AS conjunto_nombre,
                   sum(e.impresiones)::int AS impresiones,
                   sum(e.clics_contacto)::int AS clics_contacto
              FROM estadisticas_pauta e
              JOIN pautas_tienda p ON p.id = e.pauta_id
              JOIN conjuntos c ON c.id = e.conjunto_id
             WHERE p.tienda_id = %s AND e.fecha >= %s
             GROUP BY 1, e.conjunto_id, c.nombre
             ORDER BY 1 DESC, c.nombre
            """,
            (tienda_id, desde),
        )
        return [
            EstadisticaMensual(
                mes=f["mes"],
                conjunto_id=f["conjunto_id"],
                conjunto_nombre=f["conjunto_nombre"],
                impresiones=f["impresiones"],
                clics_contacto=f["clics_contacto"],
            )
            for f in filas
        ]

    async def oculta_tarjeta(self, usuario_id: UUID) -> bool:
        f = await self._uno(
            "SELECT oculta_tarjeta_inicio FROM preferencias_publicidad WHERE usuario_id = %s",
            (usuario_id,),
        )
        return bool(f and f["oculta_tarjeta_inicio"])

    async def guardar_preferencia(self, usuario_id: UUID, oculta: bool, ahora: datetime) -> None:
        await self._ejecutar(
            """
            INSERT INTO preferencias_publicidad (usuario_id, oculta_tarjeta_inicio, actualizada_en)
            VALUES (%s, %s, %s)
            ON CONFLICT (usuario_id) DO UPDATE
               SET oculta_tarjeta_inicio = EXCLUDED.oculta_tarjeta_inicio,
                   actualizada_en = EXCLUDED.actualizada_en
            """,
            (usuario_id, oculta, ahora),
        )

    # -- emprendimientos --------------------------------------------------------------------

    async def crear_emprendimiento(self, nuevo: NuevoEmprendimiento) -> UUID:
        d = nuevo.datos
        f = await self._uno_obligatorio(
            """
            INSERT INTO emprendimientos (
                conjunto_id, origen, unidad_id, usuario_id, nombre, responsable_nombre,
                categoria_id, descripcion, horario, whatsapp, telefono, sitio_web,
                mostrar_unidad, foto_ids, consentimiento_datos_en, declaracion_cumplimiento_en,
                creado_en, actualizado_en)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING id
            """,
            (
                nuevo.conjunto_id,
                d.origen,
                d.unidad_id,
                nuevo.usuario_id,
                d.nombre,
                d.responsable_nombre,
                d.categoria_id,
                d.descripcion,
                d.horario,
                d.contacto.whatsapp,
                d.contacto.telefono,
                d.contacto.sitio_web,
                d.mostrar_unidad,
                list(nuevo.foto_ids),
                nuevo.creado_en,
                nuevo.creado_en,
                nuevo.creado_en,
                nuevo.creado_en,
            ),
        )
        return UUID(str(f["id"]))

    async def emprendimiento(
        self, conjunto_id: UUID, emprendimiento_id: UUID, bloquear: bool = False
    ) -> Emprendimiento | None:
        bloqueo = " FOR UPDATE OF e" if bloquear else ""
        f = await self._uno(
            f"{_CONSULTA_EMPRENDIMIENTOS} WHERE e.conjunto_id = %s AND e.id = %s{bloqueo}",
            (conjunto_id, emprendimiento_id),
        )
        return _emprendimiento(f) if f else None

    async def emprendimientos(
        self,
        conjunto_id: UUID,
        estados: frozenset[EstadoEmprendimiento] | None,
        usuario_id: UUID | None = None,
    ) -> Sequence[Emprendimiento]:
        filtros = Filtros("e.conjunto_id = %s", conjunto_id)
        if estados is not None:
            filtros.y("e.estado = ANY(%s)", [str(e) for e in estados])
        if usuario_id is not None:
            filtros.y("e.usuario_id = %s", usuario_id)
        filas = await self._todos(
            f"{_CONSULTA_EMPRENDIMIENTOS} WHERE {filtros.sql} "
            "ORDER BY lower(c.nombre), lower(e.nombre), e.id",
            filtros.parametros,
        )
        return [_emprendimiento(f) for f in filas]

    async def cambiar_estado_emprendimiento(
        self,
        conjunto_id: UUID,
        emprendimiento_id: UUID,
        estado: EstadoEmprendimiento,
        revisado_por_id: UUID | None,
        motivo: str | None,
        ahora: datetime,
    ) -> None:
        await self._ejecutar(
            """
            UPDATE emprendimientos
               SET estado = %s, motivo = %s,
                   revisado_por_id = COALESCE(%s, revisado_por_id),
                   revisado_en = CASE WHEN %s::uuid IS NULL THEN revisado_en ELSE %s END,
                   actualizado_en = %s
             WHERE conjunto_id = %s AND id = %s
            """,
            (
                estado,
                motivo,
                revisado_por_id,
                revisado_por_id,
                ahora,
                ahora,
                conjunto_id,
                emprendimiento_id,
            ),
        )

    async def retirar_sin_residencia(
        self, conjunto_id: UUID, usuario_id: UUID, hoy: date, ahora: datetime
    ) -> Sequence[UUID]:
        filas = await self._todos(
            """
            UPDATE emprendimientos e SET estado = 'RETIRADO', actualizado_en = %(ahora)s
             WHERE e.conjunto_id = %(conjunto)s AND e.usuario_id = %(usuario)s
               AND e.estado IN ('PENDIENTE', 'PUBLICADO', 'PAUSADO')
               AND NOT EXISTS (
                   SELECT 1 FROM membresias m
                    WHERE m.usuario_id = e.usuario_id AND m.conjunto_id = e.conjunto_id
                      AND m.rol = 'RESIDENT' AND m.activo
                      AND m.fecha_inicio <= %(hoy)s
                      AND (m.fecha_fin IS NULL OR m.fecha_fin >= %(hoy)s)
                      AND (e.unidad_id IS NULL
                           OR (m.unidad_id = e.unidad_id AND m.reside_en_unidad)))
            RETURNING e.id
            """,
            {"ahora": ahora, "conjunto": conjunto_id, "usuario": usuario_id, "hoy": hoy},
        )
        return [f["id"] for f in filas]

    async def conjuntos_con_cerrados(self, ahora: datetime) -> Sequence[tuple[UUID, datetime]]:
        filas = await self._todos(
            """
            SELECT r.conjunto_id,
                   %(ahora)s::timestamptz
                       - make_interval(days => r.dias_emprendimientos_cerrados) AS antes_de
              FROM configuracion_retencion r
             WHERE EXISTS (
                   SELECT 1 FROM emprendimientos e
                    WHERE e.conjunto_id = r.conjunto_id AND e.anonimizado_en IS NULL
                      AND e.estado IN ('RECHAZADO', 'RETIRADO')
                      AND e.actualizado_en < %(ahora)s::timestamptz
                          - make_interval(days => r.dias_emprendimientos_cerrados))
            """,
            {"ahora": ahora},
        )
        return [(f["conjunto_id"], f["antes_de"]) for f in filas]

    async def anonimizar_cerrados(
        self, conjunto_id: UUID, antes_de: datetime, ahora: datetime
    ) -> Sequence[Sequence[UUID]]:
        filas = await self._todos(
            """
            WITH objetivo AS (
                SELECT id, foto_ids FROM emprendimientos
                 WHERE conjunto_id = %(conjunto)s AND anonimizado_en IS NULL
                   AND estado IN ('RECHAZADO', 'RETIRADO') AND actualizado_en < %(antes)s
                   FOR UPDATE)
            UPDATE emprendimientos e
               SET whatsapp = NULL, telefono = NULL, sitio_web = NULL, foto_ids = '{}',
                   anonimizado_en = %(ahora)s
              FROM objetivo o
             WHERE e.id = o.id
            RETURNING o.foto_ids
            """,
            {"conjunto": conjunto_id, "antes": antes_de, "ahora": ahora},
        )
        return [tuple(f["foto_ids"]) for f in filas]

    # -- reportes ---------------------------------------------------------------------------

    async def crear_reporte(self, nuevo: NuevoReporte) -> bool:
        return (
            await self._ejecutar(
                """
                INSERT INTO reportes_publicacion (
                    conjunto_id, tipo_publicacion, publicacion_id, usuario_id, motivo, creado_en)
                VALUES (%s, %s, %s, %s, %s, %s)
                ON CONFLICT (conjunto_id, tipo_publicacion, publicacion_id, usuario_id)
                   WHERE estado = 'ABIERTO' DO NOTHING
                """,
                (
                    nuevo.conjunto_id,
                    nuevo.tipo,
                    nuevo.publicacion_id,
                    nuevo.usuario_id,
                    nuevo.motivo,
                    nuevo.creado_en,
                ),
            )
            == 1
        )

    async def reportes_abiertos(
        self, conjunto_id: UUID, tipo: TipoPublicacion, publicacion_id: UUID
    ) -> int:
        f = await self._uno_obligatorio(
            """
            SELECT count(DISTINCT usuario_id) AS total FROM reportes_publicacion
             WHERE conjunto_id = %s AND tipo_publicacion = %s AND publicacion_id = %s
               AND estado = 'ABIERTO'
            """,
            (conjunto_id, tipo, publicacion_id),
        )
        return int(f["total"])

    async def reportes(
        self,
        tipo: TipoPublicacion,
        conjunto_id: UUID | None,
        estados: frozenset[EstadoReporte] | None,
    ) -> Sequence[Reporte]:
        filtros = Filtros("r.tipo_publicacion = %s", tipo)
        if conjunto_id is not None:
            filtros.y("r.conjunto_id = %s", conjunto_id)
        if estados is not None:
            filtros.y("r.estado = ANY(%s)", [str(e) for e in estados])
        filas = await self._todos(
            f"{_CONSULTA_REPORTES} WHERE {filtros.sql} ORDER BY r.creado_en DESC, r.id",
            filtros.parametros,
        )
        return [_reporte(f) for f in filas]

    async def reporte(self, reporte_id: UUID, bloquear: bool = False) -> Reporte | None:
        bloqueo = " FOR UPDATE OF r" if bloquear else ""
        f = await self._uno(f"{_CONSULTA_REPORTES} WHERE r.id = %s{bloqueo}", (reporte_id,))
        return _reporte(f) if f else None

    async def atender_reporte(
        self,
        reporte_id: UUID,
        estado: EstadoReporte,
        usuario_id: UUID,
        respuesta: str,
        ahora: datetime,
    ) -> None:
        await self._ejecutar(
            """
            UPDATE reportes_publicacion
               SET estado = %s, atendido_por_id = %s, atendido_en = %s, respuesta = %s
             WHERE id = %s
            """,
            (estado, usuario_id, ahora, respuesta, reporte_id),
        )

    async def atender_reportes_de(
        self,
        conjunto_id: UUID,
        tipo: TipoPublicacion,
        publicacion_id: UUID,
        usuario_id: UUID,
        respuesta: str,
        ahora: datetime,
    ) -> int:
        return await self._ejecutar(
            """
            UPDATE reportes_publicacion
               SET estado = 'ATENDIDO', atendido_por_id = %s, atendido_en = %s, respuesta = %s
             WHERE conjunto_id = %s AND tipo_publicacion = %s AND publicacion_id = %s
               AND estado = 'ABIERTO'
            """,
            (usuario_id, ahora, respuesta, conjunto_id, tipo, publicacion_id),
        )
