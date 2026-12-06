"""Puertos de la integración abierta de domicilios (Fase 18)."""

from collections.abc import Mapping, Sequence
from datetime import datetime
from typing import Any, Protocol
from uuid import UUID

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
    ResultadoEnvio,
    Vinculacion,
)
from app.domain.enums import EstadoAppDomicilios, EstadoDomicilio, EstadoEventoDomicilios


class ProveedorDomicilios(Protocol):
    """Contrato con las apps de domicilios. Una app con su propia API se suma con otro
    adaptador sin tocar los casos de uso."""

    def verificar_encabezados(self, encabezados: Mapping[str, str], ahora: datetime) -> None:
        """Revisa que vengan la firma y la marca de tiempo y que la marca esté dentro de la
        tolerancia, sin el secreto. Lanza ``NoAutenticado``. Se llama antes de leer el secreto
        para no consultar Secrets Manager con peticiones que ya se sabe que no valen."""
        ...

    def autenticar(
        self, secreto: str, encabezados: Mapping[str, str], cuerpo: bytes, ahora: datetime
    ) -> Mapping[str, Any]:
        """Verifica la firma y la marca de tiempo y devuelve el cuerpo. Lanza ``NoAutenticado``
        si la firma no coincide o la marca está fuera de la tolerancia."""
        ...

    def leer_codigo(self, datos: Mapping[str, Any]) -> str:
        """Código de vinculación de una solicitud de canje. Lanza ``DatosInvalidos``."""
        ...

    def leer_evento(self, datos: Mapping[str, Any]) -> EventoEntrante:
        """Evento entrante del contrato. Lanza ``DatosInvalidos``."""
        ...

    async def enviar(self, url: str, secreto: str, evento: Mapping[str, object]) -> ResultadoEnvio:
        """Envía un evento saliente firmado; nunca lanza por errores de red."""
        ...


