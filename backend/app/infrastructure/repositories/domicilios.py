"""Repositorio PostgreSQL de la integración abierta de domicilios (Fase 18)."""

from collections.abc import Sequence
from datetime import datetime, timedelta
from uuid import UUID

from psycopg.types.json import Jsonb

from app.domain.domicilios import (
    ActualizacionPedido,
    AppDomicilios,
    AppEnConjunto,
    ConfiguracionDomicilios,
    DomicilioEsperado,
    EnvioPendiente,
    EventoDomicilios,
    EventoEntrante,
    EventoSaliente,
    NuevaApp,
    NuevaVinculacion,
    NuevoDomicilio,
    Vinculacion,
)
from app.domain.enums import (
    DireccionEvento,
    EstadoAppDomicilios,
    EstadoDomicilio,
    EstadoEventoDomicilios,
    OrigenDomicilio,
)
from app.infrastructure.repositories.base import ETIQUETA_UNIDAD, Fila, RepositorioBase

_VINCULACION = f"""
    SELECT v.*, p.nombre AS app_nombre, {ETIQUETA_UNIDAD}
      FROM vinculaciones_domicilios v
      JOIN proveedores_domicilios p ON p.id = v.proveedor_id
      JOIN unidades un ON un.id = v.unidad_id
"""

_DOMICILIO = f"""
    SELECT d.*, COALESCE(p.nombre, d.aplicacion) AS app_nombre, {ETIQUETA_UNIDAD}
      FROM domicilios_esperados d
      JOIN unidades un ON un.id = d.unidad_id
      LEFT JOIN proveedores_domicilios p ON p.id = d.proveedor_id
"""


def _app(f: Fila) -> AppDomicilios:
    return AppDomicilios(
        id=f["id"],
        nombre=f["nombre"],
        url_eventos=f["url_eventos"],
        secreto_ref=f["secreto_ref"],
        secreto_pista=f["secreto_pista"],
        estado=EstadoAppDomicilios(f["estado"]),
        creado_en=f["creado_en"],
    )


def _vinculacion(f: Fila) -> Vinculacion:
    return Vinculacion(
        id=f["id"],
        usuario_id=f["usuario_id"],
        conjunto_id=f["conjunto_id"],
        unidad_id=f["unidad_id"],
        unidad_etiqueta=f["unidad_etiqueta"],
        app_id=f["proveedor_id"],
        app_nombre=f["app_nombre"],
        identificador_entrega=f["identificador_entrega"],
        codigo_vence_en=f["codigo_vence_en"],
        consentimiento_en=f["consentimiento_en"],
        vinculada_en=f["vinculada_en"],
        revocada_en=f["revocada_en"],
    )


def _domicilio(f: Fila) -> DomicilioEsperado:
    return DomicilioEsperado(
        id=f["id"],
        conjunto_id=f["conjunto_id"],
        unidad_id=f["unidad_id"],
        unidad_etiqueta=f["unidad_etiqueta"],
        origen=OrigenDomicilio(f["origen"]),
        app_id=f["proveedor_id"],
        aplicacion=f["app_nombre"],
        vinculacion_id=f["vinculacion_id"],
        referencia_pedido=f["referencia_pedido"],
        comercio=f["comercio"],
        domiciliario_nombre=f["domiciliario_nombre"],
        domiciliario_documento=f["domiciliario_documento"],
        placa=f["placa"],
        llegada_estimada=f["llegada_estimada"],
        desde=f["desde"],
        vence_en=f["vence_en"],
        estado=EstadoDomicilio(f["estado"]),
        registro_acceso_id=f["registro_acceso_id"],
        creado_en=f["creado_en"],
    )


