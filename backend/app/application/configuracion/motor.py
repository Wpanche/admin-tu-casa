"""Motor de configuración del conjunto.

- En CONFIGURACION_INICIAL los cambios se aplican de inmediato y quedan registrados.
- En EN_OPERACION cada cambio es una solicitud que necesita la aprobación unánime de los
  consejeros activos (sin contar a quien la propone); un solo rechazo la rechaza y, si nadie
  completa los votos, vence.
- Al aprobarla se aplica y se vuelven a validar las reglas globales de las secciones que toca
  (al menos un administrador, coeficientes que suman 100). Si ya no se puede aplicar, queda
  rechazada con el motivo y sin ningún cambio aplicado.
- El paso a operación es a su vez una solicitud con la instantánea de toda la configuración.
- Un parámetro incluido en una solicitud pendiente no admite otra propuesta hasta resolverla.
"""

import logging
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from uuid import UUID

from app.application.avisos import Avisos
from app.application.configuracion.coeficientes import CIEN, suma_coeficientes
from app.application.configuracion.secciones import (
    ContextoCambio,
    ManejadorSeccion,
    Parametro,
    ValidadorEstadoFinal,
    cambios_para_auditoria,
    invalido,
)
from app.application.efectos import EfectosDiferidos, efectos_diferidos
from app.core.errores import AccesoDenegado, Conflicto, DatosInvalidos, NoEncontrado
from app.domain.entidades import (
    Cambio,
    Conjunto,
    ContextoConjunto,
    EventoAuditoria,
    NuevaSolicitud,
    SolicitudCambio,
)
from app.domain.enums import (
    EstadoSolicitud,
    EtapaConjunto,
    Rol,
    SeccionConfiguracion,
    TipoSolicitud,
    Voto,
)
from app.domain.puertos import Reloj, UnidadDeTrabajo

_log = logging.getLogger(__name__)

VIGENCIA_SOLICITUD = timedelta(days=7)
RECORDATORIO_TRAS = timedelta(hours=48)
PARAMETRO_ETAPA = "conjunto.etapa"


@dataclass(frozen=True, slots=True)
class SeccionVigente:
    seccion: SeccionConfiguracion
    parametros: list[Parametro]


@dataclass(frozen=True, slots=True)
class ConfiguracionVigente:
    conjunto: Conjunto
    secciones: list[SeccionVigente]
    parametros_pendientes: frozenset[str]
    suma_coeficientes: str
    solicitud_operacion: SolicitudCambio | None


