"""Repositorio PostgreSQL de la vitrina pública del conjunto."""

from collections.abc import Sequence
from datetime import datetime
from uuid import UUID

from app.domain.vitrina import DatosVacante, FotoVitrina, TipoContrato, Vacante, Vitrina
from app.infrastructure.repositories.base import Fila, RepositorioBase

_CONSULTA_FOTOS = """
    SELECT f.id, f.conjunto_id, f.archivo_id, f.descripcion, f.orden, a.tipo_contenido
      FROM vitrina_fotos f
      JOIN archivos a ON a.id = f.archivo_id
"""


def _vitrina(f: Fila) -> Vitrina:
    return Vitrina(
        conjunto_id=f["conjunto_id"],
        direccion_web=f["direccion_web"],
        publicada=f["publicada"],
        descripcion=f["descripcion"],
        servicios=tuple(f["servicios"]),
        mostrar_direccion=f["mostrar_direccion"],
        correo_contacto=f["correo_contacto"],
        telefono_contacto=f["telefono_contacto"],
        actualizada_en=f["actualizada_en"],
        horario_atencion=tuple(f["horario_atencion"]),
        sector=f["sector"],
        documentos_publicos=tuple(f["documentos_publicos"]),
        color_principal=f["color_principal"],
        banner_archivo_id=f["banner_archivo_id"],
        lema=f["lema"],
        foto_portada_id=f["foto_portada_id"],
        whatsapp_contacto=f["whatsapp_contacto"],
        anio_construccion=f["anio_construccion"],
        mostrar_total_unidades=f["mostrar_total_unidades"],
        usar_color_en_portal=f["usar_color_en_portal"],
    )


def _foto(f: Fila) -> FotoVitrina:
    return FotoVitrina(
        id=f["id"],
        conjunto_id=f["conjunto_id"],
        archivo_id=f["archivo_id"],
        descripcion=f["descripcion"],
        orden=f["orden"],
        tipo_contenido=f["tipo_contenido"],
    )


def _vacante(f: Fila) -> Vacante:
    return Vacante(
        id=f["id"],
        conjunto_id=f["conjunto_id"],
        datos=DatosVacante(
            cargo=f["cargo"],
            descripcion=f["descripcion"],
            tipo_contrato=TipoContrato(f["tipo_contrato"]),
            salario=int(f["salario"]) if f["salario"] is not None else None,
            como_postular=f["como_postular"],
            cierra=f["cierra"],
        ),
        cerrada_en=f["cerrada_en"],
        creada_en=f["creada_en"],
    )


