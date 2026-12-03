"""Dobles de prueba. Solo existen en las pruebas; la aplicación nunca los usa."""

import time
import uuid
from dataclasses import dataclass, field
from typing import Any

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa

from app.core.errores import Conflicto, NoEncontrado
from app.domain.porteria import SuscripcionPush
from app.domain.puertos import EstadoCuenta, ResultadoPush, Sala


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

    async def estado_cuenta(self, sub: str) -> EstadoCuenta:
        cuenta = self._cuenta(sub)
        return EstadoCuenta(estado="CONFIRMED", habilitada=cuenta.habilitada, mfa=cuenta.mfa)


class AlmacenEnMemoria:
    """Guarda los archivos en memoria en lugar de S3."""

    def __init__(self) -> None:
        self.objetos: dict[str, tuple[bytes, str]] = {}

    async def guardar(self, llave: str, contenido: bytes, tipo_contenido: str) -> None:
        self.objetos[llave] = (contenido, tipo_contenido)

    async def url_descarga(self, llave: str, nombre: str, segundos: int) -> str:
        if llave not in self.objetos:
            raise NoEncontrado("ARCHIVO_NO_ENCONTRADO", "El archivo no existe")
        return f"https://almacen-de-pruebas.invalid/{llave}?expira={segundos}"


class EnviadorEnMemoria:
    """Registra los correos que la aplicación envía."""

    def __init__(self) -> None:
        self.enviados: list[tuple[str, str, str]] = []

    async def enviar(self, destinatario: str, asunto: str, cuerpo: str) -> str:
        self.enviados.append((destinatario, asunto, cuerpo))
        return uuid.uuid4().hex


class CanalPushEnMemoria:
    """Registra los avisos push. Los endpoints listados en ``caducados`` responden 410."""

    llave_publica = "llave-publica-de-pruebas"

    def __init__(self) -> None:
        self.enviados: list[tuple[str, str]] = []
        self.caducados: set[str] = set()

    async def enviar(self, suscripcion: SuscripcionPush, contenido: str) -> ResultadoPush:
        if suscripcion.endpoint in self.caducados:
            return ResultadoPush.CADUCADA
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
