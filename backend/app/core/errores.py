"""Errores de dominio con un código estable y su estado HTTP."""


class ErrorDominio(Exception):
    estado_http = 400

    def __init__(self, codigo: str, mensaje: str) -> None:
        super().__init__(mensaje)
        self.codigo = codigo
        self.mensaje = mensaje


class NoAutenticado(ErrorDominio):
    estado_http = 401


class AccesoDenegado(ErrorDominio):
    estado_http = 403


class NoEncontrado(ErrorDominio):
    estado_http = 404


class Conflicto(ErrorDominio):
    estado_http = 409


class DatosInvalidos(ErrorDominio):
    estado_http = 422


class DemasiadosIntentos(ErrorDominio):
    estado_http = 429


class ServicioNoDisponible(ErrorDominio):
    estado_http = 503


class CuerpoDemasiadoGrande(ErrorDominio):
    estado_http = 413
