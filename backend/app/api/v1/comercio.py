"""Comercio vecinal (Fase 17): consola de plataforma (SUPER_ADMIN) y vistas del conjunto."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, File, Form, Query, Response, UploadFile

from app.api.archivos import leer_limitado
from app.api.deps import Contexto, Deps, SuperAdmin, Uow
from app.api.schemas.comercio import (
    AtencionReporteEntrada,
    CategoriaEntrada,
    CategoriaSalida,
    DisponibilidadComercioSalida,
    EmprendimientoSalida,
    EstadisticaSalida,
    MotivoComercioEntrada,
    PagoPautaEntrada,
    PautaEntrada,
    PautaSalida,
    PlanPublicidadEntrada,
    PlanPublicidadSalida,
    PreferenciaPublicidadEntrada,
    ReporteEntrada,
    ReporteSalida,
    TiendaCercanaSalida,
    TiendaEnConjuntoSalida,
    TiendaEntrada,
    TiendaSalida,
    UbicacionConjuntoSalida,
    UbicacionEntrada,
)
from app.api.schemas.registros import DescargaSalida
from app.application import comercio
from app.domain.comercio import Contacto, DatosEmprendimiento, Emprendimiento
from app.domain.entidades import ContextoConjunto
from app.domain.enums import EstadoEmprendimiento, OrigenEmprendimiento, Rol

router = APIRouter(tags=["comercio"])

_PLATAFORMA = "/plataforma/comercio"

# -- plataforma: categorías y ubicación de los conjuntos ----------------------------------


@router.get(f"{_PLATAFORMA}/categorias", response_model=list[CategoriaSalida])
async def categorias_plataforma(uow: Uow, _: SuperAdmin) -> list[CategoriaSalida]:
    return [CategoriaSalida.desde(c) for c in await comercio.categorias(uow, solo_activas=False)]


@router.post(f"{_PLATAFORMA}/categorias", response_model=CategoriaSalida, status_code=201)
async def crear_categoria(
    uow: Uow, deps: Deps, super_admin: SuperAdmin, entrada: CategoriaEntrada
) -> CategoriaSalida:
    return CategoriaSalida.desde(
        await comercio.crear_categoria(uow, super_admin, entrada.nombre, deps.reloj.ahora())
    )


@router.put(f"{_PLATAFORMA}/categorias/{{categoria_id}}", response_model=CategoriaSalida)
async def actualizar_categoria(
    categoria_id: UUID, uow: Uow, super_admin: SuperAdmin, entrada: CategoriaEntrada
) -> CategoriaSalida:
    return CategoriaSalida.desde(
        await comercio.actualizar_categoria(
            uow, super_admin, categoria_id, entrada.nombre, entrada.activa
        )
    )


@router.get(f"{_PLATAFORMA}/conjuntos", response_model=list[UbicacionConjuntoSalida])
async def ubicaciones(uow: Uow, _: SuperAdmin) -> list[UbicacionConjuntoSalida]:
    return [UbicacionConjuntoSalida.desde(u) for u in await comercio.ubicaciones(uow)]


@router.put(f"{_PLATAFORMA}/conjuntos/{{conjunto_id}}/ubicacion", status_code=204)
async def ubicar_conjunto(
    conjunto_id: UUID, uow: Uow, deps: Deps, super_admin: SuperAdmin, entrada: UbicacionEntrada
) -> Response:
    await comercio.ubicar_conjunto(
        uow, super_admin, conjunto_id, entrada.a_dominio(), deps.reloj.ahora()
    )
    return Response(status_code=204)


# -- plataforma: tiendas ------------------------------------------------------------------


@router.get(f"{_PLATAFORMA}/tiendas", response_model=list[TiendaSalida])
async def tiendas(uow: Uow, _: SuperAdmin) -> list[TiendaSalida]:
    return [TiendaSalida.desde(t) for t in await comercio.tiendas(uow)]


@router.post(f"{_PLATAFORMA}/tiendas", response_model=TiendaSalida, status_code=201)
async def crear_tienda(
    uow: Uow, deps: Deps, super_admin: SuperAdmin, entrada: TiendaEntrada
) -> TiendaSalida:
    return TiendaSalida.desde(
        await comercio.crear_tienda(uow, super_admin, entrada.a_dominio(), deps.reloj.ahora())
    )


@router.put(f"{_PLATAFORMA}/tiendas/{{tienda_id}}", response_model=TiendaSalida)
async def actualizar_tienda(
    tienda_id: UUID, uow: Uow, deps: Deps, super_admin: SuperAdmin, entrada: TiendaEntrada
) -> TiendaSalida:
    return TiendaSalida.desde(
        await comercio.actualizar_tienda(
            uow, super_admin, tienda_id, entrada.a_dominio(), deps.reloj.ahora()
        )
    )


@router.post(f"{_PLATAFORMA}/tiendas/{{tienda_id}}/verificacion", response_model=TiendaSalida)
async def verificar_tienda(
    tienda_id: UUID, uow: Uow, deps: Deps, super_admin: SuperAdmin
) -> TiendaSalida:
    return TiendaSalida.desde(
        await comercio.verificar_tienda(uow, super_admin, tienda_id, deps.reloj.ahora())
    )


@router.post(f"{_PLATAFORMA}/tiendas/{{tienda_id}}/suspension", response_model=TiendaSalida)
async def suspender_tienda(
    tienda_id: UUID, uow: Uow, deps: Deps, super_admin: SuperAdmin, entrada: MotivoComercioEntrada
) -> TiendaSalida:
    return TiendaSalida.desde(
        await comercio.suspender_tienda(
            uow, super_admin, tienda_id, entrada.motivo, deps.reloj.ahora()
        )
    )


@router.get(
    f"{_PLATAFORMA}/tiendas/{{tienda_id}}/estadisticas", response_model=list[EstadisticaSalida]
)
async def estadisticas(
    tienda_id: UUID, uow: Uow, deps: Deps, _: SuperAdmin, meses: int = Query(default=6)
) -> list[EstadisticaSalida]:
    return [
        EstadisticaSalida.desde(e)
        for e in await comercio.estadisticas(uow, tienda_id, deps.hoy(), meses)
    ]


# -- plataforma: planes y pautas ----------------------------------------------------------


@router.get(f"{_PLATAFORMA}/planes", response_model=list[PlanPublicidadSalida])
async def planes(uow: Uow, _: SuperAdmin) -> list[PlanPublicidadSalida]:
    return [PlanPublicidadSalida.desde(p) for p in await comercio.planes(uow)]


@router.post(f"{_PLATAFORMA}/planes", response_model=PlanPublicidadSalida, status_code=201)
async def crear_plan(
    uow: Uow, deps: Deps, super_admin: SuperAdmin, entrada: PlanPublicidadEntrada
) -> PlanPublicidadSalida:
    return PlanPublicidadSalida.desde(
        await comercio.crear_plan(uow, super_admin, entrada.a_dominio(), deps.reloj.ahora())
    )


@router.post(f"{_PLATAFORMA}/planes/{{plan_id}}/retiro", response_model=PlanPublicidadSalida)
async def retirar_plan(
    plan_id: UUID, uow: Uow, deps: Deps, super_admin: SuperAdmin
) -> PlanPublicidadSalida:
    return PlanPublicidadSalida.desde(
        await comercio.retirar_plan(uow, super_admin, plan_id, deps.hoy())
    )


@router.get(f"{_PLATAFORMA}/tiendas/{{tienda_id}}/pautas", response_model=list[PautaSalida])
async def pautas(tienda_id: UUID, uow: Uow, deps: Deps, _: SuperAdmin) -> list[PautaSalida]:
    hoy = deps.hoy()
    return [PautaSalida.desde_pauta(p, hoy) for p in await comercio.pautas(uow, tienda_id)]


@router.post(
    f"{_PLATAFORMA}/tiendas/{{tienda_id}}/pautas", response_model=PautaSalida, status_code=201
)
async def crear_pauta(
    tienda_id: UUID, uow: Uow, deps: Deps, super_admin: SuperAdmin, entrada: PautaEntrada
) -> PautaSalida:
    hoy = deps.hoy()
    pauta = await comercio.crear_pauta(
        uow,
        super_admin,
        tienda_id,
        entrada.plan_id,
        entrada.periodicidad,
        entrada.desde,
        hoy,
        deps.reloj.ahora(),
    )
    return PautaSalida.desde_pauta(pauta, hoy)


@router.post(f"{_PLATAFORMA}/pautas/{{pauta_id}}/pago", response_model=PautaSalida)
async def pagar_pauta(
    pauta_id: UUID, uow: Uow, deps: Deps, super_admin: SuperAdmin, entrada: PagoPautaEntrada
) -> PautaSalida:
    pauta = await comercio.registrar_pago_pauta(
        uow, super_admin, pauta_id, entrada.referencia, deps.reloj.ahora()
    )
    return PautaSalida.desde_pauta(pauta, deps.hoy())


@router.post(f"{_PLATAFORMA}/pautas/{{pauta_id}}/anulacion", response_model=PautaSalida)
async def anular_pauta(
    pauta_id: UUID, uow: Uow, deps: Deps, super_admin: SuperAdmin, entrada: MotivoComercioEntrada
) -> PautaSalida:
    pauta = await comercio.anular_pauta(
        uow, super_admin, pauta_id, entrada.motivo, deps.reloj.ahora()
    )
    return PautaSalida.desde_pauta(pauta, deps.hoy())


# -- plataforma: reportes de tiendas ------------------------------------------------------


@router.get(f"{_PLATAFORMA}/reportes", response_model=list[ReporteSalida])
async def reportes_tiendas(
    uow: Uow, _: SuperAdmin, abiertos: bool = Query(default=True)
) -> list[ReporteSalida]:
    return [ReporteSalida.desde(r) for r in await comercio.reportes_tiendas(uow, abiertos)]


@router.post(f"{_PLATAFORMA}/reportes/{{reporte_id}}/atencion", response_model=ReporteSalida)
async def atender_reporte_tienda(
    reporte_id: UUID,
    uow: Uow,
    deps: Deps,
    super_admin: SuperAdmin,
    entrada: AtencionReporteEntrada,
) -> ReporteSalida:
    return ReporteSalida.desde(
        await comercio.atender_reporte_tienda(
            uow, super_admin, reporte_id, entrada.estado, entrada.respuesta, deps.reloj.ahora()
        )
    )


# -- conjunto: disponibilidad, tiendas cerca y tarjeta ------------------------------------


@router.get("/comercio/disponibilidad", response_model=DisponibilidadComercioSalida)
async def disponibilidad(uow: Uow, contexto: Contexto) -> DisponibilidadComercioSalida:
    return DisponibilidadComercioSalida.desde(await comercio.disponibilidad(uow, contexto))


@router.get("/comercio/categorias", response_model=list[CategoriaSalida])
async def categorias(uow: Uow, _: Contexto) -> list[CategoriaSalida]:
    return [CategoriaSalida.desde(c) for c in await comercio.categorias(uow, solo_activas=True)]


@router.get("/comercio/tiendas", response_model=list[TiendaCercanaSalida])
async def tiendas_cerca(
    uow: Uow,
    deps: Deps,
    contexto: Contexto,
    categoria_id: Annotated[UUID | None, Query(alias="categoriaId")] = None,
) -> list[TiendaCercanaSalida]:
    return [
        TiendaCercanaSalida.desde(t)
        for t in await comercio.tiendas_cerca(uow, contexto, categoria_id, deps.hoy())
    ]


@router.get("/comercio/tarjeta", response_model=list[TiendaCercanaSalida])
async def tarjeta(uow: Uow, deps: Deps, contexto: Contexto) -> list[TiendaCercanaSalida]:
    return [TiendaCercanaSalida.desde(t) for t in await comercio.tarjeta(uow, contexto, deps.hoy())]


@router.post("/comercio/tiendas/{tienda_id}/contacto", status_code=204)
async def registrar_contacto(tienda_id: UUID, uow: Uow, deps: Deps, contexto: Contexto) -> Response:
    await comercio.registrar_contacto(uow, contexto, tienda_id, deps.hoy())
    return Response(status_code=204)


@router.put("/comercio/preferencias", response_model=PreferenciaPublicidadEntrada)
async def preferencias(
    uow: Uow, deps: Deps, contexto: Contexto, entrada: PreferenciaPublicidadEntrada
) -> PreferenciaPublicidadEntrada:
    oculta = await comercio.ocultar_tarjeta(
        uow, contexto, entrada.oculta_tarjeta_inicio, deps.reloj.ahora()
    )
    return PreferenciaPublicidadEntrada(oculta_tarjeta_inicio=oculta)


@router.get("/comercio/tiendas-del-conjunto", response_model=list[TiendaEnConjuntoSalida])
async def tiendas_del_conjunto(
    uow: Uow, deps: Deps, contexto: Contexto
) -> list[TiendaEnConjuntoSalida]:
    return [
        TiendaEnConjuntoSalida.desde(t)
        for t in await comercio.tiendas_en_conjunto(uow, contexto, deps.hoy())
    ]


# -- conjunto: emprendimientos ------------------------------------------------------------


def _salida(e: Emprendimiento, contexto: ContextoConjunto) -> EmprendimientoSalida:
    return EmprendimientoSalida.para(e, contexto.usuario.id, contexto.tiene_rol(Rol.ADMIN))


@router.get("/comercio/emprendimientos", response_model=list[EmprendimientoSalida])
async def emprendimientos(
    uow: Uow, contexto: Contexto, estado: EstadoEmprendimiento | None = None
) -> list[EmprendimientoSalida]:
    return [_salida(e, contexto) for e in await comercio.emprendimientos(uow, contexto, estado)]


@router.get("/comercio/emprendimientos/mios", response_model=list[EmprendimientoSalida])
async def mis_emprendimientos(uow: Uow, contexto: Contexto) -> list[EmprendimientoSalida]:
    return [_salida(e, contexto) for e in await comercio.mis_emprendimientos(uow, contexto)]


@router.get("/comercio/emprendimientos/{emprendimiento_id}", response_model=EmprendimientoSalida)
async def emprendimiento(
    emprendimiento_id: UUID, uow: Uow, contexto: Contexto
) -> EmprendimientoSalida:
    return _salida(await comercio.emprendimiento(uow, contexto, emprendimiento_id), contexto)


@router.post("/comercio/emprendimientos", response_model=EmprendimientoSalida, status_code=201)
async def publicar_emprendimiento(
    uow: Uow,
    deps: Deps,
    contexto: Contexto,
    origen: Annotated[OrigenEmprendimiento, Form()],
    nombre: Annotated[str, Form(min_length=2, max_length=100)],
    responsable_nombre: Annotated[
        str, Form(alias="responsableNombre", min_length=2, max_length=100)
    ],
    categoria_id: Annotated[UUID, Form(alias="categoriaId")],
    descripcion: Annotated[str, Form(min_length=10, max_length=1000)],
    acepta_datos: Annotated[bool, Form(alias="aceptaDatos")],
    declara_cumplimiento: Annotated[bool, Form(alias="declaraCumplimiento")],
    unidad_id: Annotated[UUID | None, Form(alias="unidadId")] = None,
    horario: Annotated[str | None, Form(max_length=200)] = None,
    whatsapp: Annotated[str | None, Form(pattern=r"^\+?[0-9]{7,15}$")] = None,
    telefono: Annotated[str | None, Form(pattern=r"^\+?[0-9]{7,15}$")] = None,
    sitio_web: Annotated[str | None, Form(alias="sitioWeb", pattern=r"^https://\S{4,300}$")] = None,
    mostrar_unidad: Annotated[bool, Form(alias="mostrarUnidad")] = False,
    fotos: Annotated[list[UploadFile] | None, File()] = None,
) -> EmprendimientoSalida:
    # Se cuentan antes de leerlas: no se leen cientos de fotos para rechazarlas después.
    comercio.exigir_maximo_fotos(len(fotos or []))
    leidas = [
        (f.filename or "foto", await leer_limitado(f, deps.archivo_max_bytes)) for f in fotos or []
    ]
    creado = await comercio.publicar_emprendimiento(
        uow,
        deps.almacen,
        deps.notificaciones,
        deps.imagenes,
        contexto,
        DatosEmprendimiento(
            origen=origen,
            unidad_id=unidad_id,
            nombre=" ".join(nombre.split()),
            responsable_nombre=" ".join(responsable_nombre.split()),
            categoria_id=categoria_id,
            descripcion=descripcion.strip(),
            horario=horario.strip() if horario and horario.strip() else None,
            contacto=Contacto(whatsapp=whatsapp, telefono=telefono, sitio_web=sitio_web),
            mostrar_unidad=mostrar_unidad,
        ),
        leidas,
        acepta_datos,
        declara_cumplimiento,
        deps.archivo_max_bytes,
        deps.reloj.ahora(),
    )
    return _salida(creado, contexto)


@router.post(
    "/comercio/emprendimientos/{emprendimiento_id}/aprobacion",
    response_model=EmprendimientoSalida,
)
async def aprobar_emprendimiento(
    emprendimiento_id: UUID, uow: Uow, deps: Deps, contexto: Contexto
) -> EmprendimientoSalida:
    aprobado = await comercio.aprobar_emprendimiento(
        uow, deps.notificaciones, contexto, emprendimiento_id, deps.reloj.ahora()
    )
    return _salida(aprobado, contexto)


@router.post(
    "/comercio/emprendimientos/{emprendimiento_id}/rechazo",
    response_model=EmprendimientoSalida,
)
async def rechazar_emprendimiento(
    emprendimiento_id: UUID,
    uow: Uow,
    deps: Deps,
    contexto: Contexto,
    entrada: MotivoComercioEntrada,
) -> EmprendimientoSalida:
    rechazado = await comercio.rechazar_emprendimiento(
        uow, deps.notificaciones, contexto, emprendimiento_id, entrada.motivo, deps.reloj.ahora()
    )
    return _salida(rechazado, contexto)


@router.post(
    "/comercio/emprendimientos/{emprendimiento_id}/pausa",
    response_model=EmprendimientoSalida,
)
async def pausar_emprendimiento(
    emprendimiento_id: UUID,
    uow: Uow,
    deps: Deps,
    contexto: Contexto,
    entrada: MotivoComercioEntrada,
) -> EmprendimientoSalida:
    pausado = await comercio.pausar_emprendimiento(
        uow, deps.notificaciones, contexto, emprendimiento_id, entrada.motivo, deps.reloj.ahora()
    )
    return _salida(pausado, contexto)


@router.post(
    "/comercio/emprendimientos/{emprendimiento_id}/retiro",
    response_model=EmprendimientoSalida,
)
async def retirar_emprendimiento(
    emprendimiento_id: UUID, uow: Uow, deps: Deps, contexto: Contexto
) -> EmprendimientoSalida:
    retirado = await comercio.retirar_emprendimiento(
        uow, contexto, emprendimiento_id, deps.reloj.ahora()
    )
    return _salida(retirado, contexto)


@router.get(
    "/comercio/emprendimientos/{emprendimiento_id}/fotos/{foto_id}",
    response_model=DescargaSalida,
)
async def foto_emprendimiento(
    emprendimiento_id: UUID, foto_id: UUID, uow: Uow, deps: Deps, contexto: Contexto
) -> DescargaSalida:
    return DescargaSalida(
        url=await comercio.foto_emprendimiento(
            uow, deps.almacen, contexto, emprendimiento_id, foto_id
        )
    )


# -- conjunto: reportes -------------------------------------------------------------------


@router.post("/comercio/reportes", status_code=204)
async def reportar(uow: Uow, deps: Deps, contexto: Contexto, entrada: ReporteEntrada) -> Response:
    await comercio.reportar(
        uow,
        contexto,
        entrada.tipo_publicacion,
        entrada.publicacion_id,
        entrada.motivo,
        deps.hoy(),
        deps.reloj.ahora(),
    )
    return Response(status_code=204)


@router.get("/comercio/reportes", response_model=list[ReporteSalida])
async def reportes_emprendimientos(
    uow: Uow, contexto: Contexto, abiertos: bool = Query(default=True)
) -> list[ReporteSalida]:
    return [
        ReporteSalida.desde(r)
        for r in await comercio.reportes_emprendimientos(uow, contexto, abiertos)
    ]


@router.post("/comercio/reportes/{reporte_id}/atencion", response_model=ReporteSalida)
async def atender_reporte(
    reporte_id: UUID, uow: Uow, deps: Deps, contexto: Contexto, entrada: AtencionReporteEntrada
) -> ReporteSalida:
    return ReporteSalida.desde(
        await comercio.atender_reporte_emprendimiento(
            uow, contexto, reporte_id, entrada.estado, entrada.respuesta, deps.reloj.ahora()
        )
    )
