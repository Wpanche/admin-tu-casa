"""Repositorios de archivos, documentos, vehículos y mascotas (SQL explícito, sin ORM)."""

from collections.abc import Sequence
from datetime import date
from uuid import UUID

from app.domain.entidades import (
    Archivo,
    DatosMascota,
    Documento,
    DocumentoVehiculo,
    Mascota,
    NuevoArchivo,
    RequisitoVehiculo,
    Vehiculo,
)
from app.domain.enums import CategoriaDocumento, EstadoVehiculo, TipoVehiculo
from app.domain.puertos import TipoVencimiento, VencimientoMascota
from app.infrastructure.repositories.base import Fila, Filtros, RepositorioBase

_COLUMNAS_ARCHIVO = (
    "id, conjunto_id, llave, nombre, tipo_contenido, tamano_bytes, hash_sha256, subido_en"
)


def _archivo(fila: Fila, prefijo: str = "") -> Archivo:
    return Archivo(
        id=fila[f"{prefijo}id"],
        conjunto_id=fila[f"{prefijo}conjunto_id"],
        llave=fila[f"{prefijo}llave"],
        nombre=fila[f"{prefijo}nombre"],
        tipo_contenido=fila[f"{prefijo}tipo_contenido"],
        tamano_bytes=int(fila[f"{prefijo}tamano_bytes"]),
        hash_sha256=fila[f"{prefijo}hash_sha256"],
        subido_en=fila[f"{prefijo}subido_en"],
    )


def _archivo_opcional(fila: Fila, prefijo: str) -> Archivo | None:
    return _archivo(fila, prefijo) if fila[f"{prefijo}id"] is not None else None


def _columnas_archivo(alias: str, prefijo: str) -> str:
    return ", ".join(
        f"{alias}.{c} AS {prefijo}{c}"
        for c in (
            "id",
            "conjunto_id",
            "llave",
            "nombre",
            "tipo_contenido",
            "tamano_bytes",
            "hash_sha256",
            "subido_en",
        )
    )


class RepositorioArchivosPostgres(RepositorioBase):
    async def crear(self, nuevo: NuevoArchivo) -> Archivo:
        fila = await self._uno_obligatorio(
            f"""
            INSERT INTO archivos (conjunto_id, llave, nombre, tipo_contenido, tamano_bytes,
                                  hash_sha256, subido_por_id)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            RETURNING {_COLUMNAS_ARCHIVO}
            """,
            (
                nuevo.conjunto_id,
                nuevo.llave,
                nuevo.nombre,
                nuevo.tipo_contenido,
                nuevo.tamano_bytes,
                nuevo.hash_sha256,
                nuevo.subido_por_id,
            ),
        )
        return _archivo(fila)

    async def por_id(self, conjunto_id: UUID, archivo_id: UUID) -> Archivo | None:
        fila = await self._uno(
            f"SELECT {_COLUMNAS_ARCHIVO} FROM archivos WHERE conjunto_id = %s AND id = %s",
            (conjunto_id, archivo_id),
        )
        return _archivo(fila) if fila else None

    async def eliminar(self, conjunto_id: UUID, archivo_ids: Sequence[UUID]) -> Sequence[str]:
        if not archivo_ids:
            return []
        filas = await self._todos(
            "DELETE FROM archivos WHERE conjunto_id = %s AND id = ANY(%s) RETURNING llave",
            (conjunto_id, list(archivo_ids)),
        )
        return [f["llave"] for f in filas]


_CONSULTA_DOCUMENTOS = f"""
    SELECT d.id, d.conjunto_id, d.titulo, d.categoria, d.visible_para_residentes, d.creado_en,
           {_columnas_archivo("a", "a_")}
      FROM documentos d
      JOIN archivos a ON a.id = d.archivo_id AND a.conjunto_id = d.conjunto_id
"""


def _documento(fila: Fila) -> Documento:
    return Documento(
        id=fila["id"],
        conjunto_id=fila["conjunto_id"],
        titulo=fila["titulo"],
        categoria=CategoriaDocumento(fila["categoria"]),
        archivo=_archivo(fila, "a_"),
        visible_para_residentes=fila["visible_para_residentes"],
        creado_en=fila["creado_en"],
    )


