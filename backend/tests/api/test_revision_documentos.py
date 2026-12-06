"""Revisión del módulo de documentos, archivos y notificaciones (migración 0030).

Las pruebas no dependen de la hora: las esperas de los reintentos se simulan moviendo en la
base el momento del siguiente intento (o del abandono), no adelantando el reloj."""

import contextlib
import io
import json
from collections.abc import Callable
from datetime import timedelta
from uuid import UUID

import httpx
import pytest
from PIL import Image

from app.api.deps import Dependencias
from app.application.archivos import PDF_O_IMAGEN, SOLO_PDF, guardar_archivo
from app.application.cuentas import deshabilitar_si_sin_membresias
from app.application.documentos_pdf import (
    ResultadoTrabajo,
    ServicioDocumentos,
    entidad_informe,
    informe_recaudo,
    procesar_mensaje,
)
from app.application.efectos import EfectosDiferidos
from app.application.eventos_correo import registrar_evento
from app.domain.cartera import inicio_periodo, periodo_de
from app.domain.entidades import NuevoCorreo, Usuario
from app.domain.enums import Rol, TipoDocumentoGenerado, TipoResidente
from app.domain.puertos import AvisoInmediato, GeneradorPdf, UnidadDeTrabajo
from app.main import (
    despachar_cola,
    ejecutar_tareas_periodicas,
    procesar_avisos_push,
    relevar_documentos,
)
from tests.api.test_cartera import Conjunto, _conjunto, _facturar, _hoy
from tests.conftest import URL_APP_PRUEBAS, Escenario, Persona
from tests.dobles import (
    AlmacenEnMemoria,
    CanalPushEnMemoria,
    EnviadorEnMemoria,
    ProveedorIdentidadEnMemoria,
)

ENDPOINT = "https://push-de-pruebas.invalid/suscripcion/"
LLAVES = {"p256dh": "B" * 87, "auth": "a" * 22}


class _GeneradorEspia:
    """Registra los datos de cada PDF y falla para los que indique ``falla_si``."""

    def __init__(self, real: GeneradorPdf) -> None:
        self._real = real
        self.datos: list[dict[str, object]] = []
        self.falla_si: Callable[[dict[str, object]], bool] = lambda _datos: False

    def generar(self, plantilla: str, datos: dict[str, object]) -> bytes:
        if self.falla_si(datos):
            raise RuntimeError("El generador de pruebas falló")
        self.datos.append(datos)
        return self._real.generar(plantilla, datos)


@pytest.fixture
def espia(
    dependencias: Dependencias, almacen: AlmacenEnMemoria, monkeypatch: pytest.MonkeyPatch
) -> _GeneradorEspia:
    generador = _GeneradorEspia(dependencias.generador_pdf)
    servicio = ServicioDocumentos(generador, almacen, dependencias.reloj, URL_APP_PRUEBAS)
    monkeypatch.setattr(dependencias, "documentos", servicio)
    return generador


def _cuenta(datos: dict[str, object]) -> dict[str, object]:
    cuenta = datos.get("cuenta")
    return cuenta if isinstance(cuenta, dict) else {}


def _jpeg_con_exif() -> bytes:
    exif = Image.Exif()
    exif[0x010F] = "Fabricante del teléfono"
    exif[0x0110] = "Modelo del teléfono"
    salida = io.BytesIO()
    Image.new("RGB", (8, 8), (10, 120, 200)).save(salida, format="JPEG", exif=exif.tobytes())
    return salida.getvalue()


def _residente(
    escenario: Escenario, c: Conjunto, tipo: TipoResidente, inicio: int, fin: int
) -> Persona:
    """Residente de la unidad 101 con membresía de ``inicio`` a ``fin`` (días desde hoy)."""
    persona = escenario.con_consentimiento(escenario.persona(), c.politica)
    escenario.consultar(
        "INSERT INTO membresias (usuario_id, conjunto_id, unidad_id, rol, tipo_residente, "
        "reside_en_unidad, fecha_inicio, fecha_fin) VALUES (%s, %s, %s, 'RESIDENT', %s, true, "
        "current_date + %s, current_date + %s) RETURNING id",
        (persona.id, c.id, c.unidad, str(tipo), inicio, fin),
    )
    return persona


# -- 1. PDF de la cuenta de cobro -------------------------------------------------------------


