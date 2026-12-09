"""Piezas de la revisión del censo que no necesitan base de datos."""

import pytest

from app.application.configuracion.secciones import OCULTO, cambios_para_auditoria
from app.application.efectos import efectos_diferidos
from app.application.importacion import AccionFila, analizar_archivo
from app.domain.entidades import Cambio
from app.domain.enums import SeccionConfiguracion


async def test_efectos_se_ejecutan_al_final_y_se_compensan_si_algo_falla() -> None:
    registro: list[str] = []

    async def anotar(texto: str) -> None:
        registro.append(texto)

    async with efectos_diferidos() as efectos:
        efectos.al_revertir(lambda: anotar("eliminar cuenta"))
        efectos.al_confirmar(lambda: anotar("deshabilitar"))
        assert registro == []
    assert registro == ["deshabilitar"]

    registro.clear()
    with pytest.raises(RuntimeError):
        async with efectos_diferidos() as efectos:
            efectos.al_revertir(lambda: anotar("eliminar cuenta"))
            efectos.al_confirmar(lambda: anotar("deshabilitar"))
            raise RuntimeError("falla del caso de uso")
    assert registro == ["eliminar cuenta"]


async def test_si_falla_un_efecto_al_confirmar_se_compensa() -> None:
    registro: list[str] = []

    async def anotar(texto: str) -> None:
        registro.append(texto)

    async def fallar() -> None:
        raise ConnectionError("el proveedor no respondió")

    with pytest.raises(ConnectionError):
        async with efectos_diferidos() as externos:
            externos.al_revertir(lambda: anotar("eliminar cuenta"))
            externos.al_confirmar(fallar)
    assert registro == ["eliminar cuenta"]


def test_la_auditoria_de_cambios_enmascara_los_secretos() -> None:
    cambios = [
        Cambio(SeccionConfiguracion.GENERAL, "general.ciudad", "Ciudad", "Cali", "Pasto"),
        Cambio(
            SeccionConfiguracion.RECAUDO,
            "recaudo.wompi_secretos",
            "Secretos de Wompi",
            None,
            {"referencia": "ruta/del/secreto", "pista": "prv_…1234"},
        ),
        Cambio(
            SeccionConfiguracion.CONTABILIDAD,
            "contabilidad.factus_cuenta",
            "Cuenta de Factus",
            {"modo": "PRUEBAS", "referencia": "ruta/anterior", "pista": "a…b"},
            {"modo": "PRODUCCION", "referencia": "ruta/nueva", "clientSecret": "valor"},
        ),
    ]
    auditados = {c["parametro"]: c for c in cambios_para_auditoria(cambios)}
    assert auditados["general.ciudad"] == {
        "parametro": "general.ciudad",
        "anterior": "Cali",
        "nuevo": "Pasto",
    }
    assert auditados["recaudo.wompi_secretos"]["anterior"] is None
    assert auditados["recaudo.wompi_secretos"]["nuevo"] == OCULTO
    factus = auditados["contabilidad.factus_cuenta"]
    assert factus["anterior"] == {"modo": "PRUEBAS", "referencia": OCULTO, "pista": "a…b"}
    assert factus["nuevo"] == {"modo": "PRODUCCION", "referencia": OCULTO, "clientSecret": OCULTO}
    assert "ruta" not in str(auditados)


def test_la_importacion_rechaza_el_separador_en_torre_y_numero() -> None:
    contenido = b"torre,numero,tipo,coeficiente\nA|B,101,CASA,50\nA,1|02,CASA,50\n"
    analisis = analizar_archivo(contenido, [])
    assert not analisis.valido
    assert [f.accion for f in analisis.filas] == [AccionFila.ERROR, AccionFila.ERROR]
    assert all("«|»" in " ".join(f.errores) for f in analisis.filas)
