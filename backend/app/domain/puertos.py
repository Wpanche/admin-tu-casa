"""Puertos del dominio.

Los casos de uso dependen de estas abstracciones; las implementaciones
(PostgreSQL, Cognito) viven en ``app.infrastructure`` y se inyectan desde
``app.api.deps``.
"""

from collections.abc import Awaitable, Callable, Mapping, Sequence
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from datetime import date, datetime, time
from decimal import Decimal
from enum import StrEnum
from typing import Literal, Protocol
from uuid import UUID

from app.domain.cartera import (
    AplicacionPago,
    CertificadoCartera,
    ConceptoCobro,
    ConfiguracionCartera,
    CuentaCobro,
    DatosConcepto,
    DocumentoGenerado,
    EnvioDocumento,
    ImportacionExtracto,
    Imputacion,
    InteresMes,
    ItemCuenta,
    MovimientoBancario,
    MovimientoFondo,
    NuevaCuentaCobro,
    NuevaTasaReferencia,
    NuevoMovimientoBancario,
    NuevoMovimientoFondo,
    NuevoPagoCuota,
    PagoCuota,
    TasaMora,
    TasaReferencia,
    TrabajoDocumento,
)
from app.domain.entidades import (
    Archivo,
    Conjunto,
    CorreoSaliente,
    DatosMascota,
    Documento,
    DocumentoVehiculo,
    EventoAuditoria,
    Identidad,
    Mascota,
    Membresia,
    MembresiaDetallada,
    MiembroConjunto,
    NuevaMembresia,
    NuevaPoliticaDatos,
    NuevaSolicitud,
    NuevaUnidad,
    NuevoArchivo,
    NuevoConjunto,
    NuevoCorreo,
    NuevoUsuario,
    PeriodoResidencia,
    PoliticaDatos,
    RequisitoVehiculo,
    SolicitudCambio,
    Torre,
    Unidad,
    Usuario,
    Vehiculo,
)
from app.domain.enums import (
    CanalPagoCuota,
    CategoriaDocumento,
    CategoriaMinuta,
    CausaPagoDuplicado,
    EstadoAvisoLlegada,
    EstadoCartera,
    EstadoCertificado,
    EstadoCobro,
    EstadoCorreo,
    EstadoCorrespondencia,
    EstadoCuentaCobro,
    EstadoLlamada,
    EstadoPago,
    EstadoPagoCuota,
    EstadoPagoDuplicado,
    EstadoPrestamo,
    EstadoSolicitud,
    EstadoTrasteo,
    EstadoVehiculo,
    EstadoVisita,
    EtapaConjunto,
    FormatoExtracto,
    ModoWompi,
    MotivoSupresion,
    NaturalezaMovimiento,
    OrigenResidencia,
    Rol,
    TipoCertificado,
    TipoCorrespondencia,
    TipoDocumentoGenerado,
    TipoIntentoPorteria,
    TipoResidente,
    TipoSolicitud,
    TipoUnidad,
    TipoVehiculo,
    Voto,
)
from app.domain.parqueaderos import (
    Asignacion,
    AvisoLlegada,
    CierrePagoDuplicado,
    Cobro,
    CompromisoSorteo,
    ConfiguracionParqueaderos,
    ConfiguracionRecaudo,
    DatosCelda,
    DatosTarifa,
    Liquidacion,
    NuevaAsignacion,
    NuevaOcupacion,
    NuevoCobro,
    NuevoCompromisoSorteo,
    NuevoPago,
    Ocupacion,
    Pago,
    PagoDuplicado,
    Parqueadero,
    Prestamo,
    SecretosWompi,
    Sorteo,
    TarifaVisitante,
    TurnoCaja,
    VehiculoSorteo,
)
from app.domain.porteria import (
    AutorizacionVisita,
    ConfiguracionPorteria,
    Correspondencia,
    CorrespondenciaPorRecordar,
    DatosTrasteo,
    EntradaMinuta,
    FiltroAccesos,
    FiltroMinuta,
    LlamadaPorteria,
    NuevaAutorizacion,
    NuevoRegistroAcceso,
    RegistroAcceso,
    SuscripcionPush,
    Trasteo,
)
from app.domain.puertos_anuncios import RepositorioAnuncios
from app.domain.puertos_asambleas import RepositorioAsambleas
from app.domain.puertos_comercio import RepositorioComercio
from app.domain.puertos_comunidad import (
    RepositorioComunicados,
    RepositorioContratos,
    RepositorioConvivencia,
    RepositorioMantenimiento,
    RepositorioPolizas,
    RepositorioPqrs,
    RepositorioProveedores,
    RepositorioReservas,
    RepositorioZonas,
)
from app.domain.puertos_consejo import RepositorioCambiosConsejo
from app.domain.puertos_derechos_titular import RepositorioDerechosTitular
from app.domain.puertos_domicilios import RepositorioDomicilios
from app.domain.puertos_fraude import RepositorioFraude
from app.domain.puertos_licitaciones import RepositorioLicitaciones
from app.domain.puertos_presupuesto import RepositorioPresupuestos
from app.domain.puertos_radicacion import RepositorioRadicacion
from app.domain.puertos_reservas_externas import RepositorioReservasExternas
from app.domain.puertos_suscripciones import RepositorioSuscripciones
from app.domain.puertos_transparencia import (
    RepositorioAccesosSensibles,
    RepositorioAlertas,
    RepositorioAuditores,
    RepositorioContabilidad,
    RepositorioEgresos,
    RepositorioHallazgos,
    RepositorioInformes,
)
from app.domain.puertos_vitrina import RepositorioVitrina
from app.domain.retencion import RetencionConjunto, RetencionPlataforma


@dataclass(frozen=True, slots=True)
class EstadoCuenta:
    """Estado de una cuenta en el proveedor de identidad."""

    estado: str
    habilitada: bool
    mfa: bool


class VerificadorTokens(Protocol):
    def verificar(self, token: str) -> Identidad: ...


class ProveedorIdentidad(Protocol):
    """Operaciones administrativas sobre las cuentas (Cognito)."""

    async def invitar(self, email: str, nombre_completo: str) -> str:
        """Crea la cuenta, envía la invitación y devuelve el ``sub``."""
        ...

    async def eliminar(self, sub: str) -> None:
        """Elimina una cuenta recién creada (compensación si falla el registro local)."""
        ...

    async def sub_por_email(self, email: str) -> str:
        """``sub`` de la cuenta que ya existe con ese correo (si ``invitar`` dijo que existía)."""
        ...

    async def reenviar_invitacion(self, sub: str) -> None: ...

    async def agregar_a_grupo(self, sub: str, grupo: str) -> None: ...

    async def restablecer_contrasena(self, sub: str) -> None: ...

    async def restablecer_mfa(self, sub: str) -> None: ...

    async def deshabilitar(self, sub: str) -> None: ...

    async def habilitar(self, sub: str) -> None: ...

    async def cerrar_sesiones(self, sub: str) -> None: ...

    async def mfa_activo(self, sub: str) -> bool: ...

    async def email_verificado(self, sub: str) -> str:
        """Devuelve el email actual y verificado de la cuenta."""
        ...

    async def estado_cuenta(self, sub: str) -> EstadoCuenta: ...

    async def correos_del_grupo(self, grupo: str) -> list[str]:
        """Correos de las cuentas habilitadas de un grupo (por ejemplo, los SUPER_ADMIN)."""
        ...


class AlmacenArchivos(Protocol):
    """Almacenamiento de objetos (S3 o compatible)."""

    async def guardar(self, llave: str, contenido: bytes, tipo_contenido: str) -> None: ...

    async def leer(self, llave: str) -> bytes: ...

    async def url_descarga(self, llave: str, nombre: str, segundos: int) -> str:
        """URL temporal y firmada para descargar el archivo."""
        ...

    async def eliminar(self, llave: str) -> None:
        """Borra el objeto. No falla si ya no existe."""
        ...


class LimpiadorImagenes(Protocol):
    """Quita los metadatos (EXIF con la ubicación GPS, textos incrustados) de una foto antes de
    publicarla."""

    def sin_metadatos(self, contenido: bytes, tipo_contenido: str) -> bytes:
        """La misma imagen re-codificada sin metadatos y con la orientación aplicada. Lanza
        ``DatosInvalidos`` si no es una imagen válida."""
        ...


@dataclass(frozen=True, slots=True)
class Adjunto:
    nombre: str
    contenido: bytes
    tipo_contenido: str


class EnviadorCorreo(Protocol):
    async def enviar(
        self, destinatario: str, asunto: str, cuerpo: str, adjuntos: Sequence[Adjunto] = ()
    ) -> str:
        """Envía el correo y devuelve el identificador del mensaje."""
        ...


class ResultadoPush(StrEnum):
    ENTREGADO = "ENTREGADO"
    # El servicio de push indica que la suscripción ya no existe: se elimina.
    CADUCADA = "CADUCADA"
    FALLO = "FALLO"


class CanalPush(Protocol):
    """Envío de notificaciones Web Push (protocolo estándar con llaves VAPID)."""

    @property
    def llave_publica(self) -> str: ...

    async def enviar(self, suscripcion: SuscripcionPush, contenido: str) -> ResultadoPush: ...


class EstadoAvisoPush(StrEnum):
    PENDIENTE = "PENDIENTE"
    # Llegó por push al menos a un dispositivo.
    ENVIADO = "ENVIADO"
    # No llegó por push: salió por un canal adicional o se encoló el correo de respaldo.
    RESPALDO = "RESPALDO"
    # No llegó por ningún canal (el aviso no admite correo).
    FALLIDO = "FALLIDO"
    # La cuenta quedó deshabilitada antes del envío.
    DESCARTADO = "DESCARTADO"


@dataclass(frozen=True, slots=True)
class AvisoPushTomado:
    """Aviso de la bandeja de salida que un despachador tomó para enviar."""

    id: UUID
    usuario: Usuario
    conjunto_id: UUID | None
    aviso: dict[str, object]
    intentos: int
    suscripciones: tuple[SuscripcionPush, ...]


@dataclass(frozen=True, slots=True)
class AvisoInmediato:
    """Aviso para una persona: va por push y, si no lo tiene activo, por correo."""

    tipo: str
    titulo: str
    cuerpo: str
    # Ruta del frontend que abre el aviso (por ejemplo ``/visitas/<id>``).
    ruta: str
    # Agrupa avisos del mismo asunto en el dispositivo.
    etiqueta: str
    # Acciones de la notificación: (identificador, texto). Cada una abre ``ruta?accion=<id>``.
    acciones: tuple[tuple[str, str], ...] = ()
    # Sin push activo, el aviso sale por correo (README, 6.25). Solo se desactiva para la
    # portería, que lo ve en la tablet en tiempo real, y para una llamada en curso.
    respaldo_correo: bool = True


@dataclass(frozen=True, slots=True)
class Notificacion:
    """Aviso guardado en la bandeja de la web de una persona (la campana)."""

    id: UUID
    tipo: str
    titulo: str
    cuerpo: str
    ruta: str
    creada_en: datetime
    leida_en: datetime | None


@dataclass(frozen=True, slots=True)
class ConteosPendientes:
    """Trámites del conjunto que esperan una acción (menú y campana)."""

    pqrs_por_responder: int = 0
    reservas_por_aprobar: int = 0
    trasteos_por_aprobar: int = 0
    hallazgos_por_responder: int = 0
    vehiculos_por_revisar: int = 0
    anuncios_por_revisar: int = 0
    pagos_por_revisar: int = 0
    certificados_por_emitir: int = 0
    solicitudes_por_votar: int = 0
    cambios_consejo_por_votar: int = 0


