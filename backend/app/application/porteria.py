"""Portería: buscador de unidades, ficha de la unidad, correspondencia y minuta digital.

La correspondencia avisa al hogar tres veces: cuando llega, cuando se entrega (con el nombre de
quien la recibió) y, si sigue en portería, cada tantos días como configure el conjunto.
"""

import logging
import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from app.application.archivos import PDF_O_IMAGEN, guardar_archivo, url_de
from app.application.notificaciones import ServicioNotificaciones
from app.application.visitas import residentes_que_habitan
from app.core.errores import AccesoDenegado, Conflicto, DatosInvalidos, NoEncontrado
from app.domain.entidades import ContextoConjunto, Unidad, Vehiculo
from app.domain.enums import (
    CategoriaMinuta,
    EstadoCorrespondencia,
    EstadoTrasteo,
    EstadoVisita,
    Rol,
    TipoCorrespondencia,
    TipoResidente,
)
from app.domain.porteria import (
    AVISO_CORRESPONDENCIA,
    AVISO_CORRESPONDENCIA_ENTREGADA,
    AVISO_CORRESPONDENCIA_PENDIENTE,
    TOLERANCIA_LLEGADA_ANTICIPADA,
    AutorizacionVisita,
    Correspondencia,
    CorrespondenciaPorRecordar,
    EntradaMinuta,
    FiltroMinuta,
    Trasteo,
)
from app.domain.puertos import (
    AlmacenArchivos,
    AvisoInmediato,
    LimpiadorImagenes,
    Reloj,
    UnidadDeTrabajo,
)

_log = logging.getLogger("tucasa.porteria")

_MAX_RESULTADOS = 20
_MIN_BUSQUEDA = 1
_MAX_TEXTO = 2000

_NOMBRE_CORRESPONDENCIA = {
    TipoCorrespondencia.PAQUETE: "un paquete",
    TipoCorrespondencia.SOBRE: "un sobre",
    TipoCorrespondencia.DOMICILIO: "un domicilio",
    TipoCorrespondencia.RECIBO_PUBLICO: "un recibo de servicios",
}


def _exigir(contexto: ContextoConjunto, *roles: Rol) -> None:
    if not contexto.tiene_rol(*roles):
        raise AccesoDenegado("ROL_INSUFICIENTE", "No tienes permiso para esta acción")


def _texto(valor: str | None, maximo: int = _MAX_TEXTO) -> str | None:
    if valor is None or not valor.strip():
        return None
    limpio = valor.strip()
    if len(limpio) > maximo:
        raise DatosInvalidos("TEXTO_MUY_LARGO", f"El texto admite máximo {maximo} caracteres")
    return limpio


def _normalizar(texto: str) -> str:
    return re.sub(r"[\s\-]", "", texto).upper()


# -- buscador y ficha --------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ResultadoBusqueda:
    unidad: Unidad
    # Placas que coincidieron con la búsqueda.
    placas: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class ResidenteVisible:
    """Lo único que la portería ve de un residente: nombre y tipo, nunca su teléfono."""

    nombre: str
    tipo: TipoResidente | None


@dataclass(frozen=True, slots=True)
class FichaUnidad:
    unidad: Unidad
    residentes: tuple[ResidenteVisible, ...]
    vehiculos: tuple[Vehiculo, ...]
    visitas: tuple[AutorizacionVisita, ...]
    correspondencia: tuple[Correspondencia, ...]
    trasteos: tuple[Trasteo, ...]


def _etiqueta(unidad: Unidad) -> str:
    return _normalizar(f"{unidad.torre_bloque}{unidad.numero}")


async def buscar(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, consulta: str
) -> Sequence[ResultadoBusqueda]:
    """Buscador instantáneo por torre y apartamento (``T1 101``, ``101``) o por placa."""
    _exigir(contexto, Rol.GUARD, Rol.ADMIN)
    texto = _normalizar(consulta)
    if len(texto) < _MIN_BUSQUEDA:
        return []
    unidades = [u for u in await uow.unidades.listar(contexto.conjunto_id) if u.activa]
    por_id = {u.id: u for u in unidades}
    placas: dict[UUID, list[str]] = {}
    for vehiculo in await uow.vehiculos.listar(contexto.conjunto_id):
        if texto in vehiculo.placa and vehiculo.unidad_id in por_id:
            placas.setdefault(vehiculo.unidad_id, []).append(vehiculo.placa)
    coincidencias = [
        u
        for u in unidades
        if u.id in placas or texto in _etiqueta(u) or _normalizar(u.numero).startswith(texto)
    ]
    # Primero las coincidencias exactas del número, luego el resto en orden de torre y número.
    coincidencias.sort(key=lambda u: (_normalizar(u.numero) != texto, u.torre_bloque, u.numero))
    return [
        ResultadoBusqueda(unidad=u, placas=tuple(placas.get(u.id, ())))
        for u in coincidencias[:_MAX_RESULTADOS]
    ]


