"""Dobles de prueba. Solo existen en las pruebas; la aplicación nunca los usa."""

import asyncio
import contextlib
import io
import time
import uuid
from collections.abc import AsyncIterator, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import httpx
import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from PIL import Image

from app.core.errores import Conflicto, DatosInvalidos, NoEncontrado, ServicioNoDisponible
from app.domain.facturacion_electronica import (
    CuentaFacturacion,
    RangoNumeracion,
    RespuestaProveedor,
)
from app.domain.porteria import SuscripcionPush
from app.domain.puertos import (
    Adjunto,
    CuentaWompi,
    EstadoCuenta,
    EstadoTransaccion,
    EventoWompi,
    ResultadoPush,
    Sala,
    SecretoGuardado,
    TransaccionWompi,
)
from app.domain.puertos_fraude import DocumentoIA, ErrorIA, RespuestaIA
from app.infrastructure.wompi.cliente import PasarelaWompiHttp, checksum_evento


class LlavesLocales:
    """Par de llaves RSA generado al iniciar las pruebas, en lugar del JWKS de Cognito."""

    def __init__(self) -> None:
        self.privada = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self.kid = uuid.uuid4().hex

    def llave_para(self, token: str) -> Any:
        encabezado = jwt.get_unverified_header(token)
        if encabezado.get("kid") != self.kid:
            raise jwt.InvalidKeyError("kid desconocido")
        return self.privada.public_key()


@dataclass
class EmisorTokens:
    llaves: LlavesLocales
    issuer: str
    client_id: str

    def access_token(
        self,
        sub: str,
        grupos: list[str] | None = None,
        *,
        token_use: str = "access",
        client_id: str | None = None,
        issuer: str | None = None,
        expira_en: int = 300,
        llave: Any = None,
    ) -> str:
        ahora = int(time.time())
        claims: dict[str, Any] = {
            "sub": sub,
            "iss": issuer or self.issuer,
            "client_id": client_id or self.client_id,
            "token_use": token_use,
            "iat": ahora,
            "exp": ahora + expira_en,
        }
        if grupos:
            claims["cognito:groups"] = grupos
        return jwt.encode(
            claims,
            llave or self.llaves.privada,
            algorithm="RS256",
            headers={"kid": self.llaves.kid},
        )


@dataclass
class CuentaEnMemoria:
    sub: str
    email: str
    nombre: str
    habilitada: bool = True
    mfa: bool = False
    grupos: set[str] = field(default_factory=set)


class ProveedorIdentidadEnMemoria:
    """Registra lo que la aplicación le pide a Cognito."""

    def __init__(self) -> None:
        self.cuentas: dict[str, CuentaEnMemoria] = {}
        self.llamadas: list[tuple[str, str]] = []

    def _cuenta(self, sub: str) -> CuentaEnMemoria:
        if sub not in self.cuentas:
            raise NoEncontrado("CUENTA_NO_ENCONTRADA", "La cuenta no existe")
        return self.cuentas[sub]

    def registrar(self, email: str, nombre: str, *, mfa: bool = False) -> str:
        sub = str(uuid.uuid4())
        self.cuentas[sub] = CuentaEnMemoria(sub=sub, email=email, nombre=nombre, mfa=mfa)
        return sub

    async def invitar(self, email: str, nombre_completo: str) -> str:
        if any(c.email == email for c in self.cuentas.values()):
            raise Conflicto("CUENTA_EXISTENTE", "Ya existe una cuenta con ese correo")
        sub = self.registrar(email, nombre_completo)
        self.llamadas.append(("invitar", sub))
        return sub

    async def sub_por_email(self, email: str) -> str:
        for cuenta in self.cuentas.values():
            if cuenta.email == email:
                return cuenta.sub
        raise NoEncontrado("CUENTA_NO_ENCONTRADA", "La cuenta no existe")

    async def eliminar(self, sub: str) -> None:
        self.cuentas.pop(sub, None)
        self.llamadas.append(("eliminar", sub))

    async def reenviar_invitacion(self, sub: str) -> None:
        self._cuenta(sub)
        self.llamadas.append(("reenviar_invitacion", sub))

    async def agregar_a_grupo(self, sub: str, grupo: str) -> None:
        self._cuenta(sub).grupos.add(grupo)
        self.llamadas.append(("agregar_a_grupo", sub))

    async def restablecer_contrasena(self, sub: str) -> None:
        self._cuenta(sub)
        self.llamadas.append(("restablecer_contrasena", sub))

    async def restablecer_mfa(self, sub: str) -> None:
        self._cuenta(sub).mfa = False
        self.llamadas.append(("restablecer_mfa", sub))

    async def deshabilitar(self, sub: str) -> None:
        self._cuenta(sub).habilitada = False
        self.llamadas.append(("deshabilitar", sub))

    async def habilitar(self, sub: str) -> None:
        self._cuenta(sub).habilitada = True
        self.llamadas.append(("habilitar", sub))

    async def cerrar_sesiones(self, sub: str) -> None:
        self._cuenta(sub)
        self.llamadas.append(("cerrar_sesiones", sub))

    async def mfa_activo(self, sub: str) -> bool:
        return self._cuenta(sub).mfa

    async def email_verificado(self, sub: str) -> str:
        return self._cuenta(sub).email

    async def correos_del_grupo(self, grupo: str) -> list[str]:
        return sorted(c.email for c in self.cuentas.values() if grupo in c.grupos and c.habilitada)

    async def estado_cuenta(self, sub: str) -> EstadoCuenta:
        cuenta = self._cuenta(sub)
        return EstadoCuenta(estado="CONFIRMED", habilitada=cuenta.habilitada, mfa=cuenta.mfa)