class RepositorioDomicilios(Protocol):
    # -- apps (plataforma) ------------------------------------------------------------------

    async def apps(self) -> Sequence[AppDomicilios]: ...

    async def app(self, app_id: UUID) -> AppDomicilios | None: ...

    async def nombre_en_uso(self, nombre: str, excepto: UUID | None) -> bool: ...

    async def crear_app(self, nueva: NuevaApp) -> AppDomicilios: ...

    async def actualizar_app(self, app_id: UUID, nombre: str, url_eventos: str) -> None: ...

    async def cambiar_estado_app(self, app_id: UUID, estado: EstadoAppDomicilios) -> None: ...

    async def cambiar_secreto_app(self, app_id: UUID, referencia: str, pista: str) -> None: ...

    async def apps_activas(self, ids: Sequence[UUID]) -> frozenset[UUID]: ...

    # -- configuración del conjunto ---------------------------------------------------------

    async def configuracion(self, conjunto_id: UUID) -> ConfiguracionDomicilios: ...

    async def guardar_configuracion(self, c: ConfiguracionDomicilios, ahora: datetime) -> None:
        """Guarda el margen y deja aceptadas exactamente las apps de la lista."""
        ...

    async def acepta(self, conjunto_id: UUID, app_id: UUID) -> bool:
        """La app está activa y el conjunto la aceptó."""
        ...

    async def apps_del_conjunto(self, conjunto_id: UUID) -> Sequence[AppEnConjunto]:
        """Apps activas, con la marca de si el conjunto las aceptó."""
        ...

    # -- vinculaciones ----------------------------------------------------------------------

    async def crear_vinculacion(self, nueva: NuevaVinculacion) -> Vinculacion | None:
        """``None`` si el código ya existe para esa app (se genera otro)."""
        ...

    async def descartar_codigos(
        self, usuario_id: UUID, unidad_id: UUID, app_id: UUID, ahora: datetime
    ) -> None:
        """Revoca los códigos sin canjear del residente para esa unidad y app."""
        ...

    async def vinculacion(self, vinculacion_id: UUID) -> Vinculacion | None: ...

    async def vinculaciones(self, usuario_id: UUID, conjunto_id: UUID) -> Sequence[Vinculacion]:
        """Vigentes (sin revocar) del residente en el conjunto."""
        ...

    async def vinculada_vigente(self, usuario_id: UUID, unidad_id: UUID, app_id: UUID) -> bool: ...

    async def revocar(self, vinculacion_id: UUID, ahora: datetime) -> bool: ...

    async def canjear(
        self, app_id: UUID, codigo_hash: str, identificador: str, ahora: datetime
    ) -> Vinculacion | None:
        """Canjea un código vigente y sin usar; el código deja de existir."""
        ...

    async def por_identificador(self, app_id: UUID, identificador: str) -> Vinculacion | None:
        """Vinculación vigente (canjeada y sin revocar) con ese identificador."""
        ...

    # -- domicilios esperados ---------------------------------------------------------------

    async def crear_domicilio(self, nuevo: NuevoDomicilio) -> DomicilioEsperado | None:
        """``None`` si la app ya anunció ese pedido."""
        ...

    async def domicilio(
        self, conjunto_id: UUID, domicilio_id: UUID, bloquear: bool = False
    ) -> DomicilioEsperado | None: ...

    async def vigentes(
        self,
        conjunto_id: UUID,
        ahora: datetime,
        unidades: Sequence[UUID] | None,
        *,
        incluir_futuros: bool,
        adentro_desde: datetime,
    ) -> Sequence[DomicilioEsperado]:
        """Esperados sin vencer (sin ``incluir_futuros``, solo los que ya empezaron su franja) y
        los que entraron después de ``adentro_desde`` y no han salido. Con ``unidades``, solo
        los de esas unidades."""
        ...

    async def domicilio_de_pedido(
        self, app_id: UUID, referencia: str, bloquear: bool = False
    ) -> DomicilioEsperado | None:
        """Domicilio que la app anunció con esa referencia, en cualquier estado."""
        ...

    async def actualizar_pedido(self, domicilio_id: UUID, datos: ActualizacionPedido) -> None:
        """Corrige los datos de un domicilio integrado que sigue esperado."""
        ...

    async def marcar_cancelado(
        self, app_id: UUID, referencia: str, vinculacion_id: UUID, ahora: datetime
    ) -> None:
        """Recuerda que la app canceló el pedido (aunque aún no lo hubiera anunciado)."""
        ...

    async def pedido_cancelado(self, app_id: UUID, referencia: str) -> bool: ...

    async def cancelar_pedido(self, vinculacion_id: UUID, referencia: str) -> int: ...

    async def cancelar_de_vinculacion(self, vinculacion_id: UUID) -> int:
        """Cancela los domicilios esperados que anunció la app con esa vinculación."""
        ...

    async def cambiar_estado(
        self,
        domicilio_id: UUID,
        estado: EstadoDomicilio,
        registro_acceso_id: UUID | None = None,
    ) -> None: ...

    async def salida_de_acceso(
        self, conjunto_id: UUID, registro_acceso_id: UUID
    ) -> DomicilioEsperado | None:
        """Marca SALIDA el domicilio que entró con ese registro, si lo hay."""
        ...

    async def vencer(self, ahora: datetime) -> int: ...

    async def cerrar_adentro(self, entrada_hasta: datetime) -> int:
        """Cierra como SALIDA (sin aviso) los domicilios que entraron hasta esa hora y siguen
        adentro."""
        ...

    async def anonimizar(self, conjunto_id: UUID, antes_de: datetime, ahora: datetime) -> int: ...

    # -- eventos ----------------------------------------------------------------------------

    async def registrar_entrante(
        self, app_id: UUID, evento: EventoEntrante, ahora: datetime
    ) -> UUID | None:
        """Registra el evento como RECIBIDO; ``None`` si ya se había recibido (repetido)."""
        ...

    async def cerrar_entrante(
        self, registro_id: UUID, estado: EstadoEventoDomicilios, error: str | None, ahora: datetime
    ) -> None: ...

    async def encolar(self, app_id: UUID, evento: EventoSaliente, ahora: datetime) -> None: ...

    async def descartar_envios_suspendidas(self, ahora: datetime, motivo: str) -> int:
        """Cierra como FALLIDO, con ese motivo, los avisos pendientes de apps no activas."""
        ...

    async def descartar_envios_de(
        self, app_id: UUID, identificador: str, motivo: str, ahora: datetime
    ) -> int:
        """Cierra como FALLIDO, con ese motivo, los avisos pendientes para ese identificador."""
        ...

    async def tomar_envio(self, ahora: datetime, minutos_abandono: int) -> EnvioPendiente | None:
        """Toma el siguiente aviso pendiente de una app activa."""
        ...

    async def cerrar_envio(
        self,
        registro_id: UUID,
        estado: EstadoEventoDomicilios,
        error: str | None,
        proximo_intento: datetime | None,
        ahora: datetime,
    ) -> None: ...

    async def purgar(self, app_id: UUID, antes_de: datetime) -> int:
        """Borra los eventos cerrados de la app y las marcas de pedidos cancelados anteriores a
        ``antes_de``."""
        ...

    async def eventos(self, app_id: UUID | None, limite: int) -> Sequence[EventoDomicilios]: ...
