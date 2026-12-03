"""Configuración de la aplicación.

Todos los valores que dependen del ambiente son obligatorios y se leen de
variables de entorno: si falta uno, la aplicación no arranca.
"""

from functools import lru_cache
from typing import Annotated

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", frozen=True)

    database_url: str = Field(pattern=r"^postgres(ql)?://")
    aws_region: str = Field(min_length=1)
    cognito_user_pool_id: str = Field(min_length=1)
    cognito_app_client_id: str = Field(min_length=1)
    cors_origins: Annotated[list[str], NoDecode]

    # Parámetros técnicos de operación (no son datos del negocio).
    db_pool_min: int = 1
    db_pool_max: int = 10
    mfa_cache_segundos: int = 60

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _separar_origenes(cls, valor: object) -> object:
        if isinstance(valor, str):
            return [origen.strip() for origen in valor.split(",") if origen.strip()]
        return valor

    @property
    def cognito_issuer(self) -> str:
        return f"https://cognito-idp.{self.aws_region}.amazonaws.com/{self.cognito_user_pool_id}"

    @property
    def cognito_jwks_url(self) -> str:
        return f"{self.cognito_issuer}/.well-known/jwks.json"


@lru_cache
def obtener_settings() -> Settings:
    return Settings()  # type: ignore[call-arg, unused-ignore]