async def test_cuenta_de_cobro_sin_deudas_previas_al_arriendo_y_solo_destinatarios_vigentes(
    cliente: httpx.AsyncClient,
    escenario: Escenario,
    dependencias: Dependencias,
    espia: _GeneradorEspia,
) -> None:
    c = await _conjunto(cliente, escenario)
    actual = periodo_de(_hoy())
    anterior = periodo_de(inicio_periodo(actual) - timedelta(days=1))
    for periodo in (anterior, actual):
        respuesta = await cliente.post(
            "/api/v1/cartera/facturacion",
            headers=c.admin.encabezados(c.id),
            json={"periodo": periodo},
        )
        assert respuesta.status_code == 200, respuesta.text
    # El arriendo vigente empieza hoy; un antiguo propietario ya entregó la unidad; otro tiene
    # la cuenta deshabilitada.
    arrendatario = _residente(escenario, c, TipoResidente.ARRENDATARIO, 0, 365)
    antiguo = _residente(escenario, c, TipoResidente.PROPIETARIO, -400, -30)
    inactivo = escenario.con_consentimiento(escenario.persona(), c.politica)
    escenario.membresia(inactivo, c.id, Rol.RESIDENT, c.unidad, TipoResidente.PROPIETARIO)
    escenario.consultar(
        "UPDATE usuarios SET activo = false WHERE id = %s RETURNING id", (inactivo.id,)
    )

    assert await relevar_documentos(dependencias) == 4
    cuentas = {(str(_cuenta(d)["unidad"]), _cuenta(d)["periodo"]): d for d in espia.datos}
    (unidad_101,) = {u for u, p in cuentas if p == actual and "101" in u}
    (unidad_102,) = {u for u, p in cuentas if p == actual and "102" in u}
    # Con arrendatario: la cuenta no muestra la deuda del periodo anterior a su arriendo.
    del_arriendo = cuentas[(unidad_101, actual)]
    assert del_arriendo["anteriores"] == []
    assert del_arriendo["saldo_anterior"] == 0
    assert del_arriendo["total_a_pagar"] == _cuenta(del_arriendo)["saldo"]
    # Sin arrendatario: la deuda anterior sí aparece.
    sin_arriendo = cuentas[(unidad_102, actual)]
    assert [a["periodo"] for a in sin_arriendo["anteriores"]] == [anterior]  # type: ignore[attr-defined]

    await despachar_cola(dependencias)
    admin = c.admin.encabezados(c.id)
    documentos = (await cliente.get("/api/v1/cartera/documentos", headers=admin)).json()
    lista = (await cliente.get("/api/v1/cartera/cuentas", headers=admin)).json()
    cuenta_id = next(
        x["id"] for x in lista if x["unidadId"] == str(c.unidad) and x["periodo"] == actual
    )
    documento = next(d for d in documentos if d["entidadId"] == cuenta_id)
    destinatarios = {e["destinatario"] for e in documento["envios"]}
    assert destinatarios == {c.residente.email, arrendatario.email}
    assert antiguo.email not in destinatarios
    assert inactivo.email not in destinatarios


# -- 2. Generación idempotente con reintentos ---------------------------------------------------


async def test_trabajo_fallido_reintenta_con_espera_y_no_bloquea_a_los_demas(
    cliente: httpx.AsyncClient,
    escenario: Escenario,
    dependencias: Dependencias,
    espia: _GeneradorEspia,
) -> None:
    c = await _conjunto(cliente, escenario)
    espia.falla_si = lambda datos: "101" in str(_cuenta(datos).get("unidad"))
    await _facturar(cliente, c)
    # El trabajo de la 101 falla; el de la 102 se genera igual.
    assert await relevar_documentos(dependencias) == 1
    consulta = (
        "SELECT estado || ':' || intentos || ':' || (siguiente_intento_en > now())::text "
        "|| ':' || (ultimo_error IS NOT NULL)::text FROM trabajos_documento "
        "WHERE conjunto_id = %s AND estado <> 'PROCESADO'"
    )
    assert escenario.consultar(consulta, (c.id,)) == "PENDIENTE:1:true:true"
    # Aún no le toca: el relevo no lo repite de inmediato.
    assert await relevar_documentos(dependencias) == 0
    # Pasó la espera y es su último intento: queda FALLIDO y no se reintenta más.
    escenario.consultar(
        "UPDATE trabajos_documento SET intentos = 4, siguiente_intento_en = now() - "
        "interval '1 second' WHERE conjunto_id = %s AND estado = 'PENDIENTE' RETURNING id",
        (c.id,),
    )
    assert await relevar_documentos(dependencias) == 0
    assert (
        escenario.consultar(
            "SELECT estado || ':' || intentos FROM trabajos_documento "
            "WHERE conjunto_id = %s AND estado <> 'PROCESADO'",
            (c.id,),
        )
        == "FALLIDO:5"
    )
    espia.falla_si = lambda _datos: False
    assert await relevar_documentos(dependencias) == 0
    assert (
        escenario.consultar(
            "SELECT count(*) FROM documentos_generados WHERE conjunto_id = %s", (c.id,)
        )
        == 1
    )


