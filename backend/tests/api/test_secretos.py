"""Limpieza de secretos reemplazados: se programa el borrado de los que ya no referencia la base
de datos y se respetan los vigentes, los de solicitudes sin aplicar y los recién creados."""

from datetime import UTC, datetime, timedelta

import httpx
import psycopg

from app.api.deps import Dependencias
from app.domain.enums import Rol
from app.main import ejecutar_tareas_periodicas
from tests.conftest import Escenario
from tests.dobles import AlmacenSecretosEnMemoria

_APPS = "/api/v1/plataforma/domicilios/apps"


async def test_borra_solo_los_secretos_reemplazados(
    cliente: httpx.AsyncClient,
    escenario: Escenario,
    dependencias: Dependencias,
    secretos: AlmacenSecretosEnMemoria,
    dsn: str,
) -> None:
    super_admin = escenario.persona(super_admin=True, mfa=True)
    escenario.acepta(super_admin, escenario.politica(super_admin))
    conjunto = escenario.conjunto(super_admin)
    escenario.membresia(super_admin, conjunto, Rol.ADMIN)

    creada = await cliente.post(
        _APPS,
        headers=super_admin.encabezados(),
        json={"nombre": "Limpieza", "urlEventos": "https://limpieza.example.com/eventos"},
    )
    assert creada.status_code == 201, creada.text
    app_id = creada.json()["app"]["id"]
    [primero] = list(secretos.secretos)
    rotada = await cliente.post(f"{_APPS}/{app_id}/secreto", headers=super_admin.encabezados())
    assert rotada.status_code == 200
    [vigente] = [r for r in secretos.secretos if r != primero]

    # Un secreto propuesto en una solicitud que el consejo aún no vota sigue en uso.
    propuesto = await secretos.guardar("wompi/propuesta", {"llavePrivada": "x"})
    with psycopg.connect(dsn, autocommit=True) as conexion:
        conexion.execute(
            "INSERT INTO solicitudes_cambio (conjunto_id, tipo, propuesta_por_id, motivo, "
            "secciones, parametros, cambios, estado, expira_en) VALUES "
            "(%s, 'APROBACION', %s, 'Llaves nuevas', '{RECAUDO}', '{recaudo.wompi}', %s, "
            "'PENDIENTE', now() + interval '7 days')",
            (
                conjunto,
                super_admin.id,
                psycopg.types.json.Jsonb([{"nuevo": {"referencia": propuesto}}]),
            ),
        )
    # Huérfano de una transacción que no confirmó, pero reciente: aún no se toca.
    reciente = await secretos.guardar("factus/en-curso", {"clave": "y"})
    # Fuera de las familias de la aplicación: nunca se toca.
    ajeno = await secretos.guardar("otro/vapid", {"llavePrivada": "z"})

    antes = datetime.now(UTC) - timedelta(days=2)
    for referencia in (primero, vigente, propuesto, ajeno):
        secretos.creados[referencia] = antes

    resultado = await ejecutar_tareas_periodicas(dependencias)
    assert resultado["secretosReemplazados"] == 1
    assert secretos.por_borrar == {primero: dependencias.dias_recuperacion_secretos}
    assert reciente not in secretos.por_borrar

    # Ya programado, no se vuelve a contar.
    assert (await ejecutar_tareas_periodicas(dependencias))["secretosReemplazados"] == 0
