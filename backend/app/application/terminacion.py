"""Salida de un residente: lo que pasa cuando su membresía termina o se desactiva.

- El hogar del titular (sus familiares, incluso los que aún no empiezan) sale con él.
- Las visitas vigentes que registró cada uno y sus trasteos de entrada por hacer se cancelan:
  sin membresía ya no puede autorizar ingresos a la unidad. Los trasteos de SALIDA ya
  programados siguen en pie: la mudanza es justo lo que sigue al fin de la residencia y la
  portería debe seguir viéndolos.
- Las reservas de zonas comunes que hizo cada uno y aún no empiezan se cancelan si no tienen
  pago reportado ni recaudado. Las que tienen dinero de por medio siguen su curso: la
  administración decide la cancelación y la devolución (``reservas.cancelar``).
- Los poderes de asamblea que otorgó o recibió para la unidad, en asambleas aún no
  instaladas, se revocan (y los que recibió de otras unidades, si sale del conjunto): la
  unidad no queda representada por alguien que ya no puede entrar.
- Si termina el arriendo (con su hogar), las mascotas de la unidad registradas durante el
  arriendo se dan de baja: en ese periodo solo su hogar vivía allí
  (``residencia.aplicar_arriendo``). El registro no guarda de qué hogar es cada mascota.
- Los vehículos que registró cada uno en la unidad se desactivan. Si termina el arriendo,
  también los de la unidad registrados durante el arriendo (por ejemplo, los que registró la
  administración para el inquilino), con el mismo criterio que las mascotas. Un vehículo dado
  de baja sale del sorteo de parqueaderos y su celda asignada (por sorteo o por la
  administración) queda libre; la asignación cerrada sigue en el historial. La celda privada
  asignada por propiedad es de la unidad y no se toca.
- Los emprendimientos activos que publicó cada uno se retiran si ya no reside (comercio
  vecinal): no siguen publicados con el contacto de alguien que dejó el conjunto.
- El propietario que se queda sin propiedades en el conjunto sale del consejo.
- La cuenta de quien se queda sin membresías se deshabilita al final del caso de uso. Si
  terminó su residencia (no una desactivación ni una supresión), conserva el ingreso solo a su
  perfil y a «Mis datos» (Ley 1581).
- Si sale un arrendatario que pasó propietarios a no residentes, la administración recibe un
  aviso para confirmar si vuelven a vivir en la unidad (no se revierte solo).
"""

from collections.abc import Sequence
from datetime import date, datetime
from uuid import UUID