class MotorConfiguracion:
    def __init__(
        self, manejadores: Sequence[ManejadorSeccion], avisos: Avisos, reloj: Reloj
    ) -> None:
        self._manejadores = list(manejadores)
        self._avisos = avisos
        self._reloj = reloj

    # -- utilidades ---------------------------------------------------------------------

    def _manejador_de(self, parametro: str) -> ManejadorSeccion:
        for manejador in self._manejadores:
            if parametro.startswith(manejador.prefijo):
                return manejador
        raise invalido(parametro, "parámetro desconocido")

    def _por_seccion(self, seccion: SeccionConfiguracion) -> ManejadorSeccion:
        return next(m for m in self._manejadores if m.seccion == seccion)

    async def _conjunto_bloqueado(self, uow: UnidadDeTrabajo, conjunto_id: UUID) -> Conjunto:
        conjunto = await uow.conjuntos.bloquear(conjunto_id)
        if conjunto is None:
            raise NoEncontrado("CONJUNTO_NO_ENCONTRADO", "El conjunto no existe")
        return conjunto

    async def _solicitud(
        self, uow: UnidadDeTrabajo, conjunto_id: UUID, solicitud_id: UUID, *, bloquear: bool
    ) -> SolicitudCambio:
        solicitud = await uow.solicitudes.por_id(conjunto_id, solicitud_id, bloquear=bloquear)
        if solicitud is None:
            raise NoEncontrado("SOLICITUD_NO_ENCONTRADA", "La solicitud no existe")
        return solicitud

    async def _aplicar(
        self, uow: UnidadDeTrabajo, contexto: ContextoCambio, cambios: Sequence[Cambio]
    ) -> None:
        agrupados: dict[SeccionConfiguracion, list[Cambio]] = defaultdict(list)
        for cambio in cambios:
            agrupados[cambio.seccion].append(cambio)
        for manejador in self._manejadores:
            if manejador.seccion in agrupados:
                await manejador.aplicar(uow, contexto, agrupados[manejador.seccion])

    async def _validar_estado_final(
        self,
        uow: UnidadDeTrabajo,
        contexto: ContextoCambio,
        secciones: Iterable[SeccionConfiguracion],
    ) -> None:
        tocadas = set(secciones)
        for manejador in self._manejadores:
            if manejador.seccion in tocadas and isinstance(manejador, ValidadorEstadoFinal):
                await manejador.validar_estado_final(uow, contexto)

    async def _auditar(
        self,
        uow: UnidadDeTrabajo,
        conjunto_id: UUID,
        usuario_id: UUID | None,
        accion: str,
        solicitud_id: UUID,
        **datos: object,
    ) -> None:
        await uow.auditoria.registrar(
            EventoAuditoria(
                accion=accion,
                entidad="solicitud_cambio",
                entidad_id=str(solicitud_id),
                usuario_id=usuario_id,
                conjunto_id=conjunto_id,
                datos=dict(datos),
            )
        )

    # -- consulta -----------------------------------------------------------------------

    async def configuracion(self, uow: UnidadDeTrabajo, conjunto_id: UUID) -> ConfiguracionVigente:
        conjunto = await uow.conjuntos.por_id(conjunto_id)
        if conjunto is None:
            raise NoEncontrado("CONJUNTO_NO_ENCONTRADO", "El conjunto no existe")
        secciones = [
            SeccionVigente(m.seccion, await m.instantanea(uow, conjunto)) for m in self._manejadores
        ]
        return ConfiguracionVigente(
            conjunto=conjunto,
            secciones=secciones,
            parametros_pendientes=await uow.solicitudes.parametros_pendientes(conjunto_id),
            suma_coeficientes=str(suma_coeficientes(await uow.unidades.listar(conjunto_id))),
            solicitud_operacion=await uow.solicitudes.pendiente_de_tipo(
                conjunto_id, TipoSolicitud.CONFIGURACION_INICIAL
            ),
        )

    async def listar(
        self, uow: UnidadDeTrabajo, conjunto_id: UUID, estado: EstadoSolicitud | None
    ) -> Sequence[SolicitudCambio]:
        return await uow.solicitudes.listar(conjunto_id, estado)

    async def obtener(
        self, uow: UnidadDeTrabajo, conjunto_id: UUID, solicitud_id: UUID
    ) -> SolicitudCambio:
        return await self._solicitud(uow, conjunto_id, solicitud_id, bloquear=False)

    # -- propuestas ---------------------------------------------------------------------

    async def proponer(
        self,
        uow: UnidadDeTrabajo,
        contexto: ContextoConjunto,
        motivo: str,
        propuestas: Sequence[tuple[str, object]],
    ) -> SolicitudCambio:
        motivo = motivo.strip()
        if not motivo:
            raise DatosInvalidos("MOTIVO_REQUERIDO", "Indica el motivo del cambio")
        if not propuestas:
            raise DatosInvalidos("SIN_CAMBIOS", "No hay cambios para proponer")
        conjunto = await self._conjunto_bloqueado(uow, contexto.conjunto_id)
        en_operacion = conjunto.etapa == EtapaConjunto.EN_OPERACION
        if not en_operacion and await uow.solicitudes.pendiente_de_tipo(
            conjunto.id, TipoSolicitud.CONFIGURACION_INICIAL
        ):
            raise Conflicto(
                "CONFIGURACION_EN_APROBACION",
                "La configuración inicial está en aprobación del consejo; cancela la solicitud "
                "para hacer cambios",
            )

        por_manejador: dict[SeccionConfiguracion, dict[str, object]] = defaultdict(dict)
        for parametro, valor in propuestas:
            manejador = self._manejador_de(parametro)
            if parametro in por_manejador[manejador.seccion]:
                raise invalido(parametro, "está repetido")
            por_manejador[manejador.seccion][parametro] = valor

        cambio_ctx = ContextoCambio(conjunto=conjunto, usuario_id=contexto.usuario.id)
        cambios: list[Cambio] = []
        for manejador in self._manejadores:
            if manejador.seccion in por_manejador:
                cambios.extend(
                    await manejador.preparar(uow, cambio_ctx, por_manejador[manejador.seccion])
                )
        if not cambios:
            raise DatosInvalidos("SIN_CAMBIOS", "Los valores propuestos son iguales a los vigentes")

        ahora = self._reloj.ahora()
        if not en_operacion:
            async with efectos_diferidos() as efectos:
                aplicar_ctx = replace(cambio_ctx, efectos=efectos)
                await self._aplicar(uow, aplicar_ctx, cambios)
                await self._validar_estado_final(uow, aplicar_ctx, {c.seccion for c in cambios})
                solicitud_id = await uow.solicitudes.crear(
                    NuevaSolicitud(
                        conjunto_id=conjunto.id,
                        tipo=TipoSolicitud.DIRECTO,
                        propuesta_por_id=contexto.usuario.id,
                        motivo=motivo,
                        cambios=tuple(cambios),
                        estado=EstadoSolicitud.APROBADA,
                        expira_en=None,
                        aplicada_en=ahora,
                    )
                )
                await self._auditar(
                    uow,
                    conjunto.id,
                    contexto.usuario.id,
                    "APLICAR_CONFIGURACION",
                    solicitud_id,
                    parametros=[c.parametro for c in cambios],
                    cambios=cambios_para_auditoria(cambios),
                )
            return await self._solicitud(uow, conjunto.id, solicitud_id, bloquear=False)

        bloqueados = await uow.solicitudes.parametros_pendientes(conjunto.id)
        en_conflicto = sorted(c.etiqueta for c in cambios if c.parametro in bloqueados)
        if en_conflicto:
            raise Conflicto(
                "PARAMETRO_EN_APROBACION",
                "Ya hay una solicitud pendiente para: " + ", ".join(en_conflicto),
            )
        return await self._crear_pendiente(
            uow, conjunto, contexto, TipoSolicitud.APROBACION, motivo, cambios
        )

    async def _crear_pendiente(
        self,
        uow: UnidadDeTrabajo,
        conjunto: Conjunto,
        contexto: ContextoConjunto,
        tipo: TipoSolicitud,
        motivo: str,
        cambios: Sequence[Cambio],
    ) -> SolicitudCambio:
        consejo = await uow.membresias.buscar(conjunto.id, rol=Rol.CONSEJO)
        if not consejo:
            raise Conflicto(
                "SIN_CONSEJO",
                "El conjunto no tiene consejeros registrados para aprobar la solicitud",
            )
        # Nadie aprueba su propia propuesta.
        consejeros = [c for c in consejo if c.usuario.id != contexto.usuario.id]
        if not consejeros:
            raise Conflicto(
                "SIN_APROBADORES",
                "Quien propone no puede aprobar su propia solicitud y no hay otros consejeros "
                "que la aprueben",
            )
        solicitud_id = await uow.solicitudes.crear(
            NuevaSolicitud(
                conjunto_id=conjunto.id,
                tipo=tipo,
                propuesta_por_id=contexto.usuario.id,
                motivo=motivo,
                cambios=tuple(cambios),
                estado=EstadoSolicitud.PENDIENTE,
                expira_en=self._reloj.ahora() + VIGENCIA_SOLICITUD,
                aplicada_en=None,
            )
        )
        for consejero in consejeros:
            await uow.solicitudes.agregar_aprobador(
                solicitud_id, consejero.usuario.id, consejero.membresia.id
            )
        solicitud = await self._solicitud(uow, conjunto.id, solicitud_id, bloquear=False)
        await self._avisos.solicitud_creada(uow, conjunto, solicitud, consejeros)
        await self._auditar(
            uow,
            conjunto.id,
            contexto.usuario.id,
            "PROPONER_CONFIGURACION",
            solicitud_id,
            tipo=str(tipo),
            cambios=cambios_para_auditoria(cambios),
        )
        return solicitud

    async def solicitar_operacion(
        self, uow: UnidadDeTrabajo, contexto: ContextoConjunto, motivo: str
    ) -> SolicitudCambio:
        """Envía la configuración inicial completa al consejo para pasar a operación."""
        motivo = motivo.strip()
        if not motivo:
            raise DatosInvalidos("MOTIVO_REQUERIDO", "Indica el motivo de la solicitud")
        conjunto = await self._conjunto_bloqueado(uow, contexto.conjunto_id)
        if conjunto.etapa != EtapaConjunto.CONFIGURACION_INICIAL:
            raise Conflicto("CONJUNTO_EN_OPERACION", "El conjunto ya está en operación")
        if await uow.solicitudes.pendiente_de_tipo(
            conjunto.id, TipoSolicitud.CONFIGURACION_INICIAL
        ):
            raise Conflicto(
                "CONFIGURACION_EN_APROBACION", "Ya hay una solicitud de paso a operación pendiente"
            )
        unidades = [u for u in await uow.unidades.listar(conjunto.id) if u.activa]
        suma = suma_coeficientes(unidades)
        if not unidades or suma != CIEN:
            raise DatosInvalidos(
                "SUMA_COEFICIENTES",
                f"Los coeficientes de las unidades activas deben sumar 100; suman {suma}",
            )
        cambios = [
            Cambio(manejador.seccion, p.parametro, p.etiqueta, p.valor, p.valor)
            for manejador in self._manejadores
            for p in await manejador.instantanea(uow, conjunto)
        ]
        cambios.append(
            Cambio(
                SeccionConfiguracion.GENERAL,
                PARAMETRO_ETAPA,
                "Etapa del conjunto",
                str(EtapaConjunto.CONFIGURACION_INICIAL),
                str(EtapaConjunto.EN_OPERACION),
            )
        )
        return await self._crear_pendiente(
            uow, conjunto, contexto, TipoSolicitud.CONFIGURACION_INICIAL, motivo, cambios
        )

    # -- resolución ---------------------------------------------------------------------

    async def _aplicar_aprobada(
        self, uow: UnidadDeTrabajo, conjunto: Conjunto, solicitud: SolicitudCambio
    ) -> tuple[EfectosDiferidos, str | None]:
        """Aplica la solicitud y valida el estado final en un punto de guardado.

        Devuelve los efectos externos por confirmar y, si ya no se puede aplicar, el motivo (en
        ese caso no queda ningún cambio aplicado).
        """
        efectos = EfectosDiferidos()
        inicial = solicitud.tipo == TipoSolicitud.CONFIGURACION_INICIAL
        contexto = ContextoCambio(
            conjunto=replace(conjunto, etapa=EtapaConjunto.EN_OPERACION) if inicial else conjunto,
            usuario_id=solicitud.propuesta_por_id,
            efectos=efectos,
        )
        try:
            async with uow.punto_de_guardado():
                if inicial:
                    await uow.conjuntos.cambiar_etapa(conjunto.id, EtapaConjunto.EN_OPERACION)
                    secciones = {m.seccion for m in self._manejadores}
                else:
                    await self._aplicar(uow, contexto, solicitud.cambios)
                    secciones = {c.seccion for c in solicitud.cambios}
                await self._validar_estado_final(uow, contexto, secciones)
        except (DatosInvalidos, Conflicto) as error:
            await efectos.revertir()
            return efectos, error.mensaje
        except BaseException:
            await efectos.revertir()
            raise
        return efectos, None

    async def _resolver(
        self,
        uow: UnidadDeTrabajo,
        conjunto: Conjunto,
        solicitud: SolicitudCambio,
        estado: EstadoSolicitud,
        usuario_id: UUID | None,
    ) -> SolicitudCambio:
        ahora = self._reloj.ahora()
        efectos: EfectosDiferidos | None = None
        motivo_resolucion: str | None = None
        if estado == EstadoSolicitud.APROBADA:
            efectos, motivo_resolucion = await self._aplicar_aprobada(uow, conjunto, solicitud)
            if motivo_resolucion is not None:
                # No se deja la solicitud abierta: ya no se puede aplicar tal como se aprobó.
                estado = EstadoSolicitud.RECHAZADA
                motivo_resolucion = f"Ya no se puede aplicar: {motivo_resolucion}"
        aplicada = estado == EstadoSolicitud.APROBADA
        await uow.solicitudes.resolver(solicitud.id, estado, ahora, aplicada, motivo_resolucion)
        datos: dict[str, object] = {"cambios": cambios_para_auditoria(solicitud.cambios)}
        if motivo_resolucion is not None:
            datos["motivoResolucion"] = motivo_resolucion
        await self._auditar(
            uow, conjunto.id, usuario_id, f"SOLICITUD_{estado}", solicitud.id, **datos
        )
        resuelta = await self._solicitud(uow, conjunto.id, solicitud.id, bloquear=False)
        await self._avisos.solicitud_resuelta(uow, conjunto, resuelta, estado)
        if efectos is not None and aplicada:
            # Las cuentas (administradores nuevos o retirados) cambian al final.
            try:
                await efectos.confirmar()
            except BaseException:
                await efectos.revertir()
                raise
        return resuelta

    async def _evaluar(
        self,
        uow: UnidadDeTrabajo,
        conjunto: Conjunto,
        solicitud: SolicitudCambio,
        usuario_id: UUID | None,
    ) -> SolicitudCambio:
        """Aplica la solicitud si todos los consejeros que siguen activos la aprobaron."""
        if solicitud.expira_en is not None and solicitud.expira_en <= self._reloj.ahora():
            return await self._resolver(uow, conjunto, solicitud, EstadoSolicitud.VENCIDA, None)
        if any(a.voto == Voto.RECHAZADA for a in solicitud.aprobadores):
            return await self._resolver(
                uow, conjunto, solicitud, EstadoSolicitud.RECHAZADA, usuario_id
            )
        activos = {
            m.membresia.id for m in await uow.membresias.buscar(conjunto.id, rol=Rol.CONSEJO)
        }
        vigentes = [a for a in solicitud.aprobadores if a.membresia_id in activos]
        if vigentes and all(a.voto == Voto.APROBADA for a in vigentes):
            return await self._resolver(
                uow, conjunto, solicitud, EstadoSolicitud.APROBADA, usuario_id
            )
        return solicitud

    async def votar(
        self,
        uow: UnidadDeTrabajo,
        contexto: ContextoConjunto,
        solicitud_id: UUID,
        voto: Voto,
        comentario: str | None,
    ) -> SolicitudCambio:
        comentario = comentario.strip() if comentario else None
        if voto == Voto.RECHAZADA and not comentario:
            raise DatosInvalidos("COMENTARIO_REQUERIDO", "Explica el motivo del rechazo")
        conjunto = await self._conjunto_bloqueado(uow, contexto.conjunto_id)
        solicitud = await self._solicitud(uow, conjunto.id, solicitud_id, bloquear=True)
        if solicitud.estado != EstadoSolicitud.PENDIENTE:
            raise Conflicto("SOLICITUD_RESUELTA", "La solicitud ya fue resuelta")
        ahora = self._reloj.ahora()
        if solicitud.expira_en is not None and solicitud.expira_en <= ahora:
            return await self._resolver(uow, conjunto, solicitud, EstadoSolicitud.VENCIDA, None)
        aprobador = next(
            (a for a in solicitud.aprobadores if a.usuario_id == contexto.usuario.id), None
        )
        consejo_activo = {m.id for m in contexto.membresias if m.rol == Rol.CONSEJO and m.activo}
        if aprobador is None or aprobador.membresia_id not in consejo_activo:
            raise AccesoDenegado("NO_ES_APROBADOR", "No eres aprobador de esta solicitud")
        if aprobador.voto is not None:
            raise Conflicto("VOTO_REGISTRADO", "Ya votaste esta solicitud")
        await uow.solicitudes.registrar_voto(
            solicitud.id, contexto.usuario.id, voto, comentario, ahora
        )
        await self._auditar(
            uow,
            conjunto.id,
            contexto.usuario.id,
            "VOTAR_SOLICITUD",
            solicitud.id,
            voto=str(voto),
        )
        actualizada = await self._solicitud(uow, conjunto.id, solicitud.id, bloquear=False)
        return await self._evaluar(uow, conjunto, actualizada, contexto.usuario.id)

    async def cancelar(
        self, uow: UnidadDeTrabajo, contexto: ContextoConjunto, solicitud_id: UUID
    ) -> SolicitudCambio:
        conjunto = await self._conjunto_bloqueado(uow, contexto.conjunto_id)
        solicitud = await self._solicitud(uow, conjunto.id, solicitud_id, bloquear=True)
        if solicitud.propuesta_por_id != contexto.usuario.id:
            raise AccesoDenegado(
                "SOLO_PROPONENTE", "Solo quien propuso la solicitud puede cancelarla"
            )
        if solicitud.estado != EstadoSolicitud.PENDIENTE:
            raise Conflicto("SOLICITUD_RESUELTA", "La solicitud ya fue resuelta")
        return await self._resolver(
            uow, conjunto, solicitud, EstadoSolicitud.CANCELADA, contexto.usuario.id
        )

    async def reevaluar_por_retiro(
        self, uow: UnidadDeTrabajo, conjunto_id: UUID, usuario_id: UUID, actor_id: UUID | None
    ) -> None:
        """Tras retirar a un consejero, sus solicitudes pendientes se evalúan sin su voto."""
        conjunto = await self._conjunto_bloqueado(uow, conjunto_id)
        for solicitud_id in await uow.solicitudes.pendientes_con_aprobador(conjunto_id, usuario_id):
            solicitud = await self._solicitud(uow, conjunto_id, solicitud_id, bloquear=True)
            if solicitud.estado == EstadoSolicitud.PENDIENTE:
                await self._evaluar(uow, conjunto, solicitud, actor_id)

    # -- tareas periódicas --------------------------------------------------------------

    async def vencer(self, uow: UnidadDeTrabajo, ahora: datetime) -> int:
        """Vence las solicitudes de cada conjunto en su propio punto de guardado.

        Bloquea en el mismo orden que votar (conjunto y luego solicitud) para no cruzarse con un
        voto en curso.
        """
        total = 0
        for conjunto_id in await uow.solicitudes.conjuntos_con_vencidas(ahora):
            try:
                async with uow.punto_de_guardado():
                    conjunto = await self._conjunto_bloqueado(uow, conjunto_id)
                    vencidas = await uow.solicitudes.vencidas(conjunto_id, ahora)
                    for solicitud in vencidas:
                        await self._resolver(
                            uow, conjunto, solicitud, EstadoSolicitud.VENCIDA, None
                        )
            except Exception:
                _log.exception("No se pudieron vencer las solicitudes del conjunto %s", conjunto_id)
                continue
            total += len(vencidas)
        return total

    async def recordar(self, uow: UnidadDeTrabajo, ahora: datetime) -> int:
        enviados = 0
        for solicitud in await uow.solicitudes.por_recordar(ahora - RECORDATORIO_TRAS):
            conjunto = await uow.conjuntos.por_id(solicitud.conjunto_id)
            if conjunto is None:
                continue
            activos = {
                m.membresia.id: m.usuario.email
                for m in await uow.membresias.buscar(conjunto.id, rol=Rol.CONSEJO)
            }
            destinatarios = [
                activos[a.membresia_id]
                for a in solicitud.aprobadores
                if a.voto is None and a.membresia_id in activos
            ]
            if destinatarios:
                await self._avisos.recordatorio_solicitud(uow, conjunto, solicitud, destinatarios)
                enviados += 1
            await uow.solicitudes.marcar_recordatorio(solicitud.id, ahora)
        return enviados
