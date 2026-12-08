import { DOCUMENT } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { MatSnackBar } from '@angular/material/snack-bar';
import { SwUpdate, type VersionEvent } from '@angular/service-worker';
import { Subject } from 'rxjs';
import { describe, expect, it, vi } from 'vitest';
import { CONFIGURACION, type ConfiguracionApp } from '../config/configuracion';
import { ActualizacionService } from './actualizacion.service';

function preparar(actualizacionAutomatica: boolean) {
  const versiones = new Subject<VersionEvent>();
  const sw = {
    isEnabled: true,
    versionUpdates: versiones,
    unrecoverable: new Subject(),
    checkForUpdate: vi.fn().mockResolvedValue(false),
    activateUpdate: vi.fn().mockResolvedValue(true),
  };
  const accion = new Subject<void>();
  const avisos = { open: vi.fn().mockReturnValue({ onAction: () => accion }) };
  const recargar = vi.fn();
  const documento = {
    addEventListener: vi.fn(),
    visibilityState: 'visible',
    location: { reload: recargar },
  };
  const config = { actualizacionAutomatica } as ConfiguracionApp;
  TestBed.configureTestingModule({
    providers: [
      { provide: SwUpdate, useValue: sw },
      { provide: MatSnackBar, useValue: avisos },
      { provide: DOCUMENT, useValue: documento },
      { provide: CONFIGURACION, useValue: config },
    ],
  });
  TestBed.inject(ActualizacionService);
  const lista = () =>
    versiones.next({
      type: 'VERSION_READY',
      currentVersion: { hash: 'a' },
      latestVersion: { hash: 'b' },
    });
  return { sw, avisos, accion, recargar, lista };
}

const esperar = () => new Promise((r) => setTimeout(r));

describe('ActualizacionService', () => {
  it('en desarrollo aplica la versión nueva y recarga sin preguntar', async () => {
    const { sw, avisos, recargar, lista } = preparar(true);
    lista();
    await esperar();
    expect(sw.activateUpdate).toHaveBeenCalled();
    expect(recargar).toHaveBeenCalledOnce();
    expect(avisos.open).not.toHaveBeenCalled();
  });

  it('en producción ofrece actualizar y solo recarga si el usuario acepta', async () => {
    const { avisos, accion, recargar, lista } = preparar(false);
    lista();
    await esperar();
    expect(avisos.open).toHaveBeenCalledWith('Hay una versión nueva del portal.', 'Actualizar');
    expect(recargar).not.toHaveBeenCalled();
    accion.next();
    await esperar();
    expect(recargar).toHaveBeenCalledOnce();
  });
});
