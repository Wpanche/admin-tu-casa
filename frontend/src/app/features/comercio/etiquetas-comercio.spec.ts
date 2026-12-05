import { describe, expect, it } from 'vitest';
import { listaBloqueadas } from '../configuracion/seccion-comercio';
import { coordenadaValida } from '../plataforma/comercio/ubicaciones-plataforma';
import { distancia, enlacesDeContacto } from './etiquetas-comercio';

describe('etiquetas de comercio', () => {
  it('arma los enlaces de contacto en orden y deja solo dígitos para WhatsApp', () => {
    const enlaces = enlacesDeContacto({
      whatsapp: '+57 300 123 4567',
      telefono: '6015551234',
      sitioWeb: 'https://panaderia.test',
    });
    expect(enlaces.map((e) => e.tipo)).toEqual(['whatsapp', 'telefono', 'web']);
    expect(enlaces[0].url).toBe('https://wa.me/573001234567');
    expect(enlaces[1].url).toBe('tel:6015551234');
    expect(enlaces[2].url).toBe('https://panaderia.test');
  });

  it('omite las formas de contacto vacías', () => {
    expect(
      enlacesDeContacto({ whatsapp: null, telefono: '3001234567', sitioWeb: null }),
    ).toHaveLength(1);
    expect(enlacesDeContacto({ whatsapp: null, telefono: null, sitioWeb: null })).toEqual([]);
  });

  it('muestra la distancia en metros bajo un kilómetro y en km con coma decimal', () => {
    expect(distancia('0.35')).toBe('350 m');
    expect(distancia('1')).toBe('1 km');
    expect(distancia('2.46')).toBe('2,5 km');
  });

  it('ordena y quita repetidos de las tiendas bloqueadas', () => {
    expect(listaBloqueadas(['b', 'a', 'b'])).toEqual(['a', 'b']);
  });

  it('valida coordenadas con su límite y hasta seis decimales', () => {
    expect(coordenadaValida('4.6097', 90)).toBe(true);
    expect(coordenadaValida(' -74.081749 ', 180)).toBe(true);
    expect(coordenadaValida('91', 90)).toBe(false);
    expect(coordenadaValida('4,6', 90)).toBe(false);
    expect(coordenadaValida('4.1234567', 90)).toBe(false);
    expect(coordenadaValida('', 90)).toBe(false);
  });
});