class RepositorioNotificaciones(Protocol):
    """Bandeja de notificaciones de la web y conteo de trámites pendientes."""

    async def registrar(
        self, usuario_id: UUID, conjunto_id: UUID | None, aviso: AvisoInmediato, cuando: datetime
    ) -> None: ...

    async def recientes(
        self, usuario_id: UUID, conjunto_id: UUID | None, limite: int
    ) -> Sequence[Notificacion]:
        """Las más recientes de la persona: las del conjunto indicado y las de la plataforma
        (sin conjunto). Sin conjunto, todas las suyas."""
        ...

    async def sin_leer(self, usuario_id: UUID, conjunto_id: UUID | None) -> int: ...

    async def recibio_desde(
        self, usuario_id: UUID, conjunto_id: UUID | None, tipo: str, desde: datetime
    ) -> bool:
        """Si la persona recibió un aviso de ``tipo`` en el conjunto desde ``desde``."""
        ...

    async def marcar_leida(self, notificacion_id: UUID, usuario_id: UUID, cuando: datetime) -> bool:
        """Marca una notificación propia; ``False`` si no existe o es de otra persona."""
        ...

    async def marcar_todas(
        self, usuario_id: UUID, conjunto_id: UUID | None, cuando: datetime
    ) -> int: ...

    async def purgar(self, antes_de: datetime) -> int:
        """Borra las notificaciones creadas antes de la fecha."""
        ...

    async def pendientes(self, conjunto_id: UUID, usuario_id: UUID) -> ConteosPendientes:
        """Trámites abiertos del conjunto. ``solicitudes_por_votar`` y
        ``cambios_consejo_por_votar`` cuentan solo los que esperan el voto de ``usuario_id``."""
        ...


class CanalAdicional(Protocol):
    """Canal adicional de avisos (por ejemplo WhatsApp). Devuelve si lo entregó."""

    async def notificar(self, usuario: Usuario, aviso: AvisoInmediato) -> bool: ...


@dataclass(frozen=True, slots=True)
class Sala:
    """Sala de audio creada en el proveedor de llamadas; ``datos`` va tal cual al cliente."""

    id: str
    datos: dict[str, object]


class ProveedorLlamadas(Protocol):
    """Llamadas de audio entre la portería y la unidad (Amazon Chime SDK)."""

    async def crear_sala(self, referencia: str) -> Sala: ...

    async def agregar_participante(self, sala_id: str, referencia: str) -> dict[str, object]:
        """Registra a un participante y devuelve sus credenciales para unirse."""
        ...

    async def cerrar_sala(self, sala_id: str) -> None: ...


class RepositorioUsuarios(Protocol):
    async def por_sub(self, sub: str) -> Usuario | None: ...

    async def por_id(self, usuario_id: UUID) -> Usuario | None: ...

    async def por_email(self, email: str) -> Usuario | None: ...

    async def crear(self, nuevo: NuevoUsuario) -> Usuario: ...

    async def actualizar_perfil(
        self,
        usuario_id: UUID,
        nombre_completo: str,
        telefono: str | None,
        documento_identidad: str | None,
    ) -> Usuario: ...

    async def actualizar_email(self, usuario_id: UUID, email: str) -> Usuario: ...

    async def tiene_membresia_de_control(self, usuario_id: UUID) -> bool: ...

    async def cambiar_activo(
        self, usuario_id: UUID, activo: bool, *, solo_titular: bool = False
    ) -> Usuario:
        """Sigue al estado de la cuenta en el proveedor de identidad. ``solo_titular`` (con
        ``activo`` en falso): conserva el ingreso solo a su perfil y a «Mis datos»."""
        ...

    async def acceso_solo_titular(self, usuario_id: UUID) -> bool:
        """Si la cuenta inactiva conserva el ingreso a su perfil y a «Mis datos»."""
        ...


class RepositorioPoliticas(Protocol):
    async def vigente(self, ahora: datetime) -> PoliticaDatos | None: ...

    async def por_id(self, politica_id: UUID) -> PoliticaDatos | None: ...

    async def listar(self) -> Sequence[PoliticaDatos]: ...

    async def publicar(self, nueva: NuevaPoliticaDatos) -> PoliticaDatos: ...

    async def acepto(self, usuario_id: UUID, politica_id: UUID) -> bool: ...

    async def registrar_aceptacion(
        self, usuario_id: UUID, politica_id: UUID, ip: str | None, user_agent: str | None
    ) -> None: ...


class RepositorioConjuntos(Protocol):
    async def crear(self, nuevo: NuevoConjunto) -> Conjunto: ...

    async def por_id(self, conjunto_id: UUID) -> Conjunto | None: ...

    async def por_nit(self, nit: str) -> Conjunto | None:
        """Conjunto con el mismo NIT sin dígito de verificación ni ceros a la izquierda."""
        ...

    async def listar(self) -> Sequence[Conjunto]: ...

    async def activos(self) -> Sequence[Conjunto]:
        """Conjuntos activos: los que recorren las tareas periódicas."""
        ...

    async def cambiar_activo(self, conjunto_id: UUID, activo: bool) -> None: ...

    async def bloquear(self, conjunto_id: UUID) -> Conjunto | None:
        """Lee el conjunto bloqueándolo hasta el fin de la transacción."""
        ...

    async def actualizar_general(
        self,
        conjunto_id: UUID,
        nombre: str,
        nit: str,
        direccion: str,
        ciudad: str,
        telefono: str | None,
        email_administracion: str | None,
    ) -> Conjunto: ...

    async def cambiar_etapa(self, conjunto_id: UUID, etapa: EtapaConjunto) -> None: ...

    async def logo(self, conjunto_id: UUID) -> UUID | None:
        """Archivo del logo del conjunto, si tiene."""
        ...

    async def fijar_logo(
        self, conjunto_id: UUID, archivo_id: UUID, usuario_id: UUID, ahora: datetime
    ) -> UUID | None:
        """Pone el logo y devuelve el archivo del anterior (para borrarlo), si había."""
        ...

    async def quitar_logo(self, conjunto_id: UUID) -> UUID | None:
        """Quita el logo y devuelve su archivo, si había."""
        ...


class RepositorioUnidades(Protocol):
    async def listar(
        self, conjunto_id: UUID, solo_ids: frozenset[UUID] | None = None
    ) -> Sequence[Unidad]: ...

    async def por_id(self, conjunto_id: UUID, unidad_id: UUID) -> Unidad | None: ...

    async def por_ubicacion(
        self, conjunto_id: UUID, torre_bloque: str, numero: str
    ) -> Unidad | None: ...

    async def crear(self, nueva: NuevaUnidad) -> Unidad: ...

    async def actualizar(
        self, conjunto_id: UUID, unidad_id: UUID, torre_bloque: str, numero: str, tipo: TipoUnidad
    ) -> Unidad: ...

    async def cambiar_coeficiente(
        self, conjunto_id: UUID, unidad_id: UUID, coeficiente: Decimal
    ) -> None: ...

    async def cambiar_activa(self, conjunto_id: UUID, unidad_id: UUID, activa: bool) -> None: ...

    async def torres(self, conjunto_id: UUID) -> Sequence[Torre]: ...

    async def renombrar_torre(self, conjunto_id: UUID, actual: str, nueva: str) -> int: ...


class RepositorioMembresias(Protocol):
    async def crear(self, nueva: NuevaMembresia) -> Membresia: ...

    async def activas_de_usuario(self, usuario_id: UUID) -> Sequence[MembresiaDetallada]: ...

    async def activas_en_conjunto(
        self, usuario_id: UUID, conjunto_id: UUID
    ) -> Sequence[Membresia]: ...

    async def vigente_en_conjunto_inactivo(self, usuario_id: UUID, conjunto_id: UUID) -> bool:
        """Si la persona tiene una membresía vigente en el conjunto aunque esté inactivo (para
        explicarle que la suscripción se canceló)."""
        ...

    async def fin_de_arriendo_terminado(
        self, usuario_id: UUID, conjunto_id: UUID | None = None
    ) -> date | None:
        """Último día del arriendo más reciente que ya terminó de la persona en el conjunto (o
        en cualquiera, si no se indica), como arrendatario o familiar de su hogar, para
        explicarle por qué ya no entra."""
        ...

    async def por_id(self, conjunto_id: UUID, membresia_id: UUID) -> Membresia | None: ...

    async def miembros(self, conjunto_id: UUID) -> Sequence[MiembroConjunto]: ...

    async def cambiar_estado(
        self, conjunto_id: UUID, membresia_id: UUID, activo: bool
    ) -> Membresia: ...

    async def existe_activa(self, usuario_id: UUID, conjunto_id: UUID, rol: Rol) -> bool: ...

    async def contar_activas_de_usuario(self, usuario_id: UUID) -> int: ...

    async def buscar(
        self,
        conjunto_id: UUID,
        *,
        rol: Rol | None = None,
        unidad_id: UUID | None = None,
        tipo_residente: TipoResidente | None = None,
        hogar_de_id: UUID | None = None,
        solo_activas: bool = True,
        incluir_fuera_de_vigencia: bool = False,
    ) -> Sequence[MiembroConjunto]:
        """Miembros del conjunto que cumplen todos los filtros dados.

        Con ``solo_activas``, solo las membresías activas y vigentes hoy (ya empezaron y no han
        terminado). ``incluir_fuera_de_vigencia`` incluye además las activas que empiezan en el
        futuro o cuyo periodo ya venció sin cerrarse: es para la gestión de ocupantes, que debe
        ver y terminar también esas."""
        ...

    async def miembro(self, conjunto_id: UUID, membresia_id: UUID) -> MiembroConjunto | None: ...

    async def terminar(
        self, conjunto_id: UUID, membresia_id: UUID, fecha_fin: date, cuando: datetime
    ) -> None:
        """Cierra la membresía: queda inactiva con su fecha de fin."""
        ...

    async def cambiar_ve_finanzas(
        self, conjunto_id: UUID, membresia_id: UUID, ve_finanzas: bool
    ) -> None: ...

    async def arriendos_vencidos(self, hoy: date) -> Sequence[Membresia]:
        """Arriendos activos (de todos los conjuntos) cuya fecha de fin ya pasó."""
        ...

    async def cambiar_fin_arriendo(
        self, conjunto_id: UUID, membresia_id: UUID, fecha_fin: date
    ) -> None:
        """Fija la fecha de fin del arriendo y la de los familiares de su hogar que la
        heredaron (o que terminarían después)."""
        ...

    async def arriendos_por_vencer(self, hoy: date, hasta: date) -> Sequence[Membresia]:
        """Arriendos activos ya iniciados (de todos los conjuntos) que terminan entre ``hoy`` y
        ``hasta`` y cuyo aviso de vencimiento aún no se envió para esa fecha de fin."""
        ...

    async def marcar_aviso_vencimiento(
        self, conjunto_id: UUID, membresia_id: UUID, fecha_fin: date
    ) -> None:
        """Deja constancia de que ya se avisó el vencimiento de esa fecha de fin."""
        ...

    async def arriendos_por_aplicar(self, hoy: date) -> Sequence[Membresia]:
        """Arriendos vigentes hoy (de todos los conjuntos) con algún propietario que aún reside
        en la unidad y al que ese arriendo no ha pasado todavía a no residente."""
        ...

    async def historial_residencia(
        self, conjunto_id: UUID, unidad_id: UUID
    ) -> Sequence[PeriodoResidencia]:
        """Periodos de residencia de la unidad, el más reciente primero."""
        ...

    async def residencia_abierta(
        self, conjunto_id: UUID, membresia_id: UUID
    ) -> PeriodoResidencia | None:
        """El periodo de residencia vigente de la membresía (sin fecha de fin)."""
        ...

    async def residencias_por_arriendo(
        self, conjunto_id: UUID, arriendo_id: UUID
    ) -> Sequence[PeriodoResidencia]:
        """Periodos que abrió ese arriendo (propietarios que dejaron de residir por él)."""
        ...

    async def cambiar_residencia(
        self,
        conjunto_id: UUID,
        membresia_id: UUID,
        reside: bool,
        desde: date,
        origen: OrigenResidencia,
        motivo: str | None,
        arriendo_id: UUID | None,
        registrado_por_id: UUID | None,
    ) -> None:
        """Fija ``reside_en_unidad``, cierra el periodo abierto en ``desde`` y abre uno nuevo."""
        ...


