import { gruposPara, type VistaConfiguracion } from './secciones';

describe('gruposPara', () => {
  const claves = (vista: VistaConfiguracion) =>
    gruposPara(vista).flatMap((g) => g.secciones.map((s) => s.clave));

  it('el consejo ve las solicitudes y no el historial; la administración, al revés', () => {
    expect(claves('consejo')).toContain('solicitudes');
    expect(claves('consejo')).not.toContain('historial');
    expect(claves('administracion')).toContain('historial');
    expect(claves('administracion')).not.toContain('solicitudes');
    expect(claves('administracion')[0]).toBe('general');
  });

  it('el auditor consulta las solicitudes y el historial', () => {
    expect(claves('auditoria')).toEqual(
      expect.arrayContaining(['solicitudes', 'general', 'historial']),
    );
  });
});