async def test_mensaje_repetido_del_worker_no_genera_otra_version(
    cliente: httpx.AsyncClient,
    escenario: Escenario,
    dependencias: Dependencias,
    espia: _GeneradorEspia,
) -> None:
    c = await _conjunto(cliente, escenario)
    await _facturar(cliente, c)
    # Con cola: el relevo publica los trabajos y el worker procesa cada mensaje.
    escenario.consultar(
        "WITH t AS (UPDATE trabajos_documento SET publicado_en = now() WHERE conjunto_id = %s "
        "RETURNING 1) SELECT count(*) FROM t",
        (c.id,),
    )
    trabajos = [
        UUID(x)
        for x in escenario.consultar(
            "SELECT array_agg(id::text ORDER BY creado_en) FROM trabajos_documento "
            "WHERE conjunto_id = %s",
            (c.id,),
        )
    ]
    politica = dependencias.reintentos_documentos

    async def procesar(trabajo_id: UUID) -> ResultadoTrabajo:
        async def uno(uow: UnidadDeTrabajo) -> ResultadoTrabajo:
            return await procesar_mensaje(
                uow, dependencias.documentos, trabajo_id, politica, dependencias.reloj
            )

        return await dependencias.en_transaccion(uno)

    assert await procesar(trabajos[0]) == ResultadoTrabajo.PROCESADO
    assert await procesar(trabajos[0]) == ResultadoTrabajo.OMITIDO
    # Un fallo en el worker deja el trabajo sin publicar hasta su siguiente intento: un
    # mensaje repetido mientras tanto no lo adelanta, y el relevo lo publicará de nuevo.
    espia.falla_si = lambda _datos: True
    assert await procesar(trabajos[1]) == ResultadoTrabajo.REINTENTAR
    assert await procesar(trabajos[1]) == ResultadoTrabajo.OMITIDO
    assert (
        escenario.consultar(
            "SELECT (publicado_en IS NULL)::text || ':' || intentos FROM trabajos_documento "
            "WHERE id = %s",
            (trabajos[1],),
        )
        == "true:1"
    )
    assert (
        escenario.consultar(
            "SELECT count(*) FROM documentos_generados WHERE conjunto_id = %s", (c.id,)
        )
        == 1
    )
    assert (
        escenario.consultar(
            "SELECT count(*) FROM envios_correo WHERE conjunto_id = %s AND tipo = 'CUENTA_COBRO'",
            (c.id,),
        )
        == 1
    )


# -- 4 y 10. Archivos: compensación y metadatos -------------------------------------------------


async def test_archivo_subido_se_borra_si_la_transaccion_se_revierte(
    escenario: Escenario, dependencias: Dependencias, almacen: AlmacenEnMemoria
) -> None:
    super_admin = escenario.persona(super_admin=True)
    conjunto = escenario.conjunto(super_admin)
    pdf = b"%PDF-1.4 archivo de pruebas"

    async def guardar(uow: UnidadDeTrabajo, nombre: str) -> str:
        archivo = await guardar_archivo(
            uow, almacen, conjunto, None, "pruebas", nombre, pdf, SOLO_PDF, 1000
        )
        return archivo.llave

    with pytest.raises(RuntimeError):
        async with dependencias.transaccion() as uow:
            await guardar(uow, "revertido.pdf")
            assert len(almacen.objetos) == 1
            raise RuntimeError("falla después de subir el archivo")
    assert almacen.objetos == {}

    async with dependencias.transaccion() as uow:
        with contextlib.suppress(RuntimeError):
            async with uow.punto_de_guardado():
                await guardar(uow, "del-punto.pdf")
                raise RuntimeError("falla dentro del punto de guardado")
        conservado = await guardar(uow, "conservado.pdf")
    assert list(almacen.objetos) == [conservado]
    assert (
        escenario.consultar("SELECT count(*) FROM archivos WHERE conjunto_id = %s", (conjunto,))
        == 1
    )

    # Las fotos se guardan sin metadatos: sin limpiador solo se admiten si se pide conservarlas.
    async with dependencias.transaccion() as uow:
        with pytest.raises(ValueError, match="limpiador"):
            await guardar_archivo(
                uow, almacen, conjunto, None, "pruebas", "f.jpg", pdf, PDF_O_IMAGEN, 1000
            )


