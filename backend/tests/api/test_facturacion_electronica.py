"""Fase 11: facturación electrónica real con el proveedor tecnológico (Factus).

El proveedor se reemplaza por un doble en memoria que responde con la forma documentada de
la API; las pruebas contra el sandbox real se hacen con el comando de la CLI."""

from dataclasses import dataclass
from typing import Any
from uuid import UUID

import httpx

from app.api.deps import Dependencias
from app.domain.facturacion_electronica import RespuestaProveedor
from app.main import ejecutar_tareas_periodicas, enviar_facturas_electronicas
from tests.api.test_contabilidad import Datos, _cambiar, _operaciones_del_mes, cuenta_factus
from tests.conftest import Escenario
from tests.dobles import AlmacenSecretosEnMemoria, ProveedorFacturacionEnMemoria, rechazada

_FACTURAS = "/api/v1/contabilidad/facturas"


@dataclass
class Facturacion:
    d: Datos
    reservas: list[str]

    async def facturas(self, cliente: httpx.AsyncClient) -> list[dict[str, Any]]:
        respuesta = await cliente.get(_FACTURAS, headers=self.d.de(self.d.admin))
        assert respuesta.status_code == 200, respuesta.text
        facturas: list[dict[str, Any]] = respuesta.json()
        return facturas

    async def de_reserva(self, cliente: httpx.AsyncClient, indice: int = 0) -> dict[str, Any]:
        return next(
            f for f in await self.facturas(cliente) if f["origenId"] == self.reservas[indice]
        )


async def _con_facturas(
    cliente: httpx.AsyncClient,
    escenario: Escenario,
    dependencias: Dependencias,
    facturador: ProveedorFacturacionEnMemoria,
    cantidad: int = 1,
) -> Facturacion:
    """Activa la facturación con una cuenta de Factus y registra ``cantidad`` facturas de
    reservas de zona común (sin enviarlas)."""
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
            "contabilidad.factus_rango_factura": 8,
            "contabilidad.factus_rango_nota_credito": 9,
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
                "acepto_reglamento, actualizada_en) VALUES (%s, %s, %s, %s, current_date + %s, "
                "'10:00', '14:00', 20, 119000, 'CONFIRMADA', true, "
                "now() + interval '1 second') RETURNING id",
                (d.conjunto, zona, unidad, d.propietario.id, 10 + i),
            )
        )
        for i in range(cantidad)
    ]
    resultado = await ejecutar_tareas_periodicas(dependencias)
    assert resultado["facturasElectronicas"] == cantidad
    return Facturacion(d, reservas)


async def test_la_cuenta_de_factus_se_prueba_y_queda_en_secrets_manager(
    cliente: httpx.AsyncClient,
    escenario: Escenario,
    facturador: ProveedorFacturacionEnMemoria,
    secretos: AlmacenSecretosEnMemoria,
) -> None:
    d = await _operaciones_del_mes(cliente, escenario)
    cuenta = cuenta_factus(facturador)

    facturador.credenciales_validas = False
    malas = await _cambiar(cliente, d, cuenta)
    assert malas.status_code == 422, malas.text
    facturador.credenciales_validas = True

    rango_inexistente = await _cambiar(
        cliente, d, {**cuenta, "contabilidad.factus_rango_factura": 99}
    )
    assert rango_inexistente.status_code == 422, rango_inexistente.text
    assert "99" in rango_inexistente.json()["mensaje"]
    assert secretos.secretos == {}

    concepto = escenario.documento(d.conjunto, d.admin)
    sin_cuenta = await _cambiar(
        cliente,
        d,
        {
            "contabilidad.facturacion_electronica": True,
            "contabilidad.porcentaje_iva": "19",
            "contabilidad.concepto_tributario": str(concepto),
        },
    )
    assert sin_cuenta.status_code == 422, sin_cuenta.text
    assert "cuenta de Factus" in sin_cuenta.json()["mensaje"]

    guardada = await _cambiar(cliente, d, cuenta)
    assert guardada.status_code == 201, guardada.text
    [(referencia, valores)] = secretos.secretos.items()
    assert valores["clientSecret"] == "secreto-de-pruebas"
    assert valores["contrasena"] == "clave-de-pruebas"
    # Ni la solicitud aprobada ni la configuración exponen los secretos.
    assert "secreto-de-pruebas" not in guardada.text
    assert "clave-de-pruebas" not in guardada.text
    configuracion = await cliente.get("/api/v1/configuracion", headers=d.de(d.admin))
    assert configuracion.status_code == 200, configuracion.text
    assert "secreto-de-pruebas" not in configuracion.text
    assert "clave-de-pruebas" not in configuracion.text
    assert (
        escenario.consultar(
            "SELECT factus_secreto_ref FROM configuracion_contable WHERE conjunto_id = %s",
            (d.conjunto,),
        )
        == referencia
    )


