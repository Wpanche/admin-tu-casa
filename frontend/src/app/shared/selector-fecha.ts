import { Directive, inject } from '@angular/core';
import {
  MatDatepicker,
  MatDatepickerInput,
  MatDatepickerIntl,
  MatDatepickerToggle,
} from '@angular/material/datepicker';

/** Textos del calendario en español, para lectores de pantalla y tooltips. */
const TEXTOS_CALENDARIO: Partial<MatDatepickerIntl> = {
  calendarLabel: 'Calendario',
  openCalendarLabel: 'Abrir el calendario',
  closeCalendarLabel: 'Cerrar el calendario',
  prevMonthLabel: 'Mes anterior',
  nextMonthLabel: 'Mes siguiente',
  prevYearLabel: 'Año anterior',
  nextYearLabel: 'Año siguiente',
  prevMultiYearLabel: '24 años anteriores',
  nextMultiYearLabel: '24 años siguientes',
  switchToMonthViewLabel: 'Elegir día',
  switchToMultiYearViewLabel: 'Elegir mes y año',
  startDateLabel: 'Fecha inicial',
  endDateLabel: 'Fecha final',
};

/**
 * Traduce, la primera vez que aparece un selector, los textos que comparte toda la aplicación.
 * Se hace aquí y no en la configuración de la aplicación: así el calendario (unos 100 kB) solo
 * se descarga con las pantallas que lo usan y no en la carga inicial.
 */
@Directive({
  // Se engancha sola a cada botón del calendario, sin marcar nada en las plantillas.
  // eslint-disable-next-line @angular-eslint/directive-selector
  selector: 'mat-datepicker-toggle',
})
export class TextosSelectorFecha {
  constructor() {
    const textos = inject(MatDatepickerIntl);
    if (textos.openCalendarLabel !== TEXTOS_CALENDARIO.openCalendarLabel) {
      Object.assign(textos, TEXTOS_CALENDARIO);
      textos.changes.next();
    }
  }
}

/**
 * Piezas del selector de fecha para los `imports` de cada componente. Sueltas y no como
 * `MatDatepickerModule`: el módulo trae sus propios textos en inglés, que taparían estos.
 */
export const SELECTOR_FECHA = [
  MatDatepicker,
  MatDatepickerInput,
  MatDatepickerToggle,
  TextosSelectorFecha,
] as const;
