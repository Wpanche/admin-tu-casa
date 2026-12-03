"""Configuración de la aplicación.

Todos los valores que dependen del ambiente son obligatorios y se leen de
variables de entorno: si falta uno, la aplicación no arranca.
"""

from functools import lru_cache
from typing import Annotated

from psycopg import conninfo
from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", frozen=True)

    # Conexión: una URL completa (desarrollo) o sus partes (en AWS, la contraseña
    # llega desde el secreto que RDS administra en Secrets Manager).
    database_url: str | None = Field(default=None, pattern=r"^postgres(ql)?://")
    db_host: str | None = None
    db_port: int = 5432
    db_name: str | None = None
    db_user: str | None = None
    db_password: SecretStr | None = None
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

    @model_validator(mode="after")
    def _exigir_conexion(self) -> "Settings":
        partes = (self.db_host, self.db_name, self.db_user, self.db_password)
        if self.database_url is None and not all(partes):
            raise ValueError("Define DATABASE_URL o DB_HOST, DB_NAME, DB_USER y DB_PASSWORD")
        return self

    @property
    def dsn(self) -> str:
        if self.database_url is not None:
            return self.database_url
        if self.db_password is None:
            raise RuntimeError("Falta DB_PASSWORD")
        return conninfo.make_conninfo(
            host=self.db_host,
            port=self.db_port,
            dbname=self.db_name,
            user=self.db_user,
            password=self.db_password.get_secret_value(),
            sslmode="require",
        )

    @property
    def cognito_issuer(self) -> str:
        return f"https://cognito-idp.{self.aws_region}.amazonaws.com/{self.cognito_user_pool_id}"

    @property
    def cognito_jwks_url(self) -> str:
        return f"{self.cognito_issuer}/.well-known/jwks.json"


@lru_cache
def obtener_settings() -> Settings:
    return Settings()  # type: ignore[call-arg, unused-ignore]
