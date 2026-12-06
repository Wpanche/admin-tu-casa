"""Operaciones administrativas sobre cuentas de Amazon Cognito.

Las cuentas usan el email como nombre de usuario (``UsernameAttributes``),
así que el *username* interno de Cognito es el ``sub``.
"""

import asyncio
from collections.abc import Callable
from functools import partial
from typing import Any, TypeVar

import boto3
from botocore.exceptions import ClientError

from app.core.errores import Conflicto, NoEncontrado, ServicioNoDisponible
from app.domain.puertos import EstadoCuenta

T = TypeVar("T")


class ProveedorIdentidadCognito:
    def __init__(self, region: str, user_pool_id: str) -> None:
        self._cliente: Any = boto3.client("cognito-idp", region_name=region)
        self._pool = user_pool_id

    async def _llamar(self, operacion: Callable[[], T]) -> T:
        try:
            return await asyncio.to_thread(operacion)
        except ClientError as error:
            codigo = error.response.get("Error", {}).get("Code", "")
            if codigo == "UsernameExistsException":
                raise Conflicto(
                    "CUENTA_EXISTENTE", "Ya existe una cuenta con ese correo"
                ) from error
            if codigo == "UserNotFoundException":
                raise NoEncontrado("CUENTA_NO_ENCONTRADA", "La cuenta no existe") from error
            if codigo in {"UnsupportedUserStateException", "InvalidParameterException"}:
                raise Conflicto(
                    "ESTADO_CUENTA_INVALIDO", "La operación no aplica al estado actual de la cuenta"
                ) from error
            raise ServicioNoDisponible(
                "PROVEEDOR_IDENTIDAD", "El servicio de identidad no respondió correctamente"
            ) from error

    async def invitar(self, email: str, nombre_completo: str) -> str:
        respuesta = await self._llamar(
            lambda: self._cliente.admin_create_user(
                UserPoolId=self._pool,
                Username=email,
                UserAttributes=[
                    {"Name": "email", "Value": email},
                    {"Name": "email_verified", "Value": "true"},
                    {"Name": "name", "Value": nombre_completo},
                ],
                DesiredDeliveryMediums=["EMAIL"],
            )
        )
        atributos = {a["Name"]: a["Value"] for a in respuesta["User"]["Attributes"]}
        return str(atributos["sub"])

    async def sub_por_email(self, email: str) -> str:
        # El correo es alias del nombre de usuario: admin_get_user lo acepta como Username.
        respuesta: dict[str, Any] = await self._llamar(
            lambda: self._cliente.admin_get_user(UserPoolId=self._pool, Username=email)
        )
        atributos = {a["Name"]: a["Value"] for a in respuesta.get("UserAttributes", [])}
        if not atributos.get("sub"):
            raise NoEncontrado("CUENTA_NO_ENCONTRADA", "La cuenta no existe")
        return str(atributos["sub"])

    async def eliminar(self, sub: str) -> None:
        await self._llamar(
            lambda: self._cliente.admin_delete_user(UserPoolId=self._pool, Username=sub)
        )

    async def reenviar_invitacion(self, sub: str) -> None:
        await self._llamar(
            lambda: self._cliente.admin_create_user(
                UserPoolId=self._pool,
                Username=sub,
                MessageAction="RESEND",
                DesiredDeliveryMediums=["EMAIL"],
            )
        )

    async def agregar_a_grupo(self, sub: str, grupo: str) -> None:
        await self._llamar(
            lambda: self._cliente.admin_add_user_to_group(
                UserPoolId=self._pool, Username=sub, GroupName=grupo
            )
        )

    async def restablecer_contrasena(self, sub: str) -> None:
        await self._llamar(
            lambda: self._cliente.admin_reset_user_password(UserPoolId=self._pool, Username=sub)
        )

    async def restablecer_mfa(self, sub: str) -> None:
        await self._llamar(
            lambda: self._cliente.admin_set_user_mfa_preference(
                UserPoolId=self._pool,
                Username=sub,
                SoftwareTokenMfaSettings={"Enabled": False, "PreferredMfa": False},
            )
        )

    async def deshabilitar(self, sub: str) -> None:
        await self._llamar(
            lambda: self._cliente.admin_disable_user(UserPoolId=self._pool, Username=sub)
        )

    async def habilitar(self, sub: str) -> None:
        await self._llamar(
            lambda: self._cliente.admin_enable_user(UserPoolId=self._pool, Username=sub)
        )

    async def cerrar_sesiones(self, sub: str) -> None:
        await self._llamar(
            lambda: self._cliente.admin_user_global_sign_out(UserPoolId=self._pool, Username=sub)
        )

    async def _usuario(self, sub: str) -> dict[str, Any]:
        respuesta: dict[str, Any] = await self._llamar(
            lambda: self._cliente.admin_get_user(UserPoolId=self._pool, Username=sub)
        )
        return respuesta

    async def mfa_activo(self, sub: str) -> bool:
        usuario = await self._usuario(sub)
        return "SOFTWARE_TOKEN_MFA" in (usuario.get("UserMFASettingList") or [])

    async def email_verificado(self, sub: str) -> str:
        usuario = await self._usuario(sub)
        atributos = {a["Name"]: a["Value"] for a in usuario.get("UserAttributes", [])}
        if atributos.get("email_verified") != "true":
            raise Conflicto("EMAIL_NO_VERIFICADO", "El correo de la cuenta no está verificado")
        return str(atributos["email"])

    async def correos_del_grupo(self, grupo: str) -> list[str]:
        correos: list[str] = []
        token: str | None = None
        while True:
            parametros: dict[str, Any] = {"UserPoolId": self._pool, "GroupName": grupo}
            if token:
                parametros["NextToken"] = token
            respuesta = await self._llamar(partial(self._cliente.list_users_in_group, **parametros))
            for usuario in respuesta.get("Users", []):
                if not usuario.get("Enabled", False):
                    continue
                atributos = {a["Name"]: a["Value"] for a in usuario.get("Attributes", [])}
                if atributos.get("email"):
                    correos.append(str(atributos["email"]))
            token = respuesta.get("NextToken")
            if not token:
                return correos

    async def estado_cuenta(self, sub: str) -> EstadoCuenta:
        usuario = await self._usuario(sub)
        return EstadoCuenta(
            estado=str(usuario.get("UserStatus", "")),
            habilitada=bool(usuario.get("Enabled", False)),
            mfa="SOFTWARE_TOKEN_MFA" in (usuario.get("UserMFASettingList") or []),
        )
