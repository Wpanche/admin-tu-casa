import { signal } from '@angular/core';
import { describe, expect, it } from 'vitest';
import { FiltroTabla, normalizar, VACIO } from './filtro-tabla';

interface Fila {
  nombre: string;
  tipo: string;
  numero: number | null;
  correo: string;
}

const FILAS: Fila[] = [
  { nombre: 'Ana Gómez', tipo: 'Apartamento', numero: 10, correo: 'ana@correo.co' },
  { nombre: 'Luis Díaz', tipo: 'Local', numero: 2, correo: 'luis@correo.co' },
  { nombre: 'Marta Ríos', tipo: 'Apartamento', numero: null, correo: 'marta@otro.co' },
];

function tabla(filas = FILAS) {
  return new FiltroTabla<Fila>(
    signal(filas),
    [
      { clave: 'nombre', titulo: 'Nombre', valor: (f) => f.nombre, filtro: 'texto' },
      { clave: 'tipo', titulo: 'Tipo', valor: (f) => f.tipo },
      { clave: 'numero', titulo: 'Número', valor: (f) => f.numero },
    ],
    (f) => f.correo,
  );
}

const nombres = (t: ReturnType<typeof tabla>) => t.filas().map((f) => f.nombre);

describe('normalizar', () => {
  it('ignora tildes y mayúsculas', () => {
    expect(normalizar('  GÓMEZ Díaz ')).toBe('gomez diaz');
  });
});

describe('FiltroTabla', () => {
  it('busca en todas las columnas y en el texto extra, sin tildes y por palabras', () => {
    const t = tabla();
    t.busqueda.set('gomez apartamento');
    expect(nombres(t)).toEqual(['Ana Gómez']);
    t.busqueda.set('otro.co');
    expect(nombres(t)).toEqual(['Marta Ríos']);
    expect(t.filtrando()).toBe(true);
  });

  it('filtra por valores de una columna y lo describe', () => {
    const t = tabla();
    t.filtrarOpciones('tipo', ['Local']);
    expect(nombres(t)).toEqual(['Luis Díaz']);
    expect(t.activos()).toEqual([{ clave: 'tipo', descripcion: 'Tipo: Local' }]);
    t.quitarFiltro('tipo');
    expect(t.filas()).toHaveLength(3);
  });

  it('filtra por texto contenido', () => {
    const t = tabla();
    t.filtrarTexto('nombre', 'RIOS');
    expect(nombres(t)).toEqual(['Marta Ríos']);
    expect(t.activos()[0].descripcion).toBe('Nombre: contiene «RIOS»');
  });

  it('las opciones cuentan las filas que dejan pasar los demás filtros', () => {
    const t = tabla();
    expect(t.opciones('tipo')).toEqual([
      { valor: 'Apartamento', cantidad: 2 },
      { valor: 'Local', cantidad: 1 },
    ]);
    t.filtrarTexto('nombre', 'ana');
    expect(t.opciones('tipo')).toEqual([{ valor: 'Apartamento', cantidad: 1 }]);
    t.quitarFiltro('nombre');
    // Las celdas vacías tienen su propia opción, al final.
    expect(t.opciones('numero').map((o) => o.valor)).toEqual(['2', '10', VACIO]);
  });

  it('ordena números como números, deja los vacíos al final y alterna la dirección', () => {
    const t = tabla();
    t.alternarOrden('numero');
    expect(nombres(t)).toEqual(['Luis Díaz', 'Ana Gómez', 'Marta Ríos']);
    t.alternarOrden('numero');
    expect(t.orden()).toEqual({ clave: 'numero', direccion: 'desc' });
    expect(nombres(t)).toEqual(['Ana Gómez', 'Luis Díaz', 'Marta Ríos']);
    t.alternarOrden('numero');
    expect(t.orden()).toBeNull();
  });

  it('limpiar quita búsqueda y filtros', () => {
    const t = tabla();
    t.busqueda.set('ana');
    t.filtrarOpciones('tipo', ['Local']);
    expect(t.filas()).toHaveLength(0);
    t.limpiar();
    expect(t.filas()).toHaveLength(3);
    expect(t.filtrando()).toBe(false);
  });
});
