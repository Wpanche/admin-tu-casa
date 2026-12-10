"""Primeros pasos de la plataforma (SUPER_ADMIN) y de cada conjunto (ADMIN).

El estado de cada paso sale de los datos que ya existen; la lista no guarda avance propio.
Los pasos obligatorios son los que el código exige para operar: sin ellos algo responde error.
"""

from collections.abc import Sequence
from datetime import date, datetime
from uuid import UUID

from app.application.configuracion.coeficientes import CIEN, suma_coeficientes
from app.core.errores import NoEncontrado
from app.domain.entidades import Usuario
from app.domain.enums import EtapaConjunto, Rol, TipoResidente, TipoSolicitud
from app.domain.primeros_pasos import Paso, PasoConjunto, PasoPlataforma, ResponsablePaso, paso
from app.domain.puertos import UnidadDeTrabajo
from app.domain.suscripciones import plan_vigente

TUCASA = ResponsablePaso.TUCASA
ADMINISTRADOR = ResponsablePaso.ADMINISTRADOR


async def pasos_plataforma(
    uow: UnidadDeTrabajo, super_admin: Usuario, ahora: datetime, hoy: date
) -> Sequence[Paso]:
    politica = await uow.politicas.vigente(ahora)
    aceptada = politica is not None and await uow.politicas.acepto(super_admin.id, politica.id)
    activos = await uow.conjuntos.activos()
    con_administrador = 0
    for conjunto in activos:
        if await uow.membresias.buscar(conjunto.id, rol=Rol.ADMIN):
            con_administrador += 1
    return [
        paso(PasoPlataforma.POLITICA_PUBLICADA, politica is not None, TUCASA),
        paso(PasoPlataforma.POLITICA_ACEPTADA, aceptada, TUCASA),
        paso(
            PasoPlataforma.TARIFA_BASE,
            plan_vigente(await uow.suscripciones.planes(), hoy) is not None,
            TUCASA,
        ),
        paso(
            PasoPlataforma.DATOS_FACTURACION,
            await uow.suscripciones.datos_facturacion() is not None,
            TUCASA,
        ),
        # Sin tasa vigente no se valida el tope de la tasa de mora ni se liquidan intereses,
        # pero se puede crear y operar el conjunto.
        paso(
            PasoPlataforma.TASA_REFERENCIA,
            await uow.tasas_referencia.vigente_en(hoy) is not None,
            TUCASA,
            obligatorio=False,
        ),
        paso(PasoPlataforma.PRIMER_CONJUNTO, bool(activos), TUCASA),
        paso(
            PasoPlataforma.ADMINISTRADORES,
            bool(activos) and con_administrador == len(activos),
            TUCASA,
            en_curso=con_administrador > 0,
            hechos=con_administrador,
            total=len(activos),
        ),
    ]


async def pasos_conjunto(uow: UnidadDeTrabajo, conjunto_id: UUID) -> Sequence[Paso]:
    conjunto = await uow.conjuntos.por_id(conjunto_id)
    if conjunto is None:
        raise NoEncontrado("CONJUNTO_NO_ENCONTRADO", "El conjunto no existe")
    unidades = [u for u in await uow.unidades.listar(conjunto_id) if u.activa]
    propietarios = await uow.membresias.buscar(
        conjunto_id, rol=Rol.RESIDENT, tipo_residente=TipoResidente.PROPIETARIO
    )
    ids_unidades = {u.id for u in unidades}
    con_propietario = len({p.membresia.unidad_id for p in propietarios} & ids_unidades)
    administradores = await uow.membresias.buscar(conjunto_id, rol=Rol.ADMIN)
    ids_administradores = {a.usuario.id for a in administradores}
    # El administrador propone el paso a operación y nadie aprueba su propia propuesta.
    aprobadores = [
        c
        for c in await uow.membresias.buscar(conjunto_id, rol=Rol.CONSEJO)
        if c.usuario.id not in ids_administradores
    ]
    revisor = await uow.membresias.buscar(conjunto_id, rol=Rol.REVISOR_FISCAL)
    recaudo = await uow.configuracion_recaudo.obtener(conjunto_id)
    en_operacion = conjunto.etapa == EtapaConjunto.EN_OPERACION
    enviada = await uow.solicitudes.pendiente_de_tipo(
        conjunto_id, TipoSolicitud.CONFIGURACION_INICIAL
    )
    return [
        paso(PasoConjunto.UNIDADES, bool(unidades), ADMINISTRADOR, total=len(unidades)),
        paso(
            PasoConjunto.COEFICIENTES,
            bool(unidades) and suma_coeficientes(unidades) == CIEN,
            ADMINISTRADOR,
        ),
        paso(
            PasoConjunto.PROPIETARIOS,
            bool(unidades) and con_propietario == len(unidades),
            ADMINISTRADOR,
            en_curso=con_propietario > 0,
            hechos=con_propietario,
            total=len(unidades),
        ),
        paso(PasoConjunto.ADMINISTRADOR, bool(administradores), TUCASA),
        paso(PasoConjunto.CONSEJO, bool(aprobadores), ADMINISTRADOR, total=len(aprobadores)),
        paso(PasoConjunto.REVISOR_FISCAL, bool(revisor), TUCASA, obligatorio=False),
        paso(
            PasoConjunto.RECAUDO,
            recaudo.wompi_activo or recaudo.breb_activo,
            ADMINISTRADOR,
            obligatorio=False,
        ),
        paso(PasoConjunto.OPERACION, en_operacion, ADMINISTRADOR, en_curso=enviada is not None),
    ]