class RepositorioDocumentosPostgres(RepositorioBase):
    async def crear(
        self,
        conjunto_id: UUID,
        titulo: str,
        categoria: CategoriaDocumento,
        archivo_id: UUID,
        visible_para_residentes: bool,
        creado_por_id: UUID,
    ) -> Documento:
        fila = await self._uno_obligatorio(
            """
            INSERT INTO documentos (conjunto_id, titulo, categoria, archivo_id,
                                    visible_para_residentes, creado_por_id)
            VALUES (%s, %s, %s, %s, %s, %s)
            RETURNING id
            """,
            (
                conjunto_id,
                titulo,
                str(categoria),
                archivo_id,
                visible_para_residentes,
                creado_por_id,
            ),
        )
        documento = await self.por_id(conjunto_id, fila["id"])
        if documento is None:
            raise LookupError("El documento recién creado no existe")
        return documento

    async def listar(
        self,
        conjunto_id: UUID,
        categorias: frozenset[CategoriaDocumento] | None = None,
        solo_visibles: bool = False,
    ) -> Sequence[Documento]:
        condiciones = ["d.conjunto_id = %s", "d.activo"]
        parametros: list[object] = [conjunto_id]
        if categorias is not None:
            condiciones.append("d.categoria = ANY(%s)")
            parametros.append([str(c) for c in categorias])
        if solo_visibles:
            condiciones.append("d.visible_para_residentes")
        filas = await self._todos(
            f"{_CONSULTA_DOCUMENTOS} WHERE {' AND '.join(condiciones)} ORDER BY d.creado_en DESC",
            parametros,
        )
        return [_documento(fila) for fila in filas]

    async def por_id(self, conjunto_id: UUID, documento_id: UUID) -> Documento | None:
        fila = await self._uno(
            f"{_CONSULTA_DOCUMENTOS} WHERE d.conjunto_id = %s AND d.id = %s AND d.activo",
            (conjunto_id, documento_id),
        )
        return _documento(fila) if fila else None

    async def actualizar(
        self, conjunto_id: UUID, documento_id: UUID, titulo: str, visible_para_residentes: bool
    ) -> Documento:
        await self._ejecutar(
            "UPDATE documentos SET titulo = %s, visible_para_residentes = %s "
            "WHERE conjunto_id = %s AND id = %s AND activo",
            (titulo, visible_para_residentes, conjunto_id, documento_id),
        )
        documento = await self.por_id(conjunto_id, documento_id)
        if documento is None:
            raise LookupError("El documento no existe")
        return documento

    async def desactivar(self, conjunto_id: UUID, documento_id: UUID) -> None:
        await self._ejecutar(
            "UPDATE documentos SET activo = false WHERE conjunto_id = %s AND id = %s",
            (conjunto_id, documento_id),
        )

    async def en_uso_como_acta(self, conjunto_id: UUID, documento_id: UUID) -> bool:
        fila = await self._uno_obligatorio(
            "SELECT EXISTS (SELECT 1 FROM membresias WHERE conjunto_id = %s "
            "AND acta_documento_id = %s) OR EXISTS (SELECT 1 FROM cambios_consejo "
            "WHERE conjunto_id = %s AND acta_documento_id = %s) AS existe",
            (conjunto_id, documento_id, conjunto_id, documento_id),
        )
        return bool(fila["existe"])


_COLUMNAS_VEHICULO = (
    "id, conjunto_id, unidad_id, placa, tipo, marca_color, estado, motivo_rechazo, revisado_en, "
    "solicita_parqueadero"
)


def _vehiculo(fila: Fila) -> Vehiculo:
    return Vehiculo(
        id=fila["id"],
        conjunto_id=fila["conjunto_id"],
        unidad_id=fila["unidad_id"],
        placa=fila["placa"],
        tipo=TipoVehiculo(fila["tipo"]),
        marca_color=fila["marca_color"],
        estado=EstadoVehiculo(fila["estado"]),
        motivo_rechazo=fila["motivo_rechazo"],
        revisado_en=fila["revisado_en"],
        solicita_parqueadero=fila["solicita_parqueadero"],
    )


