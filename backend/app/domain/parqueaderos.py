"""Entidades y reglas puras de parqueaderos, cobro a visitantes y recaudo.

Aquí viven el cálculo del estado de cada celda, la liquidación del cobro y el sorteo;
son funciones sin efectos secundarios, fáciles de probar con casos límite.
"""

import math
import random
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from uuid import UUID

from app.domain.enums import (
    CATEGORIAS_ASIGNABLES,
    CanalCuotas,
    CategoriaParqueadero,
    CausaPagoDuplicado,
    EstadoAvisoLlegada,
    EstadoCelda,
    EstadoCobro,
    EstadoCompromisoSorteo,
    EstadoPago,
    EstadoPagoDuplicado,
    EstadoPrestamo,
    MetodoCobroParqueadero,
    MetodoPago,
    ModalidadParqueadero,
    ModoInicioCobro,
    ModoWompi,
    OrigenAsignacion,
    ResolucionPagoDuplicado,
    TipoLlaveBreB,
    TipoOcupacion,
    TipoVehiculo,
    UnidadCobro,
)

# Tipos de aviso de parqueaderos cuyo texto lleva la placa del visitante. Sus correos de
# respaldo se purgan con la retención de datos de visitantes (Ley 1581), igual que las placas
# de las ocupaciones y de los cobros.
TIPOS_CORREO_PARQUEADERO = frozenset(
    {
        "VISITANTE_PARQUEADO",
        "VISITANTE_REASIGNADO",
        "RESIDENTE_EN_CAMINO",
        "TIEMPO_EXCEDIDO",
        "CARGO_PARQUEADERO",
    }
)

# -- configuración --------------------------------------------------------------------


# Horas que puede quedarse un visitante como máximo (tope de la regla del conjunto).
MAX_HORAS_VISITANTE = 72


@dataclass(frozen=True, slots=True)
class ConfiguracionParqueaderos:
    conjunto_id: UUID
    modalidad: ModalidadParqueadero
    horas_max_visitante: int
    permite_prestamo: bool
    minutos_vigencia_aviso_llegada: int
    cobro_activo: bool
    modo_inicio_cobro: ModoInicioCobro
    unidad_cobro: UnidadCobro
    minutos_fraccion: int | None
    metodos_permitidos: tuple[MetodoCobroParqueadero, ...]
    # Reserva de celdas de visitantes por días a externos (README, 6.31).
    valor_dia_externo: int = 0
    max_dias_externo: int = 3
    # Sorteo por vehículo (README, 6.33): cuántos vehículos de cada tipo puede inscribir una
    # unidad y si quedan fuera las unidades con saldo vencido.
    cupo_sorteo_carro: int = 1
    cupo_sorteo_moto: int = 1
    cupo_sorteo_bicicleta: int = 1
    excluir_morosos_sorteo: bool = False

    def cupo_sorteo(self, tipo: TipoVehiculo) -> int:
        return {
            TipoVehiculo.CARRO: self.cupo_sorteo_carro,
            TipoVehiculo.MOTO: self.cupo_sorteo_moto,
            TipoVehiculo.BICICLETA: self.cupo_sorteo_bicicleta,
        }[tipo]

    @property
    def habilitado(self) -> bool:
        return self.modalidad != ModalidadParqueadero.SIN_PARQUEADERO


@dataclass(frozen=True, slots=True)
class DatosTarifa:
    activa: bool
    minutos_gratis: int
    valor_hora: int
    tope_diario: int | None


@dataclass(frozen=True, slots=True)
class TarifaVisitante:
    id: UUID
    conjunto_id: UUID
    tipo_vehiculo: TipoVehiculo
    datos: DatosTarifa
    vigente_desde: datetime


@dataclass(frozen=True, slots=True)
class ConfiguracionRecaudo:
    conjunto_id: UUID
    version: int
    canales_cuotas: tuple[CanalCuotas, ...]
    wompi_activo: bool
    wompi_modo: ModoWompi
    wompi_llave_publica: str | None
    wompi_secreto_ref: str | None
    wompi_secreto_pista: str | None
    breb_activo: bool
    breb_llave: str | None
    breb_tipo_llave: TipoLlaveBreB | None
    breb_banco: str | None
    breb_titular: str | None
    breb_nit_titular: str | None
    aprobada_en: datetime | None


