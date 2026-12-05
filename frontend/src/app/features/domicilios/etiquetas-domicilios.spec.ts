import { describe, expect, it } from 'vitest';
import { listaApps } from '../configuracion/seccion-domicilios';
import { descripcionDomicilio } from './etiquetas-domicilios';

describe('etiquetas de domicilios', () => {
  it('describe el domicilio con la app y el comercio que haya', () => {
    expect(descripcionDomicilio({ aplicacion: 'App', comercio: 'Pizzería' })).toBe('App · Pizzería');
    expect(descripcionDomicilio({ aplicacion: null, comercio: 'Farmacia' })).toBe('Farmacia');
    expect(descripcionDomicilio({ aplicacion: '', comercio: null })).toBe('Domicilio');
  });

  it('ordena las apps aceptadas y quita las repetidas', () => {
    expect(listaApps(['b', 'a', 'b'])).toEqual(['a', 'b']);
    expect(listaApps([])).toEqual([]);
  });
});
