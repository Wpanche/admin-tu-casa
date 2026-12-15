import type { Vitrina, VitrinaEntrada } from '../../core/api/tipos';

/**
 * La ficha tal como está guardada, para cambiar un solo dato sin pasar por el formulario (p. ej.
 * elegir la foto de portada desde la galería). Los campos opcionales que no se envían (lema,
 * WhatsApp, año, interruptores) la API los conserva; lo que la persona esté escribiendo en la
 * ficha sin guardar no se envía.
 */
export function entradaGuardada(v: Vitrina, cambios: Partial<VitrinaEntrada> = {}): VitrinaEntrada {
  return {
    direccionWeb: v.direccionWeb,
    publicada: v.publicada,
    descripcion: v.descripcion,
    servicios: v.servicios,
    mostrarDireccion: v.mostrarDireccion,
    correoContacto: v.correoContacto,
    telefonoContacto: v.telefonoContacto,
    horarioAtencion: v.horarioAtencion,
    sector: v.sector,
    documentosPublicos: v.documentosPublicos,
    colorPrincipal: v.colorPrincipal,
    ...cambios,
  };
}
