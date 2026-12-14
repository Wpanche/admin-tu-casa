"""Indicadores nuevos del tablero de inicio: recaudo del mes, visitantes dentro y reservas de hoy.

Los datos se siembran directo en la base para controlar fechas y estados; el tablero solo los lee.
"""

from datetime import timedelta
from uuid import UUID

import httpx

from app.domain.cartera import periodo_de
from app.domain.enums import Rol, TipoResidente
from tests.api.test_transparencia import _hoy
from tests.conftest import Escenario, Persona


def _visita(
    escenario: Escenario,
    conjunto: UUID,
    unidad: UUID,
    guarda: Persona,
    tipo: str,
    horas_atras: int,
    salio: bool = False,
) -> None:
    escenario.consultar(
        "INSERT INTO registros_acceso (conjunto_id, unidad_id, guarda_id, tipo, nombre_persona, "
        "metodo_validacion, documento_verificado, hora_entrada, hora_salida) "
        "VALUES (%s, %s, %s, %s, 'Visitante de prueba', 'PROTOCOLO_CONJUNTO', false, "
        "now() - make_interval(hours => %s), CASE WHEN %s THEN now() END) RETURNING id",
        (conjunto, unidad, guarda.id, tipo, horas_atras, salio),
    )


async def test_recaudo_visitantes_y_reservas_de_hoy(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    sa = escenario.persona(super_admin=True, mfa=True)
    politica = escenario.politica(sa)
    escenario.acepta(sa, politica)
    conjunto = escenario.conjunto(sa)
    escenario.en_operacion(conjunto)
    admin = escenario.con_consentimiento(escenario.persona(mfa=True), politica)
    guarda = escenario.con_consentimiento(escenario.persona(), politica)
    residente = escenario.con_consentimiento(escenario.persona(), politica)
    escenario.membresia(admin, conjunto, Rol.ADMIN)
    u1, u2 = escenario.unidad(conjunto, "101"), escenario.unidad(conjunto, "102")
    escenario.membresia(residente, conjunto, Rol.RESIDENT, u1, TipoResidente.PROPIETARIO)

    async def tablero() -> dict[str, object]:
        r = await cliente.get("/api/v1/tablero", headers=admin.encabezados(conjunto))
        assert r.status_code == 200, r.text
        cuerpo: dict[str, object] = r.json()
        return cuerpo

    vacio = await tablero()
    assert (
        vacio["recaudoMesPorcentaje"],
        vacio["visitantesActivosAhora"],
        vacio["reservasHoy"],
    ) == (None, 0, 0)

    # -- recaudo: 500.000 pagados de 500.000 y 250.000 de 500.000 → 75 %. El mes anterior no
    # cuenta.
    hoy = _hoy()
    periodo = periodo_de(hoy)
    anterior = periodo_de(hoy.replace(day=1) - timedelta(days=1))
    for numero, (unidad, per, pagado, estado) in enumerate(
        (
            (u1, periodo, 500_000, "PAGADA"),
            (u2, periodo, 250_000, "PAGO_PARCIAL"),
            (u1, anterior, 0, "VENCIDA"),
        ),
        start=1,
    ):
        escenario.consultar(
            "INSERT INTO cuentas_cobro (conjunto_id, unidad_id, periodo, anio, numero, "
            "fecha_emision, fecha_vencimiento, valor_capital, capital_pagado, estado, creada_en) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, 500000, %s, %s, now()) RETURNING id",
            (conjunto, unidad, per, int(per[:4]), numero, hoy, hoy, pagado, estado),
        )

    # -- portería: cuenta a los visitantes sin salida que entraron en las últimas 24 horas.
    _visita(escenario, conjunto, u1, guarda, "VISITANTE", 1)
    _visita(escenario, conjunto, u2, guarda, "VISITANTE", 3)
    _visita(escenario, conjunto, u1, guarda, "VISITANTE", 2, salio=True)
    _visita(escenario, conjunto, u1, guarda, "DOMICILIO", 0)
    # Salida olvidada hace más de un día: ya no se cuenta como dentro.
    _visita(escenario, conjunto, u2, guarda, "VISITANTE", 30)

    # -- reservas: solo las confirmadas de hoy (las aprobadas sin pagar aún no van).
    zona = escenario.consultar(
        "INSERT INTO zonas_comunes (conjunto_id, nombre, capacidad, requiere_aprobacion, "
        "bloquear_si_en_mora, horario_apertura, horario_cierre, max_horas, anticipacion_dias) "
        "VALUES (%s, 'Salón social', 50, true, false, '06:00', '22:00', 4, 30) RETURNING id",
        (conjunto,),
    )
    for fecha, inicio, fin, estado in (
        (hoy, "08:00", "10:00", "CONFIRMADA"),
        (hoy, "10:00", "12:00", "APROBADA"),
        (hoy, "14:00", "16:00", "PENDIENTE_PAGO"),
        (hoy, "16:00", "18:00", "CANCELADA"),
        (hoy + timedelta(days=1), "08:00", "10:00", "CONFIRMADA"),
    ):
        escenario.consultar(
            "INSERT INTO reservas_zona (conjunto_id, zona_comun_id, unidad_id, solicitante_id, "
            "fecha_reserva, hora_inicio, hora_fin, asistentes, valor, estado, acepto_reglamento, "
            "aprobada_en, motivo) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, 10, 0, %s, true, "
            "CASE WHEN %s = 'APROBADA' THEN now() END, "
            "CASE WHEN %s = 'CANCELADA' THEN 'Cambio de planes' END) RETURNING id",
            (conjunto, zona, u1, residente.id, fecha, inicio, fin, estado, estado, estado),
        )

    lleno = await tablero()
    assert lleno["recaudoMesPorcentaje"] == 75.0
    assert lleno["visitantesActivosAhora"] == 2
    assert lleno["reservasHoy"] == 1
    # Lo que ya existía no cambia.
    assert lleno["accesosHoy"] == escenario.consultar(
        "SELECT count(*) FROM registros_acceso WHERE conjunto_id = %s "
        "AND hora_entrada >= date_trunc('day', now())",
        (conjunto,),
    )

    # El residente sigue sin acceso al tablero.
    prohibido = await cliente.get("/api/v1/tablero", headers=residente.encabezados(conjunto))
    assert prohibido.status_code == 403
