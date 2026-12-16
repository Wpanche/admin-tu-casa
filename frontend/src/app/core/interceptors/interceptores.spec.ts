import { HttpClient, provideHttpClient, withInterceptors } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { provideRouter, Router } from '@angular/router';
import { firstValueFrom } from 'rxjs';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import type { Perfil } from '../api/tipos';
import { ErrorApi } from '../api/tipos';
import { AutenticacionService } from '../auth/autenticacion.service';
import { CONFIGURACION } from '../config/configuracion';
import { SesionService } from '../sesion/sesion.service';
import { conjuntoInterceptor, erroresInterceptor, mensajeValidacionApi, tokenInterceptor } from './interceptores';

const API = 'https://api.pruebas.example.com/api/v1';

function perfilCon(conjuntoId: string): Perfil {
  return {
    usuario: { id: 'u1', email: 'persona@pruebas.example.com', nombreCompleto: 'Persona', telefono: null, documentoIdentidad: null },
    superAdmin: false,
    membresias: [
      { id: 'm1', conjuntoId, conjuntoNombre: 'Conjunto', rol: 'ADMIN', unidadId: null, unidad: null, tipoResidente: null, resideEnUnidad: false, fechaFin: null, veFinanzas: false },
    ],
    politicaDatosAceptada: true,
    politicaDatosPublicada: true,
    mfaRequerido: true,
    conjuntosConPoder: [],
  };
}

describe('interceptores', () => {
  let http: HttpClient;
  let control: HttpTestingController;

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [
        provideRouter([]),
        provideHttpClient(withInterceptors([tokenInterceptor, conjuntoInterceptor, erroresInterceptor])),
        provideHttpClientTesting(),
        { provide: CONFIGURACION, useValue: { apiUrl: API, cognito: { region: 'r', userPoolId: 'p', clientId: 'c' } } },
        { provide: AutenticacionService, useValue: { tokenAcceso: () => Promise.resolve('token-de-prueba') } },
      ],
    });
    http = TestBed.inject(HttpClient);
    control = TestBed.inject(HttpTestingController);
    TestBed.inject(SesionService).perfil.set(perfilCon('conjunto-1'));
  });

  it('agrega el token y el conjunto activo a las peticiones del API', async () => {
    const respuesta = firstValueFrom(http.get(`${API}/conjunto`));
    await Promise.resolve();
    const peticion = control.expectOne(`${API}/conjunto`);
    expect(peticion.request.headers.get('Authorization')).toBe('Bearer token-de-prueba');
    expect(peticion.request.headers.get('X-Conjunto-Id')).toBe('conjunto-1');
    peticion.flush({});
    await respuesta;
  });

  it('no envía el token a otros dominios', async () => {
    const respuesta = firstValueFrom(http.get('https://otro.example.com/recurso'));
    const peticion = control.expectOne('https://otro.example.com/recurso');
    expect(peticion.request.headers.has('Authorization')).toBe(false);
    peticion.flush({});
    await respuesta;
  });

  it('convierte el error del backend y redirige a Habeas Data', async () => {
    const navegar = vi.spyOn(TestBed.inject(Router), 'navigate').mockResolvedValue(true);
    const respuesta = firstValueFrom(http.get(`${API}/unidades`));
    await Promise.resolve();
    control
      .expectOne(`${API}/unidades`)
      .flush({ codigo: 'HABEAS_DATA_REQUERIDO', mensaje: 'Debes aceptar' }, { status: 403, statusText: 'Forbidden' });
    const error = await respuesta.catch((e: unknown) => e);
    expect(error).toBeInstanceOf(ErrorApi);
    expect((error as ErrorApi).codigo).toBe('HABEAS_DATA_REQUERIDO');
    expect(navegar).toHaveBeenCalledWith(['/habeas-data']);
  });
});

describe('mensajeValidacionApi', () => {
  it('dice el campo y el límite de un 422 de validación', () => {
    const largo = { detail: [{ type: 'string_too_long', loc: ['body', 'referencia'], ctx: { max_length: 60 } }] };
    expect(mensajeValidacionApi(largo)).toBe('La referencia admite máximo 60 caracteres.');
    const falta = { detail: [{ type: 'missing', loc: ['body', 'referencia'] }] };
    expect(mensajeValidacionApi(falta)).toBe('Falta la referencia.');
    const corto = { detail: [{ type: 'string_too_short', loc: ['body', 'placa'], ctx: { min_length: 3 } }] };
    expect(mensajeValidacionApi(corto)).toBe('La placa debe tener al menos 3 caracteres.');
  });

  it('sin un campo conocido deja el mensaje general', () => {
    expect(mensajeValidacionApi({ detail: [{ type: 'missing', loc: ['body', 'otro'] }] })).toBe(
      'Revisa los datos ingresados.',
    );
    expect(mensajeValidacionApi(null)).toBe('Revisa los datos ingresados.');
  });
});
