"""Residentes y guardas: invitaciones, hogares, arriendos y su terminación.

- El ADMIN invita propietarios, arrendatarios, familiares y guardas.
- El propietario de una unidad invita y termina el arriendo de su unidad y, si reside,
  invita a los familiares de su hogar.
- El arrendatario invita a los familiares de su hogar.
- Cuando un residente hace un cambio, la administración recibe un aviso por correo.
- Terminar un arriendo (o la residencia del titular) termina también a su hogar.
- Un copropietario puede retirar a otro, salvo que quien retira no viva en la unidad y el otro
  sí: sacar de su casa a quien la habita queda en manos de la administración (con soporte).
- El arriendo no empieza más de ``DIAS_MAX_INICIO_RETROACTIVO`` días antes de hoy ni dura más
  de ``ANIOS_MAX_ARRIENDO`` años: su inicio fija desde cuándo el arrendatario ve el historial
  de la unidad (``Membresia.historial_desde``), y un inicio inventado le mostraría lo que
  radicaron o reservaron los ocupantes anteriores (Ley 1581: finalidad y circulación
  restringida).
- El propietario o la administración prorrogan (o acortan) un arriendo activo cambiando su
  fecha de fin (``cambiar_fin_arriendo``): nunca a antes de hoy ni a más de
  ``ANIOS_MAX_ARRIENDO`` años desde su inicio; los familiares del hogar la siguen.
- ``DIAS_AVISO_FIN_ARRIENDO`` días antes del fin, el arrendatario, los propietarios de la unidad
  y la administración reciben un aviso, una sola vez por cada fecha de fin
  (``avisar_arriendos_por_vencer``).
- Registrar un arriendo vigente pasa a no residentes a los propietarios que residían en la
  unidad (``residencia.aplicar_arriendo``).
"""

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from uuid import UUID

from app.application.avisos import Avisos
from app.application.configuracion.motor import MotorConfiguracion
from app.application.cuentas import registrar_cuenta
from app.application.efectos import efectos_diferidos
from app.application.residencia import aplicar_arriendo
from app.application.terminacion import dar_de_baja_residente
from app.application.unidades import exigir_ficha_de_unidad
from app.core.errores import AccesoDenegado, Conflicto, DatosInvalidos, NoEncontrado
from app.domain.entidades import (
    ContextoConjunto,
    EventoAuditoria,
    Membresia,
    MiembroConjunto,
    NuevaMembresia,
    Unidad,
)
from app.domain.enums import Rol, TipoResidente
from app.domain.mensajeria import normalizar_correo
from app.domain.puertos import EstadoCuenta, ProveedorIdentidad, UnidadDeTrabajo

_log = logging.getLogger(__name__)

DIAS_MAX_INICIO_RETROACTIVO = 60
ANIOS_MAX_ARRIENDO = 10
# Cuántos días antes del fin del arriendo se avisa al arrendatario, al propietario y a la
# administración.
DIAS_AVISO_FIN_ARRIENDO = 15


@dataclass(frozen=True, slots=True)
class Invitacion:
    email: str
    nombre_completo: str
    tipo: TipoResidente
    reside_en_unidad: bool = True
    fecha_inicio: date | None = None
    fecha_fin: date | None = None
    hogar_de_id: UUID | None = None


def _es_titular_de_hogar(m: Membresia) -> bool:
    """Puede tener hogar: el propietario que reside o el arrendatario."""
    return m.activo and (
        m.tipo_residente == TipoResidente.ARRENDATARIO
        or (m.tipo_residente == TipoResidente.PROPIETARIO and m.reside_en_unidad)
    )


def _sumar_anios(fecha: date, anios: int) -> date:
    """La misma fecha ``anios`` después (el 29 de febrero pasa al 28 si el año no es bisiesto)."""
    try:
        return fecha.replace(year=fecha.year + anios)
    except ValueError:
        return fecha.replace(year=fecha.year + anios, day=28)


def _validar_periodo_arriendo(fecha_inicio: date | None, fecha_fin: date, hoy: date) -> None:
    inicio = fecha_inicio or hoy
    limite = hoy - timedelta(days=DIAS_MAX_INICIO_RETROACTIVO)
    if inicio < limite:
        raise DatosInvalidos(
            "FECHA_INICIO_MUY_ANTIGUA",
            f"El arriendo puede empezar como máximo {DIAS_MAX_INICIO_RETROACTIVO} días antes de "
            f"hoy (desde el {limite:%d/%m/%Y}). El arrendatario ve el historial de la unidad "
            "desde esa fecha.",
        )
    if fecha_fin > _sumar_anios(inicio, ANIOS_MAX_ARRIENDO):
        raise DatosInvalidos(
            "PERIODO_MUY_LARGO",
            f"El arriendo puede durar como máximo {ANIOS_MAX_ARRIENDO} años",
        )


