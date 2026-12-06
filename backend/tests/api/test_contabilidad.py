"""Fase 7: exportación contable mensual (CSV, Siigo, World Office y Helisa) y registro de
facturas electrónicas de ingresos gravados."""

import csv
import io
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

import httpx
from openpyxl import load_workbook

from app.api.deps import Dependencias
from app.domain.enums import Rol, TipoResidente
from app.domain.facturacion_electronica import RangoNumeracion
from app.main import ejecutar_tareas_periodicas, enviar_facturas_electronicas
from tests.conftest import Escenario, Persona
from tests.dobles import AlmacenEnMemoria, ProveedorFacturacionEnMemoria, rechazada

_ZONA = ZoneInfo("America/Bogota")
_FIRMA_OLE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"


def _mes_anterior() -> tuple[date, str]:
    inicio_actual = datetime.now(_ZONA).date().replace(day=1)
    inicio = (inicio_actual - timedelta(days=1)).replace(day=1)
    return inicio, f"{inicio:%Y-%m}"


@dataclass
class Datos:
    conjunto: UUID
    admin: Persona
    propietario: Persona
    periodo: str
    cuota: str
    fondo: str
    categoria: str

    def de(self, persona: Persona) -> dict[str, str]:
        return persona.encabezados(self.conjunto)


async def _cambiar(
    cliente: httpx.AsyncClient, d: Datos, cambios: dict[str, object]
) -> httpx.Response:
    return await cliente.post(
        "/api/v1/configuracion/cambios",
        headers=d.de(d.admin),
        json={
            "motivo": "Configuración contable",
            "cambios": [{"parametro": k, "valor": v} for k, v in cambios.items()],
        },
    )


def cuenta_factus(facturador: ProveedorFacturacionEnMemoria) -> dict[str, object]:
    """Rangos vigentes en el proveedor simulado y el cambio que registra la cuenta."""
    facturador.rangos_por_documento = {
        "21": [RangoNumeracion(8, "SETP", "18760000001", 1, 5000, 1, True, False)],
        "22": [RangoNumeracion(9, "NC", None, 1, 5000, 1, True, False)],
    }
    return {
        "contabilidad.factus_cuenta": {
            "modo": "PRUEBAS",
            "clientId": "cliente-de-pruebas",
            "clientSecret": "secreto-de-pruebas",
            "usuario": "facturador@pruebas.invalid",
            "contrasena": "clave-de-pruebas",
        }
    }


def _archivo(escenario: Escenario, conjunto: UUID, usuario: Persona) -> UUID:
    return UUID(
        str(
            escenario.consultar(
                "INSERT INTO archivos (conjunto_id, llave, nombre, tipo_contenido, tamano_bytes, "
                "hash_sha256, subido_por_id) VALUES (%s, gen_random_uuid()::text, 'f.pdf', "
                "'application/pdf', 10, %s, %s) RETURNING id",
                (conjunto, "0" * 64, usuario.id),
            )
        )
    )