class RepositorioVehiculosPostgres(RepositorioBase):
    async def listar(
        self,
        conjunto_id: UUID,
        unidad_id: UUID | None = None,
        estado: EstadoVehiculo | None = None,
    ) -> Sequence[Vehiculo]:
        filas = await self._todos(
            f"SELECT {_COLUMNAS_VEHICULO} FROM vehiculos "
            "WHERE conjunto_id = %s AND activo "
            "AND (%s::uuid IS NULL OR unidad_id = %s) AND (%s::text IS NULL OR estado = %s) "
            "ORDER BY placa",
            (
                conjunto_id,
                unidad_id,
                unidad_id,
                None if estado is None else str(estado),
                None if estado is None else str(estado),
            ),
        )
        return [_vehiculo(fila) for fila in filas]

    async def por_id(self, conjunto_id: UUID, vehiculo_id: UUID) -> Vehiculo | None:
        fila = await self._uno(
            f"SELECT {_COLUMNAS_VEHICULO} FROM vehiculos "
            "WHERE conjunto_id = %s AND id = %s AND activo",
            (conjunto_id, vehiculo_id),
        )
        return _vehiculo(fila) if fila else None

    async def por_placa(self, conjunto_id: UUID, placa: str) -> Vehiculo | None:
        fila = await self._uno(
            f"SELECT {_COLUMNAS_VEHICULO} FROM vehiculos "
            "WHERE conjunto_id = %s AND placa = %s AND activo",
            (conjunto_id, placa),
        )
        return _vehiculo(fila) if fila else None

    async def crear(
        self,
        conjunto_id: UUID,
        unidad_id: UUID,
        placa: str,
        tipo: TipoVehiculo,
        marca_color: str | None,
        registrado_por_id: UUID,
    ) -> Vehiculo:
        fila = await self._uno_obligatorio(
            f"""
            INSERT INTO vehiculos (conjunto_id, unidad_id, placa, tipo, marca_color,
                                   registrado_por_id)
            VALUES (%s, %s, %s, %s, %s, %s)
            RETURNING {_COLUMNAS_VEHICULO}
            """,
            (conjunto_id, unidad_id, placa, str(tipo), marca_color, registrado_por_id),
        )
        return _vehiculo(fila)

    async def actualizar(
        self,
        conjunto_id: UUID,
        vehiculo_id: UUID,
        placa: str,
        tipo: TipoVehiculo,
        marca_color: str | None,
    ) -> Vehiculo:
        fila = await self._uno_obligatorio(
            f"""
            UPDATE vehiculos SET placa = %s, tipo = %s, marca_color = %s,
                   -- Con otro tipo cuenta en otro cupo: la unidad lo vuelve a inscribir.
                   solicita_parqueadero = solicita_parqueadero AND tipo = %s
             WHERE conjunto_id = %s AND id = %s AND activo
            RETURNING {_COLUMNAS_VEHICULO}
            """,
            (placa, str(tipo), marca_color, str(tipo), conjunto_id, vehiculo_id),
        )
        return _vehiculo(fila)

    async def solicitar_parqueadero(
        self, conjunto_id: UUID, vehiculo_id: UUID, solicita: bool
    ) -> Vehiculo:
        fila = await self._uno_obligatorio(
            f"""
            UPDATE vehiculos SET solicita_parqueadero = %s
             WHERE conjunto_id = %s AND id = %s AND activo
            RETURNING {_COLUMNAS_VEHICULO}
            """,
            (solicita, conjunto_id, vehiculo_id),
        )
        return _vehiculo(fila)

    async def solicitantes(self, conjunto_id: UUID) -> Sequence[Vehiculo]:
        filas = await self._todos(
            f"SELECT {_COLUMNAS_VEHICULO} FROM vehiculos "
            "WHERE conjunto_id = %s AND activo AND solicita_parqueadero "
            "ORDER BY unidad_id, tipo, creado_en, id",
            (conjunto_id,),
        )
        return [_vehiculo(fila) for fila in filas]

    async def desactivar(self, conjunto_id: UUID, vehiculo_id: UUID) -> None:
        await self._ejecutar(
            "UPDATE vehiculos SET activo = false, solicita_parqueadero = false "
            "WHERE conjunto_id = %s AND id = %s",
            (conjunto_id, vehiculo_id),
        )

    async def desactivar_de_registrador(
        self, conjunto_id: UUID, unidad_id: UUID, usuario_id: UUID
    ) -> Sequence[UUID]:
        filas = await self._todos(
            "UPDATE vehiculos SET activo = false, solicita_parqueadero = false "
            "WHERE conjunto_id = %s AND unidad_id = %s AND registrado_por_id = %s AND activo "
            "RETURNING id",
            (conjunto_id, unidad_id, usuario_id),
        )
        return [f["id"] for f in filas]

    async def desactivar_registrados_desde(
        self, conjunto_id: UUID, unidad_id: UUID, desde: date
    ) -> Sequence[UUID]:
        filas = await self._todos(
            "UPDATE vehiculos SET activo = false, solicita_parqueadero = false "
            "WHERE conjunto_id = %s AND unidad_id = %s AND activo AND creado_en >= %s::date "
            "RETURNING id",
            (conjunto_id, unidad_id, desde),
        )
        return [f["id"] for f in filas]

    async def revisar(
        self,
        conjunto_id: UUID,
        vehiculo_id: UUID,
        estado: EstadoVehiculo,
        motivo_rechazo: str | None,
        revisado_por_id: UUID | None,
    ) -> Vehiculo:
        pendiente = estado == EstadoVehiculo.PENDIENTE
        fila = await self._uno_obligatorio(
            f"""
            UPDATE vehiculos
               SET estado = %s, motivo_rechazo = %s, revisado_por_id = %s,
                   revisado_en = CASE WHEN %s THEN NULL ELSE now() END
             WHERE conjunto_id = %s AND id = %s AND activo
            RETURNING {_COLUMNAS_VEHICULO}
            """,
            (
                str(estado),
                motivo_rechazo,
                None if pendiente else revisado_por_id,
                pendiente,
                conjunto_id,
                vehiculo_id,
            ),
        )
        return _vehiculo(fila)

    async def documentos(self, conjunto_id: UUID, vehiculo_id: UUID) -> Sequence[DocumentoVehiculo]:
        filas = await self._todos(
            f"{_CONSULTA_DOCUMENTOS_VEHICULO} WHERE d.conjunto_id = %s AND d.vehiculo_id = %s "
            "ORDER BY d.subido_en, d.id",
            (conjunto_id, vehiculo_id),
        )
        return [_documento_vehiculo(f) for f in filas]

    async def agregar_documento(
        self,
        conjunto_id: UUID,
        vehiculo_id: UUID,
        requisito_id: UUID,
        archivo_id: UUID,
        vence_en: date | None,
        subido_por_id: UUID,
    ) -> DocumentoVehiculo:
        nuevo = await self._uno_obligatorio(
            """
            INSERT INTO documentos_vehiculo (conjunto_id, vehiculo_id, requisito_id, archivo_id,
                                             vence_en, subido_por_id)
            VALUES (%s, %s, %s, %s, %s, %s)
            RETURNING id
            """,
            (conjunto_id, vehiculo_id, requisito_id, archivo_id, vence_en, subido_por_id),
        )
        fila = await self._uno_obligatorio(
            f"{_CONSULTA_DOCUMENTOS_VEHICULO} WHERE d.id = %s", (nuevo["id"],)
        )
        return _documento_vehiculo(fila)

    async def quitar_documento(
        self, conjunto_id: UUID, vehiculo_id: UUID, documento_id: UUID
    ) -> UUID | None:
        fila = await self._uno(
            "DELETE FROM documentos_vehiculo "
            "WHERE conjunto_id = %s AND vehiculo_id = %s AND id = %s RETURNING archivo_id",
            (conjunto_id, vehiculo_id, documento_id),
        )
        return fila["archivo_id"] if fila else None