class RepositorioArchivos(Protocol):
    async def crear(self, nuevo: NuevoArchivo) -> Archivo: ...

    async def por_id(self, conjunto_id: UUID, archivo_id: UUID) -> Archivo | None: ...

    async def eliminar(self, conjunto_id: UUID, archivo_ids: Sequence[UUID]) -> Sequence[str]:
        """Borra los registros de esos archivos y devuelve sus llaves en el almacén."""
        ...


class RepositorioDocumentos(Protocol):
    async def crear(
        self,
        conjunto_id: UUID,
        titulo: str,
        categoria: CategoriaDocumento,
        archivo_id: UUID,
        visible_para_residentes: bool,
        creado_por_id: UUID,
    ) -> Documento: ...

    async def listar(
        self,
        conjunto_id: UUID,
        categorias: frozenset[CategoriaDocumento] | None = None,
        solo_visibles: bool = False,
    ) -> Sequence[Documento]: ...

    async def por_id(self, conjunto_id: UUID, documento_id: UUID) -> Documento | None: ...

    async def actualizar(
        self, conjunto_id: UUID, documento_id: UUID, titulo: str, visible_para_residentes: bool
    ) -> Documento: ...

    async def desactivar(self, conjunto_id: UUID, documento_id: UUID) -> None: ...

    async def en_uso_como_acta(self, conjunto_id: UUID, documento_id: UUID) -> bool: ...


class RepositorioVehiculos(Protocol):
    async def listar(
        self,
        conjunto_id: UUID,
        unidad_id: UUID | None = None,
        estado: EstadoVehiculo | None = None,
    ) -> Sequence[Vehiculo]: ...

    async def por_id(self, conjunto_id: UUID, vehiculo_id: UUID) -> Vehiculo | None: ...

    async def por_placa(self, conjunto_id: UUID, placa: str) -> Vehiculo | None: ...

    async def crear(
        self,
        conjunto_id: UUID,
        unidad_id: UUID,
        placa: str,
        tipo: TipoVehiculo,
        marca_color: str | None,
        registrado_por_id: UUID,
    ) -> Vehiculo: ...

    async def actualizar(
        self,
        conjunto_id: UUID,
        vehiculo_id: UUID,
        placa: str,
        tipo: TipoVehiculo,
        marca_color: str | None,
    ) -> Vehiculo: ...

    async def solicitar_parqueadero(
        self, conjunto_id: UUID, vehiculo_id: UUID, solicita: bool
    ) -> Vehiculo:
        """Inscribe o retira el vehículo del sorteo de parqueaderos."""
        ...

    async def solicitantes(self, conjunto_id: UUID) -> Sequence[Vehiculo]:
        """Vehículos activos inscritos al sorteo, por unidad y tipo, del más antiguo al más
        reciente."""
        ...

    async def desactivar(self, conjunto_id: UUID, vehiculo_id: UUID) -> None: ...

    async def desactivar_de_registrador(
        self, conjunto_id: UUID, unidad_id: UUID, usuario_id: UUID
    ) -> Sequence[UUID]:
        """Desactiva los vehículos de la unidad que registró esa persona (y los saca del sorteo
        de parqueaderos); devuelve sus ids."""
        ...

    async def desactivar_registrados_desde(
        self, conjunto_id: UUID, unidad_id: UUID, desde: date
    ) -> Sequence[UUID]:
        """Desactiva los vehículos de la unidad registrados desde ``desde`` (y los saca del
        sorteo de parqueaderos); devuelve sus ids."""
        ...

    async def revisar(
        self,
        conjunto_id: UUID,
        vehiculo_id: UUID,
        estado: EstadoVehiculo,
        motivo_rechazo: str | None,
        revisado_por_id: UUID | None,
    ) -> Vehiculo:
        """Fija el estado de revisión; ``PENDIENTE`` borra la revisión anterior."""
        ...

    async def documentos(
        self, conjunto_id: UUID, vehiculo_id: UUID
    ) -> Sequence[DocumentoVehiculo]: ...

    async def agregar_documento(
        self,
        conjunto_id: UUID,
        vehiculo_id: UUID,
        requisito_id: UUID,
        archivo_id: UUID,
        vence_en: date | None,
        subido_por_id: UUID,
    ) -> DocumentoVehiculo: ...

    async def quitar_documento(
        self, conjunto_id: UUID, vehiculo_id: UUID, documento_id: UUID
    ) -> UUID | None:
        """Borra el documento y devuelve el id de su archivo (``None`` si no existía)."""
        ...


class RepositorioRequisitosVehiculo(Protocol):
    async def listar(
        self, conjunto_id: UUID, tipo: TipoVehiculo | None = None
    ) -> Sequence[RequisitoVehiculo]:
        """Los requisitos vigentes, por tipo y nombre."""
        ...

    async def por_id(self, conjunto_id: UUID, requisito_id: UUID) -> RequisitoVehiculo | None: ...

    async def crear(
        self,
        conjunto_id: UUID,
        tipo: TipoVehiculo,
        nombre: str,
        descripcion: str | None,
        pide_vencimiento: bool,
        creado_por_id: UUID,
    ) -> RequisitoVehiculo: ...

    async def actualizar(
        self,
        conjunto_id: UUID,
        requisito_id: UUID,
        nombre: str,
        descripcion: str | None,
        pide_vencimiento: bool,
    ) -> RequisitoVehiculo: ...

    async def desactivar(self, conjunto_id: UUID, requisito_id: UUID) -> None: ...


TipoVencimiento = Literal["VACUNAS", "POLIZA"]


@dataclass(frozen=True, slots=True)
class VencimientoMascota:
    mascota_id: UUID
    conjunto_id: UUID
    unidad_id: UUID
    nombre: str
    tipo: TipoVencimiento
    vence: date


class RepositorioMascotas(Protocol):
    async def listar(
        self, conjunto_id: UUID, unidad_id: UUID | None = None, desde: date | None = None
    ) -> Sequence[Mascota]:
        """Mascotas activas; ``desde``: solo las registradas desde esa fecha (el historial que
        ve el residente)."""
        ...

    async def por_id(self, conjunto_id: UUID, mascota_id: UUID) -> Mascota | None: ...

    async def crear(self, conjunto_id: UUID, unidad_id: UUID, datos: DatosMascota) -> Mascota: ...

    async def actualizar(
        self, conjunto_id: UUID, mascota_id: UUID, datos: DatosMascota
    ) -> Mascota: ...

    async def asignar_archivo(
        self, conjunto_id: UUID, mascota_id: UUID, tipo: TipoVencimiento, archivo_id: UUID
    ) -> Mascota: ...

    async def desactivar(self, conjunto_id: UUID, mascota_id: UUID) -> None: ...

    async def desactivar_registradas_desde(
        self, conjunto_id: UUID, unidad_id: UUID, desde: date
    ) -> Sequence[UUID]:
        """Da de baja las mascotas activas de la unidad registradas desde esa fecha; devuelve
        las afectadas."""
        ...

    async def vencimientos(self, conjunto_id: UUID, hasta: date) -> Sequence[VencimientoMascota]:
        """Vacunas o pólizas vencidas o que vencen hasta la fecha dada."""
        ...

    async def por_recordar(self, hasta: date) -> Sequence[VencimientoMascota]:
        """Vencimientos de todos los conjuntos aún sin recordatorio enviado."""
        ...

    async def marcar_recordatorio(self, vencimiento: VencimientoMascota) -> None: ...


class RepositorioSolicitudes(Protocol):
    async def crear(self, nueva: NuevaSolicitud) -> UUID: ...

    async def agregar_aprobador(
        self, solicitud_id: UUID, usuario_id: UUID, membresia_id: UUID
    ) -> None: ...

    async def por_id(
        self, conjunto_id: UUID, solicitud_id: UUID, *, bloquear: bool = False
    ) -> SolicitudCambio | None: ...

    async def listar(
        self, conjunto_id: UUID, estado: EstadoSolicitud | None = None
    ) -> Sequence[SolicitudCambio]: ...

    async def parametros_pendientes(self, conjunto_id: UUID) -> frozenset[str]: ...

    async def pendiente_de_tipo(
        self, conjunto_id: UUID, tipo: TipoSolicitud
    ) -> SolicitudCambio | None: ...

    async def registrar_voto(
        self,
        solicitud_id: UUID,
        usuario_id: UUID,
        voto: Voto,
        comentario: str | None,
        cuando: datetime,
    ) -> None: ...

    async def resolver(
        self,
        solicitud_id: UUID,
        estado: EstadoSolicitud,
        cuando: datetime,
        aplicada: bool,
        motivo_resolucion: str | None = None,
    ) -> None: ...

    async def conjuntos_con_vencidas(self, ahora: datetime) -> Sequence[UUID]:
        """Conjuntos con solicitudes pendientes ya vencidas (sin bloquear)."""
        ...

    async def vencidas(self, conjunto_id: UUID, ahora: datetime) -> Sequence[SolicitudCambio]:
        """Pendientes vencidas del conjunto, bloqueadas. Bloquear antes el conjunto."""
        ...

    async def por_recordar(self, limite_creacion: datetime) -> Sequence[SolicitudCambio]:
        """Pendientes creadas antes del límite que aún no tienen recordatorio."""
        ...

    async def marcar_recordatorio(self, solicitud_id: UUID, cuando: datetime) -> None: ...

    async def pendientes_con_aprobador(self, conjunto_id: UUID, usuario_id: UUID) -> Sequence[UUID]:
        """Solicitudes pendientes en las que el usuario debe votar."""
        ...


class RepositorioCorreos(Protocol):
    async def encolar(self, nuevo: NuevoCorreo) -> None: ...

    async def purgar(self, conjunto_id: UUID, tipos: frozenset[str], antes_de: datetime) -> int:
        """Borra los correos ya despachados del conjunto con esos tipos, creados antes de la
        fecha. Devuelve cuántos borró."""
        ...

    async def encolado_desde(self, tipo: str, fecha: date) -> bool:
        """Si ya se encoló un correo de ese tipo desde esa fecha."""
        ...

    async def tomar_pendientes(
        self, limite: int, ahora: datetime, abandonados_antes_de: datetime
    ) -> Sequence[CorreoSaliente]:
        """Toma hasta ``limite`` correos para enviar (los que están en cola y ya les toca, y los
        ENVIANDO tomados antes de ``abandonados_antes_de``): quedan ENVIANDO con
        ``tomado_en = ahora``. Antes cierra como SUPRIMIDO los que van a la lista de supresión."""
        ...

    async def marcar_enviado(self, correo_id: UUID, mensaje_id: str, cuando: datetime) -> None: ...

    async def marcar_fallo(
        self, correo_id: UUID, error: str, siguiente_intento: datetime | None, cuando: datetime
    ) -> None:
        """Devuelve el correo a la cola para ``siguiente_intento`` o, sin él, lo deja FALLIDO."""
        ...

    async def descartar_de_inactivos(self, cuando: datetime) -> int:
        """Cierra como DESCARTADO los correos en cola de conjuntos inactivos."""
        ...

    async def depurar(self, antes_de: datetime, cuando: datetime) -> int:
        """Vacía el asunto y el cuerpo de los correos ya despachados creados antes de la fecha."""
        ...

    async def destinatario_de_mensaje(self, mensaje_id: str) -> str | None: ...

    async def suprimir(
        self, destinatario: str, motivo: MotivoSupresion, detalle: str | None, cuando: datetime
    ) -> None:
        """Agrega la dirección a la lista de supresión (si ya estaba, la deja como estaba)."""
        ...

    async def quitar_supresion(self, destinatario: str) -> bool:
        """Saca la dirección de la lista; falso si no estaba."""
        ...

    async def suprimidos(self, destinatarios: Sequence[str]) -> frozenset[str]:
        """Las direcciones (normalizadas) de la lista que están en la lista de supresión."""
        ...


