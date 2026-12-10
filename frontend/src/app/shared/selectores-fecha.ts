import { Injectable, type Provider } from '@angular/core';
import {
  MatDatepicker,
  MatDatepickerInput,
  MatDatepickerIntl,
  MatDatepickerToggle,
} from '@angular/material/datepicker';
import {
  DateAdapter,
  MAT_DATE_FORMATS,
  MAT_DATE_LOCALE,
  type MatDateFormats,
  NativeDateAdapter,
} from '@angular/material/core';

/**
 * Selectores de fecha y hora de Material con valores de texto: fechas `YYYY-MM-DD` y horas
 * `HH:MM`, lo mismo que manda y recibe el API. Los formularios no cambian de tipo y el selector
 * se ve y se usa igual en Chrome de escritorio, iPhone y Android, a diferencia de los campos
 * nativos (`type="date"`, `type="time"`), que en cada navegador se diligencian distinto.
 *
 * Por dentro delega en `NativeDateAdapter` (calendario, nombres de meses y días en español) y
 * solo convierte en el borde entre texto y `Date`.
 */

const FECHA = /^(\d{4})-(\d{2})-(\d{2})$/;
const HORA = /^(\d{2}):(\d{2})$/;
const INVALIDO = 'invalido';

const dos = (n: number): string => String(n).padStart(2, '0');
const textoFecha = (d: Date): string =>
  `${d.getFullYear()}-${dos(d.getMonth() + 1)}-${dos(d.getDate())}`;
const textoHora = (d: Date): string => `${dos(d.getHours())}:${dos(d.getMinutes())}`;

/** Día de referencia para operar con horas sueltas: así se nota si una suma pasa la medianoche. */
const DIA_DE_LAS_HORAS = { anio: 2000, mes: 0, dia: 1 };

/** Lee lo que la persona escribe como fecha: `31/12/2026`, `31-12-26` o `2026-12-31`. */
export function leerFecha(valor: string): string | null {
  const limpio = valor.trim();
  let anio: number, mes: number, dia: number;
  const iso = FECHA.exec(limpio);
  const local = /^(\d{1,2})[/.-](\d{1,2})[/.-](\d{2}|\d{4})$/.exec(limpio);
  if (iso) {
    [anio, mes, dia] = [Number(iso[1]), Number(iso[2]), Number(iso[3])];
  } else if (local) {
    [dia, mes, anio] = [Number(local[1]), Number(local[2]), Number(local[3])];
    if (anio < 100) anio += 2000;
  } else {
    return null;
  }
  const fecha = new Date(anio, mes - 1, dia);
  // `Date` corre el 31 de febrero al 3 de marzo: una fecha que no existe no se acepta.
  if (fecha.getFullYear() !== anio || fecha.getMonth() !== mes - 1 || fecha.getDate() !== dia) {
    return null;
  }
  return textoFecha(fecha);
}

/**
 * Lee lo que la persona escribe como hora: `18:30`, `6:30 pm`, `6 p. m.`, `630`, `1830` o `6`.
 * Sin a. m. ni p. m., se toma en formato de 24 horas.
 */
export function leerHora(valor: string): string | null {
  const limpio = valor.toLowerCase().replace(/[\s.]/g, '');
  const partes = /^(\d{1,2})(?::?(\d{2}))?(am|pm|a|p)?$/.exec(limpio);
  if (!partes) return null;
  let horas = Number(partes[1]);
  const minutos = Number(partes[2] ?? 0);
  const sufijo = partes[3]?.[0];
  if (minutos > 59) return null;
  if (sufijo) {
    if (horas < 1 || horas > 12) return null;
    horas = (horas % 12) + (sufijo === 'p' ? 12 : 0);
  } else if (horas > 23) {
    return null;
  }
  return `${dos(horas)}:${dos(minutos)}`;
}