_CONSULTA_DOCUMENTOS_VEHICULO = f"""
    SELECT d.id, d.vehiculo_id, d.requisito_id, d.vence_en, d.subido_en,
           {_columnas_archivo("a", "a_")}
      FROM documentos_vehiculo d
      JOIN archivos a ON a.id = d.archivo_id AND a.conjunto_id = d.conjunto_id
"""


def _documento_vehiculo(fila: Fila) -> DocumentoVehiculo:
    return DocumentoVehiculo(
        id=fila["id"],
        vehiculo_id=fila["vehiculo_id"],
        requisito_id=fila["requisito_id"],
        archivo=_archivo(fila, "a_"),
        vence_en=fila["vence_en"],
        subido_en=fila["subido_en"],
    )


_COLUMNAS_REQUISITO = "id, conjunto_id, tipo_vehiculo, nombre, descripcion, pide_vencimiento"


def _requisito(fila: Fila) -> RequisitoVehiculo:
    return RequisitoVehiculo(
        id=fila["id"],
        conjunto_id=fila["conjunto_id"],
        tipo_vehiculo=TipoVehiculo(fila["tipo_vehiculo"]),
        nombre=fila["nombre"],
        descripcion=fila["descripcion"],
        pide_vencimiento=fila["pide_vencimiento"],
    )