async def _operaciones_del_mes(cliente: httpx.AsyncClient, escenario: Escenario) -> Datos:
    super_admin = escenario.persona(super_admin=True, mfa=True)
    politica = escenario.politica(super_admin)
    escenario.acepta(super_admin, politica)
    conjunto = escenario.conjunto(super_admin)
    unidad = escenario.unidad(conjunto, "101", Decimal("100.0000"))
    admin = escenario.con_consentimiento(escenario.persona(mfa=True), politica)
    escenario.membresia(admin, conjunto, Rol.ADMIN)
    propietario = escenario.con_consentimiento(escenario.persona(), politica)
    escenario.membresia(propietario, conjunto, Rol.RESIDENT, unidad, TipoResidente.PROPIETARIO)
    escenario.consultar(
        "UPDATE usuarios SET documento_identidad = '1020304050' WHERE id = %s RETURNING id",
        (propietario.id,),
    )
    inicio, periodo = _mes_anterior()

    cuota = str(
        escenario.consultar(
            "INSERT INTO conceptos_cobro (conjunto_id, nombre, tipo, calculo_por_coeficiente, "
            "valor_base) VALUES (%s, 'Cuota de administración', 'ORDINARIA', true, 280000) "
            "RETURNING id",
            (conjunto,),
        )
    )
    fondo = str(
        escenario.consultar(
            "SELECT id FROM conceptos_cobro WHERE conjunto_id = %s AND tipo = 'FONDO_IMPREVISTOS'",
            (conjunto,),
        )
    )
    cuenta = escenario.consultar(
        "INSERT INTO cuentas_cobro (conjunto_id, unidad_id, periodo, anio, numero, fecha_emision, "
        "fecha_vencimiento, valor_capital, capital_pagado, estado, creada_en) VALUES "
        "(%s, %s, %s, %s, 1, %s, %s, 300000, 200000, 'PAGO_PARCIAL', now()) RETURNING id",
        (conjunto, unidad, periodo, inicio.year, inicio, inicio + timedelta(days=9)),
    )
    for concepto, valor in ((cuota, 280_000), (fondo, 20_000)):
        escenario.consultar(
            "INSERT INTO cuenta_cobro_items (cuenta_cobro_id, concepto_cobro_id, descripcion, "
            "valor) VALUES (%s, %s, 'Ítem', %s) RETURNING id",
            (cuenta, concepto, valor),
        )
    pago = escenario.consultar(
        "INSERT INTO pagos_cuota (conjunto_id, unidad_id, registrado_por_id, monto, canal, "
        "metodo, estado, fecha_pago, anio_recibo, numero_recibo, creado_en) VALUES "
        "(%s, %s, %s, 250000, 'EFECTIVO', 'EFECTIVO', 'APROBADO', %s, %s, 1, now()) RETURNING id",
        (conjunto, unidad, admin.id, inicio + timedelta(days=14), inicio.year),
    )
    escenario.consultar(
        "INSERT INTO aplicaciones_pago (pago_id, cuenta_cobro_id, monto_interes, monto_capital, "
        "fecha, creada_en) VALUES (%s, %s, 0, 200000, %s, %s) RETURNING id",
        (
            pago,
            cuenta,
            inicio + timedelta(days=14),
            datetime.combine(inicio, datetime.min.time(), _ZONA) + timedelta(days=14, hours=10),
        ),
    )
    zona = escenario.consultar(
        "INSERT INTO zonas_comunes (conjunto_id, nombre, capacidad, valor_alquiler, "
        "requiere_aprobacion, bloquear_si_en_mora, horario_apertura, horario_cierre, max_horas, "
        "anticipacion_dias) VALUES (%s, 'Salón social', 40, 120000, true, false, '08:00', "
        "'22:00', 6, 60) RETURNING id",
        (conjunto,),
    )
    escenario.consultar(
        "INSERT INTO reservas_zona (conjunto_id, zona_comun_id, unidad_id, solicitante_id, "
        "fecha_reserva, hora_inicio, hora_fin, asistentes, valor, estado, acepto_reglamento, "
        "actualizada_en, pagada_en) VALUES (%s, %s, %s, %s, %s, '10:00', '14:00', 20, 120000, "
        "'CONFIRMADA', true, %s, %s) RETURNING id",
        (
            conjunto,
            zona,
            unidad,
            propietario.id,
            inicio + timedelta(days=20),
            datetime.combine(inicio, datetime.min.time(), _ZONA) + timedelta(days=19, hours=12),
            datetime.combine(inicio, datetime.min.time(), _ZONA) + timedelta(days=19, hours=12),
        ),
    )

    datos = Datos(conjunto, admin, propietario, periodo, cuota, fondo, "")
    respuesta = await _cambiar(
        cliente,
        datos,
        {"egresos.categoria.nueva.vigilancia": {"nombre": "Vigilancia", "presupuestos": {}}},
    )
    assert respuesta.status_code == 201, respuesta.text
    datos.categoria = str(
        escenario.consultar("SELECT id FROM categorias_egreso WHERE conjunto_id = %s", (conjunto,))
    )
    proveedor = await cliente.post(
        "/api/v1/proveedores",
        headers=datos.de(admin),
        json={"nombre": "Seguridad Andina", "nit": "900777888-1"},
    )
    assert proveedor.status_code == 201, proveedor.text
    pagado = datetime.combine(inicio, datetime.min.time(), _ZONA) + timedelta(days=24, hours=9)
    escenario.consultar(
        "INSERT INTO egresos (conjunto_id, anio, numero, fecha, categoria_id, proveedor_id, "
        "descripcion, valor, medio_pago, soporte_archivo_id, comprobante_archivo_id, "
        "regla_aprobacion, aprobadores_requeridos, estado, enviado_en, resuelto_en, fecha_pago, "
        "pagado_en, pagado_por_id, registrado_por_id, registrado_en, actualizado_en) VALUES "
        "(%s, %s, 1, %s, %s, %s, 'Vigilancia del mes', 400000, 'TRANSFERENCIA', %s, %s, "
        "'MAYORIA', ARRAY[]::uuid[], 'PAGADO', %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
        (
            conjunto,
            inicio.year,
            inicio + timedelta(days=20),
            datos.categoria,
            proveedor.json()["id"],
            _archivo(escenario, conjunto, admin),
            _archivo(escenario, conjunto, admin),
            pagado,
            pagado,
            pagado.date(),
            pagado,
            admin.id,
            admin.id,
            pagado,
            pagado,
        ),
    )
    return datos


