import { BarraTabla } from './barra-tabla';
import { ColumnaTabla } from './columna-tabla';

export { BarraTabla } from './barra-tabla';
export { ColumnaTabla } from './columna-tabla';
export * from './filtro-tabla';

/** Lo que importa una pantalla para tener búsqueda, filtros por columna y orden en sus tablas. */
export const TABLA_FILTRABLE = [BarraTabla, ColumnaTabla] as const;