@dataclass(frozen=True, slots=True)
class SecretosWompi:
    """Llave privada y secretos de eventos e integridad de la cuenta Wompi del conjunto."""

    llave_privada: str
    secreto_eventos: str
    secreto_integridad: str


# -- celdas ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class DatosCelda:
    codigo: str
    zona: str
    tipo_vehiculo: TipoVehiculo
    categoria: CategoriaParqueadero
    unidad_privada_id: UUID | None
    activo: bool
    # Una celda de visitantes que se ofrece por días a externos en la página pública.
    reservable_externos: bool = False


@dataclass(frozen=True, slots=True)
class Parqueadero:
    id: UUID
    conjunto_id: UUID
    datos: DatosCelda
    unidad_privada_etiqueta: str | None
    fuera_de_servicio: bool
    motivo_fuera_servicio: str | None

    @property
    def codigo(self) -> str:
        return self.datos.codigo

    @property
    def categoria(self) -> CategoriaParqueadero:
        return self.datos.categoria

    @property
    def tipo_vehiculo(self) -> TipoVehiculo:
        return self.datos.tipo_vehiculo

    @property
    def asignable(self) -> bool:
        return self.datos.categoria in CATEGORIAS_ASIGNABLES


@dataclass(frozen=True, slots=True)
class Asignacion:
    id: UUID
    conjunto_id: UUID
    parqueadero_id: UUID
    unidad_id: UUID
    unidad_etiqueta: str
    vehiculo_id: UUID | None
    origen: OrigenAsignacion
    sorteo_id: UUID | None
    fecha_inicio: datetime
    vigente_hasta: date | None
    fecha_fin: datetime | None


@dataclass(frozen=True, slots=True)
class NuevaAsignacion:
    conjunto_id: UUID
    parqueadero_id: UUID
    unidad_id: UUID
    vehiculo_id: UUID | None
    origen: OrigenAsignacion
    sorteo_id: UUID | None
    fecha_inicio: datetime
    vigente_hasta: date | None
    creada_por_id: UUID


@dataclass(frozen=True, slots=True)
class Prestamo:
    id: UUID
    conjunto_id: UUID
    parqueadero_id: UUID
    unidad_id: UUID
    creada_por_id: UUID
    desde: datetime
    hasta: datetime
    estado: EstadoPrestamo

    def vigente(self, ahora: datetime) -> bool:
        return self.estado == EstadoPrestamo.ACTIVA and self.desde <= ahora < self.hasta


@dataclass(frozen=True, slots=True)
class Ocupacion:
    id: UUID
    conjunto_id: UUID
    parqueadero_id: UUID
    tipo: TipoOcupacion
    unidad_id: UUID
    unidad_etiqueta: str
    registro_acceso_id: UUID | None
    vehiculo_id: UUID | None
    placa: str | None
    tipo_vehiculo: TipoVehiculo
    inicio: datetime
    fin_previsto: datetime | None
    fin: datetime | None
    alerta_excedido_en: datetime | None

    def excedida(self, ahora: datetime) -> bool:
        return self.fin is None and self.fin_previsto is not None and ahora > self.fin_previsto


@dataclass(frozen=True, slots=True)
class NuevaOcupacion:
    conjunto_id: UUID
    parqueadero_id: UUID
    tipo: TipoOcupacion
    unidad_id: UUID
    registro_acceso_id: UUID | None
    vehiculo_id: UUID | None
    placa: str
    tipo_vehiculo: TipoVehiculo
    inicio: datetime
    fin_previsto: datetime | None
    registrada_por_id: UUID