class RepositorioConfiguracionPorteria(Protocol):
    async def obtener(self, conjunto_id: UUID) -> ConfiguracionPorteria: ...

    async def guardar(self, configuracion: ConfiguracionPorteria) -> None: ...

    async def todas(self) -> Sequence[ConfiguracionPorteria]: ...


class RepositorioVisitas(Protocol):
    async def crear(self, nueva: NuevaAutorizacion, codigo_corto: str) -> AutorizacionVisita | None:
        """Crea la autorización; devuelve ``None`` si el código corto ya está en uso."""
        ...

    async def por_id(
        self, conjunto_id: UUID, autorizacion_id: UUID, *, bloquear: bool = False
    ) -> AutorizacionVisita | None: ...

    async def por_codigo_qr(self, conjunto_id: UUID, codigo: UUID) -> AutorizacionVisita | None: ...

    async def por_codigo_corto(
        self, conjunto_id: UUID, codigo: str, recientes_desde: datetime
    ) -> AutorizacionVisita | None:
        """La visita vigente con ese código o, si no hay, la más reciente que lo usó y cuya
        franja terminó después de ``recientes_desde``."""
        ...

    async def vigentes_por_documento(
        self, conjunto_id: UUID, documento: str, ahora: datetime
    ) -> Sequence[AutorizacionVisita]: ...

    async def de_unidades(
        self,
        conjunto_id: UUID,
        unidad_ids: frozenset[UUID],
        desde: datetime | None = None,
        hasta: datetime | None = None,
        estados: frozenset[EstadoVisita] | None = None,
        historial: Mapping[UUID, date | None] | None = None,
    ) -> Sequence[AutorizacionVisita]:
        """Autorizaciones de las unidades cuya franja se cruza con [desde, hasta].
        ``historial``: por unidad, desde qué fecha de creación se ven (``None``: todas)."""
        ...

    async def cambiar_estado(
        self,
        conjunto_id: UUID,
        autorizacion_id: UUID,
        estado: EstadoVisita,
        *,
        respondida_por_id: UUID | None = None,
        cuando: datetime | None = None,
        fecha_fin: datetime | None = None,
    ) -> None: ...

    async def vencer(self, ahora: datetime) -> int:
        """Marca como expiradas las autorizaciones cuya franja ya terminó."""
        ...

    async def anonimizar(self, conjunto_id: UUID, antes_de: datetime, cuando: datetime) -> int:
        """Anonimiza las creadas antes de ``antes_de``; las que siguen vigentes, solo si su
        franja también terminó antes (y dejan de estar vigentes)."""
        ...

    async def cancelar_de_creador(
        self, conjunto_id: UUID, unidad_id: UUID, creado_por_id: UUID
    ) -> int:
        """Cancela las autorizaciones vigentes que esa persona registró para la unidad."""
        ...


class RepositorioAccesos(Protocol):
    async def crear(self, nuevo: NuevoRegistroAcceso) -> RegistroAcceso: ...

    async def por_id(self, conjunto_id: UUID, registro_id: UUID) -> RegistroAcceso | None: ...

    async def listar(
        self, conjunto_id: UUID, filtro: FiltroAccesos
    ) -> Sequence[RegistroAcceso]: ...

    async def registrar_salida(
        self, conjunto_id: UUID, registro_id: UUID, guarda_id: UUID, cuando: datetime
    ) -> bool:
        """Marca la salida si aún no estaba marcada."""
        ...

    async def registrar_intento_fallido(
        self,
        conjunto_id: UUID,
        guarda_id: UUID,
        cuando: datetime,
        tipo: TipoIntentoPorteria = TipoIntentoPorteria.CODIGO,
    ) -> None: ...

    async def intentos_fallidos(
        self,
        guarda_id: UUID,
        desde: datetime,
        tipo: TipoIntentoPorteria = TipoIntentoPorteria.CODIGO,
    ) -> int: ...

    async def contar(self, conjunto_id: UUID, desde: datetime, hasta: datetime) -> int:
        """Ingresos registrados en portería entre dos instantes."""
        ...

    async def visitantes_dentro(self, conjunto_id: UUID, desde: datetime) -> int:
        """Visitantes que entraron desde ``desde`` y siguen sin salida registrada."""
        ...

    async def anonimizar(self, conjunto_id: UUID, antes_de: datetime, cuando: datetime) -> int: ...


class RepositorioCorrespondencia(Protocol):
    async def crear(
        self,
        conjunto_id: UUID,
        unidad_id: UUID,
        guarda_id: UUID,
        tipo: TipoCorrespondencia,
        remitente: str | None,
        foto_archivo_id: UUID | None,
        cuando: datetime,
    ) -> Correspondencia: ...

    async def por_id(
        self, conjunto_id: UUID, correspondencia_id: UUID
    ) -> Correspondencia | None: ...

    async def listar(
        self,
        conjunto_id: UUID,
        unidad_ids: frozenset[UUID] | None = None,
        estado: EstadoCorrespondencia | None = None,
        historial: Mapping[UUID, date | None] | None = None,
    ) -> Sequence[Correspondencia]:
        """``historial``: por unidad, desde qué fecha de recepción se ve (``None``: toda)."""
        ...

    async def entregar(
        self,
        conjunto_id: UUID,
        correspondencia_id: UUID,
        entregado_por_id: UUID,
        recibido_por_nombre: str,
        cuando: datetime,
    ) -> bool: ...

    async def por_recordar(self, ahora: datetime) -> Sequence[CorrespondenciaPorRecordar]:
        """Unidades con algún envío que lleva en portería (o desde el último recordatorio) los
        días que configuró su conjunto, con todo lo que la unidad tiene en portería."""
        ...

    async def marcar_recordadas(self, ids: Sequence[UUID], cuando: datetime) -> None: ...

    async def anonimizar(self, conjunto_id: UUID, antes_de: datetime, cuando: datetime) -> int:
        """Borra el nombre de quien recibió lo entregado antes de ``antes_de``."""
        ...


class RepositorioMinuta(Protocol):
    async def crear(
        self,
        conjunto_id: UUID,
        guarda_id: UUID,
        categoria: CategoriaMinuta,
        descripcion: str,
        foto_archivo_id: UUID | None,
        cuando: datetime,
    ) -> EntradaMinuta: ...

    async def por_id(self, conjunto_id: UUID, entrada_id: UUID) -> EntradaMinuta | None: ...

    async def listar(self, conjunto_id: UUID, filtro: FiltroMinuta) -> Sequence[EntradaMinuta]: ...


class RepositorioTrasteos(Protocol):
    async def crear(
        self,
        conjunto_id: UUID,
        unidad_id: UUID,
        solicitado_por_id: UUID,
        datos: DatosTrasteo,
        estado: EstadoTrasteo,
        aprobado_por_id: UUID | None,
    ) -> Trasteo: ...

    async def por_id(
        self, conjunto_id: UUID, trasteo_id: UUID, *, bloquear: bool = False
    ) -> Trasteo | None: ...

    async def listar(
        self,
        conjunto_id: UUID,
        unidad_ids: frozenset[UUID] | None = None,
        fecha: date | None = None,
        estados: frozenset[EstadoTrasteo] | None = None,
        historial: Mapping[UUID, date | None] | None = None,
        solicitante_id: UUID | None = None,
    ) -> Sequence[Trasteo]:
        """``historial``: por unidad, desde qué fecha de solicitud se ven (``None``: todos).
        ``solicitante_id``: también los suyos anteriores a esa fecha (el trasteo de entrada que
        se agendó a su nombre antes de empezar el arriendo)."""
        ...

    async def resolver(
        self,
        conjunto_id: UUID,
        trasteo_id: UUID,
        estado: EstadoTrasteo,
        aprobado_por_id: UUID | None,
        motivo_rechazo: str | None,
    ) -> None: ...

    async def iniciar(
        self,
        conjunto_id: UUID,
        trasteo_id: UUID,
        guarda_id: UUID,
        observaciones: str | None,
        cuando: datetime,
    ) -> None: ...

    async def terminar(
        self,
        conjunto_id: UUID,
        trasteo_id: UUID,
        guarda_id: UUID,
        observaciones: str | None,
        novedades_danos: str | None,
        foto_archivo_id: UUID | None,
        cuando: datetime,
    ) -> None: ...

    async def anonimizar(self, conjunto_id: UUID, antes_de: date, cuando: datetime) -> int: ...

    async def bloquear_dia(self, conjunto_id: UUID, fecha: date) -> None:
        """Bloquea los trasteos de ese día del conjunto hasta el fin de la transacción."""
        ...

    async def cruzado(
        self,
        conjunto_id: UUID,
        fecha: date,
        hora_inicio: time,
        hora_fin: time,
        excluir_id: UUID | None = None,
    ) -> bool:
        """Si la franja se cruza con otro trasteo solicitado, aprobado o en curso del día."""
        ...

    async def cancelar_de_solicitante(
        self, conjunto_id: UUID, unidad_id: UUID, solicitado_por_id: UUID
    ) -> int:
        """Cancela los trasteos solicitados o aprobados que esa persona pidió para la unidad,
        salvo los de salida: la mudanza es justo lo que sigue al fin de la residencia y la
        portería debe seguir viéndola."""
        ...


class RepositorioLlamadas(Protocol):
    async def crear(
        self,
        conjunto_id: UUID,
        unidad_id: UUID,
        guarda_id: UUID,
        autorizacion_id: UUID | None,
        sala: Sala,
        cuando: datetime,
    ) -> LlamadaPorteria: ...

    async def por_id(
        self, conjunto_id: UUID, llamada_id: UUID, *, bloquear: bool = False
    ) -> LlamadaPorteria | None: ...

    async def timbrando(
        self, conjunto_id: UUID, unidad_ids: frozenset[UUID], desde: datetime
    ) -> Sequence[LlamadaPorteria]:
        """Llamadas que siguen timbrando y empezaron después de ``desde``."""
        ...

    async def timbrando_desde_antes(self, antes_de: datetime) -> Sequence[LlamadaPorteria]:
        """Llamadas de todos los conjuntos que siguen timbrando desde antes de ``antes_de``,
        bloqueadas para quien las cierra."""
        ...

    async def listar(
        self, conjunto_id: UUID, unidad_id: UUID | None = None, limite: int = 50
    ) -> Sequence[LlamadaPorteria]: ...

    async def cambiar_estado(
        self,
        conjunto_id: UUID,
        llamada_id: UUID,
        estado: EstadoLlamada,
        cuando: datetime,
        contestada_por_id: UUID | None = None,
    ) -> None: ...


class RepositorioSuscripcionesPush(Protocol):
    async def guardar(
        self, usuario_id: UUID, endpoint: str, p256dh: str, auth: str, user_agent: str | None
    ) -> None:
        """Registra la suscripción; si el endpoint ya existía, lo asigna a este usuario."""
        ...

    async def eliminar(self, usuario_id: UUID, endpoint: str) -> None: ...

    async def eliminar_por_id(self, suscripcion_id: UUID) -> None: ...

    async def de_usuario(self, usuario_id: UUID) -> Sequence[SuscripcionPush]: ...

    async def marcar_usada(self, suscripcion_id: UUID, cuando: datetime) -> None: ...

    async def eliminar_de_usuario(self, usuario_id: UUID) -> int:
        """Borra todas las suscripciones de la cuenta (al deshabilitarla)."""
        ...

    async def eliminar_de_inactivos(self) -> int:
        """Borra las suscripciones de las cuentas deshabilitadas."""
        ...

    async def cobertura(self, conjunto_id: UUID, rol: Rol) -> tuple[int, int]:
        """(miembros activos del rol con al menos una suscripción, miembros activos del rol)."""
        ...