class RepositorioVitrinaPostgres(RepositorioBase):
    async def de_conjunto(self, conjunto_id: UUID) -> Vitrina | None:
        fila = await self._uno("SELECT * FROM vitrinas WHERE conjunto_id = %s", (conjunto_id,))
        return _vitrina(fila) if fila else None

    async def por_direccion(self, direccion_web: str) -> Vitrina | None:
        fila = await self._uno("SELECT * FROM vitrinas WHERE direccion_web = %s", (direccion_web,))
        return _vitrina(fila) if fila else None

    async def direccion_ocupada(self, direccion_web: str, salvo_conjunto: UUID) -> bool:
        fila = await self._uno(
            "SELECT 1 FROM vitrinas WHERE direccion_web = %s AND conjunto_id <> %s",
            (direccion_web, salvo_conjunto),
        )
        return fila is not None

    async def guardar(self, vitrina: Vitrina, usuario_id: UUID, ahora: datetime) -> None:
        await self._ejecutar(
            """
            INSERT INTO vitrinas (conjunto_id, direccion_web, publicada, descripcion, servicios,
                                  mostrar_direccion, correo_contacto, telefono_contacto,
                                  horario_atencion, sector, documentos_publicos,
                                  color_principal, lema, foto_portada_id,
                                  whatsapp_contacto, anio_construccion,
                                  mostrar_total_unidades, usar_color_en_portal,
                                  actualizada_por_id, actualizada_en)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                    %s)
            ON CONFLICT (conjunto_id) DO UPDATE SET
                direccion_web = EXCLUDED.direccion_web,
                publicada = EXCLUDED.publicada,
                descripcion = EXCLUDED.descripcion,
                servicios = EXCLUDED.servicios,
                mostrar_direccion = EXCLUDED.mostrar_direccion,
                correo_contacto = EXCLUDED.correo_contacto,
                telefono_contacto = EXCLUDED.telefono_contacto,
                horario_atencion = EXCLUDED.horario_atencion,
                sector = EXCLUDED.sector,
                documentos_publicos = EXCLUDED.documentos_publicos,
                color_principal = EXCLUDED.color_principal,
                lema = EXCLUDED.lema,
                foto_portada_id = EXCLUDED.foto_portada_id,
                whatsapp_contacto = EXCLUDED.whatsapp_contacto,
                anio_construccion = EXCLUDED.anio_construccion,
                mostrar_total_unidades = EXCLUDED.mostrar_total_unidades,
                usar_color_en_portal = EXCLUDED.usar_color_en_portal,
                actualizada_por_id = EXCLUDED.actualizada_por_id,
                actualizada_en = EXCLUDED.actualizada_en
            """,
            (
                vitrina.conjunto_id,
                vitrina.direccion_web,
                vitrina.publicada,
                vitrina.descripcion,
                list(vitrina.servicios),
                vitrina.mostrar_direccion,
                vitrina.correo_contacto,
                vitrina.telefono_contacto,
                list(vitrina.horario_atencion),
                vitrina.sector,
                list(vitrina.documentos_publicos),
                vitrina.color_principal,
                vitrina.lema,
                vitrina.foto_portada_id,
                vitrina.whatsapp_contacto,
                vitrina.anio_construccion,
                vitrina.mostrar_total_unidades,
                vitrina.usar_color_en_portal,
                usuario_id,
                ahora,
            ),
        )

    async def fotos(self, conjunto_id: UUID) -> Sequence[FotoVitrina]:
        filas = await self._todos(
            f"{_CONSULTA_FOTOS} WHERE f.conjunto_id = %s ORDER BY f.orden, f.creado_en",
            (conjunto_id,),
        )
        return [_foto(f) for f in filas]

    async def foto(self, conjunto_id: UUID, foto_id: UUID) -> FotoVitrina | None:
        fila = await self._uno(
            f"{_CONSULTA_FOTOS} WHERE f.conjunto_id = %s AND f.id = %s", (conjunto_id, foto_id)
        )
        return _foto(fila) if fila else None

    async def agregar_foto(
        self,
        conjunto_id: UUID,
        archivo_id: UUID,
        descripcion: str,
        usuario_id: UUID,
        ahora: datetime,
    ) -> FotoVitrina:
        # El conjunto se bloquea para que dos subidas simultáneas no superen el cupo.
        await self._ejecutar("SELECT 1 FROM conjuntos WHERE id = %s FOR UPDATE", (conjunto_id,))
        fila = await self._uno_obligatorio(
            """
            INSERT INTO vitrina_fotos (conjunto_id, archivo_id, descripcion, orden,
                                       creado_por_id, creado_en)
            SELECT %s, %s, %s, COALESCE(max(orden) + 1, 0), %s, %s
              FROM vitrina_fotos WHERE conjunto_id = %s
            RETURNING id
            """,
            (conjunto_id, archivo_id, descripcion, usuario_id, ahora, conjunto_id),
        )
        foto = await self.foto(conjunto_id, fila["id"])
        if foto is None:
            raise LookupError("La foto recién creada no existe")
        return foto

    async def contar_fotos(self, conjunto_id: UUID) -> int:
        fila = await self._uno_obligatorio(
            "SELECT count(*) AS n FROM vitrina_fotos WHERE conjunto_id = %s", (conjunto_id,)
        )
        return int(fila["n"])

    async def quitar_foto(self, conjunto_id: UUID, foto_id: UUID) -> UUID | None:
        fila = await self._uno(
            "DELETE FROM vitrina_fotos WHERE conjunto_id = %s AND id = %s RETURNING archivo_id",
            (conjunto_id, foto_id),
        )
        return fila["archivo_id"] if fila else None

    async def ordenar_fotos(self, conjunto_id: UUID, ids: Sequence[UUID]) -> None:
        await self._ejecutar(
            """
            UPDATE vitrina_fotos f SET orden = o.posicion - 1
              FROM unnest(%s::uuid[]) WITH ORDINALITY AS o(id, posicion)
             WHERE f.id = o.id AND f.conjunto_id = %s
            """,
            (list(ids), conjunto_id),
        )

    async def cambiar_banner(
        self, conjunto_id: UUID, archivo_id: UUID | None
    ) -> tuple[bool, UUID | None]:
        fila = await self._uno(
            """
            WITH previa AS (
                SELECT conjunto_id, banner_archivo_id FROM vitrinas
                 WHERE conjunto_id = %s FOR UPDATE
            )
            UPDATE vitrinas v SET banner_archivo_id = %s
              FROM previa
             WHERE v.conjunto_id = previa.conjunto_id
            RETURNING previa.banner_archivo_id AS previo
            """,
            (conjunto_id, archivo_id),
        )
        return (fila is not None, fila["previo"] if fila else None)

    async def vacantes(self, conjunto_id: UUID) -> Sequence[Vacante]:
        filas = await self._todos(
            "SELECT * FROM vacantes WHERE conjunto_id = %s ORDER BY cierra DESC, creada_en DESC",
            (conjunto_id,),
        )
        return [_vacante(f) for f in filas]

    async def vacante(self, conjunto_id: UUID, vacante_id: UUID) -> Vacante | None:
        fila = await self._uno(
            "SELECT * FROM vacantes WHERE conjunto_id = %s AND id = %s", (conjunto_id, vacante_id)
        )
        return _vacante(fila) if fila else None

    async def crear_vacante(
        self, conjunto_id: UUID, datos: DatosVacante, usuario_id: UUID, ahora: datetime
    ) -> Vacante:
        fila = await self._uno_obligatorio(
            """
            INSERT INTO vacantes (conjunto_id, cargo, descripcion, tipo_contrato, salario,
                                  como_postular, cierra, creada_por_id, creada_en, actualizada_en)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING *
            """,
            (
                conjunto_id,
                datos.cargo,
                datos.descripcion,
                datos.tipo_contrato.value,
                datos.salario,
                datos.como_postular,
                datos.cierra,
                usuario_id,
                ahora,
                ahora,
            ),
        )
        return _vacante(fila)

    async def actualizar_vacante(
        self, conjunto_id: UUID, vacante_id: UUID, datos: DatosVacante, ahora: datetime
    ) -> Vacante | None:
        fila = await self._uno(
            """
            UPDATE vacantes SET cargo = %s, descripcion = %s, tipo_contrato = %s, salario = %s,
                                como_postular = %s, cierra = %s, actualizada_en = %s
             WHERE conjunto_id = %s AND id = %s AND cerrada_en IS NULL
            RETURNING *
            """,
            (
                datos.cargo,
                datos.descripcion,
                datos.tipo_contrato.value,
                datos.salario,
                datos.como_postular,
                datos.cierra,
                ahora,
                conjunto_id,
                vacante_id,
            ),
        )
        return _vacante(fila) if fila else None

    async def cerrar_vacante(self, conjunto_id: UUID, vacante_id: UUID, ahora: datetime) -> bool:
        return (
            await self._ejecutar(
                "UPDATE vacantes SET cerrada_en = %s, actualizada_en = %s "
                "WHERE conjunto_id = %s AND id = %s AND cerrada_en IS NULL",
                (ahora, ahora, conjunto_id, vacante_id),
            )
            == 1
        )
