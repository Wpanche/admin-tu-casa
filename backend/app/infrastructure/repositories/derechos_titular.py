"""«Mis datos» en PostgreSQL: solicitudes de los titulares, copias de sus datos y supresión.

Las consultas de la copia de datos nombran cada columna: solo sale lo que es del titular (no
los códigos internos, las llaves del almacén ni los datos de terceros que no le corresponden).
"""

from collections.abc import Collection, Mapping, Sequence
from datetime import date, datetime
from uuid import UUID

from app.domain.derechos_titular import (
    NOMBRE_SUPRIMIDO,
    TEXTO_SUPRIMIDO,
    ConfiguracionDerechos,
    ConjuntoDelTitular,
    EstadoExportacion,
    EstadoSolicitudTitular,
    Exportacion,
    NuevaSolicitudTitular,
    SolicitudPorVencer,
    SolicitudTitular,
    TipoSolicitudTitular,
)
from app.domain.enums import EstadoSancion
from app.domain.puertos_derechos_titular import (
    ObligacionesTitular,
    ProcesoAbierto,
    Registro,
    ResultadoAnonimizacion,
    SaldoUnidad,
)
from app.infrastructure.repositories.base import ETIQUETA_UNIDAD, Fila, RepositorioBase

_TIPO_CONSECUTIVO = "SOLICITUD_TITULAR"
# Etiqueta de la unidad en los registros exportados (requiere el alias ``un``).
_UNIDAD = ETIQUETA_UNIDAD.replace("unidad_etiqueta", "unidad")
_PROCESOS_ABIERTOS = [
    str(e) for e in EstadoSancion if e not in {EstadoSancion.ARCHIVADO, EstadoSancion.EN_FIRME}
]

_SOLICITUD = """
    SELECT s.id, s.conjunto_id, c.nombre AS conjunto_nombre, s.titular_id,
           t.nombre_completo AS titular_nombre, t.email::text AS titular_email, s.anio, s.numero,
           s.tipo, s.descripcion, s.estado, s.radicada_en, s.vence_el, s.prorrogada_en,
           s.motivo_prorroga, s.respuesta, r.nombre_completo AS respondida_por_nombre,
           s.resuelta_en, s.conservado, s.supresion_aplicada_en
      FROM solicitudes_titular s
      JOIN usuarios t ON t.id = s.titular_id
      LEFT JOIN conjuntos c ON c.id = s.conjunto_id
      LEFT JOIN usuarios r ON r.id = s.respondida_por_id
"""

_EXPORTACION = """
    id, usuario_id, estado, solicitada_en, lista_en, expira_en, llave, tamano_bytes, intentos,
    ultimo_error
"""


def _solicitud(f: Fila) -> SolicitudTitular:
    return SolicitudTitular(
        id=f["id"],
        conjunto_id=f["conjunto_id"],
        conjunto_nombre=f["conjunto_nombre"],
        titular_id=f["titular_id"],
        titular_nombre=f["titular_nombre"],
        titular_email=f["titular_email"],
        anio=f["anio"],
        numero=f["numero"],
        tipo=TipoSolicitudTitular(f["tipo"]),
        descripcion=f["descripcion"],
        estado=EstadoSolicitudTitular(f["estado"]),
        radicada_en=f["radicada_en"],
        vence_el=f["vence_el"],
        prorrogada_en=f["prorrogada_en"],
        motivo_prorroga=f["motivo_prorroga"],
        respuesta=f["respuesta"],
        respondida_por_nombre=f["respondida_por_nombre"],
        resuelta_en=f["resuelta_en"],
        conservado=tuple(f["conservado"]),
        supresion_aplicada_en=f["supresion_aplicada_en"],
    )


def _exportacion(f: Fila) -> Exportacion:
    return Exportacion(
        id=f["id"],
        usuario_id=f["usuario_id"],
        estado=EstadoExportacion(f["estado"]),
        solicitada_en=f["solicitada_en"],
        lista_en=f["lista_en"],
        expira_en=f["expira_en"],
        llave=f["llave"],
        tamano_bytes=f["tamano_bytes"],
        intentos=f["intentos"],
        ultimo_error=f["ultimo_error"],
    )


def _registros(filas: Sequence[Fila]) -> list[Registro]:
    return [dict(f) for f in filas]