class AlmacenEnMemoria:
    """Guarda los archivos en memoria en lugar de S3."""

    def __init__(self) -> None:
        self.objetos: dict[str, tuple[bytes, str]] = {}

    async def guardar(self, llave: str, contenido: bytes, tipo_contenido: str) -> None:
        self.objetos[llave] = (contenido, tipo_contenido)

    async def leer(self, llave: str) -> bytes:
        if llave not in self.objetos:
            raise NoEncontrado("ARCHIVO_NO_ENCONTRADO", "El archivo no existe")
        return self.objetos[llave][0]

    async def url_descarga(self, llave: str, nombre: str, segundos: int) -> str:
        if llave not in self.objetos:
            raise NoEncontrado("ARCHIVO_NO_ENCONTRADO", "El archivo no existe")
        return f"https://almacen-de-pruebas.invalid/{llave}?expira={segundos}"

    async def eliminar(self, llave: str) -> None:
        self.objetos.pop(llave, None)


class EnviadorEnMemoria:
    """Registra los correos que la aplicación envía. A los destinatarios listados en
    ``fallan`` el envío falla (como un error de SES)."""

    def __init__(self) -> None:
        self.enviados: list[tuple[str, str, str]] = []
        # Nombres de los adjuntos de cada correo, en el mismo orden de ``enviados``.
        self.adjuntos: list[list[str]] = []
        self.fallan: set[str] = set()

    async def enviar(
        self, destinatario: str, asunto: str, cuerpo: str, adjuntos: Sequence[Adjunto] = ()
    ) -> str:
        if destinatario in self.fallan:
            raise ServicioNoDisponible("CORREO_NO_DISPONIBLE", "El servicio de correo falló")
        self.enviados.append((destinatario, asunto, cuerpo))
        self.adjuntos.append([a.nombre for a in adjuntos])
        return uuid.uuid4().hex


class CanalPushEnMemoria:
    """Registra los avisos push. Los endpoints listados en ``caducados`` responden 410 y los
    de ``fallan``, un error transitorio."""

    llave_publica = "llave-publica-de-pruebas"

    def __init__(self) -> None:
        self.enviados: list[tuple[str, str]] = []
        self.caducados: set[str] = set()
        self.fallan: set[str] = set()

    async def enviar(self, suscripcion: SuscripcionPush, contenido: str) -> ResultadoPush:
        if suscripcion.endpoint in self.caducados:
            return ResultadoPush.CADUCADA
        if suscripcion.endpoint in self.fallan:
            return ResultadoPush.FALLO
        self.enviados.append((suscripcion.endpoint, contenido))
        return ResultadoPush.ENTREGADO


class ProveedorLlamadasEnMemoria:
    """Simula las salas de audio: registra salas, participantes y cierres."""

    def __init__(self) -> None:
        self.salas: dict[str, list[str]] = {}
        self.cerradas: list[str] = []

    async def crear_sala(self, referencia: str) -> Sala:
        sala_id = uuid.uuid4().hex
        self.salas[sala_id] = []
        return Sala(id=sala_id, datos={"MeetingId": sala_id, "ExternalMeetingId": referencia})

    async def agregar_participante(self, sala_id: str, referencia: str) -> dict[str, object]:
        self.salas[sala_id].append(referencia)
        return {"AttendeeId": uuid.uuid4().hex, "ExternalUserId": referencia}

    async def cerrar_sala(self, sala_id: str) -> None:
        self.cerradas.append(sala_id)


