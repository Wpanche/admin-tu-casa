"""El código de producción no contiene datos quemados (README, sección 9).

Recorre el backend (``app/``), el frontend (``src/``, sin pruebas ni el esquema generado) y las
funciones Lambda, y falla si encuentra correos, llaves de API, identificadores de AWS o URLs de
servicios que no sean los públicos y documentados de cada proveedor. La configuración de cada
ambiente llega por variables de entorno, Secrets Manager o ``config.json`` en tiempo de
ejecución.
"""

import re
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[3]
CARPETAS = (RAIZ / "backend" / "app", RAIZ / "frontend" / "src", RAIZ / "infra" / "lambdas")
EXTENSIONES = {".py", ".ts", ".html", ".json", ".j2", ".jinja", ".scss", ".css"}
EXCLUIDOS = (".spec.ts", "esquema.ts")

# Hosts públicos de los proveedores, iguales en todos los ambientes. Las URLs propias de cada
# ambiente (API, Cognito, buckets) nunca van en el código.
HOSTS_PUBLICOS = {
    "fonts.googleapis.com",
    "fonts.gstatic.com",
    "wa.me",
    "sandbox.wompi.co",
    "production.wompi.co",
    "checkout.wompi.co",
    "api-sandbox.factus.com.co",
    "api.factus.com.co",
    "developers.factus.com.co",
}
_HOST_PLANTILLA = re.compile(r"\{[^}]+\}|\$\{[^}]+\}")
_URL = re.compile(r"https?://([^/\s\"'`)>?]+)")
PATRONES = {
    "correo": re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+\.[A-Za-z0-9.-]*[a-z]{2,}"),
    "llave de API": re.compile(r"\b(?:pub|prv|pk|sk|test)_(?:test|prod)_[A-Za-z0-9]{6,}"),
    "user pool de Cognito": re.compile(r"\b[a-z]{2}-[a-z]+-\d_[A-Za-z0-9]{6,}\b"),
    "ARN de AWS": re.compile(r"arn:aws:[a-z0-9-]+:[a-z0-9-]*:\d{12}"),
    "llave de acceso de AWS": re.compile(r"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b"),
}
# Fragmentos legítimos que parecen correos: decoradores de Angular dentro de plantillas y
# dominios reservados para documentación (RFC 2606).
_CORREO_PERMITIDO = re.compile(r"@(?:example\.(?:com|org)|[a-z]+\.invalid)$|^[^@]*@(?:\d|media)")


def _archivos() -> list[Path]:
    return sorted(
        ruta
        for carpeta in CARPETAS
        if carpeta.exists()
        for ruta in carpeta.rglob("*")
        if ruta.is_file()
        and ruta.suffix in EXTENSIONES
        and not ruta.name.endswith(EXCLUIDOS)
        and "node_modules" not in ruta.parts
        and "__pycache__" not in ruta.parts
    )


def _hallazgos(ruta: Path, raiz: Path = RAIZ) -> list[str]:
    texto = ruta.read_text(encoding="utf-8", errors="ignore")
    encontrados = []
    for numero, linea in enumerate(texto.splitlines(), start=1):
        for host in _URL.findall(linea):
            if _HOST_PLANTILLA.search(host) or host in HOSTS_PUBLICOS:
                continue
            if host.startswith(("localhost", "127.0.0.1")) or host.endswith(".amazonaws.com"):
                continue
            encontrados.append(f"{ruta.relative_to(raiz)}:{numero}: URL {host}")
        for nombre, patron in PATRONES.items():
            for valor in patron.findall(linea):
                if nombre == "correo" and _CORREO_PERMITIDO.search(valor):
                    continue
                encontrados.append(f"{ruta.relative_to(raiz)}:{numero}: {nombre} {valor}")
    return encontrados


def test_hay_codigo_que_revisar() -> None:
    if not (RAIZ / "frontend" / "src").exists():
        pytest.skip("El frontend no está en este árbol")
    assert len(_archivos()) > 100


def test_el_codigo_no_contiene_datos_quemados() -> None:
    hallazgos = [h for ruta in _archivos() for h in _hallazgos(ruta)]
    assert hallazgos == [], "\n".join(hallazgos)


@pytest.mark.parametrize(
    "linea",
    [
        'API_URL = "https://api.miconjunto.co/v1"',
        "correo = 'admin@conjunto-real.com'",
        'llave = "pub_prod_AbCdEf123456"',
        'pool = "us-east-1_AbCdEf123"',
        "arn:aws:iam::123456789012:role/tucasa",
    ],
)
def test_detecta_datos_quemados(tmp_path: Path, linea: str) -> None:
    archivo = tmp_path / "modulo.py"
    archivo.write_text(linea + "\n", encoding="utf-8")
    assert _hallazgos(archivo, tmp_path)


# Plazos de retención que viven en la base (migración 0036): no deben volver a ser constantes
# del código.
_PLAZOS_EN_BASE = re.compile(
    r"^\s*_?DIAS_RETENCION_(?:EMPRENDIMIENTO_CERRADO|EVENTOS|CUERPO_CORREO|AVISOS_PUSH)\s*=",
    re.MULTILINE,
)


def test_los_plazos_de_retencion_no_estan_quemados() -> None:
    hallazgos = [
        str(ruta.relative_to(RAIZ))
        for ruta in (RAIZ / "backend" / "app").rglob("*.py")
        if _PLAZOS_EN_BASE.search(ruta.read_text(encoding="utf-8"))
    ]
    assert hallazgos == []
