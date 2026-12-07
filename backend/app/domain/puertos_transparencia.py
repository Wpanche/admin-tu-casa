"""Puertos de la Fase 7 (egresos, auditoría, alertas, contabilidad e informes).

Se separan de ``puertos.py`` para que cada módulo dependa solo de lo que usa.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from typing import Protocol
from uuid import UUID

from app.domain.contabilidad import HechoContable, LibroContable
from app.domain.entidades import Conjunto
from app.domain.enums import (
    DecisionVoto,
    EstadoEgreso,
    EstadoFactura,
    EstadoHallazgo,
    FormatoContable,
    OrigenFactura,
    OrigenMapeo,
    Rol,
    TipoAlertaControl,
    TipoInforme,
)
from app.domain.transparencia import (
    AccesoSensible,
    AlertaControl,
    Candidato,
    CategoriaEgreso,
    CierreEnvio,
    CompromisoSorteoAuditoria,
    ConfiguracionAuditoria,
    ConfiguracionContable,
    ConfiguracionEgresos,
    DatosCategoriaEgreso,
    Egreso,
    EjecucionCategoria,
    EnvioEgreso,
    ExportacionContable,
    FacturaElectronica,
    Hallazgo,
    HechoControl,
    InformeTransparencia,
    IngresoGravado,
    Inscripcion,
    MapeoContable,
    NotaCredito,
    NuevaAlerta,
    NuevaExportacion,
    NuevaFactura,
    NuevaNotaCredito,
    NuevoCompromisoAuditoria,
    NuevoEgreso,
    NuevoHallazgo,
    NuevoTurno,
    PagoEgreso,
    RespuestaHallazgo,
    ResumenControl,
    TurnoAuditoria,
    VotoEgreso,
)


class RepositorioEgresos(Protocol):
    async def configuracion(self, conjunto_id: UUID) -> ConfiguracionEgresos: ...

    async def guardar_configuracion(self, configuracion: ConfiguracionEgresos) -> None: ...

    async def categorias(self, conjunto_id: UUID) -> Sequence[CategoriaEgreso]: ...

    async def crear_categoria(
        self, conjunto_id: UUID, datos: DatosCategoriaEgreso
    ) -> CategoriaEgreso: ...

    async def actualizar_categoria(
        self, conjunto_id: UUID, categoria_id: UUID, datos: DatosCategoriaEgreso
    ) -> None: ...

    async def crear(self, nuevo: NuevoEgreso) -> Egreso: ...

    async def por_id(
        self, conjunto_id: UUID, egreso_id: UUID, *, bloquear: bool = False
    ) -> Egreso | None: ...

    async def listar(
        self,
        conjunto_id: UUID,
        *,
        estados: frozenset[EstadoEgreso] | None = None,
        desde: date | None = None,
        hasta: date | None = None,
    ) -> Sequence[Egreso]: ...

    async def acumulado_proveedor(
        self,
        conjunto_id: UUID,
        proveedor_id: UUID,
        fecha: date,
        dias: int,
        enviados_desde: datetime,
        excluir: UUID,
    ) -> int:
        """Suma de los egresos enviados (no rechazados ni anulados) al proveedor cuya fecha
        está a ``dias`` o menos de ``fecha`` (antes o después) o que se enviaron desde
        ``enviados_desde``. Bloquea al proveedor hasta el fin de la transacción, para que dos
        envíos simultáneos al mismo proveedor se sumen entre sí."""
        ...

    async def urgentes_proveedor(
        self, conjunto_id: UUID, proveedor_id: UUID, pagados_desde: date, excluir: UUID
    ) -> int:
        """Suma de los pagos urgentes al proveedor con fecha de pago desde ``pagados_desde``.
        Bloquea al proveedor hasta el fin de la transacción."""
        ...

    async def enviar(self, conjunto_id: UUID, egreso_id: UUID, envio: EnvioEgreso) -> None: ...

    async def resolver(
        self, conjunto_id: UUID, egreso_id: UUID, estado: EstadoEgreso, cuando: datetime
    ) -> None: ...

    async def pagar(
        self, conjunto_id: UUID, egreso_id: UUID, estado: EstadoEgreso, pago: PagoEgreso
    ) -> None: ...

    async def ligar_movimiento(
        self, conjunto_id: UUID, egreso_id: UUID, movimiento_id: UUID
    ) -> None: ...

    async def anular(
        self, conjunto_id: UUID, egreso_id: UUID, motivo: str, usuario_id: UUID, cuando: datetime
    ) -> None: ...

    async def votar(
        self,
        conjunto_id: UUID,
        egreso_id: UUID,
        consejero_id: UUID,
        decision: DecisionVoto,
        comentario: str | None,
        cuando: datetime,
    ) -> bool:
        """Registra el voto; devuelve False si el consejero ya había votado."""
        ...

    async def votos(self, egreso_id: UUID) -> Sequence[VotoEgreso]: ...

    async def en_votacion(self) -> Sequence[Egreso]:
        """Egresos de todos los conjuntos que esperan aprobación o ratificación."""
        ...

    async def marcar_recordado(self, egreso_id: UUID, cuando: datetime) -> None: ...

    async def con_movimiento(self, conjunto_id: UUID, movimiento_id: UUID) -> Egreso | None:
        """Egreso vigente (no anulado) ligado a ese débito del extracto."""
        ...

    async def con_soporte(self, conjunto_id: UUID, hash_sha256: str) -> Sequence[Egreso]:
        """Egresos vigentes (no anulados) cuyo soporte tiene ese contenido."""
        ...


class RepositorioAlertas(Protocol):
    async def hechos(
        self, conjunto_id: UUID, configuracion: ConfiguracionAuditoria, hoy: date, desde: date
    ) -> Sequence[HechoControl]:
        """Hechos ocurridos desde la fecha que ameritan alerta: pagos aprobados sin respaldo
        bancario, exoneraciones altas, diferencias de caja, cambios de configuración aplicados
        y débitos sin egreso, según los plazos y umbrales de la configuración."""
        ...

    async def registrar(self, nueva: NuevaAlerta) -> AlertaControl | None:
        """Crea la alerta; devuelve None si ya existía una del mismo tipo para la entidad."""
        ...

    async def listar(
        self,
        conjunto_id: UUID,
        *,
        tipo: TipoAlertaControl | None = None,
        desde: date | None = None,
        hasta: date | None = None,
    ) -> Sequence[AlertaControl]: ...


class RepositorioAuditores(Protocol):
    async def configuracion(self, conjunto_id: UUID) -> ConfiguracionAuditoria: ...

    async def guardar_configuracion(self, configuracion: ConfiguracionAuditoria) -> None: ...

    async def inscribir(
        self, conjunto_id: UUID, usuario_id: UUID, unidad_id: UUID, cuando: datetime
    ) -> Inscripcion | None:
        """None si la persona ya tiene una inscripción activa."""
        ...

    async def retirar(self, conjunto_id: UUID, usuario_id: UUID, cuando: datetime) -> bool: ...

    async def inscripciones(
        self, conjunto_id: UUID, *, usuario_id: UUID | None = None
    ) -> Sequence[Inscripcion]:
        """Inscripciones activas (de una persona, si se indica)."""
        ...

    async def candidatos(self, conjunto_id: UUID, hoy: date) -> Sequence[Candidato]:
        """Inscritos que siguen siendo propietarios de su unidad y no tienen un rol de
        administración, consejo o revisoría, con su historial de turnos cumplidos."""
        ...

    async def situacion(
        self, conjunto_id: UUID, usuario_id: UUID, unidad_id: UUID, hoy: date
    ) -> Candidato | None:
        """La persona como candidata por esa unidad (aunque ya no esté inscrita), o None si ya
        no es propietaria de la unidad, tiene un rol incompatible o su cuenta está inactiva."""
        ...

    async def compromiso_vigente(self, usuario_id: UUID) -> bool:
        """Si la persona tiene, en cualquier conjunto, una inscripción activa o un turno
        asignado o aceptado."""
        ...

    async def documentos_proveedores(self, conjunto_id: UUID, desde: date) -> set[str]:
        """NIT (sin dígito de verificación) de los proveedores con egresos desde la fecha."""
        ...

    async def crear_turno(self, nuevo: NuevoTurno) -> TurnoAuditoria: ...

    async def turno(
        self, conjunto_id: UUID, turno_id: UUID, *, bloquear: bool = False
    ) -> TurnoAuditoria | None: ...

    async def turnos(
        self,
        conjunto_id: UUID,
        *,
        periodo: str | None = None,
        auditor_id: UUID | None = None,
    ) -> Sequence[TurnoAuditoria]: ...

    async def aceptar(self, turno_id: UUID, membresia_id: UUID, cuando: datetime) -> None: ...

    async def declinar(self, turno_id: UUID, cuando: datetime) -> bool:
        """Declina el turno si sigue ASIGNADO; devuelve si lo declinó."""
        ...

    async def cerrar(self, turno_id: UUID, informe: str, cuando: datetime) -> None: ...

    async def marcar_sin_cierre(self, turno_id: UUID) -> bool:
        """Marca el turno SIN_CIERRE si sigue ACEPTADO; devuelve si lo marcó."""
        ...

    async def asignados_vencidos(self, ahora: datetime) -> Sequence[TurnoAuditoria]:
        """Turnos de todos los conjuntos que nadie aceptó a tiempo."""
        ...

    async def vigentes(self, hoy: date) -> Sequence[TurnoAuditoria]:
        """Turnos asignados o aceptados de todos los conjuntos cuyo plazo no ha terminado."""
        ...

    async def revocar(self, turno_id: UUID) -> bool:
        """Marca el turno REVOCADO si sigue ACEPTADO; devuelve si lo marcó."""
        ...

    async def aceptados_sin_cierre(self, hoy: date) -> Sequence[TurnoAuditoria]:
        """Turnos aceptados de todos los conjuntos cuyo plazo de cierre ya pasó."""
        ...

    async def extender_membresia(self, membresia_id: UUID, fecha_fin: date) -> None: ...

    async def publicar_compromiso(
        self, nuevo: NuevoCompromisoAuditoria
    ) -> CompromisoSorteoAuditoria | None:
        """None si el periodo ya tiene un compromiso publicado."""
        ...

    async def compromiso_publicado(
        self, conjunto_id: UUID, periodo: str, *, bloquear: bool = False
    ) -> CompromisoSorteoAuditoria | None: ...

    async def compromiso(
        self, conjunto_id: UUID, compromiso_id: UUID, *, bloquear: bool = False
    ) -> CompromisoSorteoAuditoria | None: ...

    async def compromisos(
        self, conjunto_id: UUID, periodo: str | None = None
    ) -> Sequence[CompromisoSorteoAuditoria]:
        """Los más recientes primero."""
        ...

    async def compromisos_con_usuario(
        self, conjunto_id: UUID, usuario_id: UUID
    ) -> Sequence[CompromisoSorteoAuditoria]:
        """Compromisos publicados (aún sin sortear) en cuya lista está la persona."""
        ...

    async def marcar_compromiso_ejecutado(self, compromiso_id: UUID, cuando: datetime) -> bool:
        """Marca el compromiso EJECUTADO si seguía publicado; devuelve si lo marcó."""
        ...

    async def anular_compromiso(
        self,
        conjunto_id: UUID,
        compromiso_id: UUID,
        usuario_id: UUID | None,
        motivo: str,
        cuando: datetime,
    ) -> bool:
        """Anula el compromiso si seguía publicado (``usuario_id`` nulo: lo anula el sistema)."""
        ...


class RepositorioHallazgos(Protocol):
    async def crear(self, nuevo: NuevoHallazgo) -> Hallazgo: ...

    async def por_id(
        self, conjunto_id: UUID, hallazgo_id: UUID, *, bloquear: bool = False
    ) -> Hallazgo | None: ...

    async def listar(
        self,
        conjunto_id: UUID,
        *,
        autor_id: UUID | None = None,
        solo_publicados: bool = False,
        desde: date | None = None,
        hasta: date | None = None,
    ) -> Sequence[Hallazgo]: ...

    async def responder(
        self,
        conjunto_id: UUID,
        hallazgo_id: UUID,
        autor_id: UUID,
        rol: Rol,
        mensaje: str,
        adjunto_archivo_id: UUID | None,
        cuando: datetime,
        estado: EstadoHallazgo,
    ) -> None:
        """Agrega la respuesta y deja el hallazgo en el estado indicado."""
        ...

    async def respuestas(self, hallazgo_id: UUID) -> Sequence[RespuestaHallazgo]: ...

    async def publicar(self, conjunto_id: UUID, hallazgo_id: UUID, cuando: datetime) -> None: ...

    async def cerrar(self, conjunto_id: UUID, hallazgo_id: UUID, cuando: datetime) -> None: ...


class RepositorioAccesosSensibles(Protocol):
    async def registrar(
        self,
        conjunto_id: UUID,
        usuario_id: UUID,
        rol: Rol,
        recurso: str,
        entidad_id: UUID,
        cuando: datetime,
    ) -> None: ...

    async def listar(
        self, conjunto_id: UUID, desde: datetime, hasta: datetime
    ) -> Sequence[AccesoSensible]: ...


class RepositorioContabilidad(Protocol):
    async def configuracion(self, conjunto_id: UUID) -> ConfiguracionContable: ...

    async def guardar_configuracion(self, configuracion: ConfiguracionContable) -> None: ...

    async def mapeos(self, conjunto_id: UUID) -> Sequence[MapeoContable]: ...

    async def guardar_mapeo(self, conjunto_id: UUID, mapeo: MapeoContable) -> None: ...

    async def eliminar_mapeo(self, conjunto_id: UUID, origen: OrigenMapeo, clave: str) -> None: ...

    async def hechos(
        self, conjunto_id: UUID, desde: date, hasta: date, zona: str
    ) -> Sequence[HechoContable]:
        """Operaciones del rango que se contabilizan (ver ``app.domain.contabilidad``). Las
        fechas de los instantes se toman en la zona horaria ``zona`` (nombre IANA)."""
        ...

    async def registrar_exportacion(self, nueva: NuevaExportacion) -> ExportacionContable: ...

    async def exportaciones(self, conjunto_id: UUID) -> Sequence[ExportacionContable]: ...

    async def exportacion(
        self, conjunto_id: UUID, exportacion_id: UUID
    ) -> ExportacionContable | None: ...

    async def con_facturacion(self) -> Sequence[ConfiguracionContable]:
        """Conjuntos con la facturación electrónica activa."""
        ...

    async def ingresos_sin_factura(
        self, configuracion: ConfiguracionContable
    ) -> Sequence[IngresoGravado]:
        """Ingresos gravados recibidos desde la activación que aún no tienen factura."""
        ...

    async def registrar_factura(self, nueva: NuevaFactura) -> None:
        """Registra la factura; si el ingreso ya tenía una, no hace nada."""
        ...

    async def facturas(
        self, conjunto_id: UUID, estado: EstadoFactura | None
    ) -> Sequence[FacturaElectronica]: ...

    async def factura(self, conjunto_id: UUID, factura_id: UUID) -> FacturaElectronica | None: ...

    async def factura_de_origen(
        self, conjunto_id: UUID, origen: OrigenFactura, origen_id: UUID
    ) -> FacturaElectronica | None: ...

    async def tomar_factura(
        self, ahora: datetime, libre_desde: datetime
    ) -> FacturaElectronica | None:
        """Toma la próxima factura por enviar (``FOR UPDATE SKIP LOCKED``) de un conjunto sin
        otro envío en curso desde ``libre_desde``, y la marca como tomada."""
        ...

    async def tomar_nota_credito(
        self, ahora: datetime, libre_desde: datetime
    ) -> tuple[NotaCredito, FacturaElectronica] | None: ...

    async def cerrar_factura(self, factura_id: UUID, cierre: CierreEnvio) -> bool:
        """Guarda el resultado del envío. Falso si la factura ya estaba anulada (no se toca)."""
        ...

    async def cerrar_nota_credito(self, nota_id: UUID, cierre: CierreEnvio) -> None: ...

    async def bloquear_factura(self, factura_id: UUID) -> None:
        """Bloquea la fila de la factura hasta el fin de la transacción (``FOR UPDATE``), para
        decidir su anulación sin carreras con el cierre del worker."""
        ...

    async def anular_factura(self, factura_id: UUID, ahora: datetime) -> None: ...

    async def reenviar_factura(
        self,
        factura_id: UUID,
        adquiriente: Mapping[str, object],
        referencia: str,
        ahora: datetime,
    ) -> None: ...

    async def crear_nota_credito(self, nueva: NuevaNotaCredito) -> None: ...

    async def descartar_nota_credito(self, nota_id: UUID) -> None: ...

    async def reenviar_nota_credito(
        self, nota_id: UUID, referencia: str, ahora: datetime
    ) -> None: ...


@dataclass(frozen=True, slots=True)
class ArchivoContable:
    nombre: str
    tipo_contenido: str
    contenido: bytes


class EscritorContable(Protocol):
    """Convierte el libro neutro al archivo que importa un software contable."""

    @property
    def formato(self) -> FormatoContable: ...

    @property
    def exige_comprobantes(self) -> bool:
        """Si el software necesita el código de cada tipo de comprobante."""
        ...

    @property
    def exige_empresa(self) -> bool: ...

    def escribir(
        self, libro: LibroContable, configuracion: ConfiguracionContable, conjunto: Conjunto
    ) -> ArchivoContable: ...


class RepositorioInformes(Protocol):
    async def crear(
        self,
        conjunto_id: UUID,
        tipo: TipoInforme,
        periodo: str,
        datos: Mapping[str, object],
        publicado_en: datetime,
    ) -> InformeTransparencia | None:
        """Publica el informe; ``None`` si el periodo ya tenía uno."""
        ...

    async def por_id(self, conjunto_id: UUID, informe_id: UUID) -> InformeTransparencia | None: ...

    async def listar(self, conjunto_id: UUID) -> Sequence[InformeTransparencia]: ...

    async def existe(self, conjunto_id: UUID, tipo: TipoInforme, periodo: str) -> bool: ...

    async def marcar_enviado(self, informe_id: UUID) -> None: ...

    async def ejecucion_egresos(
        self, conjunto_id: UUID, desde: date, hasta: date
    ) -> Sequence[EjecucionCategoria]:
        """Egresos pagados en el rango por categoría, con el presupuesto del año de ``desde``."""
        ...

    async def resumen_control(
        self, conjunto_id: UUID, desde: date, hasta: date
    ) -> ResumenControl: ...