async def test_la_factura_aceptada_queda_con_numero_cufe_y_enlace(
    cliente: httpx.AsyncClient,
    escenario: Escenario,
    dependencias: Dependencias,
    facturador: ProveedorFacturacionEnMemoria,
) -> None:
    f = await _con_facturas(cliente, escenario, dependencias, facturador)
    pendiente = await f.de_reserva(cliente)
    assert pendiente["estado"] == "PENDIENTE"
    assert pendiente["descripcion"].startswith("Alquiler ")
    assert pendiente["adquirienteTipo"] == "PERSONA_NATURAL"
    assert pendiente["referencia"] == "TC-FE-" + pendiente["id"].replace("-", "")

    assert await enviar_facturas_electronicas(dependencias) == 1
    assert await enviar_facturas_electronicas(dependencias) == 0

    [(tipo, cuenta, cuerpo)] = facturador.emitidas
    assert tipo == "factura"
    assert (cuenta.client_id, cuenta.usuario) == (
        "cliente-de-pruebas",
        "facturador@pruebas.invalid",
    )
    assert cuerpo["reference_code"] == pendiente["referencia"]
    assert cuerpo["numbering_range_id"] == 8
    [item] = cuerpo["items"]  # type: ignore[misc]
    # 119.000 con IVA del 19 %: el precio sin impuesto es 100.000.
    assert item["price"] == "100000.00"
    assert item["taxes"] == [{"code": "01", "rate": "19.00"}]
    aceptada = await f.de_reserva(cliente)
    assert aceptada["estado"] == "ACEPTADA"
    assert aceptada["numero"] == "SETP1"
    assert aceptada["cufe"] == f"cufe-{pendiente['referencia']}"
    assert aceptada["urlPublica"].startswith("https://")
    assert aceptada["modo"] == "PRUEBAS"
    assert aceptada["validadaEn"] is not None


async def test_el_rechazo_se_elimina_avisa_y_se_reenvia_corregido(
    cliente: httpx.AsyncClient,
    escenario: Escenario,
    dependencias: Dependencias,
    facturador: ProveedorFacturacionEnMemoria,
) -> None:
    f = await _con_facturas(cliente, escenario, dependencias, facturador)
    factura = await f.de_reserva(cliente)
    facturador.respuestas.append(rechazada("FAK24", "NIT del adquiriente inválido"))
    assert await enviar_facturas_electronicas(dependencias) == 1

    rechazo = await f.de_reserva(cliente)
    assert rechazo["estado"] == "RECHAZADA"
    assert "FAK24" in rechazo["detalleRechazo"]
    # Se elimina en el proveedor para que no bloquee los siguientes documentos.
    assert facturador.eliminadas == [("factura", factura["referencia"])]
    # La administración recibe el aviso.
    assert (
        escenario.consultar(
            "SELECT count(*) FROM envios_correo WHERE conjunto_id = %s AND tipo = %s",
            (f.d.conjunto, "FACTURA_ELECTRONICA_RECHAZADA"),
        )
        == 1
    )
    # No se vuelve a enviar sola.
    assert await enviar_facturas_electronicas(dependencias) == 0

    ruta = f"{_FACTURAS}/{factura['id']}/reenviar"
    juridica = {
        "tipo": "PERSONA_JURIDICA",
        "documento": "900.123.456-8",
        "nombre": "Eventos  del Norte SAS",
        "correo": "facturas@example.com",
    }
    sin_rol = await cliente.post(
        ruta, headers=f.d.de(f.d.propietario), json={"adquiriente": juridica}
    )
    assert sin_rol.status_code == 403, sin_rol.text
    invalido = await cliente.post(
        ruta,
        headers=f.d.de(f.d.admin),
        json={"adquiriente": {**juridica, "documento": "900.123.456-7"}},
    )
    assert invalido.status_code == 422, invalido.text
    assert "dígito de verificación" in invalido.json()["mensaje"]

    reenviada = await cliente.post(ruta, headers=f.d.de(f.d.admin), json={"adquiriente": juridica})
    assert reenviada.status_code == 200, reenviada.text
    cuerpo = reenviada.json()
    assert cuerpo["estado"] == "PENDIENTE"
    assert cuerpo["referencia"] == f"{factura['referencia']}-1"
    assert (cuerpo["adquirienteTipo"], cuerpo["adquirienteDocumento"]) == (
        "PERSONA_JURIDICA",
        "900123456",
    )
    assert cuerpo["adquirienteNombre"] == "Eventos del Norte SAS"

    assert await enviar_facturas_electronicas(dependencias) == 1
    _, _, enviado = facturador.emitidas[-1]
    assert enviado["reference_code"] == f"{factura['referencia']}-1"
    assert enviado["customer"]["company"] == "Eventos del Norte SAS"  # type: ignore[index]
    assert enviado["send_email"] is True
    assert (await f.de_reserva(cliente))["estado"] == "ACEPTADA"

    otra_vez = await cliente.post(ruta, headers=f.d.de(f.d.admin), json={"adquiriente": juridica})
    assert otra_vez.status_code == 409, otra_vez.text


