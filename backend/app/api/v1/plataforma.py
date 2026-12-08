"""Operaciones de plataforma reservadas al SUPER_ADMIN."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, File, Form, UploadFile

from app.api.archivos import leer_limitado
from app.api.deps import Deps, SuperAdmin, SuperAdminSinConsentimiento, Uow
from app.api.schemas.esquemas import (
    ConjuntoEntrada,
    ConjuntoSalida,
    CorreoSuprimidoEntrada,
    InvitacionAdministradorEntrada,
    MembresiaCreadaSalida,
    MiembroSalida,
    PoliticaEntrada,
    PoliticaSalida,
)
from app.api.schemas.primeros_pasos import PrimerosPasosSalida
from app.api.schemas.registros import ConsejeroEntrada, DocumentoSalida, RevisorEntrada
from app.api.schemas.retencion import RetencionPlataformaEntrada, RetencionPlataformaSalida
from app.application import conjuntos, habeas_data, organos, primeros_pasos, retencion, usuarios

router = APIRouter(prefix="/plataforma", tags=["plataforma"])


@router.get("/politicas-datos", response_model=list[PoliticaSalida])
async def listar_politicas(uow: Uow, _: SuperAdminSinConsentimiento) -> list[PoliticaSalida]:
    return [PoliticaSalida.desde(p) for p in await habeas_data.listar_politicas(uow)]


@router.post("/politicas-datos", response_model=PoliticaSalida, status_code=201)
async def publicar_politica(
    uow: Uow, deps: Deps, super_admin: SuperAdminSinConsentimiento, entrada: PoliticaEntrada
) -> PoliticaSalida:
    politica = await habeas_data.publicar_politica(
        uow,
        deps.reloj,
        deps.zona_horaria,
        super_admin,
        entrada.version,
        entrada.texto,
        entrada.vigente_desde,
    )
    return PoliticaSalida.desde(politica)


@router.get("/primeros-pasos", response_model=PrimerosPasosSalida)
async def primeros_pasos_plataforma(
    uow: Uow, deps: Deps, super_admin: SuperAdminSinConsentimiento
) -> PrimerosPasosSalida:
    """Lo que falta para que la plataforma pueda dar de alta y operar conjuntos. Responde aun
    sin política publicada ni aceptada: es justamente lo primero que indica."""
    return PrimerosPasosSalida.desde(
        await primeros_pasos.pasos_plataforma(uow, super_admin, deps.reloj.ahora(), deps.hoy())
    )


@router.get("/conjuntos/{conjunto_id}/primeros-pasos", response_model=PrimerosPasosSalida)
async def primeros_pasos_conjunto(
    conjunto_id: UUID, uow: Uow, _: SuperAdmin
) -> PrimerosPasosSalida:
    return PrimerosPasosSalida.desde(await primeros_pasos.pasos_conjunto(uow, conjunto_id))


@router.get("/retencion", response_model=RetencionPlataformaSalida)
async def obtener_retencion(uow: Uow, _: SuperAdmin) -> RetencionPlataformaSalida:
    """Plazos de retención de datos que tuCasa aplica a todos los conjuntos."""
    return RetencionPlataformaSalida.desde(await retencion.retencion_plataforma(uow))


@router.put("/retencion", response_model=RetencionPlataformaSalida)
async def guardar_retencion(
    uow: Uow, deps: Deps, super_admin: SuperAdmin, entrada: RetencionPlataformaEntrada
) -> RetencionPlataformaSalida:
    guardada = await retencion.guardar_retencion_plataforma(
        uow, deps.reloj, super_admin, entrada.a_retencion()
    )
    return RetencionPlataformaSalida.desde(guardada)


@router.get("/conjuntos", response_model=list[ConjuntoSalida])
async def listar_conjuntos(uow: Uow, _: SuperAdmin) -> list[ConjuntoSalida]:
    return [ConjuntoSalida.desde(c) for c in await conjuntos.listar_conjuntos(uow)]


@router.post("/conjuntos", response_model=ConjuntoSalida, status_code=201)
async def crear_conjunto(
    uow: Uow, deps: Deps, super_admin: SuperAdmin, entrada: ConjuntoEntrada
) -> ConjuntoSalida:
    """Crea el conjunto y su suscripción en la misma transacción."""
    alta = await conjuntos.crear_conjunto(
        uow,
        deps.reloj,
        super_admin,
        conjuntos.DatosConjunto(
            nombre=entrada.nombre,
            nit=entrada.nit,
            direccion=entrada.direccion,
            ciudad=entrada.ciudad,
            telefono=entrada.telefono,
            email_administracion=(
                str(entrada.email_administracion) if entrada.email_administracion else None
            ),
        ),
        conjuntos.SuscripcionInicial(
            tarifa_id=entrada.tarifa_id,
            periodicidad=entrada.periodicidad,
            fecha_inicio=entrada.fecha_inicio,
        ),
        deps.hoy(),
    )
    return ConjuntoSalida.desde(alta.conjunto)


@router.post(
    "/conjuntos/{conjunto_id}/administradores",
    response_model=MembresiaCreadaSalida,
    status_code=201,
)
async def invitar_administrador(
    conjunto_id: UUID,
    uow: Uow,
    deps: Deps,
    super_admin: SuperAdmin,
    entrada: InvitacionAdministradorEntrada,
) -> MembresiaCreadaSalida:
    membresia = await usuarios.invitar_administrador(
        uow,
        deps.proveedor_identidad,
        super_admin,
        conjunto_id,
        str(entrada.email),
        entrada.nombre_completo,
    )
    return MembresiaCreadaSalida(
        id=membresia.id,
        usuario_id=membresia.usuario_id,
        conjunto_id=membresia.conjunto_id,
        rol=membresia.rol,
    )


@router.get("/conjuntos/{conjunto_id}", response_model=ConjuntoSalida)
async def obtener_conjunto(conjunto_id: UUID, uow: Uow, _: SuperAdmin) -> ConjuntoSalida:
    return ConjuntoSalida.desde(await conjuntos.obtener_conjunto(uow, conjunto_id))


@router.get("/conjuntos/{conjunto_id}/actas", response_model=list[DocumentoSalida])
async def listar_actas(conjunto_id: UUID, uow: Uow, _: SuperAdmin) -> list[DocumentoSalida]:
    return [DocumentoSalida.desde(d) for d in await organos.actas(uow, conjunto_id)]


@router.post("/conjuntos/{conjunto_id}/actas", response_model=DocumentoSalida, status_code=201)
async def subir_acta(
    conjunto_id: UUID,
    uow: Uow,
    deps: Deps,
    super_admin: SuperAdmin,
    archivo: Annotated[UploadFile, File()],
    titulo: Annotated[str, Form(min_length=1, max_length=200)],
    visible_para_residentes: Annotated[bool, Form(alias="visibleParaResidentes")] = True,
) -> DocumentoSalida:
    contenido = await leer_limitado(archivo, deps.archivo_max_bytes)
    documento = await organos.subir_acta(
        uow,
        deps.almacen,
        super_admin,
        conjunto_id,
        titulo,
        archivo.filename or titulo,
        contenido,
        visible_para_residentes,
        deps.archivo_max_bytes,
    )
    return DocumentoSalida.desde(documento)


@router.get("/conjuntos/{conjunto_id}/propietarios", response_model=list[MiembroSalida])
async def listar_propietarios(
    conjunto_id: UUID, uow: Uow, super_admin: SuperAdmin
) -> list[MiembroSalida]:
    miembros = await organos.propietarios(uow, super_admin, conjunto_id)
    suprimidos = await usuarios.correos_suprimidos(uow, miembros)
    return [MiembroSalida.desde(m, suprimidos) for m in miembros]


@router.get("/conjuntos/{conjunto_id}/organos", response_model=list[MiembroSalida])
async def listar_organos(
    conjunto_id: UUID, uow: Uow, super_admin: SuperAdmin
) -> list[MiembroSalida]:
    miembros = await organos.organos(uow, super_admin, conjunto_id)
    suprimidos = await usuarios.correos_suprimidos(uow, miembros)
    return [MiembroSalida.desde(m, suprimidos) for m in miembros]


@router.post("/correos-suprimidos/quitar", status_code=204)
async def quitar_supresion_correo(
    entrada: CorreoSuprimidoEntrada, uow: Uow, super_admin: SuperAdmin
) -> None:
    """Saca una dirección de la lista de supresión de correos (rebote permanente o queja)."""
    await usuarios.quitar_supresion(uow, super_admin, entrada.email)


@router.post("/conjuntos/{conjunto_id}/consejeros", response_model=MiembroSalida, status_code=201)
async def registrar_consejero(
    conjunto_id: UUID, uow: Uow, super_admin: SuperAdmin, entrada: ConsejeroEntrada
) -> MiembroSalida:
    miembro = await organos.registrar_consejero(
        uow, super_admin, conjunto_id, entrada.usuario_id, entrada.acta_id
    )
    return MiembroSalida.desde(miembro)


@router.post(
    "/conjuntos/{conjunto_id}/revisor-fiscal", response_model=MiembroSalida, status_code=201
)
async def registrar_revisor(
    conjunto_id: UUID, uow: Uow, deps: Deps, super_admin: SuperAdmin, entrada: RevisorEntrada
) -> MiembroSalida:
    miembro = await organos.registrar_revisor(
        uow,
        deps.proveedor_identidad,
        super_admin,
        conjunto_id,
        str(entrada.email),
        entrada.nombre_completo,
        entrada.acta_id,
    )
    return MiembroSalida.desde(miembro)


@router.post("/conjuntos/{conjunto_id}/organos/{membresia_id}/retirar", status_code=204)
async def retirar_organo(
    conjunto_id: UUID, membresia_id: UUID, uow: Uow, deps: Deps, super_admin: SuperAdmin
) -> None:
    await organos.retirar(
        uow,
        deps.proveedor_identidad,
        deps.motor,
        super_admin,
        conjunto_id,
        membresia_id,
        deps.hoy(),
        deps.reloj.ahora(),
    )