class AlmacenSecretosEnMemoria:
    """Secretos en memoria en lugar de Secrets Manager."""

    def __init__(self) -> None:
        self.secretos: dict[str, dict[str, str]] = {}
        self.creados: dict[str, datetime] = {}
        # Referencia → días de recuperación con que se programó el borrado.
        self.por_borrar: dict[str, int] = {}

    async def guardar(self, nombre: str, valores: dict[str, str]) -> str:
        referencia = f"pruebas/{nombre}"
        if referencia in self.secretos:
            raise Conflicto("SECRETO_EXISTENTE", "El secreto ya existe")
        self.secretos[referencia] = dict(valores)
        self.creados[referencia] = datetime.now(UTC)
        return referencia

    async def listar(self, familia: str) -> list[SecretoGuardado]:
        return [
            SecretoGuardado(r, self.creados[r])
            for r in self.secretos
            if r.startswith(f"pruebas/{familia}") and r not in self.por_borrar
        ]

    async def programar_borrado(self, referencia: str, dias_recuperacion: int) -> None:
        self.por_borrar[referencia] = dias_recuperacion

    async def leer(self, referencia: str) -> dict[str, str]:
        if referencia not in self.secretos:
            raise NoEncontrado("SECRETO_NO_ENCONTRADO", "El secreto no existe")
        return dict(self.secretos[referencia])


class PasarelaWompiEnMemoria:
    """Simula la API de Wompi. Las transacciones quedan en ``transacciones`` y la prueba
    decide su estado; la verificación de eventos usa la misma firma que el cliente real."""

    def __init__(self) -> None:
        self.transacciones: dict[str, TransaccionWompi] = {}
        self.cobros_nequi: list[tuple[str, int, str, str]] = []
        # Simula un timeout: la solicitud llega al celular pero Wompi no responde a tiempo.
        self.nequi_sin_respuesta = False

    async def cobrar_nequi(
        self,
        cuenta: CuentaWompi,
        referencia: str,
        monto_centavos: int,
        celular: str,
        email_cliente: str,
    ) -> TransaccionWompi:
        self.cobros_nequi.append((referencia, monto_centavos, celular, email_cliente))
        transaccion = TransaccionWompi(
            id=f"tx-{uuid.uuid4().hex[:10]}",
            estado=EstadoTransaccion.PENDING,
            referencia=referencia,
            monto_centavos=monto_centavos,
            metodo="NEQUI",
        )
        self.transacciones[transaccion.id] = transaccion
        if self.nequi_sin_respuesta:
            raise ServicioNoDisponible("WOMPI", "No fue posible comunicarse con Wompi")
        return transaccion

    def url_checkout(
        self,
        cuenta: CuentaWompi,
        referencia: str,
        monto_centavos: int,
        url_retorno: str,
        expira: datetime,
    ) -> str:
        return (
            f"https://checkout-de-pruebas.invalid/?reference={referencia}&amount={monto_centavos}"
        )

    def resolver(self, transaccion_id: str, estado: EstadoTransaccion) -> TransaccionWompi:
        actual = self.transacciones[transaccion_id]
        nueva = replace(actual, estado=estado)
        self.transacciones[transaccion_id] = nueva
        return nueva

    def pagar_en_checkout(
        self, referencia: str, monto_centavos: int, estado: EstadoTransaccion
    ) -> TransaccionWompi:
        transaccion = TransaccionWompi(
            id=f"tx-{uuid.uuid4().hex[:10]}",
            estado=estado,
            referencia=referencia,
            monto_centavos=monto_centavos,
            metodo="BANCOLOMBIA_TRANSFER",
        )
        self.transacciones[transaccion.id] = transaccion
        return transaccion

    async def consultar(self, cuenta: CuentaWompi, transaccion_id: str) -> TransaccionWompi:
        return self.transacciones[transaccion_id]

    async def transaccion_por_referencia(
        self, cuenta: CuentaWompi, referencia: str
    ) -> TransaccionWompi | None:
        coincidencias = [t for t in self.transacciones.values() if t.referencia == referencia]
        return coincidencias[-1] if coincidencias else None

    def leer_evento(self, cuenta: CuentaWompi, cuerpo: dict[str, object]) -> EventoWompi | None:
        real = PasarelaWompiHttp("https://a.invalid", "https://b.invalid", "https://c.invalid", 1)
        return real.leer_evento(cuenta, cuerpo)