async def test_la_falla_temporal_se_reintenta_con_la_misma_referencia(
    cliente: httpx.AsyncClient,
    escenario: Escenario,
    dependencias: Dependencias,
    facturador: ProveedorFacturacionEnMemoria,
) -> None:
    f = await _con_facturas(cliente, escenario, dependencias, facturador)
    facturador.respuestas.extend(
        [
            RespuestaProveedor(None, None, "Tiempo de espera agotado"),
            RespuestaProveedor(503, {"message": "Servicio no disponible"}),
        ]
    )
    assert await enviar_facturas_electronicas(dependencias) == 1
    pendiente = await f.de_reserva(cliente)
    assert pendiente["estado"] == "PENDIENTE"
    assert pendiente["intentos"] == 1
    assert "Tiempo de espera" in pendiente["ultimoError"]
    assert pendiente["proximoIntento"] is not None
    # Espera antes de reintentar.
    assert await enviar_facturas_electronicas(dependencias) == 0

    def vencer_espera() -> None:
        escenario.consultar(
            "UPDATE facturas_electronicas SET proximo_intento = now() - interval '1 minute' "
            "WHERE id = %s RETURNING id",
            (pendiente["id"],),
        )

    vencer_espera()
    assert await enviar_facturas_electronicas(dependencias) == 1
    assert (await f.de_reserva(cliente))["intentos"] == 2
    vencer_espera()
    assert await enviar_facturas_electronicas(dependencias) == 1
    aceptada = await f.de_reserva(cliente)
    assert aceptada["estado"] == "ACEPTADA"
    assert aceptada["intentos"] == 3
    referencias = {cuerpo["reference_code"] for _, _, cuerpo in facturador.emitidas}
    assert referencias == {pendiente["referencia"]}
    assert facturador.eliminadas == []


async def test_anular_una_factura_aceptada_emite_nota_credito(
    cliente: httpx.AsyncClient,
    escenario: Escenario,
    dependencias: Dependencias,
    facturador: ProveedorFacturacionEnMemoria,
) -> None:
    f = await _con_facturas(cliente, escenario, dependencias, facturador)
    assert await enviar_facturas_electronicas(dependencias) == 1
    factura = await f.de_reserva(cliente)
    ruta = f"{_FACTURAS}/{factura['id']}/anular"

    corto = await cliente.post(ruta, headers=f.d.de(f.d.admin), json={"motivo": "no"})
    assert corto.status_code == 422, corto.text
    sin_rol = await cliente.post(
        ruta, headers=f.d.de(f.d.propietario), json={"motivo": "Cobro duplicado"}
    )
    assert sin_rol.status_code == 403, sin_rol.text

    anulada = await cliente.post(
        ruta, headers=f.d.de(f.d.admin), json={"motivo": "Cobro duplicado"}
    )
    assert anulada.status_code == 200, anulada.text
    nota = anulada.json()["notaCredito"]
    assert anulada.json()["estado"] == "ACEPTADA"
    assert (nota["estado"], nota["motivo"]) == ("PENDIENTE", "Cobro duplicado")
    duplicada = await cliente.post(
        ruta, headers=f.d.de(f.d.admin), json={"motivo": "Cobro duplicado"}
    )
    assert duplicada.status_code == 409, duplicada.text

    assert await enviar_facturas_electronicas(dependencias) == 1
    tipo, _, cuerpo = facturador.emitidas[-1]
    assert tipo == "nota"
    assert cuerpo["bill_number"] == factura["numero"]
    assert cuerpo["correction_concept_code"] == "2"
    assert cuerpo["numbering_range_id"] == 9
    final = await f.de_reserva(cliente)
    assert final["estado"] == "ANULADA"
    assert final["anuladaEn"] is not None
    assert final["notaCredito"]["estado"] == "ACEPTADA"
    assert final["notaCredito"]["numero"] == "NC1"
    assert final["notaCredito"]["solicitadaPorNombre"] is not None