class RepositorioAvisosPush(Protocol):
    """Bandeja de salida de los avisos push."""

    async def encolar(
        self,
        usuario_id: UUID,
        conjunto_id: UUID | None,
        tipo: str,
        aviso: dict[str, object],
        cuando: datetime,
    ) -> None: ...

    async def tomar(
        self, limite: int, ahora: datetime, abandonados_antes_de: datetime
    ) -> Sequence[AvisoPushTomado]:
        """Avisos pendientes a los que ya les toca (o tomados antes de
        ``abandonados_antes_de`` por un despachador que no terminó), con las suscripciones de
        cada persona. Quedan marcados con ``tomado_en = ahora``."""
        ...

    async def cerrar(
        self, aviso_id: UUID, estado: EstadoAvisoPush, error: str | None, cuando: datetime
    ) -> None: ...

    async def reprogramar(
        self, aviso_id: UUID, error: str, siguiente_intento: datetime
    ) -> None: ...

    async def purgar(self, antes_de: datetime) -> int:
        """Borra los avisos cerrados antes de la fecha."""
        ...


# -- parqueaderos y recaudo -------------------------------------------------------------


class RepositorioConfiguracionParqueaderos(Protocol):
    async def obtener(self, conjunto_id: UUID) -> ConfiguracionParqueaderos: ...

    async def guardar(self, configuracion: ConfiguracionParqueaderos) -> None: ...

    async def tarifas_vigentes(
        self, conjunto_id: UUID, cuando: datetime
    ) -> dict[TipoVehiculo, TarifaVisitante]:
        """Última versión de la tarifa de cada tipo de vehículo vigente en ``cuando``."""
        ...

    async def registrar_tarifa(
        self,
        conjunto_id: UUID,
        tipo: TipoVehiculo,
        datos: DatosTarifa,
        vigente_desde: datetime,
        registrada_por_id: UUID,
    ) -> TarifaVisitante: ...


class RepositorioParqueaderos(Protocol):
    """Celdas, asignaciones a viviendas y sorteos."""

    async def listar(
        self, conjunto_id: UUID, *, solo_activos: bool = True
    ) -> Sequence[Parqueadero]:
        """Celdas ordenadas por código."""
        ...

    async def por_id(
        self, conjunto_id: UUID, parqueadero_id: UUID, *, bloquear: bool = False
    ) -> Parqueadero | None: ...

    async def por_codigo(self, conjunto_id: UUID, codigo: str) -> Parqueadero | None: ...

    async def crear(self, conjunto_id: UUID, datos: DatosCelda) -> Parqueadero: ...

    async def actualizar(
        self, conjunto_id: UUID, parqueadero_id: UUID, datos: DatosCelda
    ) -> None: ...

    async def cambiar_servicio(
        self, conjunto_id: UUID, parqueadero_id: UUID, fuera: bool, motivo: str | None
    ) -> None: ...

    async def asignaciones_vigentes(self, conjunto_id: UUID) -> Sequence[Asignacion]: ...

    async def asignacion_vigente(
        self, conjunto_id: UUID, parqueadero_id: UUID
    ) -> Asignacion | None: ...

    async def asignaciones_de_unidades(
        self, conjunto_id: UUID, unidad_ids: Sequence[UUID]
    ) -> Sequence[Asignacion]: ...

    async def asignar(self, nueva: NuevaAsignacion) -> Asignacion: ...

    async def terminar_asignacion(
        self, conjunto_id: UUID, asignacion_id: UUID, cuando: datetime
    ) -> None: ...

    async def asignaciones_de_vehiculos(
        self, conjunto_id: UUID, vehiculo_ids: Sequence[UUID]
    ) -> Sequence[Asignacion]:
        """Asignaciones vigentes ligadas a esos vehículos."""
        ...

    async def asignaciones_vencidas(self, hoy: date) -> Sequence[Asignacion]:
        """Asignaciones por sorteo abiertas cuya vigencia terminó antes de ``hoy``."""
        ...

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
    ) -> Sorteo: ...

    async def sorteo(self, conjunto_id: UUID, sorteo_id: UUID) -> Sorteo | None: ...

    async def anular_sorteo(
        self, conjunto_id: UUID, sorteo_id: UUID, usuario_id: UUID, motivo: str, cuando: datetime
    ) -> bool:
        """Marca el sorteo como anulado; falso si ya lo estaba."""
        ...

    async def sorteos(self, conjunto_id: UUID) -> Sequence[Sorteo]: ...

    async def publicar_compromiso(self, nuevo: NuevoCompromisoSorteo) -> CompromisoSorteo | None:
        """None si el conjunto ya tiene un compromiso publicado."""
        ...

    async def compromiso(
        self, conjunto_id: UUID, compromiso_id: UUID, *, bloquear: bool = False
    ) -> CompromisoSorteo | None: ...

    async def compromiso_de_sorteo(
        self, conjunto_id: UUID, sorteo_id: UUID
    ) -> CompromisoSorteo | None: ...

    async def compromisos(self, conjunto_id: UUID) -> Sequence[CompromisoSorteo]:
        """Los más recientes primero."""
        ...

    async def marcar_compromiso_ejecutado(
        self, conjunto_id: UUID, compromiso_id: UUID, sorteo_id: UUID, cuando: datetime
    ) -> bool:
        """Marca el compromiso EJECUTADO si seguía publicado; devuelve si lo marcó."""
        ...

    async def anular_compromiso(
        self,
        conjunto_id: UUID,
        compromiso_id: UUID,
        usuario_id: UUID,
        motivo: str,
        cuando: datetime,
    ) -> bool:
        """Anula el compromiso si seguía publicado; devuelve si lo anuló."""
        ...


@dataclass(frozen=True, slots=True)
class UsoPorHora:
    hora: int
    residentes: int
    visitantes: int


@dataclass(frozen=True, slots=True)
class UsoCelda:
    parqueadero_id: UUID
    codigo: str
    ocupaciones: int
    minutos: int


@dataclass(frozen=True, slots=True)
class ExcesoTiempo:
    ocupacion_id: UUID
    codigo: str
    unidad_etiqueta: str
    placa: str | None
    inicio: datetime
    fin_previsto: datetime
    fin: datetime | None


class RepositorioOcupaciones(Protocol):
    """Ocupación de las celdas, préstamos y avisos de llegada."""

    async def abiertas(self, conjunto_id: UUID) -> Sequence[Ocupacion]: ...

    async def por_id(
        self, conjunto_id: UUID, ocupacion_id: UUID, *, bloquear: bool = False
    ) -> Ocupacion | None: ...

    async def abierta_de_celda(
        self, conjunto_id: UUID, parqueadero_id: UUID
    ) -> Ocupacion | None: ...

    async def abierta_de_acceso(
        self, conjunto_id: UUID, registro_acceso_id: UUID
    ) -> Ocupacion | None: ...

    async def abierta_de_vehiculo(
        self, conjunto_id: UUID, vehiculo_id: UUID
    ) -> Ocupacion | None: ...

    async def de_visitantes_de_unidades(
        self, conjunto_id: UUID, unidad_ids: Sequence[UUID]
    ) -> Sequence[Ocupacion]:
        """Ocupaciones abiertas de visitantes de esas unidades."""
        ...

    async def crear(self, nueva: NuevaOcupacion) -> Ocupacion: ...

    async def cerrar(
        self, conjunto_id: UUID, ocupacion_id: UUID, cuando: datetime, cerrada_por_id: UUID
    ) -> bool:
        """Cierra la ocupación si sigue abierta. Devuelve si la cerró."""
        ...

    async def mover(
        self,
        conjunto_id: UUID,
        ocupacion_id: UUID,
        parqueadero_id: UUID,
        fin_previsto: datetime | None,
    ) -> None: ...

    async def excedidas_sin_alerta(self, ahora: datetime) -> Sequence[Ocupacion]: ...

    async def marcar_alerta(self, ocupacion_id: UUID, cuando: datetime) -> None: ...

    async def anonimizar(self, conjunto_id: UUID, antes_de: datetime, cuando: datetime) -> int: ...

    async def prestamos_activos(self, conjunto_id: UUID) -> Sequence[Prestamo]: ...

    async def prestamo_activo(self, conjunto_id: UUID, parqueadero_id: UUID) -> Prestamo | None: ...

    async def prestar(
        self,
        conjunto_id: UUID,
        parqueadero_id: UUID,
        unidad_id: UUID,
        creada_por_id: UUID,
        desde: datetime,
        hasta: datetime,
    ) -> Prestamo: ...

    async def terminar_prestamo(
        self, conjunto_id: UUID, prestamo_id: UUID, estado: EstadoPrestamo, cuando: datetime
    ) -> None: ...

    async def finalizar_prestamos_vencidos(self, ahora: datetime) -> int: ...

    async def avisos_vigentes(
        self, conjunto_id: UUID, ahora: datetime
    ) -> Sequence[AvisoLlegada]: ...

    async def aviso_vigente(
        self, conjunto_id: UUID, parqueadero_id: UUID, ahora: datetime
    ) -> AvisoLlegada | None: ...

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
    ) -> AvisoLlegada: ...

    async def cambiar_estado_aviso(
        self,
        conjunto_id: UUID,
        aviso_id: UUID,
        estado: EstadoAvisoLlegada,
        atendido_por_id: UUID | None,
        cuando: datetime,
    ) -> None: ...

    async def vencer_avisos(self, ahora: datetime) -> Sequence[AvisoLlegada]:
        """Marca VENCIDO los avisos vigentes cuyo plazo pasó y los devuelve."""
        ...

    async def uso_por_hora(
        self, conjunto_id: UUID, desde: datetime, hasta: datetime, zona_horaria: str
    ) -> Sequence[UsoPorHora]: ...

    async def celdas_mas_usadas(
        self, conjunto_id: UUID, desde: datetime, hasta: datetime, limite: int
    ) -> Sequence[UsoCelda]: ...

    async def excesos(
        self, conjunto_id: UUID, desde: datetime, hasta: datetime
    ) -> Sequence[ExcesoTiempo]: ...


class RepositorioConfiguracionRecaudo(Protocol):
    async def obtener(self, conjunto_id: UUID) -> ConfiguracionRecaudo: ...

    async def guardar(self, configuracion: ConfiguracionRecaudo) -> None:
        """Guarda la configuración e incrementa su versión."""
        ...


@dataclass(frozen=True, slots=True)
class FiltroCobros:
    desde: datetime | None = None
    hasta: datetime | None = None
    estado: EstadoCobro | None = None
    unidad_id: UUID | None = None


@dataclass(frozen=True, slots=True)
class LineaRecaudo:
    """Un cobro con su pago (o sin pago, si se exoneró o se cargó a la unidad)."""

    cobro: Cobro
    pago: Pago | None
    guarda_nombre: str | None