async def ficha_unidad(
    uow: UnidadDeTrabajo, reloj: Reloj, contexto: ContextoConjunto, unidad_id: UUID
) -> FichaUnidad:
    _exigir(contexto, Rol.GUARD, Rol.ADMIN)
    unidad = await uow.unidades.por_id(contexto.conjunto_id, unidad_id)
    if unidad is None or not unidad.activa:
        raise NoEncontrado("UNIDAD_NO_ENCONTRADA", "La unidad no existe")
    miembros = await uow.membresias.buscar(
        contexto.conjunto_id, rol=Rol.RESIDENT, unidad_id=unidad_id
    )
    ahora = reloj.ahora()
    unidades = frozenset({unidad_id})
    return FichaUnidad(
        unidad=unidad,
        residentes=tuple(
            ResidenteVisible(m.usuario.nombre_completo, m.membresia.tipo_residente)
            for m in miembros
            if m.membresia.reside_en_unidad
        ),
        vehiculos=tuple(await uow.vehiculos.listar(contexto.conjunto_id, unidad_id)),
        visitas=tuple(
            await uow.visitas.de_unidades(
                contexto.conjunto_id,
                unidades,
                desde=ahora,
                # Incluye las que empiezan pronto: el visitante puede llegar un poco antes.
                hasta=ahora + TOLERANCIA_LLEGADA_ANTICIPADA,
                estados=frozenset({EstadoVisita.PENDIENTE, EstadoVisita.ESPERANDO_RESIDENTE}),
            )
        ),
        correspondencia=tuple(
            await uow.correspondencia.listar(
                contexto.conjunto_id, unidades, EstadoCorrespondencia.EN_PORTERIA
            )
        ),
        trasteos=tuple(
            await uow.trasteos.listar(
                contexto.conjunto_id,
                unidades,
                fecha=None,
                estados=frozenset(
                    {EstadoTrasteo.APROBADO, EstadoTrasteo.EN_CURSO, EstadoTrasteo.SOLICITADO}
                ),
            )
        ),
    )


# -- correspondencia ---------------------------------------------------------------------


async def registrar_correspondencia(
    uow: UnidadDeTrabajo,
    reloj: Reloj,
    almacen: AlmacenArchivos,
    limpiador: LimpiadorImagenes,
    notificaciones: ServicioNotificaciones,
    contexto: ContextoConjunto,
    unidad_id: UUID,
    tipo: TipoCorrespondencia,
    remitente: str | None,
    foto: tuple[str, bytes] | None,
    max_bytes: int,
) -> Correspondencia:
    _exigir(contexto, Rol.GUARD)
    unidad = await uow.unidades.por_id(contexto.conjunto_id, unidad_id)
    if unidad is None or not unidad.activa:
        raise NoEncontrado("UNIDAD_NO_ENCONTRADA", "La unidad no existe")
    archivo_id = None
    if foto is not None:
        nombre, contenido = foto
        archivo = await guardar_archivo(
            uow,
            almacen,
            contexto.conjunto_id,
            contexto.usuario.id,
            "correspondencia",
            nombre,
            contenido,
            PDF_O_IMAGEN,
            max_bytes,
            limpiador=limpiador,
        )
        archivo_id = archivo.id
    registro = await uow.correspondencia.crear(
        contexto.conjunto_id,
        unidad_id,
        contexto.usuario.id,
        tipo,
        _texto(remitente, 200),
        archivo_id,
        reloj.ahora(),
    )
    que = _NOMBRE_CORRESPONDENCIA[tipo]
    await notificaciones.notificar(
        uow,
        contexto.conjunto_id,
        await residentes_que_habitan(uow, contexto.conjunto_id, unidad_id),
        AvisoInmediato(
            tipo=AVISO_CORRESPONDENCIA,
            titulo=f"Llegó {que} a portería",
            cuerpo=f"Para {registro.unidad_etiqueta}"
            + (f", de {registro.remitente}" if registro.remitente else "")
            + ". Recógelo en portería.",
            ruta="/correspondencia",
            etiqueta=f"correspondencia-{registro.id}",
        ),
    )
    return registro