def ve_datos_de_cuenta(contexto: ContextoConjunto, miembro: MiembroConjunto) -> bool:
    """Si quien consulta ve el correo y el estado de la cuenta de un ocupante.

    Solo la administración (gestiona las cuentas) y la propia persona. Los demás ocupantes de la
    unidad ven nombre, tipo y periodo: el correo del propietario no le concierne al
    arrendatario, ni el estado técnico de su cuenta (Ley 1581: circulación restringida).
    """
    return contexto.tiene_rol(Rol.ADMIN) or miembro.usuario.id == contexto.usuario.id


def _descripcion(m: MiembroConjunto, accion: str) -> str:
    return (
        f"{accion}: {m.usuario.nombre_completo} ({m.usuario.email}), "
        f"{str(m.membresia.tipo_residente).lower()} de la unidad {m.unidad_etiqueta}."
    )


async def _unidad_activa(uow: UnidadDeTrabajo, conjunto_id: UUID, unidad_id: UUID) -> Unidad:
    unidad = await uow.unidades.por_id(conjunto_id, unidad_id)
    if unidad is None:
        raise NoEncontrado("UNIDAD_NO_ENCONTRADA", "La unidad no existe")
    if not unidad.activa:
        raise Conflicto("UNIDAD_INACTIVA", "La unidad está dada de baja")
    return unidad


def _exigir_acceso_a_unidad(contexto: ContextoConjunto, unidad_id: UUID) -> None:
    if not contexto.tiene_rol(Rol.ADMIN) and not contexto.residencias(unidad_id):
        raise NoEncontrado("UNIDAD_NO_ENCONTRADA", "La unidad no existe")


async def _avisar_si_residente(
    uow: UnidadDeTrabajo, avisos: Avisos, contexto: ContextoConjunto, descripcion: str
) -> None:
    if contexto.tiene_rol(Rol.ADMIN):
        return
    conjunto = await uow.conjuntos.por_id(contexto.conjunto_id)
    if conjunto is not None:
        await avisos.cambio_de_ocupantes(uow, conjunto, descripcion)


async def _hogar(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, unidad_id: UUID, hogar_de_id: UUID | None
) -> Membresia:
    """Titular del hogar al que se suma un familiar."""
    if not contexto.tiene_rol(Rol.ADMIN):
        propios = [m for m in contexto.residencias(unidad_id) if _es_titular_de_hogar(m)]
        if hogar_de_id is not None:
            propios = [m for m in propios if m.id == hogar_de_id]
        if not propios:
            raise AccesoDenegado(
                "SIN_HOGAR",
                "Solo el propietario que reside o el arrendatario pueden invitar familiares",
            )
        return propios[0]
    if hogar_de_id is None:
        raise DatosInvalidos("HOGAR_REQUERIDO", "Indica el hogar al que pertenece el familiar")
    titular = await uow.membresias.por_id(contexto.conjunto_id, hogar_de_id)
    if titular is None or titular.unidad_id != unidad_id or not _es_titular_de_hogar(titular):
        raise DatosInvalidos(
            "HOGAR_INVALIDO", "El hogar debe ser de un propietario residente o del arrendatario"
        )
    return titular