async def test_fotos_sin_exif_por_defecto_y_soportes_contables_intactos(
    cliente: httpx.AsyncClient,
    escenario: Escenario,
    almacen: AlmacenEnMemoria,
) -> None:
    c = await _conjunto(cliente, escenario)
    guarda = escenario.con_consentimiento(escenario.persona(), c.politica)
    escenario.membresia(guarda, c.id, Rol.GUARD)
    foto = _jpeg_con_exif()
    assert Image.open(io.BytesIO(foto)).getexif()

    registro = await cliente.post(
        "/api/v1/correspondencia",
        headers=guarda.encabezados(c.id),
        data={"unidadId": str(c.unidad), "tipo": "PAQUETE", "remitente": "Tienda"},
        files={"foto": ("paquete.jpg", foto, "image/jpeg")},
    )
    assert registro.status_code == 201, registro.text
    (guardada,) = (v for k, (v, _) in almacen.objetos.items() if "/correspondencia/" in k)
    assert guardada != foto
    assert not Image.open(io.BytesIO(guardada)).getexif()

    # El comprobante de pago es un soporte contable: se guarda tal como llegó.
    pago = await cliente.post(
        "/api/v1/cartera/pagos/comprobante",
        headers=c.residente.encabezados(c.id),
        data={
            "unidadId": str(c.unidad),
            "monto": "1000",
            "fechaPago": _hoy().isoformat(),
            "metodo": "TRANSFERENCIA",
            "referencia": "TRF-EXIF",
        },
        files={"archivo": ("comprobante.jpg", foto, "image/jpeg")},
    )
    assert pago.status_code == 201, pago.text
    assert foto in [v for v, _ in almacen.objetos.values()]


# -- 5. Informe de recaudo ------------------------------------------------------------------------


async def test_informe_de_recaudo_cualquier_dia_una_vez_por_conjunto(
    cliente: httpx.AsyncClient,
    escenario: Escenario,
    dependencias: Dependencias,
    espia: _GeneradorEspia,
) -> None:
    primero = await _conjunto(cliente, escenario)
    segundo = await _conjunto(cliente, escenario)
    nombre_primero = escenario.consultar(
        "SELECT nombre FROM conjuntos WHERE id = %s", (primero.id,)
    )
    hoy = dependencias.hoy()
    periodo = periodo_de(hoy.replace(day=1) - timedelta(days=1))

    async def informe(uow: UnidadDeTrabajo) -> int:
        return await informe_recaudo(uow, dependencias.documentos, dependencias.reloj, hoy)

    # El del primer conjunto falla: el del segundo sale igual.
    espia.falla_si = lambda datos: (
        "facturado" in datos and dict(datos["conjunto"])["nombre"] == nombre_primero  # type: ignore[call-overload]
    )
    assert await dependencias.en_transaccion(informe) == 1
    espia.falla_si = lambda _datos: False
    assert await dependencias.en_transaccion(informe) == 1
    assert await dependencias.en_transaccion(informe) == 0
    for c in (primero, segundo):
        assert (
            escenario.consultar(
                "SELECT count(*) FROM documentos_generados WHERE conjunto_id = %s "
                "AND tipo = 'INFORME_RECAUDO' AND entidad_id = %s",
                (c.id, entidad_informe(c.id, periodo)),
            )
            == 1
        )


# -- 6. Despacho de correos -----------------------------------------------------------------------


def _correo(
    escenario: Escenario,
    conjunto: UUID,
    destinatario: str,
    tomado_hace: timedelta | None = None,
) -> UUID:
    """Correo en cola o, con ``tomado_hace``, tomado por un despachador hace ese tiempo."""
    return UUID(
        str(
            escenario.consultar(
                "INSERT INTO envios_correo (conjunto_id, tipo, destinatario, asunto, cuerpo, "
                "estado, tomado_en) VALUES (%s, 'PRUEBA', %s, 'Asunto', 'Cuerpo', %s, "
                "now() - %s::interval) RETURNING id",
                (
                    conjunto,
                    destinatario,
                    "EN_COLA" if tomado_hace is None else "ENVIANDO",
                    tomado_hace,
                ),
            )
        )
    )


