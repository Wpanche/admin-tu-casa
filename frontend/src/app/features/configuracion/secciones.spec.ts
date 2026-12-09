import { gruposPara } from './secciones';

describe('gruposPara', () => {
  it('el consejo ve las solicitudes y no el historial; la administración, al revés', () => {
    const claves = (consejo: boolean) =>
      gruposPara(consejo).flatMap((g) => g.secciones.map((s) => s.clave));
    expect(claves(true)).toContain('solicitudes');
    expect(claves(true)).not.toContain('historial');
    expect(claves(false)).toContain('historial');
    expect(claves(false)).not.toContain('solicitudes');
    expect(claves(false)[0]).toBe('general');
  });
});