class RepositorioDerechosTitularPostgres(RepositorioBase):
    # -- configuración --------------------------------------------------------------------

    async def configuracion(self) -> ConfiguracionDerechos:
        columnas = """
            dias_habiles_consulta, dias_habiles_reclamo, dias_habiles_prorroga_consulta,
            dias_habiles_prorroga_reclamo, dias_habiles_aviso_vencimiento,
            dias_retencion_exportacion, minutos_enlace_exportacion
        """
        f = await self._uno(f"SELECT {columnas} FROM configuracion_derechos_titular")
        if f is None:
            # La migración crea la fila; si falta, vuelve con los valores por defecto de la
            # tabla (los plazos legales), nunca con valores escritos en el código.
            f = await self._uno_obligatorio(
                f"""
                INSERT INTO configuracion_derechos_titular DEFAULT VALUES
                ON CONFLICT (id) DO UPDATE SET id = EXCLUDED.id
                RETURNING {columnas}
                """
            )
        return ConfiguracionDerechos(**f)

    # -- solicitudes ----------------------------------------------------------------------

    async def _siguiente_numero(self, conjunto_id: UUID | None, anio: int) -> int:
        """Número siguiente sin colisiones bajo concurrencia (bloquea la fila del contador)."""
        if conjunto_id is None:
            fila = await self._uno_obligatorio(
                """
                INSERT INTO consecutivos_plataforma (tipo, anio, ultimo) VALUES (%s, %s, 1)
                ON CONFLICT (tipo, anio) DO UPDATE SET ultimo = consecutivos_plataforma.ultimo + 1
                RETURNING ultimo
                """,
                (_TIPO_CONSECUTIVO, anio),
            )
        else:
            fila = await self._uno_obligatorio(
                """
                INSERT INTO consecutivos (conjunto_id, tipo, anio, ultimo) VALUES (%s, %s, %s, 1)
                ON CONFLICT (conjunto_id, tipo, anio) DO UPDATE SET ultimo = consecutivos.ultimo + 1
                RETURNING ultimo
                """,
                (conjunto_id, _TIPO_CONSECUTIVO, anio),
            )
        return int(fila["ultimo"])

    async def crear(self, nueva: NuevaSolicitudTitular) -> SolicitudTitular:
        numero = await self._siguiente_numero(nueva.conjunto_id, nueva.anio)
        fila = await self._uno_obligatorio(
            """
            INSERT INTO solicitudes_titular (conjunto_id, titular_id, anio, numero, tipo,
                descripcion, radicada_en, vence_el)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING id
            """,
            (
                nueva.conjunto_id,
                nueva.titular_id,
                nueva.anio,
                numero,
                str(nueva.tipo),
                nueva.descripcion,
                nueva.radicada_en,
                nueva.vence_el,
            ),
        )
        return _solicitud(
            await self._uno_obligatorio(f"{_SOLICITUD} WHERE s.id = %s", (fila["id"],))
        )

    async def por_id(
        self, conjunto_id: UUID | None, solicitud_id: UUID, *, bloquear: bool = False
    ) -> SolicitudTitular | None:
        bloqueo = " FOR UPDATE OF s" if bloquear else ""
        fila = await self._uno(
            f"{_SOLICITUD} WHERE s.id = %s AND s.conjunto_id IS NOT DISTINCT FROM %s{bloqueo}",
            (solicitud_id, conjunto_id),
        )
        return _solicitud(fila) if fila else None

    async def del_titular(self, titular_id: UUID, solicitud_id: UUID) -> SolicitudTitular | None:
        fila = await self._uno(
            f"{_SOLICITUD} WHERE s.id = %s AND s.titular_id = %s", (solicitud_id, titular_id)
        )
        return _solicitud(fila) if fila else None

    async def listar(
        self, conjunto_id: UUID | None, estados: Collection[EstadoSolicitudTitular] | None
    ) -> Sequence[SolicitudTitular]:
        filtro = " AND s.estado = ANY(%s)" if estados else ""
        parametros: tuple[object, ...] = (conjunto_id,)
        if estados:
            parametros += ([str(e) for e in estados],)
        filas = await self._todos(
            f"{_SOLICITUD} WHERE s.conjunto_id IS NOT DISTINCT FROM %s{filtro} "
            "ORDER BY s.estado IN ('RESUELTA', 'RECHAZADA'), s.vence_el, s.radicada_en",
            parametros,
        )
        return [_solicitud(f) for f in filas]

    async def de_titular(self, titular_id: UUID) -> Sequence[SolicitudTitular]:
        filas = await self._todos(
            f"{_SOLICITUD} WHERE s.titular_id = %s ORDER BY s.radicada_en DESC", (titular_id,)
        )
        return [_solicitud(f) for f in filas]

    async def supresion_abierta(self, titular_id: UUID, conjunto_id: UUID | None) -> bool:
        fila = await self._uno(
            """
            SELECT 1 FROM solicitudes_titular
             WHERE titular_id = %s AND conjunto_id IS NOT DISTINCT FROM %s
               AND tipo IN ('SUPRESION', 'REVOCACION') AND estado IN ('RADICADA', 'EN_TRAMITE')
            """,
            (titular_id, conjunto_id),
        )
        return fila is not None

    async def tramitar(self, solicitud_id: UUID) -> None:
        await self._ejecutar(
            "UPDATE solicitudes_titular SET estado = 'EN_TRAMITE' "
            "WHERE id = %s AND estado = 'RADICADA'",
            (solicitud_id,),
        )

    async def prorrogar(
        self, solicitud_id: UUID, vence_el: date, motivo: str, ahora: datetime
    ) -> None:
        # El nuevo plazo vuelve a avisarse antes de vencer.
        await self._ejecutar(
            """
            UPDATE solicitudes_titular
               SET vence_el = %s, motivo_prorroga = %s, prorrogada_en = %s,
                   aviso_por_vencer_en = NULL, aviso_vencida_en = NULL
             WHERE id = %s
            """,
            (vence_el, motivo, ahora, solicitud_id),
        )

    async def resolver(
        self,
        solicitud_id: UUID,
        estado: EstadoSolicitudTitular,
        respuesta: str,
        respondida_por_id: UUID,
        ahora: datetime,
        conservado: Sequence[str],
        supresion_aplicada: bool,
    ) -> None:
        await self._ejecutar(
            """
            UPDATE solicitudes_titular
               SET estado = %s, respuesta = %s, respondida_por_id = %s, resuelta_en = %s,
                   conservado = %s, supresion_aplicada_en = CASE WHEN %s THEN %s END
             WHERE id = %s
            """,
            (
                str(estado),
                respuesta,
                respondida_por_id,
                ahora,
                list(conservado),
                supresion_aplicada,
                ahora,
                solicitud_id,
            ),
        )

    async def por_vencer(self, hasta: date) -> Sequence[SolicitudPorVencer]:
        filas = await self._todos(
            """
            SELECT id, conjunto_id, anio, numero, vence_el,
                   aviso_por_vencer_en IS NOT NULL AS avisada_por_vencer,
                   aviso_vencida_en IS NOT NULL AS avisada_vencida
              FROM solicitudes_titular
             WHERE estado IN ('RADICADA', 'EN_TRAMITE') AND vence_el <= %s
               AND aviso_vencida_en IS NULL
             ORDER BY vence_el
               FOR UPDATE SKIP LOCKED
            """,
            (hasta,),
        )
        return [
            SolicitudPorVencer(
                id=f["id"],
                conjunto_id=f["conjunto_id"],
                radicado=(f"{'HD' if f['conjunto_id'] else 'HDP'}-{f['anio']}-{f['numero']:04d}"),
                vence_el=f["vence_el"],
                avisada_por_vencer=f["avisada_por_vencer"],
                avisada_vencida=f["avisada_vencida"],
            )
            for f in filas
        ]

    async def marcar_aviso(self, solicitud_id: UUID, vencida: bool, ahora: datetime) -> None:
        columna = "aviso_vencida_en" if vencida else "aviso_por_vencer_en"
        await self._ejecutar(
            f"UPDATE solicitudes_titular SET {columna} = %s WHERE id = %s", (ahora, solicitud_id)
        )

    # -- copias de los datos --------------------------------------------------------------

    async def exportacion_en_curso(self, usuario_id: UUID) -> bool:
        fila = await self._uno(
            "SELECT 1 FROM exportaciones_titular WHERE usuario_id = %s AND estado = 'PENDIENTE'",
            (usuario_id,),
        )
        return fila is not None

    async def crear_exportacion(self, usuario_id: UUID, ahora: datetime) -> Exportacion:
        fila = await self._uno_obligatorio(
            f"""
            INSERT INTO exportaciones_titular (usuario_id, solicitada_en, siguiente_intento_en)
            VALUES (%s, %s, %s)
            RETURNING {_EXPORTACION}
            """,
            (usuario_id, ahora, ahora),
        )
        return _exportacion(fila)

    async def exportaciones_de(self, usuario_id: UUID) -> Sequence[Exportacion]:
        filas = await self._todos(
            f"SELECT {_EXPORTACION} FROM exportaciones_titular WHERE usuario_id = %s "
            "ORDER BY solicitada_en DESC LIMIT 10",
            (usuario_id,),
        )
        return [_exportacion(f) for f in filas]

    async def exportacion(self, usuario_id: UUID, exportacion_id: UUID) -> Exportacion | None:
        fila = await self._uno(
            f"SELECT {_EXPORTACION} FROM exportaciones_titular WHERE usuario_id = %s AND id = %s",
            (usuario_id, exportacion_id),
        )
        return _exportacion(fila) if fila else None

    async def tomar_pendientes(self, ahora: datetime, lote: int) -> Sequence[Exportacion]:
        filas = await self._todos(
            f"""
            SELECT {_EXPORTACION} FROM exportaciones_titular
             WHERE estado = 'PENDIENTE' AND siguiente_intento_en <= %s
             ORDER BY siguiente_intento_en
             LIMIT %s
               FOR UPDATE SKIP LOCKED
            """,
            (ahora, lote),
        )
        return [_exportacion(f) for f in filas]

    async def marcar_lista(
        self,
        exportacion_id: UUID,
        llave: str,
        tamano_bytes: int,
        ahora: datetime,
        expira_en: datetime,
    ) -> None:
        await self._ejecutar(
            """
            UPDATE exportaciones_titular
               SET estado = 'LISTA', llave = %s, tamano_bytes = %s, lista_en = %s,
                   expira_en = %s, ultimo_error = NULL
             WHERE id = %s
            """,
            (llave, tamano_bytes, ahora, expira_en, exportacion_id),
        )

    async def marcar_fallo(
        self, exportacion_id: UUID, error: str, siguiente_intento_en: datetime | None
    ) -> None:
        await self._ejecutar(
            """
            UPDATE exportaciones_titular
               SET intentos = intentos + 1, ultimo_error = left(%s, 2000),
                   estado = CASE WHEN %s::timestamptz IS NULL THEN 'FALLIDA' ELSE estado END,
                   siguiente_intento_en = coalesce(%s, siguiente_intento_en)
             WHERE id = %s
            """,
            (error, siguiente_intento_en, siguiente_intento_en, exportacion_id),
        )

    async def vencidas(self, ahora: datetime, lote: int) -> Sequence[Exportacion]:
        filas = await self._todos(
            f"""
            SELECT {_EXPORTACION} FROM exportaciones_titular
             WHERE estado = 'LISTA' AND expira_en <= %s
             ORDER BY expira_en
             LIMIT %s
               FOR UPDATE SKIP LOCKED
            """,
            (ahora, lote),
        )
        return [_exportacion(f) for f in filas]

    async def marcar_expirada(self, exportacion_id: UUID) -> None:
        await self._ejecutar(
            "UPDATE exportaciones_titular SET estado = 'EXPIRADA', llave = NULL WHERE id = %s",
            (exportacion_id,),
        )

    async def eliminar_exportaciones(self, usuario_id: UUID) -> Sequence[str]:
        filas = await self._todos(
            "DELETE FROM exportaciones_titular WHERE usuario_id = %s RETURNING llave",
            (usuario_id,),
        )
        return [f["llave"] for f in filas if f["llave"]]

    # -- datos que se exportan ------------------------------------------------------------

    async def conjuntos_del_titular(self, usuario_id: UUID) -> Sequence[ConjuntoDelTitular]:
        filas = await self._todos(
            """
            SELECT c.id, c.nombre,
                   bool_or(m.activo AND m.fecha_inicio <= current_date
                           AND (m.fecha_fin IS NULL OR m.fecha_fin >= current_date)
                           AND c.activo) AS vigente
              FROM membresias m
              JOIN conjuntos c ON c.id = m.conjunto_id
             WHERE m.usuario_id = %s
             GROUP BY c.id, c.nombre
             ORDER BY c.nombre
            """,
            (usuario_id,),
        )
        return [
            ConjuntoDelTitular(conjunto_id=f["id"], nombre=f["nombre"], vigente=f["vigente"])
            for f in filas
        ]

    async def datos_de_plataforma(self, usuario_id: UUID) -> Mapping[str, Sequence[Registro]]:
        datos: dict[str, Sequence[Registro]] = {}
        datos["perfil"] = _registros(
            await self._todos(
                """
                SELECT nombre_completo, email::text AS email, telefono, documento_identidad,
                       activo, creado_en, actualizado_en
                  FROM usuarios WHERE id = %s
                """,
                (usuario_id,),
            )
        )
        datos["consentimientos"] = _registros(
            await self._todos(
                """
                SELECT p.version AS version_politica, a.aceptada_en, host(a.ip) AS ip,
                       a.user_agent AS navegador
                  FROM aceptaciones_politica a
                  JOIN politicas_datos p ON p.id = a.politica_id
                 WHERE a.usuario_id = %s
                 ORDER BY a.aceptada_en
                """,
                (usuario_id,),
            )
        )
        datos["membresias"] = _registros(
            await self._todos(
                f"""
                SELECT c.nombre AS conjunto, m.rol, m.tipo_residente,
                       {_UNIDAD},
                       m.reside_en_unidad, m.fecha_inicio, m.fecha_fin, m.activo,
                       m.ve_finanzas AS ve_cartera, m.invitado_en, m.terminada_en
                  FROM membresias m
                  JOIN conjuntos c ON c.id = m.conjunto_id
                  LEFT JOIN unidades un ON un.id = m.unidad_id
                 WHERE m.usuario_id = %s
                 ORDER BY c.nombre, m.fecha_inicio
                """,
                (usuario_id,),
            )
        )
        # Correos enviados a su dirección actual. Pasada la retención se conservan solo el
        # tipo, el estado y las fechas (el asunto y el cuerpo ya se depuraron).
        datos["correos"] = _registros(
            await self._todos(
                """
                SELECT c.nombre AS conjunto, e.tipo, e.estado,
                       CASE WHEN e.depurado_en IS NULL THEN e.asunto END AS asunto,
                       CASE WHEN e.depurado_en IS NULL THEN e.cuerpo END AS cuerpo,
                       e.adjunto_nombre, e.creado_en, e.enviado_en, e.entregado_en,
                       e.depurado_en
                  FROM envios_correo e
                  JOIN usuarios u ON u.email = e.destinatario
                  LEFT JOIN conjuntos c ON c.id = e.conjunto_id
                 WHERE u.id = %s
                 ORDER BY e.creado_en
                """,
                (usuario_id,),
            )
        )
        datos["avisos"] = _registros(
            await self._todos(
                """
                SELECT c.nombre AS conjunto, a.tipo, a.aviso->>'titulo' AS titulo,
                       a.aviso->>'cuerpo' AS cuerpo, a.estado, a.creado_en, a.cerrado_en
                  FROM avisos_push a
                  LEFT JOIN conjuntos c ON c.id = a.conjunto_id
                 WHERE a.usuario_id = %s
                 ORDER BY a.creado_en
                """,
                (usuario_id,),
            )
        )
        datos["notificaciones_web"] = _registros(
            await self._todos(
                """
                SELECT c.nombre AS conjunto, n.tipo, n.titulo, n.cuerpo, n.creada_en, n.leida_en
                  FROM notificaciones n
                  LEFT JOIN conjuntos c ON c.id = n.conjunto_id
                 WHERE n.usuario_id = %s
                 ORDER BY n.creada_en
                """,
                (usuario_id,),
            )
        )
        datos["dispositivos_notificaciones"] = _registros(
            await self._todos(
                """
                SELECT user_agent AS navegador, creada_en, usada_en
                  FROM suscripciones_push WHERE usuario_id = %s ORDER BY creada_en
                """,
                (usuario_id,),
            )
        )
        datos["solicitudes_habeas_data"] = _registros(
            await self._todos(
                """
                SELECT c.nombre AS conjunto,
                       CASE WHEN s.conjunto_id IS NULL THEN 'HDP' ELSE 'HD' END || '-' || s.anio
                           || '-' || lpad(s.numero::text, 4, '0') AS radicado,
                       s.tipo, s.descripcion, s.estado, s.radicada_en, s.vence_el,
                       s.motivo_prorroga, s.respuesta, s.resuelta_en, s.conservado
                  FROM solicitudes_titular s
                  LEFT JOIN conjuntos c ON c.id = s.conjunto_id
                 WHERE s.titular_id = %s
                 ORDER BY s.radicada_en
                """,
                (usuario_id,),
            )
        )
        return datos

    async def datos_en_conjunto(
        self,
        usuario_id: UUID,
        conjunto_id: UUID,
        finanzas_desde: Mapping[UUID, str | None],
        historial_desde: Mapping[UUID, date | None],
    ) -> Mapping[str, Sequence[Registro]]:
        u, c = usuario_id, conjunto_id
        finanzas = list(finanzas_desde)
        periodos = [finanzas_desde[x] for x in finanzas]
        residencias = list(historial_desde)
        desdes = [historial_desde[x] for x in residencias]
        datos: dict[str, Sequence[Registro]] = {}
        datos["unidades"] = _registros(
            await self._todos(
                f"""
                SELECT DISTINCT {_UNIDAD}, un.tipo,
                       un.coeficiente
                  FROM membresias m JOIN unidades un ON un.id = m.unidad_id
                 WHERE m.conjunto_id = %s AND m.usuario_id = %s
                 ORDER BY 1
                """,
                (c, u),
            )
        )
        datos["vehiculos"] = _registros(
            await self._todos(
                f"""
                SELECT {_UNIDAD}, v.placa, v.tipo,
                       v.marca_color, v.activo, v.creado_en,
                       v.registrado_por_id = %s AS registrado_por_mi
                  FROM vehiculos v JOIN unidades un ON un.id = v.unidad_id
                 WHERE v.conjunto_id = %s
                   AND (v.registrado_por_id = %s OR (v.activo AND v.unidad_id = ANY(%s)))
                 ORDER BY v.creado_en
                """,
                (u, c, u, residencias),
            )
        )
        datos["mascotas"] = _registros(
            await self._todos(
                f"""
                SELECT {_UNIDAD}, a.nombre, a.especie,
                       a.raza, a.potencialmente_peligrosa, a.vacunas_vigentes_hasta,
                       a.poliza_vence, a.creado_en
                  FROM mascotas a JOIN unidades un ON un.id = a.unidad_id
                 WHERE a.conjunto_id = %s AND a.activa AND a.unidad_id = ANY(%s)
                 ORDER BY a.creado_en
                """,
                (c, residencias),
            )
        )
        datos["visitas_autorizadas"] = _registros(
            await self._todos(
                f"""
                SELECT {_UNIDAD}, v.nombre_visitante,
                       v.documento_visitante, v.telefono_visitante, v.placa_vehiculo,
                       v.fecha_inicio, v.fecha_fin, v.origen, v.estado, v.creada_en,
                       v.anonimizado_en
                  FROM autorizaciones_visita v JOIN unidades un ON un.id = v.unidad_id
                 WHERE v.conjunto_id = %s AND v.creado_por_id = %s
                 ORDER BY v.creada_en
                """,
                (c, u),
            )
        )
        datos["reservas"] = _registros(
            await self._todos(
                f"""
                SELECT {_UNIDAD}, z.nombre AS zona,
                       r.fecha_reserva, r.hora_inicio, r.hora_fin, r.asistentes, r.observaciones,
                       r.valor, r.estado, r.motivo, r.creada_en, r.pagada_en,
                       d.estado AS devolucion_estado, d.porcentaje AS devolucion_porcentaje,
                       d.valor AS devolucion_valor, d.medio AS devolucion_medio,
                       d.fecha_pago AS devolucion_fecha_pago
                  FROM reservas_zona r
                  JOIN zonas_comunes z ON z.id = r.zona_comun_id
                  JOIN unidades un ON un.id = r.unidad_id
                  LEFT JOIN devoluciones_reserva d
                    ON d.reserva_id = r.id AND d.conjunto_id = r.conjunto_id
                 WHERE r.conjunto_id = %s AND r.solicitante_id = %s
                 ORDER BY r.creada_en
                """,
                (c, u),
            )
        )
        datos["pqrs"] = _registros(
            await self._todos(
                f"""
                SELECT 'PQRS-' || p.anio || '-' || lpad(p.numero::text, 4, '0') AS radicado,
                       {_UNIDAD}, p.tipo, p.asunto,
                       p.descripcion, p.estado, p.creado_en, p.resuelto_en, p.cerrado_en,
                       coalesce((
                           SELECT jsonb_agg(jsonb_build_object(
                                      'de', CASE WHEN m.de_administracion THEN 'ADMINISTRACION'
                                                 WHEN m.autor_id = %s THEN 'TITULAR'
                                                 ELSE 'RESIDENTE' END,
                                      'mensaje', m.mensaje,
                                      'respuestaOficial', m.es_respuesta_oficial,
                                      'creadoEn', m.creado_en) ORDER BY m.creado_en)
                             FROM pqrs_mensajes m
                            WHERE m.pqrs_id = p.id AND m.conjunto_id = p.conjunto_id),
                           '[]'::jsonb) AS mensajes
                  FROM pqrs p JOIN unidades un ON un.id = p.unidad_id
                 WHERE p.conjunto_id = %s AND p.creado_por_id = %s
                 ORDER BY p.creado_en
                """,
                (u, c, u),
            )
        )
        # Cartera de las unidades que ve (el arrendatario, desde el inicio de su arriendo).
        datos["cuentas_de_cobro"] = _registros(
            await self._todos(
                f"""
                SELECT {_UNIDAD}, cc.periodo,
                       cc.anio || '-' || lpad(cc.numero::text, 5, '0') AS numero,
                       cc.fecha_emision, cc.fecha_vencimiento, cc.valor_capital,
                       cc.valor_interes_mora, cc.valor_total, cc.saldo_pendiente, cc.estado
                  FROM cuentas_cobro cc
                  JOIN unidades un ON un.id = cc.unidad_id
                  JOIN unnest(%s::uuid[], %s::text[]) AS f(unidad_id, desde)
                    ON f.unidad_id = cc.unidad_id
                 WHERE cc.conjunto_id = %s AND (f.desde IS NULL OR cc.periodo >= f.desde)
                 ORDER BY un.torre_bloque, un.numero, cc.periodo
                """,
                (finanzas, periodos, c),
            )
        )
        datos["pagos"] = _registros(
            await self._todos(
                f"""
                SELECT {_UNIDAD}, cc.periodo,
                       p.monto, p.canal, p.metodo, p.referencia, p.estado, p.fecha_pago,
                       p.observacion_admin, p.creado_en, p.resuelto_en,
                       CASE WHEN p.numero_recibo IS NOT NULL
                            THEN p.anio_recibo || '-' || lpad(p.numero_recibo::text, 5, '0')
                       END AS recibo,
                       p.registrado_por_id = %s AS registrado_por_mi
                  FROM pagos_cuota p
                  JOIN unidades un ON un.id = p.unidad_id
                  LEFT JOIN cuentas_cobro cc ON cc.id = p.cuenta_cobro_id
                 WHERE p.conjunto_id = %s
                   AND (p.registrado_por_id = %s
                        OR EXISTS (
                            SELECT 1 FROM unnest(%s::uuid[], %s::text[]) AS f(unidad_id, desde)
                             WHERE f.unidad_id = p.unidad_id
                               AND (f.desde IS NULL
                                    OR coalesce(cc.periodo, to_char(p.fecha_pago, 'YYYY-MM'))
                                       >= f.desde)))
                 ORDER BY p.creado_en
                """,
                (u, c, u, finanzas, periodos),
            )
        )
        datos["procesos_convivencia"] = _registros(
            await self._todos(
                f"""
                SELECT 'CONV-' || s.anio || '-' || lpad(s.numero::text, 4, '0') AS radicado,
                       {_UNIDAD}, s.conducta,
                       s.hechos, s.estado, s.valor_multa, s.restriccion_desde,
                       s.restriccion_hasta, s.abierto_en, s.en_firme_en
                  FROM procesos_sancion s
                  JOIN unidades un ON un.id = s.unidad_id
                  JOIN unnest(%s::uuid[], %s::date[]) AS h(unidad_id, desde)
                    ON h.unidad_id = s.unidad_id
                 WHERE s.conjunto_id = %s AND (h.desde IS NULL OR s.abierto_en >= h.desde)
                 ORDER BY s.abierto_en
                """,
                (residencias, desdes, c),
            )
        )
        datos["emprendimientos"] = _registros(
            await self._todos(
                """
                SELECT e.nombre, e.responsable_nombre, k.nombre AS categoria, e.descripcion,
                       e.horario, e.whatsapp, e.telefono, e.sitio_web, e.mostrar_unidad,
                       cardinality(e.foto_ids) AS fotos, e.consentimiento_datos_en, e.estado,
                       e.motivo, e.creado_en, e.actualizado_en, e.anonimizado_en
                  FROM emprendimientos e JOIN categorias_comercio k ON k.id = e.categoria_id
                 WHERE e.conjunto_id = %s AND e.usuario_id = %s
                 ORDER BY e.creado_en
                """,
                (c, u),
            )
        )
        datos["anuncios"] = _registros(
            await self._todos(
                f"""
                SELECT {_UNIDAD}, a.tipo, a.titulo, a.descripcion, a.precio, a.area_m2,
                       a.habitaciones, a.banos, a.parqueaderos, a.contacto_nombre, a.telefono,
                       a.correo, a.estado, a.motivo_rechazo, a.motivo_retiro, a.vence_en,
                       (SELECT count(*) FROM anuncio_fotos f WHERE f.anuncio_id = a.id) AS fotos,
                       a.creado_en, a.actualizado_en
                  FROM anuncios_unidad a JOIN unidades un ON un.id = a.unidad_id
                 WHERE a.conjunto_id = %s AND a.publicado_por_id = %s
                 ORDER BY a.creado_en
                """,
                (c, u),
            )
        )
        datos["domicilios"] = _registros(
            await self._todos(
                f"""
                SELECT {_UNIDAD}, d.origen,
                       d.aplicacion, d.comercio, d.referencia_pedido, d.domiciliario_nombre,
                       d.placa, d.llegada_estimada, d.estado, d.creado_en, d.anonimizado_en
                  FROM domicilios_esperados d JOIN unidades un ON un.id = d.unidad_id
                 WHERE d.conjunto_id = %s AND d.creado_por_id = %s
                 ORDER BY d.creado_en
                """,
                (c, u),
            )
        )
        datos["trasteos"] = _registros(
            await self._todos(
                f"""
                SELECT {_UNIDAD}, t.tipo, t.fecha,
                       t.hora_inicio, t.hora_fin, t.placa_vehiculo, t.empresa, t.personal,
                       t.estado, t.motivo_rechazo, t.creado_en, t.anonimizado_en
                  FROM trasteos t JOIN unidades un ON un.id = t.unidad_id
                 WHERE t.conjunto_id = %s AND t.solicitado_por_id = %s
                 ORDER BY t.creado_en
                """,
                (c, u),
            )
        )
        datos["asambleas_asistencia"] = _registros(
            await self._todos(
                f"""
                SELECT a.titulo AS asamblea, a.fecha_hora,
                       {_UNIDAD}, s.representacion,
                       s.coeficiente, s.origen, s.llegada_en, s.retiro_en
                  FROM asistencias_asamblea s
                  JOIN asambleas a ON a.id = s.asamblea_id
                  JOIN unidades un ON un.id = s.unidad_id
                 WHERE s.conjunto_id = %s AND s.usuario_id = %s
                 ORDER BY a.fecha_hora, s.llegada_en
                """,
                (c, u),
            )
        )
        datos["asambleas_votos"] = _registros(
            await self._todos(
                f"""
                SELECT a.titulo AS asamblea, o.enunciado AS votacion,
                       {_UNIDAD},
                       o.opciones[v.opcion + 1] AS opcion, v.peso, v.emitido_en
                  FROM votos_asamblea v
                  JOIN votaciones_asamblea o ON o.id = v.votacion_id
                  JOIN asambleas a ON a.id = v.asamblea_id
                  JOIN unidades un ON un.id = v.unidad_id
                 WHERE v.conjunto_id = %s AND v.usuario_id = %s
                 ORDER BY v.emitido_en
                """,
                (c, u),
            )
        )
        datos["asambleas_poderes"] = _registros(
            await self._todos(
                f"""
                SELECT a.titulo AS asamblea,
                       {_UNIDAD},
                       CASE WHEN p.otorgado_por_id = %s THEN 'OTORGADO' ELSE 'RECIBIDO' END
                           AS calidad,
                       p.apoderado_nombre, p.apoderado_documento, p.registrado_en,
                       p.revocado_en
                  FROM poderes_asamblea p
                  JOIN asambleas a ON a.id = p.asamblea_id
                  JOIN unidades un ON un.id = p.unidad_id
                 WHERE p.conjunto_id = %s
                   AND (p.otorgado_por_id = %s OR p.apoderado_usuario_id = %s)
                 ORDER BY p.registrado_en
                """,
                (u, c, u, u),
            )
        )
        return datos

    # -- supresión ------------------------------------------------------------------------

    async def obligaciones(
        self, conjunto_id: UUID, usuario_id: UUID, hoy: date
    ) -> ObligacionesTitular:
        # Unidades en las que hoy es propietario o arrendatario (titular de la obligación).
        vigentes = """
            SELECT DISTINCT m.unidad_id, m.tipo_residente FROM membresias m
             WHERE m.conjunto_id = %(c)s AND m.usuario_id = %(u)s AND m.rol = 'RESIDENT'
               AND m.activo AND m.tipo_residente IN ('PROPIETARIO', 'ARRENDATARIO')
               AND m.fecha_inicio <= %(hoy)s AND (m.fecha_fin IS NULL OR m.fecha_fin >= %(hoy)s)
        """
        parametros = {"c": conjunto_id, "u": usuario_id, "hoy": hoy}
        propiedades = await self._todos(
            f"""
            SELECT {ETIQUETA_UNIDAD} FROM ({vigentes}) v JOIN unidades un ON un.id = v.unidad_id
             WHERE v.tipo_residente = 'PROPIETARIO' ORDER BY 1
            """,
            parametros,
        )
        saldos = await self._todos(
            f"""
            SELECT {ETIQUETA_UNIDAD}, sum(cc.saldo_pendiente)::bigint AS saldo
              FROM ({vigentes}) v
              JOIN unidades un ON un.id = v.unidad_id
              JOIN cuentas_cobro cc ON cc.unidad_id = v.unidad_id AND cc.conjunto_id = %(c)s
             WHERE cc.saldo_pendiente > 0
             GROUP BY un.torre_bloque, un.numero
             ORDER BY 1
            """,
            parametros,
        )
        procesos = await self._todos(
            f"""
            SELECT {ETIQUETA_UNIDAD},
                   'CONV-' || s.anio || '-' || lpad(s.numero::text, 4, '0') AS radicado
              FROM ({vigentes}) v
              JOIN unidades un ON un.id = v.unidad_id
              JOIN procesos_sancion s ON s.unidad_id = v.unidad_id AND s.conjunto_id = %(c)s
             WHERE s.estado = ANY(%(abiertos)s)
             ORDER BY 2
            """,
            {**parametros, "abiertos": _PROCESOS_ABIERTOS},
        )
        return ObligacionesTitular(
            propiedades=tuple(f["unidad_etiqueta"] for f in propiedades),
            saldos=tuple(SaldoUnidad(f["unidad_etiqueta"], int(f["saldo"])) for f in saldos),
            procesos=tuple(ProcesoAbierto(f["unidad_etiqueta"], f["radicado"]) for f in procesos),
        )

    async def anonimizar_en_conjunto(
        self, conjunto_id: UUID, usuario_id: UUID, email: str, ahora: datetime
    ) -> ResultadoAnonimizacion:
        c, u = conjunto_id, usuario_id
        # Emprendimientos: se retiran y se borran el responsable, los contactos y las fotos.
        emprendimientos = await self._todos(
            """
            WITH objetivo AS (
                SELECT id, foto_ids FROM emprendimientos
                 WHERE conjunto_id = %s AND usuario_id = %s AND anonimizado_en IS NULL
                   FOR UPDATE)
            UPDATE emprendimientos e
               SET responsable_nombre = %s, whatsapp = NULL, telefono = NULL, sitio_web = NULL,
                   foto_ids = '{}', mostrar_unidad = false, anonimizado_en = %s,
                   actualizado_en = %s,
                   estado = CASE WHEN e.estado = 'RECHAZADO' THEN e.estado ELSE 'RETIRADO' END
              FROM objetivo o
             WHERE e.id = o.id
            RETURNING o.foto_ids
            """,
            (c, u, NOMBRE_SUPRIMIDO, ahora, ahora),
        )
        archivos: list[UUID] = [f for fila in emprendimientos for f in fila["foto_ids"]]
        # Anuncios de arriendo o venta: llevan su contacto y fotos de su vivienda, y no son
        # prueba de nada; se borran con sus fotos (README, 6.30).
        fotos_anuncios = await self._todos(
            """
            DELETE FROM anuncio_fotos f
             USING anuncios_unidad a
             WHERE f.anuncio_id = a.id AND a.conjunto_id = %s AND a.publicado_por_id = %s
            RETURNING f.archivo_id
            """,
            (c, u),
        )
        archivos.extend(f["archivo_id"] for f in fotos_anuncios)
        anuncios = await self._ejecutar(
            "DELETE FROM anuncios_unidad WHERE conjunto_id = %s AND publicado_por_id = %s",
            (c, u),
        )
        # PQRS que radicó: su descripción y su evidencia, salvo las que originaron un proceso de
        # convivencia (son prueba del proceso). Las respuestas de la administración se conservan.
        pqrs = await self._todos(
            """
            WITH objetivo AS (
                SELECT p.id, p.evidencia_archivo_id FROM pqrs p
                 WHERE p.conjunto_id = %s AND p.creado_por_id = %s
                   AND p.descripcion <> %s
                   AND NOT EXISTS (SELECT 1 FROM procesos_sancion s
                                    WHERE s.conjunto_id = p.conjunto_id AND s.pqrs_id = p.id)
                   FOR UPDATE)
            UPDATE pqrs p SET descripcion = %s, evidencia_archivo_id = NULL
              FROM objetivo o
             WHERE p.id = o.id
            RETURNING o.evidencia_archivo_id
            """,
            (c, u, TEXTO_SUPRIMIDO, TEXTO_SUPRIMIDO),
        )
        archivos.extend(f["evidencia_archivo_id"] for f in pqrs if f["evidencia_archivo_id"])
        mensajes = await self._todos(
            """
            WITH objetivo AS (
                SELECT m.id, m.adjunto_archivo_id FROM pqrs_mensajes m
                  JOIN pqrs p ON p.id = m.pqrs_id
                 WHERE m.conjunto_id = %s AND m.autor_id = %s AND NOT m.de_administracion
                   AND m.mensaje <> %s
                   AND NOT EXISTS (SELECT 1 FROM procesos_sancion s
                                    WHERE s.conjunto_id = p.conjunto_id AND s.pqrs_id = p.id)
                   FOR UPDATE OF m)
            UPDATE pqrs_mensajes m SET mensaje = %s, adjunto_archivo_id = NULL
              FROM objetivo o
             WHERE m.id = o.id
            RETURNING o.adjunto_archivo_id
            """,
            (c, u, TEXTO_SUPRIMIDO, TEXTO_SUPRIMIDO),
        )
        archivos.extend(f["adjunto_archivo_id"] for f in mensajes if f["adjunto_archivo_id"])
        reservas = await self._ejecutar(
            """
            UPDATE reservas_zona SET observaciones = NULL
             WHERE conjunto_id = %s AND solicitante_id = %s AND observaciones IS NOT NULL
            """,
            (c, u),
        )
        # Correos del conjunto a su dirección: los que siguen en cola ya no salen y se vacían
        # el asunto y el cuerpo (se conservan el tipo, el estado y las fechas como evidencia).
        correos = await self._ejecutar(
            """
            UPDATE envios_correo
               SET estado = CASE WHEN estado = 'EN_COLA' THEN 'DESCARTADO' ELSE estado END,
                   ultimo_error = CASE WHEN estado = 'EN_COLA' THEN 'Titular suprimido'
                                       ELSE ultimo_error END,
                   siguiente_intento_en = CASE WHEN estado = 'EN_COLA' THEN NULL
                                               ELSE siguiente_intento_en END,
                   asunto = '', cuerpo = '', depurado_en = %s, actualizado_en = %s
             WHERE conjunto_id = %s AND destinatario = %s AND depurado_en IS NULL
               AND estado <> 'ENVIANDO'
            """,
            (ahora, ahora, c, email),
        )
        avisos = await self._ejecutar(
            "DELETE FROM avisos_push WHERE conjunto_id = %s AND usuario_id = %s "
            "AND estado <> 'ENVIANDO'",
            (c, u),
        )
        notificaciones = await self._ejecutar(
            "DELETE FROM notificaciones WHERE conjunto_id = %s AND usuario_id = %s", (c, u)
        )
        return ResultadoAnonimizacion(
            emprendimientos=len(emprendimientos),
            anuncios=anuncios,
            pqrs=len(pqrs),
            mensajes_pqrs=len(mensajes),
            reservas=reservas,
            correos=correos,
            avisos_push=avisos,
            notificaciones=notificaciones,
            archivos=tuple(archivos),
        )

    async def anonimizar_cuenta(
        self, usuario_id: UUID, nombre: str, email: str, conservar_identidad: bool
    ) -> None:
        if conservar_identidad:
            await self._ejecutar(
                "UPDATE usuarios SET telefono = NULL, actualizado_en = now() WHERE id = %s",
                (usuario_id,),
            )
            return
        await self._ejecutar(
            """
            UPDATE usuarios
               SET nombre_completo = %s, email = %s, telefono = NULL,
                   documento_identidad = NULL, actualizado_en = now()
             WHERE id = %s
            """,
            (nombre, email, usuario_id),
        )
        # Las de cada conjunto se borran al anonimizarlo; aquí, las de la plataforma.
        await self._ejecutar(
            "DELETE FROM notificaciones WHERE usuario_id = %s AND conjunto_id IS NULL",
            (usuario_id,),
        )

    async def marcar_suprimido(
        self,
        usuario_id: UUID,
        conjunto_id: UUID | None,
        solicitud_id: UUID,
        parcial: bool,
        ahora: datetime,
    ) -> None:
        await self._ejecutar(
            """
            INSERT INTO titulares_suprimidos (usuario_id, conjunto_id, solicitud_id, parcial,
                suprimido_en)
            VALUES (%s, %s, %s, %s, %s)
            ON CONFLICT (usuario_id, conjunto_id) DO UPDATE
               SET solicitud_id = EXCLUDED.solicitud_id, parcial = EXCLUDED.parcial,
                   suprimido_en = EXCLUDED.suprimido_en
            """,
            (usuario_id, conjunto_id, solicitud_id, parcial, ahora),
        )
