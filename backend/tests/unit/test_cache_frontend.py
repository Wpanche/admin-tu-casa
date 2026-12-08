"""El despliegue solo marca como inmutables los archivos del frontend con hash en el nombre.

Un archivo que conserva su nombre entre versiones (favicon, manifiesto, íconos, service
worker) marcado ``immutable`` se queda viejo en CloudFront y en el navegador durante un año.
"""

import re
from fnmatch import fnmatch
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[3]
FLUJO = RAIZ / ".github" / "workflows" / "desplegar.yml"
PUBLICO = RAIZ / "frontend" / "public"
DEL_SERVICE_WORKER = ["ngsw.json", "ngsw-worker.js", "safety-worker.js", "worker-basic.min.js"]


def _patrones_inmutables() -> list[str]:
    flujo = FLUJO.read_text(encoding="utf-8")
    bloque = re.search(r"CON_HASH=\((.*?)\)", flujo, re.S)
    assert bloque, "No se encontró la lista CON_HASH en desplegar.yml"
    return re.findall(r'--include "([^"]+)"', bloque.group(1))


def _sin_hash() -> list[str]:
    publicos = [str(p.relative_to(PUBLICO)) for p in PUBLICO.rglob("*") if p.is_file()]
    return publicos + DEL_SERVICE_WORKER + ["index.html", "config.json"]


def test_los_archivos_con_hash_son_inmutables() -> None:
    patrones = _patrones_inmutables()
    for nombre in ["main-R7Q4YDFH.js", "chunk-BY-9Uvc-.js", "styles-DKU7CEHJ.css"]:
        assert any(fnmatch(nombre, p) for p in patrones), nombre


def test_ningun_archivo_sin_hash_queda_inmutable() -> None:
    patrones = _patrones_inmutables()
    inmutables = [n for n in _sin_hash() if any(fnmatch(n, p) for p in patrones)]
    assert not inmutables, f"Estos archivos no cambian de nombre: {inmutables}"
    assert "favicon.ico" in _sin_hash()


def test_cada_despliegue_invalida_toda_la_distribucion() -> None:
    assert '--paths "/*"' in FLUJO.read_text(encoding="utf-8")


def test_el_build_lleva_la_version_del_despliegue() -> None:
    """La marca de agua del portal muestra el commit compilado en el JavaScript."""
    flujo = FLUJO.read_text(encoding="utf-8")
    assert '--define "VERSION_PORTAL=' in flujo
    assert "GITHUB_SHA" in flujo


def test_cloudfront_se_invalida_completo_en_cada_despliegue() -> None:
    flujo = FLUJO.read_text(encoding="utf-8")
    assert re.search(r'create-invalidation[^\n]*\\\n\s*--paths "/\*"', flujo)


def test_fuera_de_produccion_el_portal_se_actualiza_solo() -> None:
    script = (RAIZ / "infra" / "escribir-config.sh").read_text(encoding="utf-8")
    assert '"actualizacionAutomatica": ambiente != "prod"' in script