def _mapeos(d: Datos) -> dict[str, object]:
    cuentas = {
        f"CONCEPTO_COBRO.{d.cuota}": "41700501",
        f"CONCEPTO_COBRO.{d.fondo}": "28150501",
        f"CATEGORIA_EGRESO.{d.categoria}": "51350501",
        "CUENTA_BASE.CARTERA": "13050501",
        "CUENTA_BASE.SALDO_A_FAVOR": "28050501",
        "CUENTA_BASE.CAJA": "11050501",
        "CUENTA_BASE.BANCOS": "11100501",
        "CUENTA_BASE.INGRESO_ZONAS": "41750501",
        "CUENTA_BASE.INGRESO_INTERESES": "42100501",
    }
    return {
        f"contabilidad.mapeo.{clave}": {"cuenta": cuenta, "centroCosto": None}
        for clave, cuenta in cuentas.items()
    }


def _contenido(almacen: AlmacenEnMemoria, url: str) -> bytes:
    llave = url.removeprefix("https://almacen-de-pruebas.invalid/").split("?", 1)[0]
    return almacen.objetos[llave][0]


async def test_exportacion_mensual_en_los_cuatro_formatos(  # noqa: PLR0915
    cliente: httpx.AsyncClient, escenario: Escenario, almacen: AlmacenEnMemoria
) -> None:
    d = await _operaciones_del_mes(cliente, escenario)
    ruta = "/api/v1/contabilidad/exportaciones"

    # Interés del mes que quedó abierto (la cuenta se pagó dentro del mes y la liquidación
    # diaria no lo vuelve a cerrar): también se exporta, pero solo cuando la liquidación ya
    # pasó el fin del mes.
    escenario.consultar(
        "INSERT INTO intereses_mora (cuenta_cobro_id, periodo, dias_mora, capital_dias, "
        "tasa_aplicada, valor, cerrado, calculado_en) SELECT id, periodo, 5, 1500000, 1.5, "
        "8000, false, now() FROM cuentas_cobro WHERE conjunto_id = %s RETURNING id",
        (d.conjunto,),
    )
    sin_liquidar = await cliente.post(ruta, headers=d.de(d.admin), json={"periodo": d.periodo})
    assert sin_liquidar.status_code == 409, sin_liquidar.text
    assert sin_liquidar.json()["codigo"] == "INTERESES_SIN_LIQUIDAR"
    escenario.consultar(
        "UPDATE configuracion_cartera SET intereses_liquidados_hasta = current_date "
        "WHERE conjunto_id = %s RETURNING conjunto_id",
        (d.conjunto,),
    )

    # Sin mapeos no se exporta nada: el error dice qué falta.
    sin_mapeos = await cliente.post(ruta, headers=d.de(d.admin), json={"periodo": d.periodo})
    assert sin_mapeos.status_code == 422, sin_mapeos.text
    assert sin_mapeos.json()["codigo"] == "MAPEOS_CONTABLES_FALTANTES"
    mensaje = sin_mapeos.json()["mensaje"]
    for faltante in ("Cuota de administración", "Vigilancia", "CARTERA", "SALDO_A_FAVOR", "CAJA"):
        assert faltante in mensaje

    catalogo = await cliente.get("/api/v1/contabilidad/catalogo", headers=d.de(d.admin))
    assert catalogo.status_code == 200, catalogo.text
    assert all(e["cuenta"] is None for e in catalogo.json())

    respuesta = await _cambiar(cliente, d, _mapeos(d))
    assert respuesta.status_code == 201, respuesta.text
    catalogo = await cliente.get("/api/v1/contabilidad/catalogo", headers=d.de(d.admin))
    mapeados = {e["parametro"]: e["cuenta"] for e in catalogo.json() if e["cuenta"]}
    assert mapeados["contabilidad.mapeo.CUENTA_BASE.CARTERA"] == "13050501"

    # El mes en curso no se exporta; un residente tampoco puede exportar.
    abierto = await cliente.post(
        ruta, headers=d.de(d.admin), json={"periodo": f"{datetime.now(_ZONA):%Y-%m}"}
    )
    assert abierto.json()["codigo"] == "PERIODO_ABIERTO"
    ajeno = await cliente.post(ruta, headers=d.de(d.propietario), json={"periodo": d.periodo})
    assert ajeno.status_code == 403

    generada = await cliente.post(ruta, headers=d.de(d.admin), json={"periodo": d.periodo})
    assert generada.status_code == 201, generada.text
    assert generada.json()["exportacion"]["formato"] == "CSV_GENERICO"
    assert generada.json()["exportacion"]["registros"] == 12
    texto = _contenido(almacen, generada.json()["url"]).decode("utf-8-sig")
    filas = list(csv.DictReader(io.StringIO(texto), delimiter=";"))
    assert len(filas) == 12
    assert sum(int(f["Débito"]) for f in filas) == sum(int(f["Crédito"]) for f in filas)
    assert sum(int(f["Débito"]) for f in filas) == 1_078_000
    assert next(f for f in filas if f["Cuenta"] == "42100501")["Crédito"] == "8000"
    por_cuenta = {(f["Cuenta"], f["Tipo comprobante"]): f for f in filas}
    cartera = sorted(
        (f["Débito"], f["Identificación tercero"])
        for f in filas
        if (f["Cuenta"], f["Tipo comprobante"]) == ("13050501", "CAUSACION")
    )
    assert cartera == [("300000", "1020304050"), ("8000", "1020304050")]
    assert por_cuenta[("28050501", "RECAUDO")]["Crédito"] == "50000"
    assert por_cuenta[("11050501", "RECAUDO")]["Débito"] == "250000"
    gasto = por_cuenta[("51350501", "EGRESO")]
    assert (gasto["Débito"], gasto["Identificación tercero"]) == ("400000", "900777888-1")
    prefijo = d.periodo.replace("-", "")
    assert {f["Número"] for f in filas if f["Tipo comprobante"] == "RECAUDO"} == {
        f"{prefijo}0001",
        f"{prefijo}0002",
    }

    # Los formatos de software exigen los códigos de comprobante (y World Office, la empresa).
    siigo = await cliente.post(
        ruta, headers=d.de(d.admin), json={"periodo": d.periodo, "formato": "SIIGO"}
    )
    assert siigo.json()["codigo"] == "CODIGOS_CONTABLES_FALTANTES"
    respuesta = await _cambiar(
        cliente,
        d,
        {
            "contabilidad.comprobante_causacion": "CC-1",
            "contabilidad.comprobante_recaudo": "RC-1",
            "contabilidad.comprobante_egreso": "CE-1",
        },
    )
    assert respuesta.status_code == 201, respuesta.text
    siigo = await cliente.post(
        ruta, headers=d.de(d.admin), json={"periodo": d.periodo, "formato": "SIIGO"}
    )
    assert siigo.status_code == 201, siigo.text
    hoja = load_workbook(io.BytesIO(_contenido(almacen, siigo.json()["url"]))).worksheets[0]
    filas_siigo = list(hoja.iter_rows(values_only=True))
    assert filas_siigo[0][0] == "Tipo de comprobante"
    assert len(filas_siigo) == 13
    egreso = next(f for f in filas_siigo[1:] if f[5] == "51350501")
    assert (egreso[0], egreso[6], egreso[21]) == ("CE-1", "900777888", 400000)

    wo = await cliente.post(
        ruta, headers=d.de(d.admin), json={"periodo": d.periodo, "formato": "WORLD_OFFICE"}
    )
    assert wo.json()["codigo"] == "CODIGOS_CONTABLES_FALTANTES"
    assert (await _cambiar(cliente, d, {"contabilidad.empresa_software": "1"})).status_code == 201
    for formato in ("WORLD_OFFICE", "HELISA"):
        xls = await cliente.post(
            ruta, headers=d.de(d.admin), json={"periodo": d.periodo, "formato": formato}
        )
        assert xls.status_code == 201, xls.text
        assert _contenido(almacen, xls.json()["url"]).startswith(_FIRMA_OLE)

    historial = await cliente.get(ruta, headers=d.de(d.admin))
    assert [x["formato"] for x in historial.json()] == [
        "HELISA",
        "WORLD_OFFICE",
        "SIIGO",
        "CSV_GENERICO",
    ]
    descarga = await cliente.get(
        f"{ruta}/{historial.json()[-1]['id']}/archivo", headers=d.de(d.admin)
    )
    assert descarga.status_code == 200, descarga.text
    assert (await cliente.get(ruta, headers=d.de(d.propietario))).status_code == 403