class ProveedorFacturacionEnMemoria:
    """Simula Factus. Sin respuestas programadas, valida cada documento con el siguiente
    número del rango; la prueba puede encolar respuestas en ``respuestas``."""

    def __init__(self) -> None:
        self.rangos_por_documento: dict[str, list[RangoNumeracion]] = {}
        self.credenciales_validas = True
        self.respuestas: list[RespuestaProveedor] = []
        # Respuestas por ``reference_code``; tienen prioridad sobre ``respuestas``.
        self.por_referencia: dict[str, list[RespuestaProveedor]] = {}
        self.emitidas: list[tuple[str, CuentaFacturacion, dict[str, object]]] = []
        self.eliminadas: list[tuple[str, str]] = []
        self._consecutivos: dict[str, int] = {}

    async def emitir_factura(
        self, cuenta: CuentaFacturacion, cuerpo: dict[str, object]
    ) -> RespuestaProveedor:
        return self._emitir("factura", "SETP", cuenta, cuerpo)

    async def emitir_nota_credito(
        self, cuenta: CuentaFacturacion, cuerpo: dict[str, object]
    ) -> RespuestaProveedor:
        return self._emitir("nota", "NC", cuenta, cuerpo)

    def _emitir(
        self, tipo: str, prefijo: str, cuenta: CuentaFacturacion, cuerpo: dict[str, object]
    ) -> RespuestaProveedor:
        self.emitidas.append((tipo, cuenta, cuerpo))
        programadas = self.por_referencia.get(str(cuerpo["reference_code"]))
        if programadas:
            return programadas.pop(0)
        if self.respuestas:
            return self.respuestas.pop(0)
        if not self.credenciales_validas:
            return RespuestaProveedor(401, {"message": "Credenciales inválidas"})
        numero = self._consecutivos.get(prefijo, 0) + 1
        self._consecutivos[prefijo] = numero
        referencia = str(cuerpo["reference_code"])
        return aceptada(f"{prefijo}{numero}", f"cufe-{referencia}")

    async def eliminar_factura(self, cuenta: CuentaFacturacion, referencia: str) -> None:
        self.eliminadas.append(("factura", referencia))

    async def eliminar_nota_credito(self, cuenta: CuentaFacturacion, referencia: str) -> None:
        self.eliminadas.append(("nota", referencia))

    async def rangos(self, cuenta: CuentaFacturacion, documento: str) -> Sequence[RangoNumeracion]:
        if not self.credenciales_validas:
            raise DatosInvalidos("FACTUS_CREDENCIALES", "Factus no aceptó las credenciales")
        return self.rangos_por_documento.get(documento, [])


def aceptada(numero: str, cufe: str) -> RespuestaProveedor:
    """Respuesta de ``validate`` cuando la DIAN aprueba el documento."""
    return RespuestaProveedor(
        201,
        {
            "status": "Created",
            "message": "Documento con el número " + numero + " registrado con éxito",
            "data": {
                "number": numero,
                "cufe": cufe,
                "is_validated": True,
                "errors": {},
                "links": {
                    "public_url": f"https://factura-de-pruebas.invalid/{cufe}",
                    "qr": f"https://qr-de-pruebas.invalid/{cufe}",
                },
            },
        },
    )


def rechazada(regla: str, texto: str) -> RespuestaProveedor:
    """Respuesta de ``validate`` con una regla de rechazo de la DIAN."""
    return RespuestaProveedor(
        201,
        {
            "status": "Created",
            "message": "Documento con errores",
            "data": {"is_validated": False, "errors": {regla: f"Rechazo: {texto}"}},
        },
    )


def evento_wompi(transaccion: TransaccionWompi, secreto_eventos: str) -> dict[str, Any]:
    """Cuerpo de un evento ``transaction.updated`` firmado como lo firma Wompi."""
    datos = {
        "transaction": {
            "id": transaccion.id,
            "status": transaccion.estado.value,
            "reference": transaccion.referencia,
            "amount_in_cents": transaccion.monto_centavos,
        }
    }
    marca = int(time.time())
    propiedades = ["transaction.id", "transaction.status", "transaction.amount_in_cents"]
    cuerpo: dict[str, Any] = {
        "event": "transaction.updated",
        "data": datos,
        "environment": "test",
        "signature": {"properties": propiedades, "checksum": ""},
        "timestamp": marca,
        "sent_at": "2026-01-01T00:00:00.000Z",
    }
    checksum = checksum_evento(cuerpo, secreto_eventos)
    assert checksum is not None
    cuerpo["signature"]["checksum"] = checksum.upper()
    return cuerpo


@dataclass
class LlamadaIA:
    instrucciones: str
    contexto: str
    documentos: list[DocumentoIA]