async def test_anular_una_pendiente_no_la_envia(
    cliente: httpx.AsyncClient,
    escenario: Escenario,
    dependencias: Dependencias,
    facturador: ProveedorFacturacionEnMemoria,
) -> None:
    f = await _con_facturas(cliente, escenario, dependencias, facturador)
    factura = await f.de_reserva(cliente)
    anulada = await cliente.post(
        f"{_FACTURAS}/{factura['id']}/anular",
        headers=f.d.de(f.d.admin),
        json={"motivo": "Ingreso registrado por error"},
    )
    assert anulada.status_code == 200, anulada.text
    assert anulada.json()["estado"] == "ANULADA"
    assert anulada.json()["notaCredito"] is None
    assert await enviar_facturas_electronicas(dependencias) == 0
    assert facturador.emitidas == []


async def test_la_nota_credito_rechazada_se_reenvia(
    cliente: httpx.AsyncClient,
    escenario: Escenario,
    dependencias: Dependencias,
    facturador: ProveedorFacturacionEnMemoria,
) -> None:
    f = await _con_facturas(cliente, escenario, dependencias, facturador)
    assert await enviar_facturas_electronicas(dependencias) == 1
    factura = await f.de_reserva(cliente)
    anular = await cliente.post(
        f"{_FACTURAS}/{factura['id']}/anular",
        headers=f.d.de(f.d.admin),
        json={"motivo": "Cobro duplicado"},
    )
    assert anular.status_code == 200, anular.text
    facturador.respuestas.append(rechazada("CAJ02", "Concepto de corrección inválido"))
    assert await enviar_facturas_electronicas(dependencias) == 1
    rechazo = await f.de_reserva(cliente)
    assert rechazo["estado"] == "ACEPTADA"
    nota = rechazo["notaCredito"]
    assert nota["estado"] == "RECHAZADA"
    assert facturador.eliminadas == [("nota", nota["referencia"])]

    ruta = f"{_FACTURAS}/{factura['id']}/nota-credito/reenviar"
    reenvio = await cliente.post(ruta, headers=f.d.de(f.d.admin))
    assert reenvio.status_code == 200, reenvio.text
    assert reenvio.json()["notaCredito"]["referencia"] == f"{nota['referencia']}-1"
    assert await enviar_facturas_electronicas(dependencias) == 1
    assert (await f.de_reserva(cliente))["estado"] == "ANULADA"
    otra_vez = await cliente.post(ruta, headers=f.d.de(f.d.admin))
    assert otra_vez.status_code == 409, otra_vez.text


async def test_cancelar_una_reserva_anula_su_factura(
    cliente: httpx.AsyncClient,
    escenario: Escenario,
    dependencias: Dependencias,
    facturador: ProveedorFacturacionEnMemoria,
) -> None:
    f = await _con_facturas(cliente, escenario, dependencias, facturador, cantidad=2)
    assert await enviar_facturas_electronicas(dependencias) == 2
    for indice in (0, 1):
        cancelada = await cliente.post(
            f"/api/v1/reservas/{f.reservas[indice]}/cancelar",
            headers=f.d.de(f.d.admin),
            json={"motivo": "Cierre de la zona por mantenimiento"},
        )
        assert cancelada.status_code == 200, cancelada.text
        nota = (await f.de_reserva(cliente, indice))["notaCredito"]
        assert nota["estado"] == "PENDIENTE"
        assert nota["solicitadaPorNombre"] is None
        assert "Cierre de la zona" in nota["motivo"]
    # Un documento a la vez por conjunto: las dos notas salen en orden.
    assert await enviar_facturas_electronicas(dependencias) == 2
    assert {(await f.de_reserva(cliente, i))["estado"] for i in (0, 1)} == {"ANULADA"}


async def test_otro_conjunto_no_ve_ni_anula_las_facturas(
    cliente: httpx.AsyncClient,
    escenario: Escenario,
    dependencias: Dependencias,
    facturador: ProveedorFacturacionEnMemoria,
) -> None:
    f = await _con_facturas(cliente, escenario, dependencias, facturador)
    factura = await f.de_reserva(cliente)
    otro = await _operaciones_del_mes(cliente, escenario)
    ajena = await cliente.post(
        f"{_FACTURAS}/{factura['id']}/anular",
        headers=otro.de(otro.admin),
        json={"motivo": "Intento desde otro conjunto"},
    )
    assert ajena.status_code == 404, ajena.text
    assert UUID(factura["id"]) not in {
        UUID(x["id"]) for x in (await cliente.get(_FACTURAS, headers=otro.de(otro.admin))).json()
    }
