import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

from app.core.errores import NoAutenticado
from app.infrastructure.cognito.verificador import VerificadorAccessTokenCognito
from tests.conftest import CLIENTE_PRUEBAS, ISSUER_PRUEBAS
from tests.dobles import EmisorTokens, LlavesLocales


@pytest.fixture
def verificador(llaves: LlavesLocales) -> VerificadorAccessTokenCognito:
    return VerificadorAccessTokenCognito(llaves, issuer=ISSUER_PRUEBAS, client_id=CLIENTE_PRUEBAS)


def test_acepta_access_token_valido_con_grupos(
    verificador: VerificadorAccessTokenCognito, emisor: EmisorTokens
) -> None:
    identidad = verificador.verificar(emisor.access_token("sub-1", ["super-admin"]))
    assert identidad.sub == "sub-1"
    assert identidad.grupos == frozenset({"super-admin"})


@pytest.mark.parametrize(
    "parametros",
    [
        {"expira_en": -10},
        {"token_use": "id"},
        {"client_id": "otro-cliente"},
        {"issuer": "https://otro-pool.invalid"},
    ],
    ids=["vencido", "id-token", "otro-app-client", "otro-user-pool"],
)
def test_rechaza_tokens_invalidos(
    verificador: VerificadorAccessTokenCognito, emisor: EmisorTokens, parametros: dict[str, object]
) -> None:
    with pytest.raises(NoAutenticado):
        verificador.verificar(emisor.access_token("sub-1", **parametros))  # type: ignore[arg-type]


def test_rechaza_firma_de_otra_llave(
    verificador: VerificadorAccessTokenCognito, emisor: EmisorTokens
) -> None:
    otra = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    with pytest.raises(NoAutenticado):
        verificador.verificar(emisor.access_token("sub-1", llave=otra))


def test_rechaza_texto_que_no_es_jwt(verificador: VerificadorAccessTokenCognito) -> None:
    with pytest.raises(NoAutenticado):
        verificador.verificar("no-es-un-token")