async def invitar_residente(
    uow: UnidadDeTrabajo,
    identidad: ProveedorIdentidad,
    avisos: Avisos,
    contexto: ContextoConjunto,
    unidad_id: UUID,
    invitacion: Invitacion,
    hoy: date,
) -> MiembroConjunto:
    es_admin = contexto.tiene_rol(Rol.ADMIN)
    _exigir_acceso_a_unidad(contexto, unidad_id)
    await _unidad_activa(uow, contexto.conjunto_id, unidad_id)
    propias = contexto.residencias(unidad_id)
    es_propietario = any(m.tipo_residente == TipoResidente.PROPIETARIO for m in propias)
    reside = invitacion.reside_en_unidad
    fecha_inicio, fecha_fin, hogar_de_id = invitacion.fecha_inicio, invitacion.fecha_fin, None

    if invitacion.tipo == TipoResidente.PROPIETARIO:
        if not es_admin:
            raise AccesoDenegado("SOLO_ADMIN", "Solo la administración registra propietarios")
        if fecha_fin is not None and fecha_fin < (fecha_inicio or hoy):
            raise DatosInvalidos(
                "PERIODO_INVALIDO", "La fecha de fin no puede ser anterior a la de inicio"
            )
    elif invitacion.tipo == TipoResidente.ARRENDATARIO:
        if not es_admin and not es_propietario:
            raise AccesoDenegado(
                "SOLO_PROPIETARIO", "Solo el propietario o la administración registran el arriendo"
            )
        if fecha_fin is None:
            raise DatosInvalidos("FECHA_FIN_REQUERIDA", "Indica hasta cuándo va el arriendo")
        if fecha_fin < (fecha_inicio or hoy) or fecha_fin < hoy:
            raise DatosInvalidos("PERIODO_INVALIDO", "La fecha de fin del arriendo no es válida")
        _validar_periodo_arriendo(fecha_inicio, fecha_fin, hoy)
        if await uow.membresias.buscar(
            contexto.conjunto_id,
            unidad_id=unidad_id,
            tipo_residente=TipoResidente.ARRENDATARIO,
            incluir_fuera_de_vigencia=True,
        ):
            raise Conflicto("ARRIENDO_ACTIVO", "La unidad ya tiene un arriendo activo")
        reside = True
    else:
        titular = await _hogar(uow, contexto, unidad_id, invitacion.hogar_de_id)
        hogar_de_id, reside = titular.id, True
        fecha_fin = titular.fecha_fin
        if fecha_fin is not None and (fecha_inicio or hoy) > fecha_fin:
            raise DatosInvalidos(
                "PERIODO_INVALIDO",
                "El familiar no puede empezar después de que termine el periodo de su titular",
            )

    # Todo se valida antes de crear la cuenta, para no dejar cuentas sin membresía.
    existente = await uow.usuarios.por_email(invitacion.email)
    if existente is not None:
        registrados = await uow.membresias.buscar(
            contexto.conjunto_id, unidad_id=unidad_id, incluir_fuera_de_vigencia=True
        )
        if any(m.usuario.id == existente.id for m in registrados):
            raise Conflicto("MEMBRESIA_EXISTENTE", "La persona ya está registrada en esta unidad")
    async with efectos_diferidos() as efectos:
        usuario = await registrar_cuenta(
            uow, identidad, efectos, invitacion.email, invitacion.nombre_completo.strip()
        )
        return await _registrar_ocupante(
            uow,
            avisos,
            contexto,
            unidad_id,
            usuario.id,
            invitacion.tipo,
            reside,
            hogar_de_id,
            fecha_inicio,
            fecha_fin,
            hoy,
        )


async def _registrar_ocupante(
    uow: UnidadDeTrabajo,
    avisos: Avisos,
    contexto: ContextoConjunto,
    unidad_id: UUID,
    usuario_id: UUID,
    tipo: TipoResidente,
    reside: bool,
    hogar_de_id: UUID | None,
    fecha_inicio: date | None,
    fecha_fin: date | None,
    hoy: date,
) -> MiembroConjunto:
    membresia = await uow.membresias.crear(
        NuevaMembresia(
            usuario_id=usuario_id,
            conjunto_id=contexto.conjunto_id,
            rol=Rol.RESIDENT,
            invitado_por_id=contexto.usuario.id,
            unidad_id=unidad_id,
            tipo_residente=tipo,
            reside_en_unidad=reside,
            hogar_de_id=hogar_de_id,
            fecha_inicio=fecha_inicio,
            fecha_fin=fecha_fin,
        )
    )
    miembro = await uow.membresias.miembro(contexto.conjunto_id, membresia.id)
    if miembro is None:
        raise NoEncontrado("MEMBRESIA_NO_ENCONTRADA", "La membresía no existe")
    await uow.auditoria.registrar(
        EventoAuditoria(
            accion="INVITAR_RESIDENTE",
            entidad="membresia",
            entidad_id=str(membresia.id),
            usuario_id=contexto.usuario.id,
            conjunto_id=contexto.conjunto_id,
            datos={"tipo": str(tipo), "unidadId": str(unidad_id)},
        )
    )
    # Un arriendo que ya empezó saca de la residencia a los propietarios; si empieza después,
    # lo aplica la tarea periódica ese día.
    await aplicar_arriendo(uow, membresia, hoy, contexto.usuario.id)
    await _avisar_si_residente(uow, avisos, contexto, _descripcion(miembro, "Nuevo ocupante"))
    return miembro


