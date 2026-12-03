"""Puertos del dominio.

Los casos de uso dependen de estas abstracciones; las implementaciones
(PostgreSQL, Cognito) viven en ``app.infrastructure`` y se inyectan desde
``app.api.deps``.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Literal, Protocol
from uuid import UUID

from app.domain.entidades import (
    Archivo,
    Conjunto,
    CorreoSaliente,
    DatosMascota,
    Documento,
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
    PoliticaDatos,
    SolicitudCambio,
    Torre,
    Unidad,
    Usuario,
    Vehiculo,
)
from app.domain.enums import (
    CategoriaDocumento,
    EstadoSolicitud,
    EtapaConjunto,
    Rol,
    TipoResidente,
    TipoSolicitud,
    TipoUnidad,
    TipoVehiculo,
    Voto,
)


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


class AlmacenArchivos(Protocol):
    """Almacenamiento de objetos (S3 o compatible)."""

    async def guardar(self, llave: str, contenido: bytes, tipo_contenido: str) -> None: ...

    async def url_descarga(self, llave: str, nombre: str, segundos: int) -> str:
        """URL temporal y firmada para descargar el archivo."""
        ...


class EnviadorCorreo(Protocol):
    async def enviar(self, destinatario: str, asunto: str, cuerpo: str) -> str:
        """Envía el correo y devuelve el identificador del mensaje."""
        ...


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

    async def por_nit(self, nit: str) -> Conjunto | None: ...

    async def listar(self) -> Sequence[Conjunto]: ...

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
    ) -> Sequence[MiembroConjunto]:
        """Miembros del conjunto que cumplen todos los filtros dados."""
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


class RepositorioArchivos(Protocol):
    async def crear(self, nuevo: NuevoArchivo) -> Archivo: ...

    async def por_id(self, conjunto_id: UUID, archivo_id: UUID) -> Archivo | None: ...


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
        self, conjunto_id: UUID, unidad_id: UUID | None = None
    ) -> Sequence[Vehiculo]: ...

    async def por_id(self, conjunto_id: UUID, vehiculo_id: UUID) -> Vehiculo | None: ...

    async def crear(
        self,
        conjunto_id: UUID,
        unidad_id: UUID,
        placa: str,
        tipo: TipoVehiculo,
        marca_color: str | None,
    ) -> Vehiculo: ...

    async def actualizar(
        self,
        conjunto_id: UUID,
        vehiculo_id: UUID,
        placa: str,
        tipo: TipoVehiculo,
        marca_color: str | None,
    ) -> Vehiculo: ...

    async def desactivar(self, conjunto_id: UUID, vehiculo_id: UUID) -> None: ...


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
        self, conjunto_id: UUID, unidad_id: UUID | None = None
    ) -> Sequence[Mascota]: ...

    async def por_id(self, conjunto_id: UUID, mascota_id: UUID) -> Mascota | None: ...

    async def crear(self, conjunto_id: UUID, unidad_id: UUID, datos: DatosMascota) -> Mascota: ...

    async def actualizar(
        self, conjunto_id: UUID, mascota_id: UUID, datos: DatosMascota
    ) -> Mascota: ...

    async def asignar_archivo(
        self, conjunto_id: UUID, mascota_id: UUID, tipo: TipoVencimiento, archivo_id: UUID
    ) -> Mascota: ...

    async def desactivar(self, conjunto_id: UUID, mascota_id: UUID) -> None: ...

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
        self, solicitud_id: UUID, estado: EstadoSolicitud, cuando: datetime, aplicada: bool
    ) -> None: ...

    async def vencidas(self, ahora: datetime) -> Sequence[SolicitudCambio]: ...

    async def por_recordar(self, limite_creacion: datetime) -> Sequence[SolicitudCambio]:
        """Pendientes creadas antes del límite que aún no tienen recordatorio."""
        ...

    async def marcar_recordatorio(self, solicitud_id: UUID, cuando: datetime) -> None: ...

    async def pendientes_con_aprobador(self, conjunto_id: UUID, usuario_id: UUID) -> Sequence[UUID]:
        """Solicitudes pendientes en las que el usuario debe votar."""
        ...


class RepositorioCorreos(Protocol):
    async def encolar(self, nuevo: NuevoCorreo) -> None: ...

    async def tomar_pendientes(self, limite: int) -> Sequence[CorreoSaliente]:
        """Correos en cola, bloqueados para este despachador."""
        ...

    async def marcar_enviado(self, correo_id: UUID, mensaje_id: str, cuando: datetime) -> None: ...

    async def marcar_fallo(self, correo_id: UUID, error: str, definitivo: bool) -> None: ...


class RepositorioAuditoria(Protocol):
    async def registrar(self, evento: EventoAuditoria) -> None: ...


class UnidadDeTrabajo(Protocol):
    """Agrupa los repositorios que comparten una transacción."""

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
    def mascotas(self) -> RepositorioMascotas: ...

    @property
    def solicitudes(self) -> RepositorioSolicitudes: ...

    @property
    def correos(self) -> RepositorioCorreos: ...


class Reloj(Protocol):
    def ahora(self) -> datetime: ...