@Injectable()
export class AdaptadorFechaTexto extends DateAdapter<string> {
  private readonly nativo = new NativeDateAdapter();

  private aDate(valor: string): Date {
    const fecha = FECHA.exec(valor);
    if (fecha) return new Date(Number(fecha[1]), Number(fecha[2]) - 1, Number(fecha[3]));
    const hora = HORA.exec(valor);
    if (hora) {
      const { anio, mes, dia } = DIA_DE_LAS_HORAS;
      return new Date(anio, mes, dia, Number(hora[1]), Number(hora[2]));
    }
    return new Date(NaN);
  }

  /** Vuelve a texto con la misma forma que tenía el valor de origen (fecha u hora). */
  private aTexto(original: string, resultado: Date): string {
    if (isNaN(resultado.getTime())) return INVALIDO;
    if (!HORA.test(original)) return textoFecha(resultado);
    // Una hora que al sumarle pasa al día siguiente deja de ser válida: el selector de horas
    // genera sus opciones sumando y se detiene ahí, en lugar de dar la vuelta al reloj.
    return resultado.getDate() === DIA_DE_LAS_HORAS.dia ? textoHora(resultado) : INVALIDO;
  }

  override setLocale(locale: unknown): void {
    super.setLocale(locale);
    this.nativo.setLocale(locale);
  }

  getYear(d: string): number {
    return this.aDate(d).getFullYear();
  }
  getMonth(d: string): number {
    return this.aDate(d).getMonth();
  }
  getDate(d: string): number {
    return this.aDate(d).getDate();
  }
  getDayOfWeek(d: string): number {
    return this.aDate(d).getDay();
  }
  getMonthNames(estilo: 'long' | 'short' | 'narrow'): string[] {
    return this.nativo.getMonthNames(estilo);
  }
  getDateNames(): string[] {
    return this.nativo.getDateNames();
  }
  getDayOfWeekNames(estilo: 'long' | 'short' | 'narrow'): string[] {
    return this.nativo.getDayOfWeekNames(estilo);
  }
  getYearName(d: string): string {
    return this.nativo.getYearName(this.aDate(d));
  }
  /** En Colombia la semana del calendario empieza el lunes. */
  getFirstDayOfWeek(): number {
    return 1;
  }
  getNumDaysInMonth(d: string): number {
    return this.nativo.getNumDaysInMonth(this.aDate(d));
  }
  clone(d: string): string {
    return d;
  }
  createDate(anio: number, mes: number, dia: number): string {
    return textoFecha(this.nativo.createDate(anio, mes, dia));
  }
  today(): string {
    return textoFecha(new Date());
  }

  parse(valor: unknown): string | null {
    if (typeof valor !== 'string' || !valor.trim()) return null;
    return leerFecha(valor) ?? INVALIDO;
  }

  format(d: string, formato: object): string {
    if (!this.isValid(d)) throw Error('AdaptadorFechaTexto: no se puede mostrar un valor inválido');
    return this.nativo.format(this.aDate(d), formato);
  }

  addCalendarYears(d: string, anios: number): string {
    return this.aTexto(d, this.nativo.addCalendarYears(this.aDate(d), anios));
  }
  addCalendarMonths(d: string, meses: number): string {
    return this.aTexto(d, this.nativo.addCalendarMonths(this.aDate(d), meses));
  }
  addCalendarDays(d: string, dias: number): string {
    return this.aTexto(d, this.nativo.addCalendarDays(this.aDate(d), dias));
  }

  isDateInstance(valor: unknown): boolean {
    return (
      typeof valor === 'string' && (FECHA.test(valor) || HORA.test(valor) || valor === INVALIDO)
    );
  }
  isValid(d: string): boolean {
    return d !== INVALIDO && !isNaN(this.aDate(d).getTime());
  }
  invalid(): string {
    return INVALIDO;
  }