@dataclass(frozen=True, slots=True)
class AvisoLlegada:
    id: UUID
    conjunto_id: UUID
    parqueadero_id: UUID
    unidad_id: UUID
    unidad_etiqueta: str
    creado_por_id: UUID
    hora_estimada: datetime
    vence_en: datetime
    estado: EstadoAvisoLlegada
    celda_ocupada: bool
    creado_en: datetime

    def vigente(self, ahora: datetime) -> bool:
        return (
            self.estado in {EstadoAvisoLlegada.ACTIVO, EstadoAvisoLlegada.CELDA_LIBERADA}
            and ahora < self.vence_en
        )


@dataclass(frozen=True, slots=True)
class Sorteo:
    id: UUID
    conjunto_id: UUID
    realizado_por_id: UUID
    fecha: datetime
    vigencia_hasta: date
    algoritmo: str
    semilla: str
    participantes: tuple[UUID, ...]
    celdas: tuple[UUID, ...]
    resultado: tuple[tuple[UUID, UUID], ...]
    # Anulación explícita (con motivo): libera las celdas para un nuevo sorteo.
    anulado_en: datetime | None = None
    anulado_por_id: UUID | None = None
    motivo_anulacion: str | None = None
    # Sorteo por vehículo: los participantes y el resultado son vehículos; aquí su unidad y su
    # tipo, y el tipo de cada celda, tal como entraron al algoritmo. None en los de vivienda.
    vehiculos: tuple["VehiculoSorteo", ...] | None = None
    tipos_celdas: tuple[TipoVehiculo, ...] | None = None

    @property
    def por_vehiculo(self) -> bool:
        return self.vehiculos is not None


@dataclass(frozen=True, slots=True)
class VehiculoSorteo:
    """Vehículo que entra al sorteo, con la unidad que lo inscribió y su tipo."""

    vehiculo_id: UUID
    unidad_id: UUID
    tipo: TipoVehiculo


@dataclass(frozen=True, slots=True)
class NuevoCompromisoSorteo:
    conjunto_id: UUID
    publicado_por_id: UUID
    publicado_en: datetime
    vigencia_hasta: date
    hash: str
    semilla: str
    participantes: tuple[UUID, ...]
    celdas: tuple[UUID, ...]
    lista_canonica: str
    algoritmo: str
    vehiculos: tuple[VehiculoSorteo, ...]
    tipos_celdas: tuple[TipoVehiculo, ...]


@dataclass(frozen=True, slots=True)
class CompromisoSorteo:
    """Compromiso previo de un sorteo de celdas: el hash se publica antes de sortear y la
    semilla se revela al ejecutarlo (o al anularlo)."""

    id: UUID
    conjunto_id: UUID
    publicado_por_id: UUID
    publicado_en: datetime
    vigencia_hasta: date
    hash: str
    semilla: str
    participantes: tuple[UUID, ...]
    celdas: tuple[UUID, ...]
    lista_canonica: str
    estado: EstadoCompromisoSorteo
    sorteo_id: UUID | None
    ejecutado_en: datetime | None
    anulado_en: datetime | None
    anulado_por_id: UUID | None
    motivo_anulacion: str | None
    algoritmo: str = "python-random-mt19937-shuffle-v1"
    vehiculos: tuple[VehiculoSorteo, ...] | None = None
    tipos_celdas: tuple[TipoVehiculo, ...] | None = None

    @property
    def por_vehiculo(self) -> bool:
        return self.vehiculos is not None

    @property
    def semilla_revelada(self) -> str | None:
        """Mientras el compromiso está publicado la semilla es secreta."""
        return None if self.estado == EstadoCompromisoSorteo.PUBLICADO else self.semilla


@dataclass(frozen=True, slots=True)
class PagoDuplicado:
    """Pago de parqueadero que llegó cuando ya no saldaba nada: espera el cierre manual."""

    id: UUID
    conjunto_id: UUID
    pago_id: UUID
    cobro_id: UUID
    cobro_consecutivo: str
    unidad_id: UUID
    unidad_etiqueta: str
    metodo: MetodoPago
    referencia: str
    wompi_transaccion_id: str | None
    monto: int
    causa: CausaPagoDuplicado
    detectado_en: datetime
    estado: EstadoPagoDuplicado
    resolucion: ResolucionPagoDuplicado | None
    motivo: str | None
    fecha_resolucion: date | None
    cerrado_por_id: UUID | None
    cerrado_por_nombre: str | None
    cerrado_en: datetime | None


