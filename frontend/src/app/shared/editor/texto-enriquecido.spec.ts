import { desdeTextoPlano, esHtml } from './texto-enriquecido';

describe('texto enriquecido', () => {
  it('reconoce el HTML del editor por su etiqueta de bloque inicial', () => {
    expect(esHtml('<p>Hola</p>')).toBe(true);
    expect(esHtml('  <ul><li>a</li></ul>')).toBe(true);
    expect(esHtml('<b>Importante</b> texto viejo')).toBe(false);
    expect(esHtml('Texto plano')).toBe(false);
    expect(esHtml(null)).toBe(false);
  });

  it('convierte el texto plano en párrafos escapados que conservan los saltos', () => {
    expect(desdeTextoPlano('Uno\ndos\n\n<Tres>')).toBe('<p>Uno<br>dos</p><p>&lt;Tres&gt;</p>');
    expect(desdeTextoPlano('')).toBe('');
  });
});
