"""Extracción del texto de los PDF que genera WeasyPrint, para verificar su contenido en las
pruebas sin depender de librerías ni programas externos.

WeasyPrint escribe el texto con fuentes CID (Identity-H, códigos de 2 bytes) y adjunta a cada
fuente su mapa ToUnicode; los diccionarios pueden ir dentro de flujos de objetos (ObjStm).
Esto basta para los PDF del sistema; no pretende leer PDF arbitrarios.
"""

import re
import zlib

_OBJETO = re.compile(rb"(\d+) 0 obj\s*(.*?)(stream\r?\n|endobj)", re.S)
_REFERENCIA = re.compile(rb"/([^\s/<>\[\]()]+)\s+(\d+) 0 R")
_OPERACION = re.compile(
    rb"/([^\s/<>\[\]()]+)\s+[-\d.]+\s+Tf"
    rb"|[-\d.]+\s+[-\d.]+\s+[-\d.]+\s+[-\d.]+\s+[-\d.]+\s+([-\d.]+)\s+Tm"
    rb"|\[((?:[^\]\\]|\\.)*)\]\s*TJ"
    rb"|<([0-9a-fA-F]*)>\s*Tj"
)


def _objetos(pdf: bytes) -> dict[int, tuple[bytes, bytes | None]]:
    """Número de objeto → (diccionario, flujo descomprimido o ``None``)."""
    objetos: dict[int, tuple[bytes, bytes | None]] = {}
    for coincidencia in _OBJETO.finditer(pdf):
        numero, cabecera, fin = int(coincidencia[1]), coincidencia[2], coincidencia[3]
        if fin == b"endobj":
            objetos[numero] = (cabecera, None)
            continue
        largo = re.search(rb"/Length (\d+)", cabecera)
        assert largo is not None, "flujo sin /Length"
        crudo = pdf[coincidencia.end() : coincidencia.end() + int(largo[1])]
        flujo = zlib.decompress(crudo) if b"/FlateDecode" in cabecera else crudo
        objetos[numero] = (cabecera, flujo)
        if b"/ObjStm" in cabecera:
            objetos.update(_del_flujo_de_objetos(cabecera, flujo))
    return objetos


def _del_flujo_de_objetos(cabecera: bytes, flujo: bytes) -> dict[int, tuple[bytes, None]]:
    cantidad = re.search(rb"/N (\d+)", cabecera)
    primero = re.search(rb"/First (\d+)", cabecera)
    assert cantidad is not None and primero is not None
    indice = [int(x) for x in flujo[: int(primero[1])].split()]
    pares = list(zip(indice[::2], indice[1::2], strict=True))
    contenidos: dict[int, tuple[bytes, None]] = {}
    for posicion, (numero, desplazamiento) in enumerate(pares):
        inicio = int(primero[1]) + desplazamiento
        fin = int(primero[1]) + pares[posicion + 1][1] if posicion + 1 < len(pares) else len(flujo)
        contenidos[numero] = (flujo[inicio:fin], None)
    return contenidos


def _cmap(flujo: bytes) -> dict[int, str]:
    mapa: dict[int, str] = {}
    for bloque in re.findall(rb"beginbfchar(.*?)endbfchar", flujo, re.S):
        for origen, destino in re.findall(rb"<([0-9a-fA-F]+)>\s*<([0-9a-fA-F]+)>", bloque):
            mapa[int(origen, 16)] = bytes.fromhex(destino.decode()).decode("utf-16-be")
    for bloque in re.findall(rb"beginbfrange(.*?)endbfrange", flujo, re.S):
        for desde, hasta, destino in re.findall(
            rb"<([0-9a-fA-F]+)>\s*<([0-9a-fA-F]+)>\s*<([0-9a-fA-F]+)>", bloque
        ):
            base = int(destino, 16)
            for desplazamiento, codigo in enumerate(range(int(desde, 16), int(hasta, 16) + 1)):
                mapa[codigo] = chr(base + desplazamiento)
    return mapa


def _fuentes(objetos: dict[int, tuple[bytes, bytes | None]]) -> dict[bytes, dict[int, str]]:
    """Nombre de recurso de cada fuente (``/f-0-0``) → su mapa ToUnicode."""
    mapas: dict[int, dict[int, str]] = {}
    for numero, (cabecera, _) in objetos.items():
        referencia = re.search(rb"/ToUnicode (\d+) 0 R", cabecera)
        if referencia is not None:
            flujo = objetos[int(referencia[1])][1]
            mapas[numero] = _cmap(flujo or b"")
    diccionarios = [c for c, _ in objetos.values()]
    for cabecera, _ in list(objetos.values()):
        referencia = re.search(rb"/Font (\d+) 0 R", cabecera)
        if referencia is not None:
            diccionarios.append(objetos[int(referencia[1])][0])
    nombres: dict[bytes, dict[int, str]] = {}
    for diccionario in diccionarios:
        for nombre, numero in _REFERENCIA.findall(diccionario):
            if int(numero) in mapas:
                nombres[nombre] = mapas[int(numero)]
    return nombres


def _decodificar(hexadecimal: bytes, mapa: dict[int, str]) -> str:
    codigos = bytes.fromhex(hexadecimal.decode())
    return "".join(
        mapa.get(int.from_bytes(codigos[i : i + 2], "big"), "")
        for i in range(0, len(codigos) - 1, 2)
    )


def texto_pdf(pdf: bytes) -> str:
    """Texto del PDF: un salto de línea por renglón y un espacio entre bloques de un renglón."""
    assert pdf.startswith(b"%PDF"), "no es un PDF"
    objetos = _objetos(pdf)
    fuentes = _fuentes(objetos)
    contenidos = [
        int(n) for c, _ in objetos.values() for n in re.findall(rb"/Contents (\d+) 0 R", c)
    ]
    partes: list[str] = []
    for numero in contenidos:
        flujo = objetos[numero][1] or b""
        mapa: dict[int, str] = {}
        renglon: bytes | None = None
        for fuente, alto, arreglo, simple in _OPERACION.findall(flujo):
            if fuente:
                mapa = fuentes.get(fuente, {})
            elif alto:
                partes.append("\n" if renglon not in (None, alto) else " ")
                renglon = alto
            else:
                for trozo in re.findall(rb"<([0-9a-fA-F]*)>", arreglo) if arreglo else [simple]:
                    partes.append(_decodificar(trozo, mapa))
        partes.append("\n")
    return "".join(partes)


def normalizado(texto: str) -> str:
    """Texto con los espacios colapsados, para buscar frases sin depender de la maquetación."""
    return " ".join(texto.split())