async def invitar_guarda(
    uow: UnidadDeTrabajo,
    identidad: ProveedorIdentidad,
    contexto: ContextoConjunto,
    email: str,
    nombre_completo: str,
) -> MiembroConjunto:
    existente = await uow.usuarios.por_email(email)
    if existente is not None:
        if existente.id == contexto.usuario.id:
            raise Conflicto(
                "GUARDA_ES_ADMINISTRADOR",
                "No puedes invitarte a ti mismo como guarda: quien administra no puede "
                "controlar la portería",
            )
        activas = await uow.membresias.activas_en_conjunto(existente.id, contexto.conjunto_id)
        if any(m.rol == Rol.GUARD for m in activas):
            raise Conflicto("MEMBRESIA_EXISTENTE", "La persona ya es guarda de este conjunto")
        if any(m.rol == Rol.RESIDENT for m in activas):
            # Un ocupante como guarda aprobaría en portería las visitas de su propia unidad.
            raise Conflicto(
                "GUARDA_ES_RESIDENTE",
                "Esta persona vive o tiene una unidad en el conjunto; no puede ser guarda "
                "mientras sea ocupante",
            )
    nombre = nombre_completo.strip()
    async with efectos_diferidos() as efectos:
        usuario = await registrar_cuenta(uow, identidad, efectos, email, nombre)
        membresia = await uow.membresias.crear(
            NuevaMembresia(
                usuario_id=usuario.id,
                conjunto_id=contexto.conjunto_id,
                rol=Rol.GUARD,
                invitado_por_id=contexto.usuario.id,
            )
        )
        await uow.auditoria.registrar(
            EventoAuditoria(
                accion="INVITAR_GUARDA",
                entidad="membresia",
                entidad_id=str(membresia.id),
                usuario_id=contexto.usuario.id,
                conjunto_id=contexto.conjunto_id,
                datos={
                    "email": usuario.email,
                    "usuarioId": str(usuario.id),
                    "nombreIndicado": nombre,
                    # Una cuenta que ya existía conserva su nombre (es de la persona y se ve
                    # en sus otros conjuntos).
                    "cuentaExistente": existente is not None,
                },
            )
        )
        miembro = await uow.membresias.miembro(contexto.conjunto_id, membresia.id)
        if miembro is None:
            raise NoEncontrado("MEMBRESIA_NO_ENCONTRADA", "La membresía no existe")
    return miembro


async def ocupantes(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, unidad_id: UUID
) -> Sequence[MiembroConjunto]:
    # Los órganos de control la consultan en lectura; el correo y el estado de la cuenta siguen
    # siendo solo de la administración y de la propia persona (``ve_datos_de_cuenta``).
    exigir_ficha_de_unidad(contexto, unidad_id)
    # La gestión de ocupantes ve también los que empiezan después (o cuyo arriendo venció sin
    # cerrarse), para poder terminarlos.
    return await uow.membresias.buscar(
        contexto.conjunto_id,
        rol=Rol.RESIDENT,
        unidad_id=unidad_id,
        incluir_fuera_de_vigencia=True,
    )