def _estado_correo(escenario: Escenario, correo: UUID) -> str:
    return str(
        escenario.consultar(
            "SELECT estado || ':' || intentos || ':' || coalesce((siguiente_intento_en > now())"
            "::text, '-') FROM envios_correo WHERE id = %s",
            (correo,),
        )
    )


async def test_correos_fallidos_reintentan_con_espera_y_se_recuperan_los_abandonados(
    escenario: Escenario, dependencias: Dependencias, enviador: EnviadorEnMemoria
) -> None:
    super_admin = escenario.persona(super_admin=True)
    conjunto = escenario.conjunto(super_admin)
    bueno = _correo(escenario, conjunto, "bueno@pruebas.example.com")
    malo = _correo(escenario, conjunto, "malo@pruebas.example.com")
    enviador.fallan.add("malo@pruebas.example.com")

    assert await despachar_cola(dependencias) == 1
    assert _estado_correo(escenario, bueno) == "ENVIADO:1:-"
    assert _estado_correo(escenario, malo) == "EN_COLA:1:true"
    # Aún no le toca el siguiente intento.
    assert await despachar_cola(dependencias) == 0
    assert _estado_correo(escenario, malo) == "EN_COLA:1:true"
    # Último intento (máximo 3 en las pruebas): queda FALLIDO.
    escenario.consultar(
        "UPDATE envios_correo SET intentos = 2, siguiente_intento_en = now() - "
        "interval '1 second' WHERE id = %s RETURNING id",
        (malo,),
    )
    assert await despachar_cola(dependencias) == 0
    assert _estado_correo(escenario, malo) == "FALLIDO:3:-"

    # Un lote tomado por un despachador que se cayó se retoma pasado el tiempo de abandono;
    # uno recién tomado no.
    abandonado = _correo(escenario, conjunto, "abandonado@pruebas.example.com", timedelta(hours=1))
    en_curso = _correo(escenario, conjunto, "en-curso@pruebas.example.com", timedelta(0))
    assert await despachar_cola(dependencias) == 1
    assert _estado_correo(escenario, abandonado) == "ENVIADO:1:-"
    assert _estado_correo(escenario, en_curso).startswith("ENVIANDO:0")
    assert [d for d, _, _ in enviador.enviados] == [
        "bueno@pruebas.example.com",
        "abandonado@pruebas.example.com",
    ]


# -- 7. Lista de supresión ----------------------------------------------------------------------


def _evento_ses(tipo: str, mensaje_id: str, bloque: dict[str, object]) -> str:
    return json.dumps(
        {
            "Type": "Notification",
            "Message": json.dumps({"eventType": tipo, "mail": {"messageId": mensaje_id}, **bloque}),
        }
    )


