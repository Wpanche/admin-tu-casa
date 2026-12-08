"""El rol de las tareas de ECS permite cada operación de Cognito que usa el backend.

Si el código llama una operación que la política del stack compute no concede, AWS responde
AccessDeniedException solo en el ambiente desplegado. Esta prueba compara las llamadas del
proveedor de identidad con las acciones ``cognito-idp:*`` de ``infra/compute.yaml``.
"""

import re
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[3]
PROVEEDOR = RAIZ / "backend" / "app" / "infrastructure" / "cognito" / "proveedor.py"
PLANTILLA = RAIZ / "infra" / "compute.yaml"


def _operaciones_del_codigo() -> set[str]:
    codigo = PROVEEDOR.read_text(encoding="utf-8")
    metodos = set(re.findall(r"self\._cliente\.([a-z_]+)", codigo))
    return {"".join(parte.capitalize() for parte in m.split("_")).lower() for m in metodos}


def _acciones_permitidas() -> set[str]:
    plantilla = PLANTILLA.read_text(encoding="utf-8")
    return {a.lower() for a in re.findall(r"cognito-idp:([A-Za-z]+)", plantilla)}


def test_el_codigo_usa_operaciones_de_cognito() -> None:
    assert "listusersingroup" in _operaciones_del_codigo()


def test_la_politica_del_rol_de_tareas_concede_cada_operacion() -> None:
    faltantes = _operaciones_del_codigo() - _acciones_permitidas()
    assert not faltantes, f"Faltan en infra/compute.yaml: {sorted(faltantes)}"