class RepositorioCobros(Protocol):
    async def crear(self, nuevo: NuevoCobro, estado: EstadoCobro) -> Cobro:
        """Crea el cobro con el siguiente consecutivo del conjunto en el año de la salida."""
        ...

    async def por_id(
        self, conjunto_id: UUID, cobro_id: UUID, *, bloquear: bool = False
    ) -> Cobro | None: ...

    async def por_ocupacion(
        self, conjunto_id: UUID, ocupacion_id: UUID, *, bloquear: bool = False
    ) -> Cobro | None:
        """El cobro vigente de la ocupación: el complemento si lo hay, si no el original."""
        ...

    async def por_token(self, token: UUID) -> Cobro | None: ...

    async def reliquidar(
        self,
        conjunto_id: UUID,
        cobro_id: UUID,
        salida: datetime,
        liquidacion: Liquidacion,
        tarifa_id: UUID,
        estado: EstadoCobro,
        cuando: datetime,
    ) -> None: ...

    async def marcar_en_salida(
        self, conjunto_id: UUID, cobro_id: UUID, liquidado_por_id: UUID
    ) -> None:
        """El vehículo está en la salida: al saldarse el cobro se cierra la salida."""
        ...

    async def resolver(
        self,
        conjunto_id: UUID,
        cobro_id: UUID,
        estado: EstadoCobro,
        valor_final: int,
        motivo: str | None,
        resuelto_por_id: UUID | None,
        cuando: datetime,
    ) -> None: ...

    async def reabrir(self, conjunto_id: UUID, cobro_id: UUID) -> bool:
        """Devuelve a PENDIENTE un cobro PAGADO cuyo pago se rechazó."""
        ...

    async def listar(self, conjunto_id: UUID, filtro: FiltroCobros) -> Sequence[Cobro]: ...

    async def anonimizar(self, conjunto_id: UUID, antes_de: datetime, cuando: datetime) -> int: ...

    async def crear_pago(self, nuevo: NuevoPago) -> Pago: ...

    async def pago_por_id(
        self, conjunto_id: UUID, pago_id: UUID, *, bloquear: bool = False
    ) -> Pago | None: ...

    async def pago_por_referencia(
        self, referencia: str, *, bloquear: bool = False
    ) -> Pago | None: ...

    async def pagos_de_cobro(self, conjunto_id: UUID, cobro_id: UUID) -> Sequence[Pago]: ...

    async def actualizar_pago(
        self,
        conjunto_id: UUID,
        pago_id: UUID,
        estado: EstadoPago,
        wompi_transaccion_id: str | None,
        cuando: datetime,
        *,
        desde: EstadoPago = EstadoPago.PENDIENTE,
    ) -> bool:
        """Cambia el estado solo si el pago sigue en ``desde``; devuelve si lo cambió."""
        ...

    async def asignar_transaccion(
        self, conjunto_id: UUID, pago_id: UUID, wompi_transaccion_id: str, cuando: datetime
    ) -> None:
        """Guarda el id de la transacción de Wompi si el pago aún no tiene uno."""
        ...

    async def anular_pendientes(self, conjunto_id: UUID, cobro_id: UUID, cuando: datetime) -> int:
        """Anula los pagos PENDIENTE del cobro (antes de otro pago o de saldarlo)."""
        ...

    async def referencia_llave_usada(self, conjunto_id: UUID, referencia: str) -> bool:
        """Si otro pago vigente por llave Bre-B del conjunto ya tiene esa referencia."""
        ...

    async def pagos_por_conciliar(self, conjunto_id: UUID) -> Sequence[LineaRecaudo]:
        """Pagos por llave Bre-B pendientes de cruzar con el extracto, con su cobro."""
        ...

    async def conciliar_pago(
        self,
        conjunto_id: UUID,
        pago_id: UUID,
        movimiento_id: UUID,
        usuario_id: UUID,
        cuando: datetime,
    ) -> None: ...

    async def pagos_wompi_pendientes(self, creados_antes_de: datetime) -> Sequence[Pago]: ...

    async def efectivo_de_turno(self, conjunto_id: UUID, turno_id: UUID) -> int: ...

    async def recaudo(
        self, conjunto_id: UUID, desde: datetime, hasta: datetime
    ) -> Sequence[LineaRecaudo]: ...

    async def registrar_duplicado(
        self, pago: Pago, causa: CausaPagoDuplicado, cuando: datetime
    ) -> bool:
        """Lleva el pago a la bandeja de duplicados; falso si ya estaba en ella."""
        ...

    async def duplicados(
        self, conjunto_id: UUID, estado: EstadoPagoDuplicado | None = None
    ) -> Sequence[PagoDuplicado]:
        """Los abiertos primero y, dentro de cada estado, los más recientes."""
        ...

    async def duplicado(
        self, conjunto_id: UUID, duplicado_id: UUID, *, bloquear: bool = False
    ) -> PagoDuplicado | None: ...

    async def cerrar_duplicado(
        self, conjunto_id: UUID, duplicado_id: UUID, cierre: CierrePagoDuplicado
    ) -> bool:
        """Cierra el duplicado si seguía abierto; devuelve si lo cerró."""
        ...

    async def registrar_evento_wompi(
        self,
        conjunto_id: UUID,
        transaccion_id: str,
        estado: str,
        referencia: str | None,
        checksum: str,
        cuando: datetime,
    ) -> bool:
        """Registra el evento; devuelve falso si ya se había recibido (idempotencia)."""
        ...


class RepositorioTurnosCaja(Protocol):
    async def abierto(
        self, conjunto_id: UUID, guarda_id: UUID, *, bloquear: bool = False
    ) -> TurnoCaja | None: ...

    async def por_id(
        self, conjunto_id: UUID, turno_id: UUID, *, bloquear: bool = False
    ) -> TurnoCaja | None: ...

    async def abrir(self, conjunto_id: UUID, guarda_id: UUID, cuando: datetime) -> TurnoCaja: ...

    async def cerrar(
        self,
        conjunto_id: UUID,
        turno_id: UUID,
        cuando: datetime,
        esperado: int,
        entregado: int,
        observaciones: str | None,
    ) -> None: ...

    async def recibir(
        self, conjunto_id: UUID, turno_id: UUID, recibido_por_id: UUID, cuando: datetime
    ) -> None: ...

    async def listar(
        self, conjunto_id: UUID, desde: datetime | None, guarda_id: UUID | None
    ) -> Sequence[TurnoCaja]: ...


@dataclass(frozen=True, slots=True)
class EventoTiempoReal:
    """Aviso de cambio para las pantallas abiertas (SSE).

    Solo lleva el tipo y los identificadores: cada pantalla vuelve a pedir los datos con
    sus permisos. La audiencia son los roles del conjunto, los residentes de las unidades y
    las personas indicadas.
    """

    conjunto_id: UUID
    tipo: str
    roles: frozenset[Rol] = frozenset()
    unidad_ids: frozenset[UUID] = frozenset()
    usuario_ids: frozenset[UUID] = frozenset()
    datos: dict[str, str] | None = None


class PublicadorEventos(Protocol):
    async def publicar(self, evento: EventoTiempoReal) -> None:
        """Publica el evento al confirmarse la transacción en curso."""
        ...


class OyenteEventos(Protocol):
    """Recibe los eventos publicados por cualquier proceso y los reparte en este."""

    async def iniciar(self) -> None: ...

    async def detener(self) -> None: ...


@dataclass(frozen=True, slots=True)
class SecretoGuardado:
    referencia: str
    creado_en: datetime


class AlmacenSecretos(Protocol):
    """Secretos de cada conjunto (Secrets Manager). Solo se escriben y se leen en el servidor."""

    async def guardar(self, nombre: str, valores: dict[str, str]) -> str:
        """Crea o reemplaza el secreto y devuelve su referencia."""
        ...

    async def leer(self, referencia: str) -> dict[str, str]: ...

    async def listar(self, familia: str) -> Sequence[SecretoGuardado]:
        """Secretos vigentes cuyo nombre empieza por ``familia`` (por ejemplo ``wompi/``)."""
        ...

    async def programar_borrado(self, referencia: str, dias_recuperacion: int) -> None:
        """Programa el borrado; durante ``dias_recuperacion`` el secreto aún se puede restaurar."""
        ...


class RepositorioReferenciasSecretos(Protocol):
    async def en_uso(self, referencias: Sequence[str]) -> frozenset[str]:
        """Las referencias que guarda la configuración vigente o una solicitud sin aplicar."""
        ...


class EstadoTransaccion(StrEnum):
    PENDING = "PENDING"
    APPROVED = "APPROVED"
    DECLINED = "DECLINED"
    VOIDED = "VOIDED"
    ERROR = "ERROR"


@dataclass(frozen=True, slots=True)
class TransaccionWompi:
    id: str
    estado: EstadoTransaccion
    referencia: str
    monto_centavos: int
    metodo: str | None


@dataclass(frozen=True, slots=True)
class EventoWompi:
    """Evento ``transaction.updated`` ya verificado. Se confirma consultando la transacción."""

    transaccion_id: str
    estado: str
    referencia: str | None
    checksum: str


@dataclass(frozen=True, slots=True)
class CuentaWompi:
    modo: ModoWompi
    llave_publica: str
    secretos: SecretosWompi


class PasarelaWompi(Protocol):
    async def cobrar_nequi(
        self,
        cuenta: CuentaWompi,
        referencia: str,
        monto_centavos: int,
        celular: str,
        email_cliente: str,
    ) -> TransaccionWompi:
        """Envía la solicitud de pago a la app Nequi del celular indicado."""
        ...

    def url_checkout(
        self,
        cuenta: CuentaWompi,
        referencia: str,
        monto_centavos: int,
        url_retorno: str,
        expira: datetime,
    ) -> str:
        """Enlace del checkout web de Wompi (firmado con el secreto de integridad)."""
        ...

    async def consultar(self, cuenta: CuentaWompi, transaccion_id: str) -> TransaccionWompi: ...

    async def transaccion_por_referencia(
        self, cuenta: CuentaWompi, referencia: str
    ) -> TransaccionWompi | None: ...

    def leer_evento(self, cuenta: CuentaWompi, cuerpo: dict[str, object]) -> EventoWompi | None:
        """Valida la firma del evento; devuelve ``None`` si no es auténtico."""
        ...


# -- cartera y recaudo (Fase 5) ---------------------------------------------------------------


class RepositorioConfiguracionCartera(Protocol):
    async def obtener(self, conjunto_id: UUID) -> ConfiguracionCartera: ...

    async def guardar(self, configuracion: ConfiguracionCartera) -> None: ...

    async def marcar_intereses(self, conjunto_id: UUID, hasta: date) -> None: ...

    async def conceptos(
        self, conjunto_id: UUID, solo_activos: bool = False
    ) -> Sequence[ConceptoCobro]: ...

    async def crear_concepto(self, conjunto_id: UUID, datos: DatosConcepto) -> ConceptoCobro: ...

    async def actualizar_concepto(
        self, conjunto_id: UUID, concepto_id: UUID, datos: DatosConcepto
    ) -> None: ...

    async def tasas_mora(self, conjunto_id: UUID) -> Sequence[TasaMora]:
        """Historial de tasas, la más reciente primero."""
        ...

    async def registrar_tasa_mora(
        self, conjunto_id: UUID, tasa_mensual: Decimal, vigente_desde: date, usuario_id: UUID
    ) -> None:
        """Crea o reemplaza la tasa que rige desde ese mes."""
        ...

    async def tasa_mora_en(self, conjunto_id: UUID, fecha: date) -> TasaMora | None: ...


class RepositorioTasasReferencia(Protocol):
    async def crear(self, nueva: NuevaTasaReferencia, tope_mensual: Decimal) -> TasaReferencia: ...

    async def listar(self, limite: int) -> Sequence[TasaReferencia]: ...

    async def vigente_en(self, fecha: date) -> TasaReferencia | None: ...

    async def traslapa(self, desde: date, hasta: date) -> bool:
        """Si alguna tasa registrada cubre algún día entre ``desde`` y ``hasta``."""
        ...


@dataclass(frozen=True, slots=True)
class FiltroCuentas:
    periodo: str | None = None
    unidad_id: UUID | None = None
    unidad_ids: frozenset[UUID] | None = None
    estado: EstadoCuentaCobro | None = None
    solo_con_saldo: bool = False