async def test_facturacion_exige_concepto_y_registra_ingresos_gravados(
    cliente: httpx.AsyncClient,
    escenario: Escenario,
    dependencias: Dependencias,
    facturador: ProveedorFacturacionEnMemoria,
) -> None:
    d = await _operaciones_del_mes(cliente, escenario)
    cuenta = cuenta_factus(facturador)
    sin_concepto = await _cambiar(
        cliente,
        d,
        {
            "contabilidad.facturacion_electronica": True,
            "contabilidad.porcentaje_iva": "19",
            **cuenta,
        },
    )
    assert sin_concepto.status_code == 422, sin_concepto.text
    assert "concepto tributario" in sin_concepto.json()["mensaje"]

    concepto = escenario.documento(d.conjunto, d.admin)
    activada = await _cambiar(
        cliente,
        d,
        {
            "contabilidad.facturacion_electronica": True,
            "contabilidad.porcentaje_iva": "19",
            "contabilidad.concepto_tributario": str(concepto),
            "contabilidad.gravar_zonas_comunes": True,
            **cuenta,
        },
    )
    assert activada.status_code == 201, activada.text

    # La reserva del mes pasado es anterior a la activación: no se factura. Una nueva, sí.
    zona, unidad = escenario.consultar(
        "SELECT ARRAY[r.zona_comun_id, r.unidad_id]::text[] FROM reservas_zona r "
        "WHERE r.conjunto_id = %s",
        (d.conjunto,),
    )
    reserva = escenario.consultar(
        "INSERT INTO reservas_zona (conjunto_id, zona_comun_id, unidad_id, solicitante_id, "
        "fecha_reserva, hora_inicio, hora_fin, asistentes, valor, estado, acepto_reglamento, "
        "actualizada_en, pagada_en) VALUES (%s, %s, %s, %s, current_date + 10, '10:00', "
        "'14:00', 20, 119000, 'CONFIRMADA', true, now() + interval '1 second', "
        "now() + interval '1 second') RETURNING id",
        (d.conjunto, zona, unidad, d.propietario.id),
    )
    resultado = await ejecutar_tareas_periodicas(dependencias)
    assert resultado["facturasElectronicas"] == 1
    assert (await ejecutar_tareas_periodicas(dependencias))["facturasElectronicas"] == 0

    facturas = await cliente.get(
        "/api/v1/contabilidad/facturas?estado=PENDIENTE", headers=d.de(d.admin)
    )
    assert facturas.status_code == 200, facturas.text
    [factura] = facturas.json()
    assert factura["origenId"] == str(reserva)
    assert (factura["base"], factura["iva"], factura["total"]) == (100_000, 19_000, 119_000)
    assert factura["adquirienteDocumento"] == "1020304050"


