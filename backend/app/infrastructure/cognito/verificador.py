"""Validación de access tokens emitidos por Amazon Cognito."""

from typing import Any, Protocol

import jwt

from app.core.errores import NoAutenticado
from app.domain.entidades import Identidad


class ProveedorLlaves(Protocol):
    """Entrega la llave pública con la que se firmó un token."""

    def llave_para(self, token: str) -> Any: ...


class ProveedorLlavesJwks:
    """Llaves públicas del User Pool, descargadas del JWKS y guardadas en caché."""

    def __init__(self, jwks_url: str) -> None:
        self._cliente = jwt.PyJWKClient(jwks_url, cache_keys=True, lifespan=3600)

    def llave_para(self, token: str) -> Any:
        return self._cliente.get_signing_key_from_jwt(token).key


class VerificadorAccessTokenCognito:
    """Acepta solo access tokens del User Pool y del app client configurados."""

    def __init__(self, llaves: ProveedorLlaves, issuer: str, client_id: str) -> None:
        self._llaves = llaves
        self._issuer = issuer
        self._client_id = client_id

    def verificar(self, token: str) -> Identidad:
        try:
            llave = self._llaves.llave_para(token)
            claims: dict[str, Any] = jwt.decode(
                token,
                key=llave,
                algorithms=["RS256"],
                issuer=self._issuer,
                options={"require": ["exp", "iat", "iss", "sub", "token_use", "client_id"]},
            )
        except jwt.PyJWTError as error:
            raise NoAutenticado("TOKEN_INVALIDO", "El token no es válido o expiró") from error
        if claims.get("token_use") != "access":
            raise NoAutenticado("TOKEN_INVALIDO", "Se requiere un access token")
        if claims.get("client_id") != self._client_id:
            raise NoAutenticado("TOKEN_INVALIDO", "El token no pertenece a esta aplicación")
        grupos = claims.get("cognito:groups") or []
        return Identidad(sub=str(claims["sub"]), grupos=frozenset(str(g) for g in grupos))