@dataclass(frozen=True, slots=True)
class CargoParqueadero:
    cobro_id: UUID
    unidad_id: UUID
    descripcion: str
    valor: int


@dataclass(frozen=True, slots=True)
class MorosoUnidad:
    unidad_id: UUID
    unidad_etiqueta: str
    saldo_vencido: int
    cuentas_vencidas: int
    vencimiento_mas_antiguo: date


@dataclass(frozen=True, slots=True)
class RecaudoPeriodo:
    facturado: int
    recaudado: int
    cuentas: int
    pagadas: int


class RepositorioCuentasCobro(Protocol):
    async def crear(self, nueva: NuevaCuentaCobro) -> CuentaCobro | None:
        """Crea la cuenta con sus ítems; ``None`` si la unidad ya tiene cuenta del periodo."""
        ...

    async def periodos_existentes(self, conjunto_id: UUID, periodo: str) -> frozenset[UUID]:
        """Unidades que ya tienen cuenta del periodo."""
        ...

    async def por_id(
        self, conjunto_id: UUID, cuenta_id: UUID, bloquear: bool = False
    ) -> CuentaCobro | None: ...

    async def listar(
        self, conjunto_id: UUID, filtro: FiltroCuentas, limite: int = 500
    ) -> Sequence[CuentaCobro]: ...

    async def items(self, cuenta_id: UUID) -> Sequence[ItemCuenta]: ...

    async def con_saldo_de_unidad(
        self, conjunto_id: UUID, unidad_id: UUID, bloquear: bool = False
    ) -> Sequence[CuentaCobro]:
        """Cuentas con saldo, de la más antigua a la más reciente."""
        ...

    async def de_unidad(self, conjunto_id: UUID, unidad_id: UUID) -> Sequence[CuentaCobro]: ...

    async def actualizar_saldos(
        self,
        conjunto_id: UUID,
        cuenta_id: UUID,
        valor_interes_mora: int,
        capital_pagado: int,
        interes_pagado: int,
        estado: EstadoCuentaCobro,
    ) -> None: ...

    async def vencidas_con_saldo(self, conjunto_id: UUID, hoy: date) -> Sequence[CuentaCobro]: ...

    async def por_vencer_estado(self, conjunto_id: UUID, hoy: date) -> Sequence[CuentaCobro]:
        """Cuentas con saldo cuyo estado guardado no es VENCIDA pero ya vencieron."""
        ...

    async def intereses(self, cuenta_id: UUID) -> Sequence[InteresMes]: ...

    async def guardar_interes(
        self, interes: InteresMes, cuando: datetime, reabrir: bool = False
    ) -> None:
        """Guarda el interés del mes. Un mes cerrado solo se reescribe con ``reabrir`` (un
        pago con fecha anterior cambia el capital en mora de ese mes)."""
        """Crea o reemplaza el interés del mes (nunca uno cerrado)."""
        ...

    async def abonos_capital(self, cuenta_id: UUID) -> Sequence[tuple[date, int]]: ...

    async def cargos_parqueadero_pendientes(
        self, conjunto_id: UUID
    ) -> Sequence[CargoParqueadero]: ...

    async def incluir_cargo(self, cobro_id: UUID, cuenta_id: UUID) -> None: ...

    async def liberar_cargos(self, conjunto_id: UUID, cuenta_id: UUID) -> int:
        """Los cargos de parqueadero de una cuenta anulada vuelven a quedar por facturar."""
        ...

    async def anular(
        self,
        conjunto_id: UUID,
        cuenta_id: UUID,
        usuario_id: UUID,
        motivo: str,
        cuando: datetime,
    ) -> None:
        """Marca la cuenta ANULADA y deja en cero lo pagado (ya liberado como saldo a favor)."""
        ...

    async def vigente_del_periodo(
        self, conjunto_id: UUID, unidad_id: UUID, periodo: str
    ) -> CuentaCobro | None:
        """La cuenta no anulada de la unidad en el periodo."""
        ...

    async def registrar_ajuste_interes(
        self,
        cuenta_id: UUID,
        periodo: str,
        fecha: date,
        valor: int,
        pago_id: UUID | None,
        cuando: datetime,
    ) -> None:
        """Diferencia del interés de un mes ya cerrado, reconocida el día ``fecha``."""
        ...

    async def cambiar_estado_cartera(
        self, conjunto_id: UUID, unidad_id: UUID, estado: EstadoCartera
    ) -> None: ...

    async def unidades_con_saldo(self, conjunto_id: UUID) -> Sequence[UUID]: ...

    async def referencias(self, conjunto_id: UUID) -> dict[str, UUID]:
        """Referencia de pago → unidad."""
        ...

    async def referencia_de(self, conjunto_id: UUID, unidad_id: UUID) -> str: ...

    async def morosos(self, conjunto_id: UUID, hoy: date) -> Sequence[MorosoUnidad]: ...

    async def recaudo_periodo(self, conjunto_id: UUID, periodo: str) -> RecaudoPeriodo: ...


@dataclass(frozen=True, slots=True)
class FiltroPagos:
    estado: EstadoPagoCuota | None = None
    unidad_id: UUID | None = None
    canal: CanalPagoCuota | None = None
    desde: date | None = None
    hasta: date | None = None
    sin_movimiento: bool = False


@dataclass(frozen=True, slots=True)
class TotalCanal:
    canal: CanalPagoCuota
    pagos: int
    total: int


class RepositorioPagosCuota(Protocol):
    async def crear(self, nuevo: NuevoPagoCuota) -> PagoCuota: ...

    async def por_id(
        self, conjunto_id: UUID, pago_id: UUID, bloquear: bool = False
    ) -> PagoCuota | None: ...

    async def por_referencia_pasarela(
        self, referencia: str, bloquear: bool = False
    ) -> PagoCuota | None: ...

    async def listar(
        self, conjunto_id: UUID, filtro: FiltroPagos, limite: int = 500
    ) -> Sequence[PagoCuota]: ...

    async def resolver(
        self,
        conjunto_id: UUID,
        pago_id: UUID,
        estado: EstadoPagoCuota,
        usuario_id: UUID | None,
        observacion: str | None,
        cuando: datetime,
    ) -> None: ...

    async def aprobar(
        self,
        conjunto_id: UUID,
        pago_id: UUID,
        usuario_id: UUID | None,
        anio: int,
        cuando: datetime,
    ) -> int:
        """Aprueba el pago y le asigna el siguiente número de recibo del año."""
        ...

    async def registrar_transaccion(
        self, conjunto_id: UUID, pago_id: UUID, id_externo: str
    ) -> None: ...

    async def vincular_movimiento(
        self, conjunto_id: UUID, pago_id: UUID, movimiento_id: UUID
    ) -> None: ...

    async def aplicar(
        self, pago_id: UUID, imputaciones: Sequence[Imputacion], fecha: date, cuando: datetime
    ) -> None: ...

    async def aplicaciones(self, pago_id: UUID) -> Sequence[AplicacionPago]: ...

    async def revertir_aplicaciones(
        self, aplicacion_ids: Sequence[UUID], motivo: str, cuando: datetime
    ) -> None:
        """Marca las aplicaciones como revertidas (``ANULACION_PAGO`` o ``ANULACION_CUENTA``)."""
        ...

    async def anular(
        self,
        conjunto_id: UUID,
        pago_id: UUID,
        usuario_id: UUID,
        motivo: str,
        devolucion_fecha: date | None,
        soporte_archivo_id: UUID | None,
        cuando: datetime,
    ) -> None: ...

    async def aplicaciones_de_cuenta(self, cuenta_id: UUID) -> Sequence[AplicacionPago]: ...

    async def con_saldo_a_favor(
        self, conjunto_id: UUID, unidad_id: UUID, bloquear: bool = False
    ) -> Sequence[PagoCuota]:
        """Pagos aprobados con monto sin imputar, del más antiguo al más reciente."""
        ...

    async def posible_duplicado(
        self,
        conjunto_id: UUID,
        unidad_id: UUID,
        monto: int,
        referencia: str | None,
        fecha_pago: date | None,
    ) -> PagoCuota | None:
        """Pago aprobado o en revisión de la unidad por el mismo monto y con la misma referencia
        (sin distinguir mayúsculas) o, si se indica ``fecha_pago``, del mismo día."""
        ...

    async def pendiente_pasarela_reciente(
        self, conjunto_id: UUID, unidad_id: UUID, monto: int, desde: datetime
    ) -> PagoCuota | None:
        """El enlace de Wompi más reciente de la unidad por ese monto, creado desde ``desde`` y
        aún sin resolver."""
        ...

    async def pendientes_pasarela(self, antes_de: datetime) -> Sequence[PagoCuota]: ...

    async def totales_por_canal(
        self, conjunto_id: UUID, desde: date, hasta: date
    ) -> Sequence[TotalCanal]: ...


class RepositorioFondo(Protocol):
    async def crear(self, nuevo: NuevoMovimientoFondo) -> MovimientoFondo: ...

    async def listar(self, conjunto_id: UUID, limite: int = 500) -> Sequence[MovimientoFondo]: ...

    async def saldo(self, conjunto_id: UUID) -> int: ...

    async def aporte_de_cuenta(self, cuenta_id: UUID) -> MovimientoFondo | None: ...

    async def saldo_al(self, conjunto_id: UUID, fecha: date) -> int:
        """Saldo con los movimientos fechados hasta ``fecha`` (inclusive)."""
        ...


class RepositorioExtractos(Protocol):
    async def crear_importacion(
        self,
        conjunto_id: UUID,
        formato: FormatoExtracto,
        banco: str,
        archivo_id: UUID,
        usuario_id: UUID,
        cuando: datetime,
    ) -> UUID: ...

    async def cerrar_importacion(
        self, importacion_id: UUID, lineas: int, nuevas: int, conciliadas: int
    ) -> None: ...

    async def importaciones(
        self, conjunto_id: UUID, limite: int = 50
    ) -> Sequence[ImportacionExtracto]: ...

    async def crear_movimiento(self, nuevo: NuevoMovimientoBancario) -> MovimientoBancario | None:
        """``None`` si la línea ya se había importado."""
        ...

    async def por_id(
        self, conjunto_id: UUID, movimiento_id: UUID, bloquear: bool = False
    ) -> MovimientoBancario | None: ...

    async def listar(
        self,
        conjunto_id: UUID,
        solo_pendientes: bool,
        limite: int = 500,
        naturaleza: NaturalezaMovimiento | None = None,
    ) -> Sequence[MovimientoBancario]: ...

    async def marcar_conciliado(self, conjunto_id: UUID, movimiento_id: UUID) -> None: ...

    async def desmarcar_conciliado(self, conjunto_id: UUID, movimiento_id: UUID) -> None: ...


class RepositorioCertificados(Protocol):
    async def crear(
        self,
        conjunto_id: UUID,
        unidad_id: UUID,
        tipo: TipoCertificado,
        usuario_id: UUID,
        cuando: datetime,
    ) -> CertificadoCartera: ...

    async def por_id(
        self, conjunto_id: UUID, certificado_id: UUID, bloquear: bool = False
    ) -> CertificadoCartera | None: ...

    async def por_codigo(self, codigo: str) -> CertificadoCartera | None: ...

    async def listar(
        self,
        conjunto_id: UUID,
        unidad_ids: frozenset[UUID] | None = None,
        estado: EstadoCertificado | None = None,
    ) -> Sequence[CertificadoCartera]: ...

    async def emitir(
        self,
        conjunto_id: UUID,
        certificado_id: UUID,
        fecha_corte: date,
        datos: dict[str, object],
        firmado_por_id: UUID,
        codigo: str,
        vigente_hasta: date,
        cuando: datetime,
    ) -> None: ...

    async def rechazar(
        self, conjunto_id: UUID, certificado_id: UUID, motivo: str, usuario_id: UUID
    ) -> None: ...

    async def anular(
        self, conjunto_id: UUID, certificado_id: UUID, motivo: str, cuando: datetime
    ) -> None: ...

    async def emitidos_desde(
        self,
        conjunto_id: UUID,
        unidad_id: UUID,
        fecha: date,
        tipo: TipoCertificado | None = None,
    ) -> Sequence[CertificadoCartera]:
        """Certificados emitidos (no anulados) con fecha de corte igual o posterior (de un tipo,
        si se indica)."""
        ...


