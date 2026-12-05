"""Limpieza de secretos reemplazados en Secrets Manager.

Cada cambio de credenciales crea un secreto nuevo y nunca sobrescribe el anterior, para que una
solicitud rechazada no toque las credenciales vigentes. Sin limpieza, los secretos reemplazados
se acumulan y cada uno se cobra cada mes. Esta tarea programa el borrado de los que ya no
referencia la base de datos, con una ventana de recuperación durante la cual se pueden restaurar.
"""

from datetime import datetime, timedelta

from app.domain.puertos import AlmacenSecretos, UnidadDeTrabajo

# Familias de secretos que crea la aplicación; los demás del prefijo (base de datos, llaves de
# notificaciones) no se tocan.
FAMILIAS = ("wompi/", "factus/", "domicilios/")
# Un secreto recién creado puede pertenecer a una transacción que aún no confirma: se espera
# antes de considerarlo huérfano.
HORAS_GRACIA = 24


async def limpiar_reemplazados(
    uow: UnidadDeTrabajo, secretos: AlmacenSecretos, ahora: datetime, dias_recuperacion: int
) -> int:
    """Programa el borrado de los secretos sin uso. Devuelve cuántos programó."""
    limite = ahora - timedelta(hours=HORAS_GRACIA)
    candidatos = [
        s.referencia
        for familia in FAMILIAS
        for s in await secretos.listar(familia)
        if s.creado_en < limite
    ]
    if not candidatos:
        return 0
    en_uso = await uow.referencias_secretos.en_uso(candidatos)
    huerfanos = [r for r in candidatos if r not in en_uso]
    for referencia in huerfanos:
        await secretos.programar_borrado(referencia, dias_recuperacion)
    return len(huerfanos)