async def test_rebote_permanente_y_queja_suprimen_el_correo_hasta_que_se_quite(
    cliente: httpx.AsyncClient,
    escenario: Escenario,
    dependencias: Dependencias,
    enviador: EnviadorEnMemoria,
) -> None:
    c = await _conjunto(cliente, escenario)
    admin = c.admin.encabezados(c.id)
    for persona in (c.residente, c.vecino, c.admin):
        _correo(escenario, c.id, persona.email)
    await despachar_cola(dependencias)

    def mensaje_de(persona: Persona) -> str:
        return str(
            escenario.consultar(
                "SELECT ses_message_id FROM envios_correo WHERE destinatario = %s",
                (persona.email,),
            )
        )

    ahora = dependencias.reloj.ahora()
    eventos = [
        # Rebote permanente con la dirección en el evento (en mayúsculas: se normaliza).
        _evento_ses(
            "Bounce",
            mensaje_de(c.residente),
            {
                "bounce": {
                    "bounceType": "Permanent",
                    "bouncedRecipients": [{"emailAddress": c.residente.email.upper()}],
                }
            },
        ),
        # Queja sin destinatarios: se toma el del envío.
        _evento_ses("Complaint", mensaje_de(c.vecino), {"complaint": {}}),
        # Un rebote transitorio no suprime.
        _evento_ses(
            "Bounce",
            mensaje_de(c.admin),
            {
                "bounce": {
                    "bounceType": "Transient",
                    "bouncedRecipients": [{"emailAddress": c.admin.email}],
                }
            },
        ),
    ]
    for cuerpo in eventos:

        async def registrar(uow: UnidadDeTrabajo, cuerpo: str = cuerpo) -> bool:
            return await registrar_evento(uow, cuerpo, ahora)

        assert await dependencias.en_transaccion(registrar)

    usuarios = {
        u["email"]: u for u in (await cliente.get("/api/v1/usuarios", headers=admin)).json()
    }
    assert usuarios[c.residente.email]["correoSuprimido"] is True
    assert usuarios[c.vecino.email]["correoSuprimido"] is True
    assert usuarios[c.admin.email]["correoSuprimido"] is False

    # Un correo nuevo para una dirección suprimida no se envía.
    enviados = len(enviador.enviados)

    async def encolar(uow: UnidadDeTrabajo) -> None:
        await uow.correos.encolar(
            NuevoCorreo(
                conjunto_id=c.id,
                tipo="PRUEBA",
                destinatario=c.residente.email,
                asunto="Otro",
                cuerpo="Otro",
            )
        )

    await dependencias.en_transaccion(encolar)
    await despachar_cola(dependencias)
    assert len(enviador.enviados) == enviados
    assert (
        escenario.consultar(
            "SELECT estado FROM envios_correo WHERE destinatario = %s AND asunto = 'Otro'",
            (c.residente.email,),
        )
        == "SUPRIMIDO"
    )

    # El ADMIN la quita; un residente no puede.
    membresia = usuarios[c.residente.email]["membresiaId"]
    ruta = f"/api/v1/usuarios/{membresia}/quitar-supresion-correo"
    assert (await cliente.post(ruta, headers=c.residente.encabezados(c.id))).status_code == 403
    assert (await cliente.post(ruta, headers=admin)).status_code == 204
    assert (await cliente.post(ruta, headers=admin)).status_code == 404
    usuarios = {
        u["email"]: u for u in (await cliente.get("/api/v1/usuarios", headers=admin)).json()
    }
    assert usuarios[c.residente.email]["correoSuprimido"] is False
    assert (
        escenario.consultar(
            "SELECT count(*) FROM audit_log WHERE accion = 'QUITAR_SUPRESION_CORREO'", ()
        )
        == 1
    )

    # El SUPER_ADMIN quita cualquier dirección.
    quitar = await cliente.post(
        "/api/v1/plataforma/correos-suprimidos/quitar",
        headers=c.super_admin.encabezados(),
        json={"email": c.vecino.email},
    )
    assert quitar.status_code == 204, quitar.text
    assert escenario.consultar("SELECT count(*) FROM correos_suprimidos", ()) == 0


# -- 8 y 9. Avisos push ---------------------------------------------------------------------------


def _aviso() -> AvisoInmediato:
    return AvisoInmediato(
        tipo="PRUEBA_PUSH",
        titulo="Aviso de prueba",
        cuerpo="Cuerpo del aviso",
        ruta="/inicio",
        etiqueta="prueba",
    )


async def _notificar(dependencias: Dependencias, persona: Persona, conjunto: UUID) -> int:
    async def notificar(uow: UnidadDeTrabajo) -> int:
        usuario = await uow.usuarios.por_id(persona.id)
        assert isinstance(usuario, Usuario)
        return await dependencias.notificaciones.notificar(uow, conjunto, [usuario], _aviso())

    return await dependencias.en_transaccion(notificar)


def _aviso_push(escenario: Escenario) -> str:
    return str(
        escenario.consultar(
            "SELECT estado || ':' || intentos || ':' || (siguiente_intento_en > now())::text "
            "FROM avisos_push ORDER BY creado_en DESC LIMIT 1",
            (),
        )
    )