class RepositorioRequisitosVehiculoPostgres(RepositorioBase):
    async def listar(
        self, conjunto_id: UUID, tipo: TipoVehiculo | None = None
    ) -> Sequence[RequisitoVehiculo]:
        filas = await self._todos(
            f"SELECT {_COLUMNAS_REQUISITO} FROM requisitos_vehiculo "
            "WHERE conjunto_id = %s AND activo AND (%s::text IS NULL OR tipo_vehiculo = %s) "
            "ORDER BY tipo_vehiculo, lower(nombre)",
            (conjunto_id, None if tipo is None else str(tipo), None if tipo is None else str(tipo)),
        )
        return [_requisito(f) for f in filas]

    async def por_id(self, conjunto_id: UUID, requisito_id: UUID) -> RequisitoVehiculo | None:
        fila = await self._uno(
            f"SELECT {_COLUMNAS_REQUISITO} FROM requisitos_vehiculo "
            "WHERE conjunto_id = %s AND id = %s AND activo",
            (conjunto_id, requisito_id),
        )
        return _requisito(fila) if fila else None

    async def crear(
        self,
        conjunto_id: UUID,
        tipo: TipoVehiculo,
        nombre: str,
        descripcion: str | None,
        pide_vencimiento: bool,
        creado_por_id: UUID,
    ) -> RequisitoVehiculo:
        fila = await self._uno_obligatorio(
            f"""
            INSERT INTO requisitos_vehiculo (conjunto_id, tipo_vehiculo, nombre, descripcion,
                                             pide_vencimiento, creado_por_id)
            VALUES (%s, %s, %s, %s, %s, %s)
            RETURNING {_COLUMNAS_REQUISITO}
            """,
            (conjunto_id, str(tipo), nombre, descripcion, pide_vencimiento, creado_por_id),
        )
        return _requisito(fila)

    async def actualizar(
        self,
        conjunto_id: UUID,
        requisito_id: UUID,
        nombre: str,
        descripcion: str | None,
        pide_vencimiento: bool,
    ) -> RequisitoVehiculo:
        fila = await self._uno_obligatorio(
            f"""
            UPDATE requisitos_vehiculo SET nombre = %s, descripcion = %s, pide_vencimiento = %s
             WHERE conjunto_id = %s AND id = %s AND activo
            RETURNING {_COLUMNAS_REQUISITO}
            """,
            (nombre, descripcion, pide_vencimiento, conjunto_id, requisito_id),
        )
        return _requisito(fila)

    async def desactivar(self, conjunto_id: UUID, requisito_id: UUID) -> None:
        await self._ejecutar(
            "UPDATE requisitos_vehiculo SET activo = false WHERE conjunto_id = %s AND id = %s",
            (conjunto_id, requisito_id),
        )