async def test_cada_cobro_gravado_tiene_su_factura_aceptada_o_rechazada_visible(
    cliente: httpx.AsyncClient,
    escenario: Escenario,
    dependencias: Dependencias,
    facturador: ProveedorFacturacionEnMemoria,
) -> None:
    d = await _operaciones_del_mes(cliente, escenario)
    concepto = escenario.documento(d.conjunto, d.admin)
    activada = await _cambiar(
        cliente,
        d,
        {
            "contabilidad.facturacion_electronica": True,
            "contabilidad.porcentaje_iva": "19",
            "contabilidad.concepto_tributario": str(concepto),
            "contabilidad.gravar_zonas_comunes": True,
            **cuenta_factus(facturador),
        },
    )
    assert activada.status_code == 201, activada.text
    zona, unidad = escenario.consultar(
        "SELECT ARRAY[r.zona_comun_id, r.unidad_id]::text[] FROM reservas_zona r "
        "WHERE r.conjunto_id = %s",
        (d.conjunto,),
    )
    reservas = [
        str(
            escenario.consultar(
                "INSERT INTO reservas_zona (conjunto_id, zona_comun_id, unidad_id, solicitante_id, "
                "fecha_reserva, hora_inicio, hora_fin, asistentes, valor, estado, "
                "acepto_reglamento, actualizada_en, pagada_en) VALUES (%s, %s, %s, %s, "
                "current_date + %s, '10:00', '14:00', 20, 119000, 'CONFIRMADA', true, "
                "now() + interval '1 second', now() + interval '1 second') RETURNING id",
                (d.conjunto, zona, unidad, d.propietario.id, dias),
            )
        )
        for dias in (10, 11)
    ]
    assert (await ejecutar_tareas_periodicas(dependencias))["facturasElectronicas"] == 2

    async def listar(estado: str | None = None) -> list[dict[str, Any]]:
        respuesta = await cliente.get(
            "/api/v1/contabilidad/facturas",
            headers=d.de(d.admin),
            params={"estado": estado} if estado else {},
        )
        assert respuesta.status_code == 200, respuesta.text
        facturas: list[dict[str, Any]] = respuesta.json()
        return facturas

    # Una factura por cobro gravado, sin duplicados.
    todas = await listar()
    assert sorted(f["origenId"] for f in todas) == sorted(reservas)
    por_reserva = {f["origenId"]: f["id"] for f in todas}

    # Respuesta del proveedor tecnológico: una aceptada con su CUFE y otra rechazada.
    aceptada, rechazada_id = (por_reserva[r] for r in reservas)
    referencia_rechazada = next(f["referencia"] for f in todas if f["id"] == rechazada_id)
    facturador.por_referencia[referencia_rechazada] = [
        rechazada("FAK24", "NIT del adquiriente inválido")
    ]
    assert await enviar_facturas_electronicas(dependencias) == 2
    assert await listar("PENDIENTE") == []
    [vista_aceptada] = await listar("ACEPTADA")
    referencia_aceptada = next(f["referencia"] for f in todas if f["id"] == aceptada)
    assert (vista_aceptada["id"], vista_aceptada["cufe"]) == (
        aceptada,
        f"cufe-{referencia_aceptada}",
    )
    assert vista_aceptada["numero"].startswith("SETP")
    [vista_rechazada] = await listar("RECHAZADA")
    assert (vista_rechazada["id"], vista_rechazada["cufe"]) == (rechazada_id, None)
    # El error queda visible para la administración.
    assert vista_rechazada["detalleRechazo"] == (
        "Documento con errores; FAK24: Rechazo: NIT del adquiriente inválido"
    )
    assert vista_aceptada["detalleRechazo"] is None
    assert {f["estado"] for f in await listar()} == {"ACEPTADA", "RECHAZADA"}
    # La tarea no vuelve a registrar facturas para cobros que ya tienen la suya.
    assert (await ejecutar_tareas_periodicas(dependencias))["facturasElectronicas"] == 0