async def correspondencia(
    uow: UnidadDeTrabajo,
    contexto: ContextoConjunto,
    estado: EstadoCorrespondencia | None,
) -> Sequence[Correspondencia]:
    if contexto.tiene_rol(Rol.GUARD, Rol.ADMIN):
        return await uow.correspondencia.listar(contexto.conjunto_id, None, estado)
    if not contexto.unidad_ids:
        raise AccesoDenegado("ROL_INSUFICIENTE", "No tienes permiso para esta acción")
    # La correspondencia es de quien vive en la unidad, no del propietario no residente.
    habitadas = contexto.unidades_habitadas
    if not habitadas:
        raise AccesoDenegado(
            "NO_RESIDE_EN_UNIDAD", "Solo quien vive en la unidad ve su correspondencia"
        )
    # Desde que ve el historial de la unidad: el arrendatario nuevo no ve los remitentes del
    # ocupante anterior (Ley 1581).
    return await uow.correspondencia.listar(
        contexto.conjunto_id, habitadas, estado, contexto.historial_de(habitadas)
    )


async def entregar_correspondencia(
    uow: UnidadDeTrabajo,
    reloj: Reloj,
    notificaciones: ServicioNotificaciones,
    contexto: ContextoConjunto,
    correspondencia_id: UUID,
    recibido_por: str,
) -> Correspondencia:
    _exigir(contexto, Rol.GUARD)
    quien = _texto(recibido_por, 120)
    if quien is None:
        raise DatosInvalidos("RECIBIDO_POR_REQUERIDO", "Escribe el nombre de quien recibe")
    if not await uow.correspondencia.entregar(
        contexto.conjunto_id, correspondencia_id, contexto.usuario.id, quien, reloj.ahora()
    ):
        if await uow.correspondencia.por_id(contexto.conjunto_id, correspondencia_id) is None:
            raise NoEncontrado("CORRESPONDENCIA_NO_ENCONTRADA", "El registro no existe")
        raise Conflicto("YA_ENTREGADA", "La correspondencia ya fue entregada")
    entregada = await uow.correspondencia.por_id(contexto.conjunto_id, correspondencia_id)
    if entregada is None:
        raise NoEncontrado("CORRESPONDENCIA_NO_ENCONTRADA", "El registro no existe")
    # Quien vive en la unidad se entera de quién recogió lo suyo: si no fue nadie del hogar,
    # puede reclamar enseguida en portería.
    que = _NOMBRE_CORRESPONDENCIA[entregada.tipo]
    await notificaciones.notificar(
        uow,
        contexto.conjunto_id,
        await residentes_que_habitan(uow, contexto.conjunto_id, entregada.unidad_id),
        AvisoInmediato(
            tipo=AVISO_CORRESPONDENCIA_ENTREGADA,
            titulo=f"Portería entregó {que}",
            cuerpo=f"Lo recibió {quien}"
            + (f" ({entregada.remitente})" if entregada.remitente else "")
            + ". Si no lo reconoces, avisa en portería.",
            ruta="/correspondencia",
            etiqueta=f"correspondencia-{entregada.id}",
        ),
    )
    return entregada


async def recordar_correspondencia(
    uow: UnidadDeTrabajo, notificaciones: ServicioNotificaciones, ahora: datetime
) -> int:
    """Recuerda a cada unidad lo que lleva en portería más días de los configurados.

    Basta un envío vencido para recordar a la unidad todo lo que tiene en portería, y todo
    queda marcado como recordado. Se vuelve a recordar cada vez que pasa ese mismo número de
    días sin recogerlo. Cada unidad va en su propio punto de guardado.
    """
    recordadas = 0
    for pendiente in await uow.correspondencia.por_recordar(ahora):
        try:
            async with uow.punto_de_guardado():
                await _recordar_unidad(uow, notificaciones, pendiente, ahora)
        except Exception:
            _log.exception(
                "No se pudo recordar la correspondencia de la unidad %s", pendiente.unidad_id
            )
            continue
        recordadas += 1
    return recordadas