async def test_avisos_push_por_bandeja_de_salida(
    cliente: httpx.AsyncClient,
    escenario: Escenario,
    dependencias: Dependencias,
    push: CanalPushEnMemoria,
) -> None:
    c = await _conjunto(cliente, escenario)
    for nombre in ("uno", "dos"):
        suscrito = await cliente.post(
            "/api/v1/push/suscripciones",
            headers=c.residente.encabezados(),
            json={"endpoint": f"{ENDPOINT}{nombre}", "keys": LLAVES},
        )
        assert suscrito.status_code == 204, suscrito.text

    # Si la transacción se revierte, el aviso no sale.
    with pytest.raises(RuntimeError):
        async with dependencias.transaccion() as uow:
            usuario = await uow.usuarios.por_id(c.residente.id)
            assert usuario is not None
            await dependencias.notificaciones.notificar(uow, c.id, [usuario], _aviso())
            raise RuntimeError("se revierte")
    assert escenario.consultar("SELECT count(*) FROM avisos_push", ()) == 0

    # Confirmado: queda en cola, despierta al despachador y sale a los dos dispositivos.
    dependencias.despertar_push.clear()
    assert await _notificar(dependencias, c.residente, c.id) == 1
    assert dependencias.despertar_push.is_set()
    assert push.enviados == []
    assert await procesar_avisos_push(dependencias) == 1
    assert sorted(e for e, _ in push.enviados) == [f"{ENDPOINT}dos", f"{ENDPOINT}uno"]
    assert _aviso_push(escenario).startswith("ENVIADO:1")

    # Una suscripción caducada (404/410) se borra.
    push.caducados.add(f"{ENDPOINT}dos")
    await _notificar(dependencias, c.residente, c.id)
    await procesar_avisos_push(dependencias)
    assert escenario.consultar("SELECT count(*) FROM suscripciones_push", ()) == 1

    # Un fallo transitorio se reintenta con espera; al agotar los intentos sale por correo.
    push.fallan.add(f"{ENDPOINT}uno")
    await _notificar(dependencias, c.residente, c.id)
    assert await procesar_avisos_push(dependencias) == 1
    assert _aviso_push(escenario) == "PENDIENTE:1:true"
    assert await procesar_avisos_push(dependencias) == 0
    escenario.consultar(
        "UPDATE avisos_push SET intentos = 4, siguiente_intento_en = now() - interval '1 second' "
        "WHERE estado = 'PENDIENTE' RETURNING id",
        (),
    )
    assert await procesar_avisos_push(dependencias) == 1
    assert _aviso_push(escenario).startswith("RESPALDO:5")
    assert (
        escenario.consultar(
            "SELECT count(*) FROM envios_correo WHERE tipo = 'PRUEBA_PUSH' AND destinatario = %s",
            (c.residente.email,),
        )
        == 1
    )

    # Un aviso tomado por un despachador que se cayó se retoma pasado el tiempo de abandono.
    push.fallan.clear()
    await _notificar(dependencias, c.residente, c.id)
    escenario.consultar(
        "UPDATE avisos_push SET tomado_en = now() - interval '1 hour' "
        "WHERE estado = 'PENDIENTE' RETURNING id",
        (),
    )
    assert await procesar_avisos_push(dependencias) == 1
    assert _aviso_push(escenario).startswith("ENVIADO")


@pytest.mark.parametrize(
    "endpoint",
    [
        "https://169.254.169.254/latest/meta-data/",
        "https://servicio-interno.local/push",
        "https://fcm.googleapis.com.atacante.example/fcm/send/abc",
    ],
)
async def test_suscripcion_push_solo_a_servicios_admitidos(
    cliente: httpx.AsyncClient, escenario: Escenario, endpoint: str
) -> None:
    super_admin = escenario.persona(super_admin=True)
    persona = escenario.con_consentimiento(escenario.persona(), escenario.politica(super_admin))
    respuesta = await cliente.post(
        "/api/v1/push/suscripciones",
        headers=persona.encabezados(),
        json={"endpoint": endpoint, "keys": LLAVES},
    )
    assert respuesta.status_code == 422, respuesta.text
    assert respuesta.json()["codigo"] == "SERVICIO_PUSH_NO_PERMITIDO"


# -- 11. Retención -------------------------------------------------------------------------------


