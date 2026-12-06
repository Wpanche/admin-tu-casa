"""Configuración de la aplicación.

Todos los valores que dependen del ambiente son obligatorios y se leen de
variables de entorno: si falta uno, la aplicación no arranca.
"""

from decimal import Decimal
from functools import lru_cache
from typing import Annotated

from psycopg import conninfo
from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

from app.domain.mensajeria import HOSTS_PUSH_CONOCIDOS

_CONFIG = SettingsConfigDict(env_file=".env", extra="ignore", frozen=True, env_ignore_empty=True)


class SettingsFactus(BaseSettings):
    """Conexión con la API de Factus, proveedor tecnológico de facturación electrónica
    (documentación pública en developers.factus.com.co). Cada conjunto usa sus propias
    credenciales. Separada para que la CLI pueda probar una cuenta sin el resto del ambiente."""

    model_config = _CONFIG

    factus_url_pruebas: str = Field(
        default="https://api-sandbox.factus.com.co", pattern=r"^https://"
    )
    factus_url_produccion: str = Field(default="https://api.factus.com.co", pattern=r"^https://")
    factus_timeout_segundos: float = Field(default=30, gt=0)


class Settings(SettingsFactus):
    model_config = _CONFIG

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
    # Archivos (soportes, actas, documentos). En local, S3_ENDPOINT_URL apunta al emulador de
    # S3 dentro de la red de los contenedores y S3_ENDPOINT_PUBLICO_URL a la dirección que abre
    # el navegador (con ella se firman los enlaces de descarga). En AWS no se definen.
    s3_bucket: str = Field(min_length=1)
    s3_endpoint_url: str | None = Field(default=None, pattern=r"^https?://")
    s3_endpoint_publico_url: str | None = Field(default=None, pattern=r"^https?://")
    # Remitente verificado en SES y URL pública del frontend (para los enlaces de los correos).
    ses_remitente: str = Field(min_length=3)
    app_url: str = Field(pattern=r"^https?://")
    # Llaves VAPID de Web Push (la privada llega desde Secrets Manager) y el contacto que
    # exigen los servicios de push (mailto: o URL).
    vapid_llave_publica: str = Field(min_length=20)
    vapid_llave_privada: SecretStr
    vapid_contacto: str = Field(pattern=r"^(mailto:|https://)")
    # Prefijo de los secretos de cada conjunto en Secrets Manager (por ejemplo
    # ``tucasa/prod``); el rol de la API solo puede crear y leer secretos bajo él. En local,
    # SECRETOS_ENDPOINT_URL puede apuntar a un emulador de Secrets Manager.
    secretos_prefijo: str = Field(pattern=r"^[A-Za-z0-9/_+=.@-]{3,100}$")
    # Días en que un secreto reemplazado aún se puede restaurar antes de borrarse (AWS: 7 a 30).
    secretos_dias_recuperacion: int = Field(default=7, ge=7, le=30)
    secretos_endpoint_url: str | None = Field(default=None, pattern=r"^https?://")

    # Parámetros técnicos de operación (no son datos del negocio).
    db_pool_min: int = 1
    db_pool_max: int = 10
    mfa_cache_segundos: int = 60
    archivo_max_bytes: int = Field(default=10_000_000, gt=0)
    correo_intervalo_segundos: int = Field(default=30, gt=0)
    correo_lote: int = Field(default=20, gt=0)
    correo_max_intentos: int = Field(default=5, gt=0)
    # Espera exponencial entre reintentos de un correo (base y máximo, en segundos) y minutos
    # tras los cuales un correo ENVIANDO se da por abandonado (el proceso se cayó) y se retoma.
    correo_segundos_reintento: int = Field(default=60, gt=0)
    correo_max_segundos_reintento: int = Field(default=3600, gt=0)
    correo_minutos_abandono: int = Field(default=10, gt=0)
    # La API despacha la cola de correos en segundo plano; la tarea programada también lo hace.
    despachar_correos: bool = True
    # Zona horaria en la que se calculan "hoy" y los horarios de portería.
    zona_horaria: str = "America/Bogota"
    push_timeout_segundos: float = Field(default=5, gt=0)
    # Bandeja de salida de avisos push: avisos por ronda, envíos simultáneos, intentos, espera
    # exponencial entre ellos (segundos) y minutos para dar por abandonado un aviso tomado.
    push_lote: int = Field(default=50, gt=0)
    push_concurrencia: int = Field(default=10, gt=0, le=100)
    push_max_intentos: int = Field(default=5, gt=0)
    push_segundos_reintento: int = Field(default=30, gt=0)
    push_max_segundos_reintento: int = Field(default=900, gt=0)
    push_minutos_abandono: int = Field(default=5, gt=0)
    # Servicios de push admitidos (separados por coma; «.dominio» admite subdominios). Por
    # defecto, los de Chrome/Edge (FCM), Safari (Apple), Firefox (Mozilla) y Windows (WNS); una
    # suscripción a otro host se rechaza para que el servidor no haga peticiones arbitrarias.
    push_hosts_permitidos: Annotated[tuple[str, ...], NoDecode] = HOSTS_PUSH_CONOCIDOS
    # Generación de documentos PDF: intentos antes de dejar el trabajo FALLIDO y espera
    # exponencial entre ellos (base y máximo, en segundos).
    documentos_max_intentos: int = Field(default=5, gt=0)
    documentos_segundos_reintento: int = Field(default=60, gt=0)
    documentos_max_segundos_reintento: int = Field(default=3600, gt=0)
    # Intentos fallidos de búsqueda por código que admite cada guarda por minuto.
    porteria_intentos_por_minuto: int = Field(default=5, gt=0)
    # Segundos que una llamada de portería timbra antes de darse por no contestada.
    llamada_timbre_segundos: int = Field(default=60, gt=0)
    # API de Wompi (documentación pública de Wompi Colombia).
    wompi_url_pruebas: str = Field(default="https://sandbox.wompi.co/v1", pattern=r"^https://")
    wompi_url_produccion: str = Field(
        default="https://production.wompi.co/v1", pattern=r"^https://"
    )
    wompi_url_checkout: str = Field(default="https://checkout.wompi.co/p/", pattern=r"^https://")
    wompi_timeout_segundos: float = Field(default=10, gt=0)
    # Minutos tras los cuales una factura tomada por el worker se da por abandonada.
    factus_minutos_abandono: int = Field(default=10, gt=0)
    # Espera máxima entre reintentos de una factura que no se pudo enviar.
    factus_max_minutos_reintento: int = Field(default=360, gt=0)
    # Domicilios: espera de cada aviso a la app, intentos antes de darlo por fallido, espera
    # máxima entre reintentos y minutos tras los cuales un envío tomado se da por abandonado.
    domicilios_timeout_segundos: float = Field(default=10, gt=0)
    domicilios_max_intentos: int = Field(default=10, gt=0)
    domicilios_max_minutos_reintento: int = Field(default=60, gt=0)
    domicilios_minutos_abandono: int = Field(default=10, gt=0)
    # Minutos que dura el enlace de pago de Wompi que muestra la tablet.
    wompi_minutos_enlace: int = Field(default=30, gt=0)
    # Segundos entre mensajes de mantenimiento del flujo SSE (el ALB corta a los 60 s).
    sse_keepalive_segundos: int = Field(default=15, gt=0)
    sse_max_segundos: int = Field(default=900, gt=0)
    # Cartera: colas SQS de trabajos de documentos y de eventos de entrega de SES (vía SNS).
    # Sin cola de documentos, la API genera los PDF en línea al terminar cada transacción.
    sqs_documentos_url: str | None = Field(default=None, pattern=r"^https://")
    sqs_eventos_correo_url: str | None = Field(default=None, pattern=r"^https://")
    sqs_endpoint_url: str | None = Field(default=None, pattern=r"^https?://")
    worker_espera_segundos: int = Field(default=20, ge=1, le=20)
    # Configuration set de SES que publica entregas, rebotes y quejas.
    ses_configuracion_eventos: str | None = None
    # Fuente oficial de la tasa certificada (lista JSON). Sin URL, la registra el SUPER_ADMIN.
    tasa_referencia_url: str | None = Field(default=None, pattern=r"^https://")
    tasa_referencia_campo_desde: str | None = None
    tasa_referencia_campo_hasta: str | None = None
    tasa_referencia_campo_ibc: str | None = None
    tasa_referencia_campo_usura: str | None = None
    tasa_referencia_timeout_segundos: float = Field(default=10, gt=0)
    # Revisión de fraude con IA: modelo de Claude en Amazon Bedrock (ID con el prefijo
    # ``anthropic.``) y su precio en dólares por millón de tokens. Sin modelo, el SUPER_ADMIN
    # no puede habilitar el módulo; reglas y estadística no dependen de él.
    bedrock_modelo: str | None = Field(default=None, pattern=r"^[A-Za-z0-9._:/-]{3,200}$")
    bedrock_region: str | None = None
    bedrock_precio_entrada_usd_millon: Decimal | None = Field(default=None, gt=0)
    bedrock_precio_salida_usd_millon: Decimal | None = Field(default=None, gt=0)
    bedrock_max_tokens: int = Field(default=4096, gt=0)
    bedrock_max_reintentos: int = Field(default=3, ge=0, le=10)
    bedrock_timeout_segundos: float = Field(default=120, gt=0)
    # Minutos tras los cuales una revisión EN_PROCESO se considera abandonada y se retoma.
    ia_minutos_abandono: int = Field(default=60, gt=0)
    # Veces que se toma una revisión abandonada antes de dejarla FALLIDA, y veces que el
    # calendario reintenta un periodo cuya revisión quedó FALLIDA (un día más de espera por
    # cada falla).
    ia_max_intentos: int = Field(default=3, gt=0, le=10)

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _separar_origenes(cls, valor: object) -> object:
        if isinstance(valor, str):
            return [origen.strip() for origen in valor.split(",") if origen.strip()]
        return valor

    @field_validator("push_hosts_permitidos", mode="before")
    @classmethod
    def _separar_hosts_push(cls, valor: object) -> object:
        if isinstance(valor, str):
            return tuple(h.strip().lower() for h in valor.split(",") if h.strip())
        return valor

    @model_validator(mode="after")
    def _exigir_conexion(self) -> "Settings":
        partes = (self.db_host, self.db_name, self.db_user, self.db_password)
        if self.database_url is None and not all(partes):
            raise ValueError("Define DATABASE_URL o DB_HOST, DB_NAME, DB_USER y DB_PASSWORD")
        return self

    @model_validator(mode="after")
    def _exigir_campos_tasa(self) -> "Settings":
        campos = (
            self.tasa_referencia_campo_desde,
            self.tasa_referencia_campo_hasta,
            self.tasa_referencia_campo_ibc,
            self.tasa_referencia_campo_usura,
        )
        if self.tasa_referencia_url is not None and not all(campos):
            raise ValueError("Con TASA_REFERENCIA_URL define también los cuatro campos")
        return self

    @model_validator(mode="after")
    def _exigir_precios_ia(self) -> "Settings":
        precios = (self.bedrock_precio_entrada_usd_millon, self.bedrock_precio_salida_usd_millon)
        if self.bedrock_modelo is not None and not all(precios):
            raise ValueError("Con BEDROCK_MODELO define también los precios por millón de tokens")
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