async def _recordar_unidad(
    uow: UnidadDeTrabajo,
    notificaciones: ServicioNotificaciones,
    pendiente: CorrespondenciaPorRecordar,
    ahora: datetime,
) -> None:
    cantidad = len(pendiente.ids)
    dias = max((ahora - pendiente.desde).days, 1)
    await uow.correspondencia.marcar_recordadas(pendiente.ids, ahora)
    await notificaciones.notificar(
        uow,
        pendiente.conjunto_id,
        await residentes_que_habitan(uow, pendiente.conjunto_id, pendiente.unidad_id),
        AvisoInmediato(
            tipo=AVISO_CORRESPONDENCIA_PENDIENTE,
            titulo=(
                "Tienes correspondencia en portería"
                if cantidad == 1
                else f"Tienes {cantidad} envíos en portería"
            ),
            cuerpo=f"Para {pendiente.unidad_etiqueta}, "
            + ("desde hace 1 día" if dias == 1 else f"desde hace {dias} días")
            + ". Recógela cuando puedas.",
            ruta="/correspondencia",
            etiqueta=f"correspondencia-pendiente-{pendiente.unidad_id}",
        ),
    )


async def foto_correspondencia(
    uow: UnidadDeTrabajo,
    almacen: AlmacenArchivos,
    contexto: ContextoConjunto,
    correspondencia_id: UUID,
) -> str:
    registro = await uow.correspondencia.por_id(contexto.conjunto_id, correspondencia_id)
    if registro is None or not (
        contexto.tiene_rol(Rol.GUARD, Rol.ADMIN)
        or (
            contexto.habita(registro.unidad_id)
            and contexto.ve_historial(registro.unidad_id, registro.fecha_recepcion)
        )
    ):
        raise NoEncontrado("CORRESPONDENCIA_NO_ENCONTRADA", "El registro no existe")
    return await url_de(almacen, registro.foto)


# -- minuta ------------------------------------------------------------------------------


async def anotar_minuta(
    uow: UnidadDeTrabajo,
    reloj: Reloj,
    almacen: AlmacenArchivos,
    limpiador: LimpiadorImagenes,
    contexto: ContextoConjunto,
    categoria: CategoriaMinuta,
    descripcion: str,
    foto: tuple[str, bytes] | None,
    max_bytes: int,
) -> EntradaMinuta:
    _exigir(contexto, Rol.GUARD)
    texto = _texto(descripcion)
    if texto is None:
        raise DatosInvalidos("DESCRIPCION_REQUERIDA", "Describe la novedad")
    archivo_id = None
    if foto is not None:
        nombre, contenido = foto
        archivo = await guardar_archivo(
            uow,
            almacen,
            contexto.conjunto_id,
            contexto.usuario.id,
            "minuta",
            nombre,
            contenido,
            PDF_O_IMAGEN,
            max_bytes,
            limpiador=limpiador,
        )
        archivo_id = archivo.id
    return await uow.minuta.crear(
        contexto.conjunto_id, contexto.usuario.id, categoria, texto, archivo_id, reloj.ahora()
    )


async def minuta(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, filtro: FiltroMinuta
) -> Sequence[EntradaMinuta]:
    _exigir(contexto, Rol.GUARD, Rol.ADMIN)
    if filtro.desde and filtro.hasta and filtro.hasta < filtro.desde:
        raise DatosInvalidos("RANGO_INVALIDO", "La fecha final debe ser posterior a la inicial")
    return await uow.minuta.listar(contexto.conjunto_id, filtro)


async def foto_minuta(
    uow: UnidadDeTrabajo, almacen: AlmacenArchivos, contexto: ContextoConjunto, entrada_id: UUID
) -> str:
    _exigir(contexto, Rol.GUARD, Rol.ADMIN)
    entrada = await uow.minuta.por_id(contexto.conjunto_id, entrada_id)
    if entrada is None:
        raise NoEncontrado("ENTRADA_NO_ENCONTRADA", "La entrada no existe")
    return await url_de(almacen, entrada.foto)