async def terminar_ocupante(
    uow: UnidadDeTrabajo,
    identidad: ProveedorIdentidad,
    motor: MotorConfiguracion,
    avisos: Avisos,
    contexto: ContextoConjunto,
    membresia_id: UUID,
    hoy: date,
    ahora: datetime,
) -> None:
    objetivo = await uow.membresias.miembro(contexto.conjunto_id, membresia_id)
    if (
        objetivo is None
        or objetivo.membresia.rol != Rol.RESIDENT
        or objetivo.membresia.unidad_id is None
    ):
        raise NoEncontrado("MEMBRESIA_NO_ENCONTRADA", "La membresía no existe en este conjunto")
    m = objetivo.membresia
    _exigir_acceso_a_unidad(contexto, objetivo.membresia.unidad_id)
    if not m.activo:
        return
    # Con qué calidad se hace el retiro: queda en la auditoría.
    retirado_por = "ADMINISTRACION"
    if not contexto.tiene_rol(Rol.ADMIN):
        propias = contexto.residencias(objetivo.membresia.unidad_id)
        ids_propios = {p.id for p in propias}
        es_propietario = any(p.tipo_residente == TipoResidente.PROPIETARIO for p in propias)
        permitido = (
            (m.id in ids_propios and m.tipo_residente != TipoResidente.PROPIETARIO)
            # Un propietario se retira a sí mismo o retira a un copropietario de su unidad.
            or (m.tipo_residente == TipoResidente.PROPIETARIO and es_propietario)
            or (m.tipo_residente == TipoResidente.ARRENDATARIO and es_propietario)
            or (m.tipo_residente == TipoResidente.FAMILIAR and m.hogar_de_id in ids_propios)
        )
        if not permitido:
            raise AccesoDenegado("SIN_PERMISO", "No puedes terminar a este ocupante")
        if m.id in ids_propios:
            retirado_por = "PROPIA_PERSONA"
        elif m.tipo_residente == TipoResidente.PROPIETARIO:
            retirado_por = "COPROPIETARIO"
        elif m.tipo_residente == TipoResidente.ARRENDATARIO:
            retirado_por = "PROPIETARIO"
        else:
            retirado_por = "TITULAR_DEL_HOGAR"
        # Quien no vive en la unidad no saca de ella a un copropietario que la habita: con la
        # membresía se va su hogar y, si no tiene más, su cuenta. Eso lo decide la
        # administración con soporte (separaciones, sucesiones).
        if (
            retirado_por == "COPROPIETARIO"
            and m.reside_en_unidad
            and not contexto.habita(objetivo.membresia.unidad_id)
        ):
            raise AccesoDenegado(
                "SIN_PERMISO",
                "No puedes retirar a un copropietario que vive en la unidad porque tú no vives "
                "en ella. Si debe salir, pídeselo a la administración con el soporte.",
            )
    if m.tipo_residente == TipoResidente.PROPIETARIO:
        await _exigir_otro_propietario(
            uow, contexto.conjunto_id, objetivo.membresia.unidad_id, {m.id}
        )
    # Las cuentas se deshabilitan al final, después de la auditoría y los avisos.
    async with efectos_diferidos() as efectos:
        terminados = await dar_de_baja_residente(
            uow,
            identidad,
            efectos,
            motor,
            avisos,
            contexto.usuario.id,
            objetivo,
            hoy,
            ahora,
            terminar=True,
            conservar_acceso_titular=True,
        )
        for miembro in terminados:
            await _auditar_salida(
                uow,
                miembro,
                contexto.usuario.id,
                "TERMINAR_OCUPANTE",
                retirado_por=retirado_por,
                membresia_retiro_id=m.id,
            )
        await _avisar_si_residente(
            uow,
            avisos,
            contexto,
            "\n".join(_descripcion(t, "Salida") for t in terminados),
        )


async def cambiar_fin_arriendo(
    uow: UnidadDeTrabajo,
    avisos: Avisos,
    contexto: ContextoConjunto,
    membresia_id: UUID,
    fecha_fin: date,
    hoy: date,
) -> MiembroConjunto:
    """Prorroga (o acorta) un arriendo activo: la renovación del contrato no obliga a
    terminarlo y registrarlo de nuevo, que reiniciaría el historial del arrendatario."""
    objetivo = await uow.membresias.miembro(contexto.conjunto_id, membresia_id)
    if (
        objetivo is None
        or objetivo.membresia.tipo_residente != TipoResidente.ARRENDATARIO
        or objetivo.membresia.unidad_id is None
    ):
        raise NoEncontrado("ARRIENDO_NO_ENCONTRADO", "El arriendo no existe en este conjunto")
    m = objetivo.membresia
    unidad_id = objetivo.membresia.unidad_id
    _exigir_acceso_a_unidad(contexto, unidad_id)
    if not contexto.tiene_rol(Rol.ADMIN) and not any(
        p.tipo_residente == TipoResidente.PROPIETARIO for p in contexto.residencias(unidad_id)
    ):
        raise AccesoDenegado(
            "SOLO_PROPIETARIO", "Solo el propietario o la administración prorrogan el arriendo"
        )
    if not m.activo:
        raise Conflicto(
            "ARRIENDO_TERMINADO",
            "El arriendo ya terminó: para un contrato nuevo, registra el arriendo otra vez",
        )
    if fecha_fin < hoy or fecha_fin < m.fecha_inicio:
        raise DatosInvalidos(
            "PERIODO_INVALIDO", "La nueva fecha de fin no puede ser anterior a hoy ni al inicio"
        )
    if fecha_fin > _sumar_anios(m.fecha_inicio, ANIOS_MAX_ARRIENDO):
        raise DatosInvalidos(
            "PERIODO_MUY_LARGO",
            f"El arriendo puede durar como máximo {ANIOS_MAX_ARRIENDO} años",
        )
    if fecha_fin == m.fecha_fin:
        return objetivo
    await uow.membresias.cambiar_fin_arriendo(contexto.conjunto_id, m.id, fecha_fin)
    await uow.auditoria.registrar(
        EventoAuditoria(
            accion="CAMBIAR_FIN_ARRIENDO",
            entidad="membresia",
            entidad_id=str(m.id),
            usuario_id=contexto.usuario.id,
            conjunto_id=contexto.conjunto_id,
            datos={
                "unidadId": str(unidad_id),
                "anterior": m.fecha_fin.isoformat() if m.fecha_fin else None,
                "nuevo": fecha_fin.isoformat(),
            },
        )
    )
    await _avisar_si_residente(
        uow,
        avisos,
        contexto,
        f"Cambio de la fecha de fin del arriendo: {objetivo.usuario.nombre_completo}, unidad "
        f"{objetivo.unidad_etiqueta}, del {m.fecha_fin:%d/%m/%Y} al {fecha_fin:%d/%m/%Y}.",
    )
    actualizado = await uow.membresias.miembro(contexto.conjunto_id, m.id)
    return actualizado or objetivo