class RepositorioDomiciliosPostgres(RepositorioBase):
    # -- apps (plataforma) ------------------------------------------------------------------

    async def apps(self) -> Sequence[AppDomicilios]:
        filas = await self._todos("SELECT * FROM proveedores_domicilios ORDER BY lower(nombre)")
        return [_app(f) for f in filas]

    async def app(self, app_id: UUID) -> AppDomicilios | None:
        f = await self._uno("SELECT * FROM proveedores_domicilios WHERE id = %s", (app_id,))
        return _app(f) if f else None

    async def nombre_en_uso(self, nombre: str, excepto: UUID | None) -> bool:
        f = await self._uno(
            """
            SELECT 1 FROM proveedores_domicilios
             WHERE lower(nombre) = lower(%s) AND id IS DISTINCT FROM %s
            """,
            (nombre, excepto),
        )
        return f is not None

    async def crear_app(self, nueva: NuevaApp) -> AppDomicilios:
        f = await self._uno_obligatorio(
            """
            INSERT INTO proveedores_domicilios
                   (nombre, url_eventos, secreto_ref, secreto_pista, creado_por_id, creado_en)
            VALUES (%s, %s, %s, %s, %s, %s)
            RETURNING *
            """,
            (
                nueva.nombre,
                nueva.url_eventos,
                nueva.secreto_ref,
                nueva.secreto_pista,
                nueva.creado_por_id,
                nueva.creado_en,
            ),
        )
        return _app(f)

    async def actualizar_app(self, app_id: UUID, nombre: str, url_eventos: str) -> None:
        await self._ejecutar(
            "UPDATE proveedores_domicilios SET nombre = %s, url_eventos = %s WHERE id = %s",
            (nombre, url_eventos, app_id),
        )

    async def cambiar_estado_app(self, app_id: UUID, estado: EstadoAppDomicilios) -> None:
        await self._ejecutar(
            "UPDATE proveedores_domicilios SET estado = %s WHERE id = %s", (estado.value, app_id)
        )

    async def cambiar_secreto_app(self, app_id: UUID, referencia: str, pista: str) -> None:
        await self._ejecutar(
            """
            UPDATE proveedores_domicilios SET secreto_ref = %s, secreto_pista = %s WHERE id = %s
            """,
            (referencia, pista, app_id),
        )

    async def apps_activas(self, ids: Sequence[UUID]) -> frozenset[UUID]:
        filas = await self._todos(
            "SELECT id FROM proveedores_domicilios WHERE id = ANY(%s) AND estado = 'ACTIVO'",
            (list(ids),),
        )
        return frozenset(f["id"] for f in filas)

    # -- configuración del conjunto ---------------------------------------------------------

    async def configuracion(self, conjunto_id: UUID) -> ConfiguracionDomicilios:
        f = await self._uno_obligatorio(
            """
            SELECT c.margen_minutos, COALESCE(
                       (SELECT array_agg(a.proveedor_id ORDER BY a.proveedor_id)
                          FROM proveedores_domicilios_conjunto a
                         WHERE a.conjunto_id = c.conjunto_id),
                       '{}') AS aceptadas
              FROM configuracion_domicilios c
             WHERE c.conjunto_id = %s
            """,
            (conjunto_id,),
        )
        return ConfiguracionDomicilios(
            conjunto_id=conjunto_id,
            margen_minutos=f["margen_minutos"],
            apps_aceptadas=tuple(f["aceptadas"]),
        )

    async def guardar_configuracion(self, c: ConfiguracionDomicilios, ahora: datetime) -> None:
        await self._ejecutar(
            "UPDATE configuracion_domicilios SET margen_minutos = %s WHERE conjunto_id = %s",
            (c.margen_minutos, c.conjunto_id),
        )
        aceptadas = list(c.apps_aceptadas)
        await self._ejecutar(
            """
            DELETE FROM proveedores_domicilios_conjunto
             WHERE conjunto_id = %s AND NOT proveedor_id = ANY(%s)
            """,
            (c.conjunto_id, aceptadas),
        )
        await self._ejecutar(
            """
            INSERT INTO proveedores_domicilios_conjunto (conjunto_id, proveedor_id, aceptado_en)
            SELECT %s, unnest(%s::uuid[]), %s
            ON CONFLICT (conjunto_id, proveedor_id) DO NOTHING
            """,
            (c.conjunto_id, aceptadas, ahora),
        )

    async def acepta(self, conjunto_id: UUID, app_id: UUID) -> bool:
        f = await self._uno(
            """
            SELECT 1 FROM proveedores_domicilios_conjunto a
              JOIN proveedores_domicilios p ON p.id = a.proveedor_id AND p.estado = 'ACTIVO'
             WHERE a.conjunto_id = %s AND a.proveedor_id = %s
            """,
            (conjunto_id, app_id),
        )
        return f is not None

    async def apps_del_conjunto(self, conjunto_id: UUID) -> Sequence[AppEnConjunto]:
        filas = await self._todos(
            """
            SELECT p.id, p.nombre, a.proveedor_id IS NOT NULL AS aceptada
              FROM proveedores_domicilios p
              LEFT JOIN proveedores_domicilios_conjunto a
                     ON a.proveedor_id = p.id AND a.conjunto_id = %s
             WHERE p.estado = 'ACTIVO'
             ORDER BY lower(p.nombre)
            """,
            (conjunto_id,),
        )
        return [AppEnConjunto(f["id"], f["nombre"], f["aceptada"]) for f in filas]

    # -- vinculaciones ----------------------------------------------------------------------

    async def crear_vinculacion(self, nueva: NuevaVinculacion) -> Vinculacion | None:
        f = await self._uno(
            """
            INSERT INTO vinculaciones_domicilios
                   (usuario_id, conjunto_id, unidad_id, proveedor_id, codigo_hash,
                    codigo_vence_en, consentimiento_en)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (proveedor_id, codigo_hash) WHERE codigo_hash IS NOT NULL DO NOTHING
            RETURNING id
            """,
            (
                nueva.usuario_id,
                nueva.conjunto_id,
                nueva.unidad_id,
                nueva.app_id,
                nueva.codigo_hash,
                nueva.codigo_vence_en,
                nueva.consentimiento_en,
            ),
        )
        return await self.vinculacion(f["id"]) if f else None

    async def descartar_codigos(
        self, usuario_id: UUID, unidad_id: UUID, app_id: UUID, ahora: datetime
    ) -> None:
        await self._ejecutar(
            """
            UPDATE vinculaciones_domicilios
               SET revocada_en = %s, codigo_hash = NULL, codigo_vence_en = NULL
             WHERE usuario_id = %s AND unidad_id = %s AND proveedor_id = %s
               AND vinculada_en IS NULL AND revocada_en IS NULL
            """,
            (ahora, usuario_id, unidad_id, app_id),
        )

    async def vinculacion(self, vinculacion_id: UUID) -> Vinculacion | None:
        f = await self._uno(f"{_VINCULACION} WHERE v.id = %s", (vinculacion_id,))
        return _vinculacion(f) if f else None

    async def vinculaciones(self, usuario_id: UUID, conjunto_id: UUID) -> Sequence[Vinculacion]:
        filas = await self._todos(
            f"""
            {_VINCULACION}
             WHERE v.usuario_id = %s AND v.conjunto_id = %s AND v.revocada_en IS NULL
             ORDER BY v.consentimiento_en DESC
            """,
            (usuario_id, conjunto_id),
        )
        return [_vinculacion(f) for f in filas]

    async def vinculada_vigente(self, usuario_id: UUID, unidad_id: UUID, app_id: UUID) -> bool:
        f = await self._uno(
            """
            SELECT 1 FROM vinculaciones_domicilios
             WHERE usuario_id = %s AND unidad_id = %s AND proveedor_id = %s
               AND vinculada_en IS NOT NULL AND revocada_en IS NULL
            """,
            (usuario_id, unidad_id, app_id),
        )
        return f is not None

    async def revocar(self, vinculacion_id: UUID, ahora: datetime) -> bool:
        return (
            await self._ejecutar(
                """
                UPDATE vinculaciones_domicilios
                   SET revocada_en = %s, codigo_hash = NULL, codigo_vence_en = NULL
                 WHERE id = %s AND revocada_en IS NULL
                """,
                (ahora, vinculacion_id),
            )
            == 1
        )

    async def canjear(
        self, app_id: UUID, codigo_hash: str, identificador: str, ahora: datetime
    ) -> Vinculacion | None:
        f = await self._uno(
            """
            UPDATE vinculaciones_domicilios
               SET identificador_entrega = %s, vinculada_en = %s,
                   codigo_hash = NULL, codigo_vence_en = NULL
             WHERE proveedor_id = %s AND codigo_hash = %s AND codigo_vence_en > %s
               AND vinculada_en IS NULL AND revocada_en IS NULL
            RETURNING id
            """,
            (identificador, ahora, app_id, codigo_hash, ahora),
        )
        return await self.vinculacion(f["id"]) if f else None

    async def por_identificador(self, app_id: UUID, identificador: str) -> Vinculacion | None:
        f = await self._uno(
            f"""
            {_VINCULACION}
             WHERE v.proveedor_id = %s AND v.identificador_entrega = %s
               AND v.vinculada_en IS NOT NULL AND v.revocada_en IS NULL
            """,
            (app_id, identificador),
        )
        return _vinculacion(f) if f else None

    # -- domicilios esperados ---------------------------------------------------------------

    async def crear_domicilio(self, nuevo: NuevoDomicilio) -> DomicilioEsperado | None:
        f = await self._uno(
            """
            INSERT INTO domicilios_esperados
                   (conjunto_id, unidad_id, origen, proveedor_id, vinculacion_id,
                    referencia_pedido, aplicacion, comercio, domiciliario_nombre,
                    domiciliario_documento, placa, llegada_estimada, desde, vence_en,
                    creado_por_id, creado_en)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (proveedor_id, referencia_pedido) WHERE origen = 'INTEGRACION'
            DO NOTHING
            RETURNING id
            """,
            (
                nuevo.conjunto_id,
                nuevo.unidad_id,
                nuevo.origen.value,
                nuevo.app_id,
                nuevo.vinculacion_id,
                nuevo.referencia_pedido,
                nuevo.aplicacion,
                nuevo.comercio,
                nuevo.domiciliario_nombre,
                nuevo.domiciliario_documento,
                nuevo.placa,
                nuevo.llegada_estimada,
                nuevo.desde,
                nuevo.vence_en,
                nuevo.creado_por_id,
                nuevo.creado_en,
            ),
        )
        return await self.domicilio(nuevo.conjunto_id, f["id"]) if f else None

    async def domicilio(
        self, conjunto_id: UUID, domicilio_id: UUID, bloquear: bool = False
    ) -> DomicilioEsperado | None:
        bloqueo = " FOR UPDATE OF d" if bloquear else ""
        f = await self._uno(
            f"{_DOMICILIO} WHERE d.conjunto_id = %s AND d.id = %s{bloqueo}",
            (conjunto_id, domicilio_id),
        )
        return _domicilio(f) if f else None

    async def vigentes(
        self,
        conjunto_id: UUID,
        ahora: datetime,
        unidades: Sequence[UUID] | None,
        *,
        incluir_futuros: bool,
        adentro_desde: datetime,
    ) -> Sequence[DomicilioEsperado]:
        filtro_unidades = "" if unidades is None else " AND d.unidad_id = ANY(%(unidades)s)"
        filas = await self._todos(
            f"""
            {_DOMICILIO}
             WHERE d.conjunto_id = %(conjunto)s
               AND ((d.estado = 'ESPERADO' AND d.vence_en > %(ahora)s
                     AND (%(futuros)s OR d.desde <= %(ahora)s))
                    OR (d.estado = 'INGRESO' AND EXISTS (
                            SELECT 1 FROM registros_acceso r
                             WHERE r.id = d.registro_acceso_id
                               AND r.hora_entrada > %(adentro)s)))
               {filtro_unidades}
             ORDER BY d.estado DESC, COALESCE(d.llegada_estimada, d.desde), d.creado_en
            """,
            {
                "conjunto": conjunto_id,
                "ahora": ahora,
                "futuros": incluir_futuros,
                "adentro": adentro_desde,
                "unidades": list(unidades or []),
            },
        )
        return [_domicilio(f) for f in filas]

    async def domicilio_de_pedido(
        self, app_id: UUID, referencia: str, bloquear: bool = False
    ) -> DomicilioEsperado | None:
        bloqueo = " FOR UPDATE OF d" if bloquear else ""
        f = await self._uno(
            f"""
            {_DOMICILIO}
             WHERE d.proveedor_id = %s AND d.referencia_pedido = %s
               AND d.origen = 'INTEGRACION'{bloqueo}
            """,
            (app_id, referencia),
        )
        return _domicilio(f) if f else None

    async def actualizar_pedido(self, domicilio_id: UUID, datos: ActualizacionPedido) -> None:
        await self._ejecutar(
            """
            UPDATE domicilios_esperados
               SET comercio = %s, domiciliario_nombre = %s, domiciliario_documento = %s,
                   placa = %s, llegada_estimada = %s, vence_en = %s
             WHERE id = %s AND estado = 'ESPERADO'
            """,
            (
                datos.comercio,
                datos.domiciliario_nombre,
                datos.domiciliario_documento,
                datos.placa,
                datos.llegada_estimada,
                datos.vence_en,
                domicilio_id,
            ),
        )

    async def marcar_cancelado(
        self, app_id: UUID, referencia: str, vinculacion_id: UUID, ahora: datetime
    ) -> None:
        await self._ejecutar(
            """
            INSERT INTO pedidos_domicilios_cancelados
                   (proveedor_id, referencia_pedido, vinculacion_id, cancelado_en)
            VALUES (%s, %s, %s, %s)
            ON CONFLICT (proveedor_id, referencia_pedido) DO NOTHING
            """,
            (app_id, referencia, vinculacion_id, ahora),
        )

    async def pedido_cancelado(self, app_id: UUID, referencia: str) -> bool:
        f = await self._uno(
            """
            SELECT 1 FROM pedidos_domicilios_cancelados
             WHERE proveedor_id = %s AND referencia_pedido = %s
            """,
            (app_id, referencia),
        )
        return f is not None

    async def cancelar_de_vinculacion(self, vinculacion_id: UUID) -> int:
        return await self._ejecutar(
            """
            UPDATE domicilios_esperados SET estado = 'CANCELADO'
             WHERE vinculacion_id = %s AND estado = 'ESPERADO'
            """,
            (vinculacion_id,),
        )

    async def cancelar_pedido(self, vinculacion_id: UUID, referencia: str) -> int:
        return await self._ejecutar(
            """
            UPDATE domicilios_esperados SET estado = 'CANCELADO'
             WHERE vinculacion_id = %s AND referencia_pedido = %s AND estado = 'ESPERADO'
            """,
            (vinculacion_id, referencia),
        )

    async def cambiar_estado(
        self,
        domicilio_id: UUID,
        estado: EstadoDomicilio,
        registro_acceso_id: UUID | None = None,
    ) -> None:
        await self._ejecutar(
            """
            UPDATE domicilios_esperados
               SET estado = %s, registro_acceso_id = COALESCE(%s, registro_acceso_id)
             WHERE id = %s
            """,
            (estado.value, registro_acceso_id, domicilio_id),
        )

    async def salida_de_acceso(
        self, conjunto_id: UUID, registro_acceso_id: UUID
    ) -> DomicilioEsperado | None:
        f = await self._uno(
            """
            UPDATE domicilios_esperados SET estado = 'SALIDA'
             WHERE conjunto_id = %s AND registro_acceso_id = %s AND estado = 'INGRESO'
            RETURNING id
            """,
            (conjunto_id, registro_acceso_id),
        )
        return await self.domicilio(conjunto_id, f["id"]) if f else None

    async def vencer(self, ahora: datetime) -> int:
        return await self._ejecutar(
            """
            UPDATE domicilios_esperados SET estado = 'VENCIDO'
             WHERE estado = 'ESPERADO' AND vence_en <= %s
            """,
            (ahora,),
        )

    async def cerrar_adentro(self, entrada_hasta: datetime) -> int:
        return await self._ejecutar(
            """
            UPDATE domicilios_esperados d SET estado = 'SALIDA'
              FROM registros_acceso r
             WHERE r.id = d.registro_acceso_id AND d.estado = 'INGRESO'
               AND r.hora_entrada <= %s
            """,
            (entrada_hasta,),
        )

    async def anonimizar(self, conjunto_id: UUID, antes_de: datetime, ahora: datetime) -> int:
        return await self._ejecutar(
            """
            UPDATE domicilios_esperados
               SET domiciliario_nombre = NULL, domiciliario_documento = NULL, placa = NULL,
                   anonimizado_en = %s
             WHERE conjunto_id = %s AND creado_en < %s AND anonimizado_en IS NULL
               AND estado <> 'ESPERADO'
            """,
            (ahora, conjunto_id, antes_de),
        )

    # -- eventos ----------------------------------------------------------------------------

    async def registrar_entrante(
        self, app_id: UUID, evento: EventoEntrante, ahora: datetime
    ) -> UUID | None:
        f = await self._uno(
            """
            INSERT INTO eventos_domicilios
                   (proveedor_id, direccion, evento_id, tipo, cuerpo, estado, creado_en,
                    actualizado_en)
            VALUES (%s, 'ENTRANTE', %s, %s, %s, 'RECIBIDO', %s, %s)
            ON CONFLICT (proveedor_id, direccion, evento_id) DO NOTHING
            RETURNING id
            """,
            (app_id, evento.evento_id, evento.tipo.value, Jsonb(evento.registro()), ahora, ahora),
        )
        return f["id"] if f else None

    async def cerrar_entrante(
        self, registro_id: UUID, estado: EstadoEventoDomicilios, error: str | None, ahora: datetime
    ) -> None:
        await self._ejecutar(
            """
            UPDATE eventos_domicilios SET estado = %s, error = %s, actualizado_en = %s
             WHERE id = %s
            """,
            (estado.value, error, ahora, registro_id),
        )

    async def encolar(self, app_id: UUID, evento: EventoSaliente, ahora: datetime) -> None:
        await self._ejecutar(
            """
            INSERT INTO eventos_domicilios
                   (proveedor_id, direccion, evento_id, tipo, cuerpo, estado, proximo_intento,
                    creado_en, actualizado_en)
            VALUES (%s, 'SALIENTE', %s, %s, %s, 'PENDIENTE_ENVIO', %s, %s, %s)
            """,
            (
                app_id,
                evento.evento_id,
                evento.tipo.value,
                Jsonb(evento.cuerpo()),
                ahora,
                ahora,
                ahora,
            ),
        )

    async def descartar_envios_suspendidas(self, ahora: datetime, motivo: str) -> int:
        return await self._ejecutar(
            """
            UPDATE eventos_domicilios e
               SET estado = 'FALLIDO', error = %s, proximo_intento = NULL, tomado_en = NULL,
                   actualizado_en = %s
              FROM proveedores_domicilios p
             WHERE p.id = e.proveedor_id AND p.estado <> 'ACTIVO'
               AND e.estado = 'PENDIENTE_ENVIO'
            """,
            (motivo, ahora),
        )

    async def descartar_envios_de(
        self, app_id: UUID, identificador: str, motivo: str, ahora: datetime
    ) -> int:
        return await self._ejecutar(
            """
            UPDATE eventos_domicilios
               SET estado = 'FALLIDO', error = %s, proximo_intento = NULL, tomado_en = NULL,
                   actualizado_en = %s
             WHERE proveedor_id = %s AND direccion = 'SALIENTE' AND estado = 'PENDIENTE_ENVIO'
               AND cuerpo -> 'datos' ->> 'identificadorEntrega' = %s
            """,
            (motivo, ahora, app_id, identificador),
        )

    async def tomar_envio(self, ahora: datetime, minutos_abandono: int) -> EnvioPendiente | None:
        f = await self._uno(
            """
            UPDATE eventos_domicilios e SET tomado_en = %(ahora)s
              FROM proveedores_domicilios p
             WHERE e.id = (
                   SELECT c.id FROM eventos_domicilios c
                     JOIN proveedores_domicilios a ON a.id = c.proveedor_id AND a.estado = 'ACTIVO'
                    WHERE c.estado = 'PENDIENTE_ENVIO' AND c.proximo_intento <= %(ahora)s
                      AND (c.tomado_en IS NULL OR c.tomado_en < %(abandono)s)
                    ORDER BY c.proximo_intento
                    LIMIT 1
                    FOR UPDATE OF c SKIP LOCKED)
               AND p.id = e.proveedor_id AND p.estado = 'ACTIVO'
            RETURNING e.id, e.proveedor_id, e.cuerpo, e.intentos, p.url_eventos, p.secreto_ref
            """,
            {"ahora": ahora, "abandono": ahora - timedelta(minutes=minutos_abandono)},
        )
        if f is None:
            return None
        return EnvioPendiente(
            id=f["id"],
            app_id=f["proveedor_id"],
            url_eventos=f["url_eventos"],
            secreto_ref=f["secreto_ref"],
            cuerpo=dict(f["cuerpo"]),
            intentos=f["intentos"],
        )

    async def cerrar_envio(
        self,
        registro_id: UUID,
        estado: EstadoEventoDomicilios,
        error: str | None,
        proximo_intento: datetime | None,
        ahora: datetime,
    ) -> None:
        await self._ejecutar(
            """
            UPDATE eventos_domicilios
               SET estado = %s, error = %s, proximo_intento = %s, intentos = intentos + 1,
                   tomado_en = NULL, actualizado_en = %s
             WHERE id = %s
            """,
            (estado.value, error, proximo_intento, ahora, registro_id),
        )

    async def purgar(self, app_id: UUID, antes_de: datetime) -> int:
        eventos = await self._ejecutar(
            """
            DELETE FROM eventos_domicilios
             WHERE proveedor_id = %s AND actualizado_en < %s
               AND estado IN ('PROCESADO', 'RECHAZADO', 'ENVIADO', 'FALLIDO')
            """,
            (app_id, antes_de),
        )
        cancelados = await self._ejecutar(
            """
            DELETE FROM pedidos_domicilios_cancelados
             WHERE proveedor_id = %s AND cancelado_en < %s
            """,
            (app_id, antes_de),
        )
        return eventos + cancelados

    async def eventos(self, app_id: UUID | None, limite: int) -> Sequence[EventoDomicilios]:
        filas = await self._todos(
            """
            SELECT e.*, p.nombre AS app_nombre
              FROM eventos_domicilios e
              JOIN proveedores_domicilios p ON p.id = e.proveedor_id
             WHERE %(app)s::uuid IS NULL OR e.proveedor_id = %(app)s
             ORDER BY e.creado_en DESC, e.id
             LIMIT %(limite)s
            """,
            {"app": app_id, "limite": limite},
        )
        return [
            EventoDomicilios(
                id=f["id"],
                app_id=f["proveedor_id"],
                app_nombre=f["app_nombre"],
                direccion=DireccionEvento(f["direccion"]),
                evento_id=f["evento_id"],
                tipo=f["tipo"],
                estado=EstadoEventoDomicilios(f["estado"]),
                intentos=f["intentos"],
                error=f["error"],
                creado_en=f["creado_en"],
                actualizado_en=f["actualizado_en"],
            )
            for f in filas
        ]