async def test_retencion_de_correos_avisos_y_suscripciones(
    cliente: httpx.AsyncClient,
    escenario: Escenario,
    dependencias: Dependencias,
    identidad: ProveedorIdentidadEnMemoria,
) -> None:
    c = await _conjunto(cliente, escenario)
    # Antes de crear el otro conjunto (publica otra política de datos que aún no aceptaron).
    for persona in (c.residente, c.vecino):
        suscrito = await cliente.post(
            "/api/v1/push/suscripciones",
            headers=persona.encabezados(),
            json={"endpoint": f"{ENDPOINT}{persona.id}", "keys": LLAVES},
        )
        assert suscrito.status_code == 204, suscrito.text
    viejo = _correo(escenario, c.id, "viejo@pruebas.example.com")
    reciente = _correo(escenario, c.id, "reciente@pruebas.example.com")
    escenario.consultar(
        "UPDATE envios_correo SET estado = 'ENVIADO', creado_en = now() - interval '100 days' "
        "WHERE id = %s RETURNING id",
        (viejo,),
    )
    escenario.consultar(
        "UPDATE envios_correo SET estado = 'ENVIADO' WHERE id = %s RETURNING id", (reciente,)
    )
    # Conjunto inactivo: lo que sigue en cola se descarta, salvo su factura de suscripción.
    inactivo = await _conjunto(cliente, escenario)
    en_cola = _correo(escenario, inactivo.id, "en-cola@pruebas.example.com")
    factura = UUID(
        str(
            escenario.consultar(
                "INSERT INTO envios_correo (conjunto_id, tipo, destinatario, asunto, cuerpo) "
                "VALUES (%s, 'FACTURA_SUSCRIPCION', 'pagos@pruebas.example.com', 'F', 'F') "
                "RETURNING id",
                (inactivo.id,),
            )
        )
    )
    escenario.consultar(
        "UPDATE conjuntos SET activo = false WHERE id = %s RETURNING id", (inactivo.id,)
    )
    # Avisos push cerrados hace más de 30 días y la cuenta del vecino deshabilitada.
    escenario.consultar(
        "INSERT INTO avisos_push (usuario_id, conjunto_id, tipo, aviso, estado, "
        "siguiente_intento_en, creado_en, cerrado_en) VALUES (%s, %s, 'PRUEBA', '{}', "
        "'ENVIADO', now() - interval '40 days', now() - interval '40 days', "
        "now() - interval '40 days') RETURNING id",
        (c.residente.id, c.id),
    )
    escenario.consultar(
        "UPDATE usuarios SET activo = false WHERE id = %s RETURNING id", (c.vecino.id,)
    )

    resultado = await ejecutar_tareas_periodicas(dependencias)
    assert resultado["correosDepurados"] == 1
    assert resultado["correosDescartados"] == 1
    assert resultado["avisosPushPurgados"] == 1
    assert resultado["suscripcionesPushInactivas"] == 1
    assert (
        escenario.consultar(
            "SELECT asunto || cuerpo || ':' || estado || ':' || (depurado_en IS NOT NULL)::text "
            "FROM envios_correo WHERE id = %s",
            (viejo,),
        )
        == ":ENVIADO:true"
    )
    assert (
        escenario.consultar("SELECT cuerpo FROM envios_correo WHERE id = %s", (reciente,))
        == "Cuerpo"
    )
    assert _estado_correo(escenario, en_cola).startswith("DESCARTADO")
    assert not _estado_correo(escenario, factura).startswith("DESCARTADO")

    # Al deshabilitar la cuenta (sin membresías), sus suscripciones se borran de inmediato.
    escenario.consultar(
        "UPDATE membresias SET activo = false WHERE usuario_id = %s RETURNING id",
        (c.residente.id,),
    )

    async def deshabilitar(uow: UnidadDeTrabajo) -> None:
        usuario = await uow.usuarios.por_id(c.residente.id)
        assert usuario is not None
        await deshabilitar_si_sin_membresias(uow, identidad, EfectosDiferidos(), usuario)

    await dependencias.en_transaccion(deshabilitar)
    assert escenario.consultar("SELECT count(*) FROM suscripciones_push", ()) == 0


# -- 12. Listado de documentos --------------------------------------------------------------------


async def test_auditor_no_ve_documentos_de_convivencia_en_el_listado(
    cliente: httpx.AsyncClient, escenario: Escenario
) -> None:
    c = await _conjunto(cliente, escenario)
    auditor = escenario.con_consentimiento(escenario.persona(mfa=True), c.politica)
    escenario.membresia(auditor, c.id, Rol.AUDITOR)
    for tipo in (TipoDocumentoGenerado.CITACION_DESCARGOS, TipoDocumentoGenerado.CUENTA_COBRO):
        archivo = escenario.consultar(
            "INSERT INTO archivos (conjunto_id, llave, nombre, tipo_contenido, tamano_bytes, "
            "hash_sha256) VALUES (%s, %s, 'd.pdf', 'application/pdf', 10, %s) RETURNING id",
            (c.id, f"pruebas/{tipo}.pdf", "0" * 64),
        )
        escenario.consultar(
            "INSERT INTO documentos_generados (conjunto_id, tipo, entidad_id, version, "
            "archivo_id, hash_sha256, generado_en) VALUES (%s, %s, gen_random_uuid(), 1, %s, "
            "%s, now()) RETURNING id",
            (c.id, str(tipo), archivo, "0" * 64),
        )

    async def tipos(persona: Persona) -> set[str]:
        respuesta = await cliente.get(
            "/api/v1/cartera/documentos", headers=persona.encabezados(c.id)
        )
        assert respuesta.status_code == 200, respuesta.text
        return {d["tipo"] for d in respuesta.json()}

    assert await tipos(c.admin) == {"CITACION_DESCARGOS", "CUENTA_COBRO"}
    assert await tipos(auditor) == {"CUENTA_COBRO"}
