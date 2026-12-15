import { describe, expect, it } from 'vitest';
import { enlaceWhatsapp, whatsappLegible } from './whatsapp';

describe('enlace de WhatsApp', () => {
  it('arma el enlace de wa.me con el número en solo dígitos', () => {
    expect(enlaceWhatsapp('573001234567')).toBe('https://wa.me/573001234567');
    expect(enlaceWhatsapp('+57 300 123 4567')).toBe('https://wa.me/573001234567');
  });

  it('agrega el mensaje prellenado codificado', () => {
    expect(enlaceWhatsapp('573001234567', 'Hola, ¿tienen apartamentos?')).toBe(
      'https://wa.me/573001234567?text=Hola%2C%20%C2%BFtienen%20apartamentos%3F',
    );
    expect(enlaceWhatsapp('573001234567', '   ')).toBe('https://wa.me/573001234567');
  });

  it('sin número no hay enlace', () => {
    expect(enlaceWhatsapp(null)).toBeNull();
    expect(enlaceWhatsapp('')).toBeNull();
    expect(enlaceWhatsapp('sin número')).toBeNull();
  });
});

describe('WhatsApp para leer', () => {
  it('agrupa los números colombianos', () => {
    expect(whatsappLegible('573001234567')).toBe('+57 300 123 4567');
  });

  it('deja los de otros países con su indicativo', () => {
    expect(whatsappLegible('14155550123')).toBe('+14155550123');
    expect(whatsappLegible(null)).toBe('');
  });
});