async def avisar_arriendos_por_vencer(uow: UnidadDeTrabajo, avisos: Avisos, hoy: date) -> int:
    """Tarea periódica: avisa del fin del arriendo al arrendatario, a los propietarios de la
    unidad y a la administración, una vez por cada fecha de fin."""
    enviados = 0
    hasta = hoy + timedelta(days=DIAS_AVISO_FIN_ARRIENDO)
    for arriendo in await uow.membresias.arriendos_por_vencer(hoy, hasta):
        conjunto = await uow.conjuntos.por_id(arriendo.conjunto_id)
        miembro = await uow.membresias.miembro(arriendo.conjunto_id, arriendo.id)
        if conjunto is None or miembro is None or arriendo.fecha_fin is None:
            continue
        propietarios = await uow.membresias.buscar(
            conjunto.id, unidad_id=arriendo.unidad_id, tipo_residente=TipoResidente.PROPIETARIO
        )
        administradores = await uow.membresias.buscar(conjunto.id, rol=Rol.ADMIN)
        destinatarios = [m.usuario.email for m in (miembro, *propietarios, *administradores)]
        await avisos.arriendo_por_vencer(uow, conjunto, miembro, destinatarios)
        await uow.membresias.marcar_aviso_vencimiento(
            arriendo.conjunto_id, arriendo.id, arriendo.fecha_fin
        )
        enviados += 1
    return enviados


async def _exigir_otro_propietario(
    uow: UnidadDeTrabajo, conjunto_id: UUID, unidad_id: UUID, salientes: set[UUID]
) -> None:
    """Toda unidad conserva al menos un propietario: no se retira al último."""
    propietarios = await uow.membresias.buscar(
        conjunto_id,
        unidad_id=unidad_id,
        tipo_residente=TipoResidente.PROPIETARIO,
        incluir_fuera_de_vigencia=True,
    )
    if not any(p.membresia.id not in salientes for p in propietarios):
        raise Conflicto(
            "ULTIMO_PROPIETARIO",
            "La unidad debe conservar al menos un propietario. Si se vendió, registra el "
            "traspaso de propiedad.",
        )


@dataclass(frozen=True, slots=True)
class NuevoPropietario:
    email: str
    nombre_completo: str
    reside_en_unidad: bool = True