@dataclass(frozen=True, slots=True)
class CierrePagoDuplicado:
    resolucion: ResolucionPagoDuplicado
    motivo: str
    fecha_resolucion: date
    cerrado_por_id: UUID
    cerrado_en: datetime


# -- estado de la celda ---------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class SituacionCelda:
    """Todo lo que define el estado de una celda en un instante."""

    celda: Parqueadero
    asignacion: Asignacion | None
    ocupacion: Ocupacion | None
    prestamo: Prestamo | None
    aviso: AvisoLlegada | None
    # Franjas (inicio, fin) de las reservas vivas de externos que aún no terminan (6.31).
    reservas_externas: tuple[tuple[datetime, datetime], ...] = ()

    def reservada_a_externo(self, ahora: datetime) -> bool:
        return any(desde <= ahora < hasta for desde, hasta in self.reservas_externas)

    def proxima_reserva_externa(self, ahora: datetime) -> datetime | None:
        proximas = [desde for desde, _ in self.reservas_externas if desde > ahora]
        return min(proximas) if proximas else None


def disponible_para_visitantes(
    situacion: SituacionCelda, configuracion: ConfiguracionParqueaderos, ahora: datetime
) -> bool:
    """Si la celda vacía puede recibir visitantes (sin mirar ocupación ni avisos)."""
    celda = situacion.celda
    if celda.categoria in {CategoriaParqueadero.VISITANTE, CategoriaParqueadero.MOVILIDAD_REDUCIDA}:
        return True
    prestamo = situacion.prestamo
    if prestamo is not None and prestamo.vigente(ahora):
        return True
    # Las comunales (asignadas o no) se prestan solo si el reglamento lo permite.
    return celda.categoria == CategoriaParqueadero.COMUNAL and configuracion.permite_prestamo


def _estado_ocupada(
    situacion: SituacionCelda, ocupacion: Ocupacion, ahora: datetime
) -> EstadoCelda:
    if ocupacion.tipo == TipoOcupacion.RESIDENTE:
        return EstadoCelda.OCUPADA_RESIDENTE
    if ocupacion.excedida(ahora):
        return EstadoCelda.TIEMPO_EXCEDIDO
    if situacion.asignacion is not None:
        return EstadoCelda.PRESTADA
    return EstadoCelda.OCUPADA_VISITANTE


def estado_celda(
    situacion: SituacionCelda, configuracion: ConfiguracionParqueaderos, ahora: datetime
) -> EstadoCelda:
    if situacion.celda.fuera_de_servicio:
        return EstadoCelda.FUERA_DE_SERVICIO
    ocupacion = situacion.ocupacion
    if ocupacion is not None and ocupacion.fin is None:
        return _estado_ocupada(situacion, ocupacion, ahora)
    if situacion.aviso is not None and situacion.aviso.vigente(ahora):
        return EstadoCelda.RESIDENTE_EN_CAMINO
    if situacion.reservada_a_externo(ahora):
        return EstadoCelda.RESERVADA
    if disponible_para_visitantes(situacion, configuracion, ahora):
        return EstadoCelda.LIBRE
    return EstadoCelda.RESERVADA


def prioridad_para_visitante(
    situacion: SituacionCelda, movilidad_reducida: bool, ahora: datetime
) -> int | None:
    """Orden de sugerencia de una celda LIBRE para un visitante (menor primero).

    Primero las de visitantes; después las privadas ofrecidas y al final las comunales.
    Las de movilidad reducida solo se sugieren (y de primeras) si se piden.
    """
    categoria = situacion.celda.categoria
    if categoria == CategoriaParqueadero.MOVILIDAD_REDUCIDA:
        return 0 if movilidad_reducida else None
    if categoria == CategoriaParqueadero.VISITANTE:
        return 1
    prestamo = situacion.prestamo
    if prestamo is not None and prestamo.vigente(ahora):
        return 2
    return 3


# -- cobro ----------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Liquidacion:
    minutos_totales: int
    minutos_gratis: int
    minutos_cobrados: int
    valor: int