class AnalizadorIAEnMemoria:
    """Responde en orden lo que la prueba le programa (una respuesta o un error por llamada) y
    guarda lo que recibió. Los precios los fija cada prueba."""

    def __init__(self, precio_entrada: Decimal, precio_salida: Decimal) -> None:
        self.modelo = "modelo-de-pruebas"
        self.precio_entrada_usd_millon = precio_entrada
        self.precio_salida_usd_millon = precio_salida
        self.programadas: list[RespuestaIA | ErrorIA] = []
        self.llamadas: list[LlamadaIA] = []

    async def analizar(
        self,
        instrucciones: str,
        contexto: str,
        documentos: Sequence[DocumentoIA],
        esquema: Mapping[str, object],
    ) -> RespuestaIA:
        del esquema
        self.llamadas.append(LlamadaIA(instrucciones, contexto, list(documentos)))
        if not self.programadas:
            raise ErrorIA("No hay más respuestas programadas")
        siguiente = self.programadas.pop(0)
        if isinstance(siguiente, ErrorIA):
            raise siguiente
        return siguiente


class AppDomiciliosEnMemoria:
    """App de domicilios del otro lado del contrato estándar: guarda cada petición que le
    envía tuCasa y responde con ``estado`` (la prueba lo cambia para simular caídas)."""

    def __init__(self) -> None:
        self.recibidas: list[httpx.Request] = []
        self.estado = 200

    def atender(self, peticion: httpx.Request) -> httpx.Response:
        self.recibidas.append(peticion)
        return httpx.Response(self.estado, json={})

    def transporte(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.atender)


class _CuerpoEnVivo(httpx.AsyncByteStream):
    def __init__(
        self,
        partes: "asyncio.Queue[bytes | None]",
        desconectado: asyncio.Event,
        tarea: "asyncio.Task[None]",
    ) -> None:
        self._partes = partes
        self._desconectado = desconectado
        self._tarea = tarea

    async def __aiter__(self) -> AsyncIterator[bytes]:
        while (parte := await self._partes.get()) is not None:
            yield parte

    async def aclose(self) -> None:
        self._desconectado.set()
        try:
            await asyncio.wait_for(asyncio.shield(self._tarea), 2)
        except TimeoutError:
            self._tarea.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._tarea


class TransporteAsgiEnVivo(httpx.AsyncBaseTransport):
    """Como ``httpx.ASGITransport``, pero entrega el cuerpo a medida que la app lo envía, para
    probar flujos SSE sin esperar a que terminen. Al cerrar la respuesta, la app recibe la
    desconexión del cliente."""

    def __init__(self, app: Any) -> None:
        self._app = app

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        cuerpo = await request.aread()
        scope = {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": request.method,
            "headers": [(k.lower(), v) for k, v in request.headers.raw],
            "scheme": request.url.scheme,
            "path": request.url.path,
            "raw_path": request.url.raw_path.split(b"?")[0],
            "query_string": request.url.query,
            "server": (request.url.host, request.url.port or 80),
            "client": ("127.0.0.1", 50000),
            "root_path": "",
        }
        partes: asyncio.Queue[bytes | None] = asyncio.Queue()
        inicio: asyncio.Future[dict[str, Any]] = asyncio.get_running_loop().create_future()
        desconectado = asyncio.Event()
        leido = False

        async def recibir() -> dict[str, Any]:
            nonlocal leido
            if not leido:
                leido = True
                return {"type": "http.request", "body": cuerpo, "more_body": False}
            await desconectado.wait()
            return {"type": "http.disconnect"}

        async def enviar(mensaje: dict[str, Any]) -> None:
            if mensaje["type"] == "http.response.start":
                inicio.set_result(mensaje)
            elif mensaje["type"] == "http.response.body":
                if mensaje.get("body"):
                    await partes.put(mensaje["body"])
                if not mensaje.get("more_body", False):
                    await partes.put(None)

        async def correr() -> None:
            try:
                await self._app(scope, recibir, enviar)
            except Exception as error:
                if not inicio.done():
                    inicio.set_exception(error)
            finally:
                if not inicio.done():
                    inicio.set_exception(RuntimeError("La app no respondió"))
                await partes.put(None)

        tarea = asyncio.create_task(correr())
        respuesta = await inicio
        return httpx.Response(
            respuesta["status"],
            headers=respuesta.get("headers", []),
            stream=_CuerpoEnVivo(partes, desconectado, tarea),
        )


def png_real() -> bytes:
    """Una foto PNG real: las fotos se re-codifican para quitarles los metadatos (EXIF)."""
    salida = io.BytesIO()
    Image.new("RGB", (8, 8), (200, 120, 40)).save(salida, format="PNG")
    return salida.getvalue()
