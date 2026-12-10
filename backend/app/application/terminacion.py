"""Salida de un residente: lo que pasa cuando su membresía termina o se desactiva.

- El hogar del titular (sus familiares, incluso los que aún no empiezan) sale con él.
- Las visitas vigentes que registró cada uno y sus trasteos por hacer se cancelan: sin
  membresía ya no puede autorizar ingresos a la unidad.
- Los vehículos que registró cada uno en la unidad se desactivan.
- Los emprendimientos activos que publicó cada uno se retiran si ya no reside (comercio
  vecinal): no siguen publicados con el contacto de alguien que dejó el conjunto.
- El propietario que se queda sin propiedades en el conjunto sale del consejo.
- La cuenta de quien se queda sin membresías se deshabilita al final del caso de uso.
- Si sale un arrendatario que pasó propietarios a no residentes, la administración recibe un
  aviso para confirmar si vuelven a vivir en la unidad (no se revierte solo).
"""

from datetime import date, datetime
from uuid import UUID

from app.application.avisos import Avisos
from app.application.comercio import retirar_de_autor_sin_residencia
from app.application.configuracion.motor import MotorConfiguracion
from app.application.cuentas import deshabilitar_si_sin_membresias
from app.application.efectos import EfectosDiferidos
from app.application.organos import retirar_del_consejo_sin_propiedad
from app.application.residencia import avisar_fin_de_arriendo
from app.domain.entidades import MiembroConjunto
from app.domain.enums import TipoResidente
from app.domain.puertos import ProveedorIdentidad, UnidadDeTrabajo


async def dar_de_baja_residente(
    uow: UnidadDeTrabajo,
    identidad: ProveedorIdentidad,
    efectos: EfectosDiferidos,
    motor: MotorConfiguracion,
    avisos: Avisos,
    actor_id: UUID | None,
    objetivo: MiembroConjunto,
    hoy: date,
    ahora: datetime,
    *,
    terminar: bool,
    fecha_fin: date | None = None,
) -> list[MiembroConjunto]:
    """Da de baja la membresía y la de su hogar; devuelve las afectadas.

    ``terminar`` cierra el periodo de la membresía (fecha de fin); si no, solo se desactiva y la
    administración puede reactivarla después. ``fecha_fin`` cierra el periodo en una fecha
    anterior a hoy (un traspaso de propiedad ya ocurrido); lo demás se aplica hoy.
    """
    conjunto_id = objetivo.membresia.conjunto_id
    afectados = [objetivo]
    afectados.extend(
        m
        for m in await uow.membresias.buscar(
            conjunto_id, hogar_de_id=objetivo.membresia.id, incluir_fuera_de_vigencia=True
        )
        if m.membresia.id != objetivo.membresia.id
    )
    for miembro in afectados:
        if terminar:
            await uow.membresias.terminar(
                conjunto_id, miembro.membresia.id, fecha_fin or hoy, ahora
            )
        else:
            await uow.membresias.cambiar_estado(conjunto_id, miembro.membresia.id, False)
        unidad_id = miembro.membresia.unidad_id
        if unidad_id is not None:
            usuario_id = miembro.usuario.id
            await uow.visitas.cancelar_de_creador(conjunto_id, unidad_id, usuario_id)
            await uow.trasteos.cancelar_de_solicitante(conjunto_id, unidad_id, usuario_id)
            await uow.vehiculos.desactivar_de_registrador(conjunto_id, unidad_id, usuario_id)
    for miembro in afectados:
        await retirar_de_autor_sin_residencia(
            uow, actor_id, conjunto_id, miembro.usuario.id, hoy, ahora
        )
    for miembro in afectados:
        await avisar_fin_de_arriendo(uow, avisos, miembro)
    for miembro in afectados:
        if miembro.membresia.tipo_residente == TipoResidente.PROPIETARIO:
            await retirar_del_consejo_sin_propiedad(
                uow, motor, avisos, actor_id, conjunto_id, miembro.usuario, hoy, ahora
            )
    for miembro in afectados:
        await deshabilitar_si_sin_membresias(uow, identidad, efectos, miembro.usuario)
    return afectados