from app.application.asambleas import revocar_poderes_de_saliente
from app.application.avisos import Avisos
from app.application.celdas_asignadas import liberar_celdas_de_vehiculos_retirados
from app.application.comercio import retirar_de_autor_sin_residencia
from app.application.configuracion.motor import MotorConfiguracion
from app.application.cuentas import deshabilitar_si_sin_membresias
from app.application.efectos import EfectosDiferidos
from app.application.organos import retirar_del_consejo_sin_propiedad
from app.application.residencia import avisar_fin_de_arriendo
from app.domain.entidades import EventoAuditoria, MiembroConjunto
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
    conservar_acceso_titular: bool = False,
) -> list[MiembroConjunto]:
    """Da de baja la membresía y la de su hogar; devuelve las afectadas.

    ``terminar`` cierra el periodo de la membresía (fecha de fin); si no, solo se desactiva y la
    administración puede reactivarla después. ``fecha_fin`` cierra el periodo en una fecha
    anterior a hoy (un traspaso de propiedad ya ocurrido); lo demás se aplica hoy.
    ``conservar_acceso_titular``: quien se queda sin membresías conserva el ingreso solo a
    «Mis datos» (``cuentas.deshabilitar_si_sin_membresias``).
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
    for miembro in afectados:
        unidad_id = miembro.membresia.unidad_id
        if unidad_id is not None:
            usuario_id = miembro.usuario.id
            await uow.visitas.cancelar_de_creador(conjunto_id, unidad_id, usuario_id)
            await uow.trasteos.cancelar_de_solicitante(conjunto_id, unidad_id, usuario_id)
            retirados = await uow.vehiculos.desactivar_de_registrador(
                conjunto_id, unidad_id, usuario_id
            )
            await _retirar_vehiculos(
                uow, actor_id, miembro, retirados, "SALIDA_DE_LA_UNIDAD", ahora
            )
            await _cancelar_reservas_sin_pago(uow, actor_id, miembro, unidad_id, ahora)
            # Ya terminada su membresía: si no le queda otra en el conjunto, sale de él.
            sale_del_conjunto = not await uow.membresias.activas_en_conjunto(
                usuario_id, conjunto_id
            )
            await revocar_poderes_de_saliente(
                uow, actor_id, conjunto_id, unidad_id, usuario_id, sale_del_conjunto, ahora
            )
    if terminar:
        # Una desactivación se puede revertir: las mascotas solo salen si el arriendo termina.
        await _dar_de_baja_mascotas_del_arriendo(uow, actor_id, objetivo)
        await _dar_de_baja_vehiculos_del_arriendo(uow, actor_id, objetivo, ahora)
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
        await deshabilitar_si_sin_membresias(
            uow,
            identidad,
            efectos,
            miembro.usuario,
            conservar_acceso_titular=conservar_acceso_titular,
        )
    return afectados


_MOTIVO_RESERVA = "Terminó la residencia en la unidad de quien reservó"


async def _cancelar_reservas_sin_pago(
    uow: UnidadDeTrabajo,
    actor_id: UUID | None,
    miembro: MiembroConjunto,
    unidad_id: UUID,
    ahora: datetime,
) -> None:
    canceladas = await uow.reservas.cancelar_futuras_sin_pago(
        miembro.membresia.conjunto_id,
        unidad_id,
        miembro.usuario.id,
        actor_id,
        _MOTIVO_RESERVA,
        ahora,
    )
    for reserva_id in canceladas:
        await uow.auditoria.registrar(
            EventoAuditoria(
                accion="RESERVA_CANCELADA",
                entidad="reserva_zona",
                entidad_id=str(reserva_id),
                usuario_id=actor_id,
                conjunto_id=miembro.membresia.conjunto_id,
                datos={"motivo": _MOTIVO_RESERVA, "membresia": str(miembro.membresia.id)},
            )
        )


async def _dar_de_baja_mascotas_del_arriendo(
    uow: UnidadDeTrabajo, actor_id: UUID | None, objetivo: MiembroConjunto
) -> None:
    """Solo cuando sale el arrendatario titular, que se lleva a todo su hogar."""
    m = objetivo.membresia
    if m.tipo_residente != TipoResidente.ARRENDATARIO or m.unidad_id is None:
        return
    for mascota_id in await uow.mascotas.desactivar_registradas_desde(
        m.conjunto_id, m.unidad_id, m.fecha_inicio
    ):
        await uow.auditoria.registrar(
            EventoAuditoria(
                accion="RETIRAR_MASCOTA",
                entidad="mascota",
                entidad_id=str(mascota_id),
                usuario_id=actor_id,
                conjunto_id=m.conjunto_id,
                datos={"motivo": "FIN_DEL_ARRIENDO", "membresia": str(m.id)},
            )
        )


async def _retirar_vehiculos(
    uow: UnidadDeTrabajo,
    actor_id: UUID | None,
    miembro: MiembroConjunto,
    vehiculo_ids: Sequence[UUID],
    motivo: str,
    ahora: datetime,
) -> None:
    """Deja constancia de cada vehículo dado de baja y libera las celdas asignadas a ellos."""
    conjunto_id = miembro.membresia.conjunto_id
    for vehiculo_id in vehiculo_ids:
        await uow.auditoria.registrar(
            EventoAuditoria(
                accion="RETIRAR_VEHICULO",
                entidad="vehiculo",
                entidad_id=str(vehiculo_id),
                usuario_id=actor_id,
                conjunto_id=conjunto_id,
                datos={"motivo": motivo, "membresia": str(miembro.membresia.id)},
            )
        )
    await liberar_celdas_de_vehiculos_retirados(
        uow, actor_id, conjunto_id, vehiculo_ids, motivo, ahora
    )


async def _dar_de_baja_vehiculos_del_arriendo(
    uow: UnidadDeTrabajo, actor_id: UUID | None, objetivo: MiembroConjunto, ahora: datetime
) -> None:
    """Solo cuando sale el arrendatario titular: los vehículos de la unidad registrados durante
    el arriendo eran de su hogar, aunque los haya registrado la administración."""
    m = objetivo.membresia
    if m.tipo_residente != TipoResidente.ARRENDATARIO or m.unidad_id is None:
        return
    retirados = await uow.vehiculos.desactivar_registrados_desde(
        m.conjunto_id, m.unidad_id, m.fecha_inicio
    )
    await _retirar_vehiculos(uow, actor_id, objetivo, retirados, "FIN_DEL_ARRIENDO", ahora)