async def traspasar_propiedad(
    uow: UnidadDeTrabajo,
    identidad: ProveedorIdentidad,
    motor: MotorConfiguracion,
    avisos: Avisos,
    contexto: ContextoConjunto,
    unidad_id: UUID,
    salientes: Sequence[UUID],
    nuevos: Sequence[NuevoPropietario],
    fecha: date,
    hoy: date,
    ahora: datetime,
) -> list[MiembroConjunto]:
    """Venta de la unidad: entran los nuevos propietarios y salen los que venden (con su hogar),
    todo con la fecha del traspaso. Devuelve los nuevos propietarios."""
    if not contexto.tiene_rol(Rol.ADMIN):
        raise AccesoDenegado("SOLO_ADMIN", "Solo la administración registra un traspaso")
    await _unidad_activa(uow, contexto.conjunto_id, unidad_id)
    if not nuevos:
        raise DatosInvalidos("SIN_NUEVO_PROPIETARIO", "Indica quién es el nuevo propietario")
    if not salientes:
        raise DatosInvalidos("SIN_PROPIETARIO_SALIENTE", "Indica qué propietarios venden")
    if fecha > hoy:
        raise DatosInvalidos(
            "FECHA_FUTURA",
            "La fecha del traspaso no puede ser posterior a hoy",
        )

    # Todo se valida antes de crear cuentas, para no dejar cuentas sin membresía.
    registrados = await uow.membresias.buscar(
        contexto.conjunto_id, unidad_id=unidad_id, incluir_fuera_de_vigencia=True
    )
    propietarios = {
        m.membresia.id: m
        for m in registrados
        if m.membresia.tipo_residente == TipoResidente.PROPIETARIO
    }
    salen: list[MiembroConjunto] = []
    for membresia_id in dict.fromkeys(salientes):
        saliente = propietarios.get(membresia_id)
        if saliente is None:
            raise NoEncontrado(
                "PROPIETARIO_NO_ENCONTRADO",
                "Uno de los que venden ya no es propietario",
            )
        if fecha < saliente.membresia.fecha_inicio:
            raise DatosInvalidos(
                "PERIODO_INVALIDO",
                f"La fecha del traspaso es anterior a la llegada de "
                f"{saliente.usuario.nombre_completo}",
            )
        salen.append(saliente)
    correos = [normalizar_correo(n.email) for n in nuevos]
    if len(set(correos)) != len(correos):
        raise DatosInvalidos("CORREO_REPETIDO", "Hay un correo repetido entre los nuevos")
    if set(correos) & {normalizar_correo(s.usuario.email) for s in salen}:
        raise DatosInvalidos(
            "PROPIETARIO_SALIENTE", "Quien vende no puede ser también el nuevo propietario"
        )
    en_la_unidad = {normalizar_correo(m.usuario.email) for m in registrados}
    if set(correos) & en_la_unidad:
        raise Conflicto(
            "MEMBRESIA_EXISTENTE",
            "El nuevo propietario ya está registrado en esta unidad",
        )

    entran = [
        await invitar_residente(
            uow,
            identidad,
            avisos,
            contexto,
            unidad_id,
            Invitacion(
                email=n.email,
                nombre_completo=n.nombre_completo,
                tipo=TipoResidente.PROPIETARIO,
                reside_en_unidad=n.reside_en_unidad,
                fecha_inicio=fecha,
            ),
            hoy,
        )
        for n in nuevos
    ]
    async with efectos_diferidos() as efectos:
        terminados: list[MiembroConjunto] = []
        for saliente in salen:
            terminados.extend(
                await dar_de_baja_residente(
                    uow,
                    identidad,
                    efectos,
                    motor,
                    avisos,
                    contexto.usuario.id,
                    saliente,
                    hoy,
                    ahora,
                    terminar=True,
                    fecha_fin=fecha,
                    conservar_acceso_titular=True,
                )
            )
        for miembro in terminados:
            await _auditar_salida(uow, miembro, contexto.usuario.id, "TRASPASAR_PROPIEDAD")
        await uow.auditoria.registrar(
            EventoAuditoria(
                accion="TRASPASO_PROPIEDAD",
                entidad="unidad",
                entidad_id=str(unidad_id),
                usuario_id=contexto.usuario.id,
                conjunto_id=contexto.conjunto_id,
                datos={
                    "fecha": fecha.isoformat(),
                    "salientes": [str(s.membresia.id) for s in salen],
                    "nuevos": [str(e.membresia.id) for e in entran],
                },
            )
        )
        await _avisar_si_residente(
            uow, avisos, contexto, "\n".join(_descripcion(t, "Salida") for t in terminados)
        )
    return entran