  override deserialize(valor: unknown): string | null {
    if (valor == null || valor === '') return null;
    if (typeof valor === 'string') {
      // El API manda fechas con hora (`2026-12-10T00:00:00Z`) en algunos filtros: basta el día.
      const valorTexto = /^\d{4}-\d{2}-\d{2}T/.test(valor) ? valor.slice(0, 10) : valor;
      if (FECHA.test(valorTexto) || HORA.test(valorTexto)) return valorTexto;
      if (/^\d{2}:\d{2}:\d{2}$/.test(valorTexto)) return valorTexto.slice(0, 5);
    }
    return super.deserialize(valor);
  }

  override toIso8601(d: string): string {
    return d;
  }

  // Horas: siempre `HH:MM`, sin el día; el formulario guarda solo la hora.
  override setTime(_destino: string, horas: number, minutos: number): string {
    return `${dos(horas)}:${dos(minutos)}`;
  }
  override getHours(d: string): number {
    return this.aDate(d).getHours();
  }
  override getMinutes(d: string): number {
    return this.aDate(d).getMinutes();
  }
  override getSeconds(): number {
    return 0;
  }
  override parseTime(valor: unknown): string | null {
    if (typeof valor !== 'string' || !valor.trim()) return null;
    return leerHora(valor) ?? INVALIDO;
  }
  override addSeconds(d: string, segundos: number): string {
    return this.aTexto(d, new Date(this.aDate(d).getTime() + segundos * 1000));
  }
  override compareTime(a: string, b: string): number {
    const [x, y] = [this.aDate(a), this.aDate(b)];
    return x.getHours() * 60 + x.getMinutes() - (y.getHours() * 60 + y.getMinutes());
  }
}

/** Fechas `31/12/2026`; horas `6:30 p. m.`, como se escriben en Colombia. */
export const FORMATOS_FECHA: MatDateFormats = {
  parse: { dateInput: null, timeInput: null },
  display: {
    dateInput: { day: '2-digit', month: '2-digit', year: 'numeric' },
    monthYearLabel: { year: 'numeric', month: 'short' },
    dateA11yLabel: { year: 'numeric', month: 'long', day: 'numeric' },
    monthYearA11yLabel: { year: 'numeric', month: 'long' },
    timeInput: { hour: 'numeric', minute: '2-digit' },
    timeOptionLabel: { hour: 'numeric', minute: '2-digit' },
  },
};

/** Textos del calendario en español, para lectores de pantalla y tooltips. */
@Injectable()
export class TextosCalendario extends MatDatepickerIntl {
  override calendarLabel = 'Calendario';
  override openCalendarLabel = 'Abrir el calendario';
  override closeCalendarLabel = 'Cerrar el calendario';
  override prevMonthLabel = 'Mes anterior';
  override nextMonthLabel = 'Mes siguiente';
  override prevYearLabel = 'Año anterior';
  override nextYearLabel = 'Año siguiente';
  override prevMultiYearLabel = '24 años anteriores';
  override nextMultiYearLabel = '24 años siguientes';
  override switchToMonthViewLabel = 'Elegir día';
  override switchToMultiYearViewLabel = 'Elegir mes y año';
  override startDateLabel = 'Fecha inicial';
  override endDateLabel = 'Fecha final';
}

export function proveerSelectoresFecha(): Provider[] {
  return [
    { provide: MAT_DATE_LOCALE, useValue: 'es-CO' },
    { provide: DateAdapter, useClass: AdaptadorFechaTexto },
    { provide: MAT_DATE_FORMATS, useValue: FORMATOS_FECHA },
    { provide: MatDatepickerIntl, useClass: TextosCalendario },
  ];
}

/**
 * Piezas del selector de fecha para los `imports` de cada componente. Sueltas y no como
 * `MatDatepickerModule`: el módulo trae sus propios textos en inglés, que taparían los de aquí.
 */
export const SELECTOR_FECHA = [MatDatepicker, MatDatepickerInput, MatDatepickerToggle] as const;