_CONSULTA_MASCOTAS = f"""
    SELECT m.id, m.conjunto_id, m.unidad_id, m.nombre, m.especie, m.raza,
           m.potencialmente_peligrosa, m.vacunas_vigentes_hasta, m.poliza_vence, m.creado_en,
           {_columnas_archivo("c", "c_")}, {_columnas_archivo("p", "p_")}
      FROM mascotas m
      LEFT JOIN archivos c ON c.id = m.carne_vacunas_archivo_id
      LEFT JOIN archivos p ON p.id = m.poliza_archivo_id
"""


def _mascota(fila: Fila) -> Mascota:
    return Mascota(
        id=fila["id"],
        conjunto_id=fila["conjunto_id"],
        unidad_id=fila["unidad_id"],
        datos=DatosMascota(
            nombre=fila["nombre"],
            especie=fila["especie"],
            raza=fila["raza"],
            potencialmente_peligrosa=fila["potencialmente_peligrosa"],
            vacunas_vigentes_hasta=fila["vacunas_vigentes_hasta"],
            poliza_vence=fila["poliza_vence"],
        ),
        carne_vacunas=_archivo_opcional(fila, "c_"),
        poliza=_archivo_opcional(fila, "p_"),
        creada_en=fila["creado_en"],
    )


# Columnas de archivo y de recordatorio por tipo de vencimiento (valores fijos, no del usuario).
_COLUMNA_ARCHIVO: dict[TipoVencimiento, str] = {
    "VACUNAS": "carne_vacunas_archivo_id",
    "POLIZA": "poliza_archivo_id",
}
_COLUMNA_RECORDATORIO: dict[TipoVencimiento, str] = {
    "VACUNAS": "recordatorio_vacunas_para",
    "POLIZA": "recordatorio_poliza_para",
}

_VENCIMIENTOS = """
    SELECT id, conjunto_id, unidad_id, nombre, 'VACUNAS' AS tipo,
           vacunas_vigentes_hasta AS vence, recordatorio_vacunas_para AS recordado
      FROM mascotas WHERE activa AND vacunas_vigentes_hasta IS NOT NULL
    UNION ALL
    SELECT id, conjunto_id, unidad_id, nombre, 'POLIZA', poliza_vence, recordatorio_poliza_para
      FROM mascotas WHERE activa AND poliza_vence IS NOT NULL
"""


def _vencimiento(fila: Fila) -> VencimientoMascota:
    tipo: TipoVencimiento = "VACUNAS" if fila["tipo"] == "VACUNAS" else "POLIZA"
    return VencimientoMascota(
        mascota_id=fila["id"],
        conjunto_id=fila["conjunto_id"],
        unidad_id=fila["unidad_id"],
        nombre=fila["nombre"],
        tipo=tipo,
        vence=fila["vence"],
    )