async def _auditar_salida(
    uow: UnidadDeTrabajo,
    miembro: MiembroConjunto,
    actor_id: UUID | None,
    accion: str,
    *,
    retirado_por: str | None = None,
    membresia_retiro_id: UUID | None = None,
) -> None:
    """``usuario_id`` es quien hizo la salida; ``retiradoPor`` dice con qué calidad (la
    administración, un copropietario o la propia persona o su titular de hogar) y
    ``membresiaRetirada`` qué membresía se terminó (los familiares salen con su titular)."""
    datos: dict[str, object] = {
        "usuarioId": str(miembro.usuario.id),
        "tipo": str(miembro.membresia.tipo_residente),
        "unidadId": str(miembro.membresia.unidad_id),
    }
    if retirado_por is not None:
        datos["retiradoPor"] = retirado_por
    if membresia_retiro_id is not None:
        datos["membresiaRetirada"] = str(membresia_retiro_id)
    await uow.auditoria.registrar(
        EventoAuditoria(
            accion=accion,
            entidad="membresia",
            entidad_id=str(miembro.membresia.id),
            usuario_id=actor_id,
            conjunto_id=miembro.membresia.conjunto_id,
            datos=datos,
        )
    )


async def cambiar_ve_finanzas(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, membresia_id: UUID, ve_finanzas: bool
) -> None:
    """El propietario titular decide si un familiar de su hogar ve la información financiera."""
    familiar = await uow.membresias.por_id(contexto.conjunto_id, membresia_id)
    if familiar is None or familiar.tipo_residente != TipoResidente.FAMILIAR:
        raise NoEncontrado("MEMBRESIA_NO_ENCONTRADA", "El familiar no existe")
    titular = next((m for m in contexto.membresias if m.id == familiar.hogar_de_id), None)
    if titular is None:
        raise AccesoDenegado("SOLO_TITULAR", "Solo el titular del hogar puede cambiar este permiso")
    if titular.tipo_residente != TipoResidente.PROPIETARIO:
        raise AccesoDenegado(
            "SIN_INFORMACION_FINANCIERA",
            "Los hogares de arrendatarios no acceden a la información financiera",
        )
    await uow.membresias.cambiar_ve_finanzas(contexto.conjunto_id, familiar.id, ve_finanzas)
    await uow.auditoria.registrar(
        EventoAuditoria(
            accion="CAMBIAR_VE_FINANZAS",
            entidad="membresia",
            entidad_id=str(familiar.id),
            usuario_id=contexto.usuario.id,
            conjunto_id=contexto.conjunto_id,
            datos={"anterior": familiar.ve_finanzas, "nuevo": ve_finanzas},
        )
    )


async def estado_cuenta(
    uow: UnidadDeTrabajo,
    identidad: ProveedorIdentidad,
    contexto: ContextoConjunto,
    membresia_id: UUID,
) -> EstadoCuenta:
    miembro = await uow.membresias.miembro(contexto.conjunto_id, membresia_id)
    if miembro is None:
        raise NoEncontrado("MEMBRESIA_NO_ENCONTRADA", "La membresía no existe en este conjunto")
    return await identidad.estado_cuenta(miembro.usuario.cognito_sub)


async def cerrar_arriendos_vencidos(
    uow: UnidadDeTrabajo,
    identidad: ProveedorIdentidad,
    motor: MotorConfiguracion,
    avisos: Avisos,
    hoy: date,
    ahora: datetime,
) -> int:
    """Tarea periódica: termina los arriendos cuya fecha de fin ya pasó, con su hogar.

    Cada arriendo se cierra en su propio punto de guardado: si uno falla, los demás siguen.
    """
    cerrados = 0
    for arriendo in await uow.membresias.arriendos_vencidos(hoy):
        try:
            async with uow.punto_de_guardado(), efectos_diferidos() as efectos:
                miembro = await uow.membresias.miembro(arriendo.conjunto_id, arriendo.id)
                conjunto = await uow.conjuntos.por_id(arriendo.conjunto_id)
                if miembro is None or conjunto is None:
                    continue
                terminados = await dar_de_baja_residente(
                    uow,
                    identidad,
                    efectos,
                    motor,
                    avisos,
                    None,
                    miembro,
                    arriendo.fecha_fin or hoy,
                    ahora,
                    terminar=True,
                    conservar_acceso_titular=True,
                )
                for terminado in terminados:
                    await _auditar_salida(uow, terminado, None, "CERRAR_ARRIENDO_VENCIDO")
                await avisos.cambio_de_ocupantes(
                    uow,
                    conjunto,
                    "Terminó el periodo del arriendo.\n"
                    + "\n".join(_descripcion(t, "Salida") for t in terminados),
                )
        except Exception:
            _log.exception("No se pudo cerrar el arriendo vencido %s", arriendo.id)
            continue
        cerrados += 1
    return cerrados