class RepositorioDocumentosGenerados(Protocol):
    async def encolar_trabajo(
        self,
        conjunto_id: UUID,
        tipo: TipoDocumentoGenerado,
        entidad_id: UUID,
        enviar_correo: bool,
        cuando: datetime,
    ) -> None: ...

    async def trabajos_pendientes(self, limite: int, ahora: datetime) -> Sequence[TrabajoDocumento]:
        """Trabajos pendientes sin publicar a los que ya les toca (los que fallaron esperan
        su siguiente intento), bloqueados (``SKIP LOCKED``) para este relevo."""
        ...

    async def marcar_publicado(self, trabajo_id: UUID, cuando: datetime) -> None: ...

    async def tomar_trabajo(self, trabajo_id: UUID) -> TrabajoDocumento | None:
        """Bloquea el trabajo (espera a quien lo tenga) y lo devuelve si sigue pendiente y
        publicado (uno que falló espera a que el relevo lo publique de nuevo)."""
        ...

    async def siguiente_en_linea(self, ahora: datetime) -> TrabajoDocumento | None:
        """El trabajo pendiente más antiguo sin publicar al que ya le toca, bloqueado
        (``SKIP LOCKED``): lo procesa el relevo cuando no hay cola."""
        ...

    async def marcar_procesado(self, trabajo_id: UUID, cuando: datetime) -> None: ...

    async def bloquear_entidad(
        self, conjunto_id: UUID, tipo: TipoDocumentoGenerado, entidad_id: UUID
    ) -> None:
        """Serializa hasta el fin de la transacción la generación del documento de la
        entidad (dos tareas a la vez no crean dos versiones)."""
        ...

    async def registrar_fallo(
        self, trabajo_id: UUID, error: str, siguiente_intento: datetime | None
    ) -> None:
        """Suma un intento; sin ``siguiente_intento`` el trabajo queda FALLIDO. Con él, el
        trabajo vuelve a quedar sin publicar: el relevo lo publica (o procesa) de nuevo cuando
        llegue la hora, y un mensaje repetido de la cola mientras tanto no lo adelanta."""
        ...

    async def crear(
        self,
        conjunto_id: UUID,
        tipo: TipoDocumentoGenerado,
        entidad_id: UUID,
        archivo_id: UUID,
        hash_sha256: str,
        cuando: datetime,
    ) -> DocumentoGenerado:
        """Crea la siguiente versión del documento de la entidad."""
        ...

    async def ultimo(
        self, conjunto_id: UUID, tipo: TipoDocumentoGenerado, entidad_id: UUID
    ) -> DocumentoGenerado | None: ...

    async def por_id(self, conjunto_id: UUID, documento_id: UUID) -> DocumentoGenerado | None: ...

    async def listar(
        self, conjunto_id: UUID, tipo: TipoDocumentoGenerado | None, limite: int = 200
    ) -> Sequence[DocumentoGenerado]: ...

    async def envios(self, documento_id: UUID) -> Sequence[EnvioDocumento]: ...

    async def registrar_evento_correo(
        self, mensaje_id: str, estado: EstadoCorreo, detalle: str | None, cuando: datetime
    ) -> bool:
        """Actualiza el envío por el id del mensaje de SES; falso si no existe."""
        ...


class GeneradorPdf(Protocol):
    def generar(self, plantilla: str, datos: dict[str, object]) -> bytes:
        """Renderiza la plantilla HTML con los datos y la convierte a PDF."""
        ...


class ColaTrabajos(Protocol):
    """Cola de trabajos de documentos (SQS)."""

    async def publicar(self, trabajo: TrabajoDocumento) -> None: ...


@dataclass(frozen=True, slots=True)
class TasaCertificada:
    vigente_desde: date
    vigente_hasta: date
    interes_bancario_corriente_ea: Decimal
    tasa_usura_ea: Decimal
    fuente: str


class FuenteTasaReferencia(Protocol):
    async def certificada_para(self, fecha: date) -> TasaCertificada | None:
        """Tasa certificada vigente en esa fecha, o ``None`` si la fuente no la tiene."""
        ...


class RepositorioAuditoria(Protocol):
    async def registrar(self, evento: EventoAuditoria) -> None: ...


class RepositorioRetencion(Protocol):
    """Plazos de retención del conjunto y de la plataforma (migración 0036)."""

    async def configuracion(self, conjunto_id: UUID) -> RetencionConjunto: ...

    async def guardar_configuracion(self, configuracion: RetencionConjunto) -> None: ...

    async def plataforma(self, *, bloquear: bool = False) -> RetencionPlataforma:
        """Plazos vigentes de la plataforma. Si la fila no existe, la crea con los valores por
        defecto que define la base."""
        ...

    async def guardar_plataforma(
        self, retencion: RetencionPlataforma, usuario_id: UUID, cuando: datetime
    ) -> RetencionPlataforma: ...


class UnidadDeTrabajo(Protocol):
    """Agrupa los repositorios que comparten una transacción."""

    def punto_de_guardado(self) -> AbstractAsyncContextManager[None]:
        """Subtransacción: si el bloque falla, solo se deshace lo que hizo el bloque (y se
        ejecutan las compensaciones que registró)."""
        ...

    def al_confirmar(self, efecto: Callable[[], Awaitable[None]]) -> None:
        """Efecto externo que solo debe ocurrir si la transacción se confirma (por ejemplo,
        borrar del almacenamiento el objeto de una fila eliminada)."""
        ...

    def al_revertir(self, compensacion: Callable[[], Awaitable[None]]) -> None:
        """Compensa un efecto externo (por ejemplo, un objeto ya subido al almacenamiento) si la
        transacción, o el punto de guardado en curso, se revierte."""
        ...

    @property
    def usuarios(self) -> RepositorioUsuarios: ...

    @property
    def politicas(self) -> RepositorioPoliticas: ...

    @property
    def conjuntos(self) -> RepositorioConjuntos: ...

    @property
    def unidades(self) -> RepositorioUnidades: ...

    @property
    def membresias(self) -> RepositorioMembresias: ...

    @property
    def auditoria(self) -> RepositorioAuditoria: ...

    @property
    def archivos(self) -> RepositorioArchivos: ...

    @property
    def documentos(self) -> RepositorioDocumentos: ...

    @property
    def vehiculos(self) -> RepositorioVehiculos: ...

    @property
    def requisitos_vehiculo(self) -> RepositorioRequisitosVehiculo: ...

    @property
    def mascotas(self) -> RepositorioMascotas: ...

    @property
    def solicitudes(self) -> RepositorioSolicitudes: ...

    @property
    def correos(self) -> RepositorioCorreos: ...

    @property
    def configuracion_porteria(self) -> RepositorioConfiguracionPorteria: ...

    @property
    def visitas(self) -> RepositorioVisitas: ...

    @property
    def accesos(self) -> RepositorioAccesos: ...

    @property
    def correspondencia(self) -> RepositorioCorrespondencia: ...

    @property
    def minuta(self) -> RepositorioMinuta: ...

    @property
    def trasteos(self) -> RepositorioTrasteos: ...

    @property
    def llamadas(self) -> RepositorioLlamadas: ...

    @property
    def suscripciones_push(self) -> RepositorioSuscripcionesPush: ...

    @property
    def avisos_push(self) -> RepositorioAvisosPush: ...

    @property
    def notificaciones(self) -> RepositorioNotificaciones: ...

    @property
    def configuracion_parqueaderos(self) -> RepositorioConfiguracionParqueaderos: ...

    @property
    def parqueaderos(self) -> RepositorioParqueaderos: ...

    @property
    def ocupaciones(self) -> RepositorioOcupaciones: ...

    @property
    def configuracion_recaudo(self) -> RepositorioConfiguracionRecaudo: ...

    @property
    def cobros(self) -> RepositorioCobros: ...

    @property
    def turnos_caja(self) -> RepositorioTurnosCaja: ...

    @property
    def configuracion_cartera(self) -> RepositorioConfiguracionCartera: ...

    @property
    def tasas_referencia(self) -> RepositorioTasasReferencia: ...

    @property
    def cuentas_cobro(self) -> RepositorioCuentasCobro: ...

    @property
    def pagos_cuota(self) -> RepositorioPagosCuota: ...

    @property
    def fondo(self) -> RepositorioFondo: ...

    @property
    def extractos(self) -> RepositorioExtractos: ...

    @property
    def certificados(self) -> RepositorioCertificados: ...

    @property
    def documentos_generados(self) -> RepositorioDocumentosGenerados: ...

    @property
    def zonas(self) -> RepositorioZonas: ...

    @property
    def reservas(self) -> RepositorioReservas: ...

    @property
    def comunicados(self) -> RepositorioComunicados: ...

    @property
    def pqrs(self) -> RepositorioPqrs: ...

    @property
    def convivencia(self) -> RepositorioConvivencia: ...

    @property
    def proveedores(self) -> RepositorioProveedores: ...

    @property
    def contratos(self) -> RepositorioContratos: ...

    @property
    def polizas(self) -> RepositorioPolizas: ...

    @property
    def mantenimiento(self) -> RepositorioMantenimiento: ...

    @property
    def egresos(self) -> RepositorioEgresos: ...

    @property
    def presupuestos(self) -> RepositorioPresupuestos: ...

    @property
    def radicacion(self) -> RepositorioRadicacion: ...

    @property
    def asambleas(self) -> RepositorioAsambleas: ...

    @property
    def comercio(self) -> RepositorioComercio: ...

    @property
    def domicilios(self) -> RepositorioDomicilios: ...

    @property
    def referencias_secretos(self) -> RepositorioReferenciasSecretos: ...

    @property
    def alertas(self) -> RepositorioAlertas: ...

    @property
    def auditores(self) -> RepositorioAuditores: ...

    @property
    def hallazgos(self) -> RepositorioHallazgos: ...

    @property
    def accesos_sensibles(self) -> RepositorioAccesosSensibles: ...

    @property
    def contabilidad(self) -> RepositorioContabilidad: ...

    @property
    def informes(self) -> RepositorioInformes: ...

    @property
    def suscripciones(self) -> RepositorioSuscripciones: ...

    @property
    def fraude(self) -> RepositorioFraude: ...

    @property
    def retencion(self) -> RepositorioRetencion: ...

    @property
    def eventos(self) -> PublicadorEventos: ...

    @property
    def derechos_titular(self) -> RepositorioDerechosTitular: ...

    @property
    def vitrina(self) -> RepositorioVitrina: ...

    @property
    def cambios_consejo(self) -> RepositorioCambiosConsejo: ...

    @property
    def licitaciones(self) -> RepositorioLicitaciones: ...

    @property
    def anuncios(self) -> RepositorioAnuncios: ...

    @property
    def reservas_externas(self) -> RepositorioReservasExternas: ...


class Transacciones(Protocol):
    """Ejecuta un trabajo en su propia transacción corta, que se confirma al terminar.

    Para los casos de uso que deben dejar algo guardado antes de llamar a un servicio externo
    (por ejemplo, el pago antes de pedirle el cobro a Wompi).
    """

    async def __call__[T](self, trabajo: Callable[[UnidadDeTrabajo], Awaitable[T]]) -> T: ...


class Reloj(Protocol):
    def ahora(self) -> datetime: ...