class RepositorioMascotasPostgres(RepositorioBase):
    async def listar(
        self, conjunto_id: UUID, unidad_id: UUID | None = None, desde: date | None = None
    ) -> Sequence[Mascota]:
        filtros = Filtros("m.conjunto_id = %s", conjunto_id)
        filtros.y("m.activa")
        if unidad_id is not None:
            filtros.y("m.unidad_id = %s", unidad_id)
        if desde is not None:
            # ``creado_en`` es timestamptz: la fecha se compara a la medianoche del conjunto.
            filtros.y("m.creado_en >= %s::date", desde)
        filas = await self._todos(
            f"{_CONSULTA_MASCOTAS} WHERE {filtros.sql} ORDER BY m.nombre", filtros.parametros
        )
        return [_mascota(fila) for fila in filas]

    async def por_id(self, conjunto_id: UUID, mascota_id: UUID) -> Mascota | None:
        fila = await self._uno(
            f"{_CONSULTA_MASCOTAS} WHERE m.conjunto_id = %s AND m.id = %s AND m.activa",
            (conjunto_id, mascota_id),
        )
        return _mascota(fila) if fila else None

    async def _obligatoria(self, conjunto_id: UUID, mascota_id: UUID) -> Mascota:
        mascota = await self.por_id(conjunto_id, mascota_id)
        if mascota is None:
            raise LookupError("La mascota no existe")
        return mascota

    async def crear(self, conjunto_id: UUID, unidad_id: UUID, datos: DatosMascota) -> Mascota:
        fila = await self._uno_obligatorio(
            """
            INSERT INTO mascotas (conjunto_id, unidad_id, nombre, especie, raza,
                                  potencialmente_peligrosa, vacunas_vigentes_hasta, poliza_vence)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING id
            """,
            (
                conjunto_id,
                unidad_id,
                datos.nombre,
                datos.especie,
                datos.raza,
                datos.potencialmente_peligrosa,
                datos.vacunas_vigentes_hasta,
                datos.poliza_vence,
            ),
        )
        return await self._obligatoria(conjunto_id, fila["id"])

    async def actualizar(self, conjunto_id: UUID, mascota_id: UUID, datos: DatosMascota) -> Mascota:
        await self._ejecutar(
            """
            UPDATE mascotas
               SET nombre = %s, especie = %s, raza = %s, potencialmente_peligrosa = %s,
                   vacunas_vigentes_hasta = %s, poliza_vence = %s
             WHERE conjunto_id = %s AND id = %s AND activa
            """,
            (
                datos.nombre,
                datos.especie,
                datos.raza,
                datos.potencialmente_peligrosa,
                datos.vacunas_vigentes_hasta,
                datos.poliza_vence,
                conjunto_id,
                mascota_id,
            ),
        )
        return await self._obligatoria(conjunto_id, mascota_id)

    async def asignar_archivo(
        self, conjunto_id: UUID, mascota_id: UUID, tipo: TipoVencimiento, archivo_id: UUID
    ) -> Mascota:
        await self._ejecutar(
            f"UPDATE mascotas SET {_COLUMNA_ARCHIVO[tipo]} = %s "
            "WHERE conjunto_id = %s AND id = %s AND activa",
            (archivo_id, conjunto_id, mascota_id),
        )
        return await self._obligatoria(conjunto_id, mascota_id)

    async def desactivar(self, conjunto_id: UUID, mascota_id: UUID) -> None:
        await self._ejecutar(
            "UPDATE mascotas SET activa = false WHERE conjunto_id = %s AND id = %s",
            (conjunto_id, mascota_id),
        )

    async def desactivar_registradas_desde(
        self, conjunto_id: UUID, unidad_id: UUID, desde: date
    ) -> Sequence[UUID]:
        filas = await self._todos(
            "UPDATE mascotas SET activa = false "
            "WHERE conjunto_id = %s AND unidad_id = %s AND activa AND creado_en >= %s::date "
            "RETURNING id",
            (conjunto_id, unidad_id, desde),
        )
        return [f["id"] for f in filas]

    async def vencimientos(self, conjunto_id: UUID, hasta: date) -> Sequence[VencimientoMascota]:
        filas = await self._todos(
            f"SELECT * FROM ({_VENCIMIENTOS}) v WHERE conjunto_id = %s AND vence <= %s "
            "ORDER BY vence",
            (conjunto_id, hasta),
        )
        return [_vencimiento(fila) for fila in filas]

    async def por_recordar(self, hasta: date) -> Sequence[VencimientoMascota]:
        filas = await self._todos(
            f"SELECT * FROM ({_VENCIMIENTOS}) v "
            "WHERE vence <= %s AND recordado IS DISTINCT FROM vence ORDER BY vence",
            (hasta,),
        )
        return [_vencimiento(fila) for fila in filas]

    async def marcar_recordatorio(self, vencimiento: VencimientoMascota) -> None:
        await self._ejecutar(
            f"UPDATE mascotas SET {_COLUMNA_RECORDATORIO[vencimiento.tipo]} = %s "
            "WHERE conjunto_id = %s AND id = %s",
            (vencimiento.vence, vencimiento.conjunto_id, vencimiento.mascota_id),
        )