_MINUTOS_DIA = 24 * 60


def _pesos(valor: Decimal) -> int:
    return int(valor.quantize(Decimal(1), rounding=ROUND_HALF_UP))


def liquidar(
    entrada: datetime,
    salida: datetime,
    tarifa: DatosTarifa,
    modo: ModoInicioCobro,
    unidad: UnidadCobro,
    minutos_fraccion: int | None,
) -> Liquidacion:
    """Valor del parqueadero de un visitante (README, sección 6.11).

    Los minutos se cuentan completos (los segundos sobrantes no se cobran). Si el
    tiempo no supera los minutos gratis, el valor es cero. El tope diario se aplica por
    cada día o fracción de día de permanencia.
    """
    if salida < entrada:
        raise ValueError("La salida no puede ser anterior a la entrada")
    totales = int((salida - entrada).total_seconds() // 60)
    gratis = tarifa.minutos_gratis
    if not tarifa.activa or totales <= gratis:
        return Liquidacion(totales, gratis, 0, 0)
    cobrables = totales - gratis if modo == ModoInicioCobro.DESDE_FIN_TIEMPO_GRATIS else totales
    if unidad == UnidadCobro.HORA_O_FRACCION:
        bloque = 60
    elif unidad == UnidadCobro.FRACCION_MINUTOS:
        if minutos_fraccion is None or minutos_fraccion <= 0:
            raise ValueError("Falta el tamaño de la fracción")
        bloque = minutos_fraccion
    else:
        bloque = 1
    cobrados = math.ceil(cobrables / bloque) * bloque
    valor = _pesos(Decimal(tarifa.valor_hora) * cobrados / 60)
    if tarifa.tope_diario is not None:
        dias = math.ceil(totales / _MINUTOS_DIA)
        valor = min(valor, tarifa.tope_diario * dias)
    return Liquidacion(totales, gratis, cobrados, valor)


@dataclass(frozen=True, slots=True)
class Cobro:
    id: UUID
    conjunto_id: UUID
    anio: int
    numero: int
    ocupacion_id: UUID
    parqueadero_codigo: str
    unidad_visitada_id: UUID
    unidad_etiqueta: str
    placa: str | None
    tipo_vehiculo: TipoVehiculo
    entrada: datetime
    salida: datetime
    liquidacion: Liquidacion
    tarifa_id: UUID
    valor_final: int
    estado: EstadoCobro
    motivo_exoneracion: str | None
    resuelto_en: datetime | None
    token_comprobante: UUID
    liquidado_por_id: UUID
    en_salida: bool
    creado_en: datetime
    # Cobro complementario: cobra el tiempo que siguió después de un cobro ya saldado por el
    # anfitrión (el original). ``None`` en un cobro original.
    complementa_cobro_id: UUID | None = None

    @property
    def consecutivo(self) -> str:
        return f"{self.anio}-{self.numero:06d}"


@dataclass(frozen=True, slots=True)
class NuevoCobro:
    conjunto_id: UUID
    # Año del consecutivo (en la zona horaria del conjunto).
    anio: int
    ocupacion_id: UUID
    unidad_visitada_id: UUID
    placa: str
    tipo_vehiculo: TipoVehiculo
    entrada: datetime
    salida: datetime
    liquidacion: Liquidacion
    tarifa_id: UUID
    modo_inicio_cobro: ModoInicioCobro
    unidad_cobro: UnidadCobro
    minutos_fraccion: int | None
    liquidado_por_id: UUID
    en_salida: bool
    creado_en: datetime
    complementa_cobro_id: UUID | None = None


@dataclass(frozen=True, slots=True)
class Pago:
    id: UUID
    conjunto_id: UUID
    cobro_id: UUID
    metodo: MetodoPago
    monto: int
    referencia: str
    wompi_transaccion_id: str | None
    wompi_modo: ModoWompi | None
    referencia_transferencia: str | None
    estado: EstadoPago
    recibido_por_id: UUID | None
    pagado_por_id: UUID | None
    turno_caja_id: UUID | None
    creado_en: datetime
    actualizado_en: datetime
    # Llave Bre-B: movimiento del extracto con el que el ADMIN concilió el pago.
    movimiento_bancario_id: UUID | None = None
    conciliado_en: datetime | None = None


@dataclass(frozen=True, slots=True)
class NuevoPago:
    conjunto_id: UUID
    cobro_id: UUID
    metodo: MetodoPago
    monto: int
    referencia: str
    wompi_modo: ModoWompi | None
    referencia_transferencia: str | None
    estado: EstadoPago
    recibido_por_id: UUID | None
    pagado_por_id: UUID | None
    turno_caja_id: UUID | None
    creado_en: datetime


@dataclass(frozen=True, slots=True)
class TurnoCaja:
    id: UUID
    conjunto_id: UUID
    guarda_id: UUID
    guarda_nombre: str
    apertura: datetime
    cierre: datetime | None
    efectivo_esperado: int | None
    efectivo_entregado: int | None
    diferencia: int | None
    observaciones: str | None
    recibido_por_id: UUID | None
    recibido_por_nombre: str | None
    recibido_en: datetime | None


# -- sorteo ---------------------------------------------------------------------------

ALGORITMO_SORTEO = "python-random-mt19937-shuffle-v1"


def sortear(
    semilla: str, participantes: Sequence[UUID], celdas: Sequence[UUID]
) -> list[tuple[UUID, UUID]]:
    """Asigna celdas a participantes al azar, de forma reproducible con la semilla.

    Los participantes se ordenan por su identificador y las celdas llegan ya ordenadas
    por código; se baraja la lista de participantes con un generador sembrado y se
    reparte en orden. Si hay más participantes que celdas, los últimos quedan sin celda.
    """
    ordenados = sorted(participantes, key=str)
    generador = random.Random(semilla)  # noqa: S311 (el azar debe ser reproducible, no secreto)
    generador.shuffle(ordenados)
    return list(zip(ordenados, celdas, strict=False))


ALGORITMO_SORTEO_VEHICULOS = "python-random-mt19937-shuffle-por-tipo-v1"


def sortear_por_tipo(
    semilla: str,
    vehiculos: Sequence[VehiculoSorteo],
    celdas: Sequence[UUID],
    tipos_celdas: Sequence[TipoVehiculo],
) -> list[tuple[UUID, UUID]]:
    """Asigna cada celda a un vehículo de su mismo tipo, al azar y de forma reproducible.

    Los vehículos se ordenan por su identificador y se barajan con un generador sembrado; las
    celdas llegan ordenadas por código. Cada celda, en ese orden, se queda con el primer vehículo
    de la baraja de su mismo tipo que aún no tiene celda. Si sobran vehículos de un tipo, los
    últimos de la baraja quedan sin celda; si sobran celdas, quedan libres.
    """
    if len(celdas) != len(tipos_celdas):
        raise ValueError("Cada celda necesita su tipo de vehículo")
    tipos = {v.vehiculo_id: v.tipo for v in vehiculos}
    baraja = sorted(tipos, key=str)
    generador = random.Random(semilla)  # noqa: S311 (el azar debe ser reproducible, no secreto)
    generador.shuffle(baraja)
    resultado: list[tuple[UUID, UUID]] = []
    for celda, tipo in zip(celdas, tipos_celdas, strict=True):
        for posicion, vehiculo in enumerate(baraja):
            if tipos[vehiculo] == tipo:
                resultado.append((vehiculo, celda))
                del baraja[posicion]
                break
    return resultado


def fin_previsto_visitante(
    inicio: datetime,
    horas_max: int,
    fin_autorizacion: datetime | None,
    fin_prestamo: datetime | None,
    reserva_externa: datetime | None = None,
) -> datetime:
    """Hora límite del visitante: el menor entre el máximo, la autorización, el préstamo y el
    inicio de la próxima reserva de un externo en la celda."""
    limites = [inicio + timedelta(hours=horas_max)]
    limites.extend(
        f for f in (fin_autorizacion, fin_prestamo, reserva_externa) if f is not None and f > inicio
    )
    return min(limites)