async def test_el_pago_se_contabiliza_en_el_mes_en_que_se_aprueba(
    cliente: httpx.AsyncClient, escenario: Escenario, almacen: AlmacenEnMemoria
) -> None:
    """Un pago declarado en un mes y aprobado en el siguiente entra, con su imputación, en el
    mes de la aprobación: no se pierde si su mes ya se había exportado."""
    d = await _operaciones_del_mes(cliente, escenario)
    inicio, _ = _mes_anterior()
    unidad, cuenta = escenario.consultar(
        "SELECT ARRAY[unidad_id, id]::text[] FROM cuentas_cobro WHERE conjunto_id = %s",
        (d.conjunto,),
    )
    aprobado_en = datetime.combine(inicio, datetime.min.time(), _ZONA) + timedelta(days=2)
    # Recibo 2: pagado el mes antepasado, aprobado el mes pasado. Recibo 3: pagado el mes
    # pasado, aprobado este mes (se exportará con este mes).
    for numero, fecha_pago, resuelto_en in (
        (2, inicio - timedelta(days=3), aprobado_en),
        (3, inicio + timedelta(days=5), datetime.now(_ZONA)),
    ):
        pago = escenario.consultar(
            "INSERT INTO pagos_cuota (conjunto_id, unidad_id, registrado_por_id, monto, canal, "
            "metodo, estado, fecha_pago, anio_recibo, numero_recibo, resuelto_en, creado_en) "
            "VALUES (%s, %s, %s, 30000, 'EFECTIVO', 'EFECTIVO', 'APROBADO', %s, %s, %s, %s, "
            "now()) RETURNING id",
            (d.conjunto, unidad, d.admin.id, fecha_pago, inicio.year, numero, resuelto_en),
        )
        escenario.consultar(
            "INSERT INTO aplicaciones_pago (pago_id, cuenta_cobro_id, monto_interes, "
            "monto_capital, fecha, creada_en) VALUES (%s, %s, 0, 30000, %s, %s) RETURNING id",
            (pago, cuenta, resuelto_en.date(), resuelto_en),
        )
    escenario.consultar(
        "UPDATE configuracion_cartera SET intereses_liquidados_hasta = current_date "
        "WHERE conjunto_id = %s RETURNING conjunto_id",
        (d.conjunto,),
    )
    assert (await _cambiar(cliente, d, _mapeos(d))).status_code == 201
    generada = await cliente.post(
        "/api/v1/contabilidad/exportaciones", headers=d.de(d.admin), json={"periodo": d.periodo}
    )
    assert generada.status_code == 201, generada.text
    texto = _contenido(almacen, generada.json()["url"]).decode("utf-8-sig")
    filas = list(csv.DictReader(io.StringIO(texto), delimiter=";"))
    recibo_2 = [f for f in filas if f["Descripción asiento"] == f"Recibo de pago {inicio.year}-2"]
    assert {(f["Cuenta"], f["Débito"], f["Crédito"]) for f in recibo_2} == {
        ("11050501", "30000", "0"),
        ("13050501", "0", "30000"),
    }
    assert {f["Fecha"] for f in recibo_2} == {aprobado_en.date().isoformat()}
    assert not any(f"{inicio.year}-3" in f["Descripción asiento"] for f in filas)
    assert not any("Aplicación de saldo" in f["Descripción"] for f in filas)
    assert sum(int(f["Débito"]) for f in filas) == sum(int(f["Crédito"]) for f in filas)
