import { TestBed } from '@angular/core/testing';
import { DateAdapter } from '@angular/material/core';
import { describe, expect, it } from 'vitest';
import {
  AdaptadorFechaTexto,
  FORMATOS_FECHA,
  leerFecha,
  leerHora,
  proveerSelectoresFecha,
} from './selectores-fecha';

function adaptador(): DateAdapter<string> {
  TestBed.configureTestingModule({ providers: proveerSelectoresFecha() });
  return TestBed.inject(DateAdapter) as AdaptadorFechaTexto;
}

describe('selectores de fecha y hora', () => {
  it('lee las fechas como se escriben en Colombia y en ISO', () => {
    expect(leerFecha('31/12/2026')).toBe('2026-12-31');
    expect(leerFecha('1-2-26')).toBe('2026-02-01');
    expect(leerFecha('2026-12-31')).toBe('2026-12-31');
    expect(leerFecha('31/02/2026')).toBeNull();
    expect(leerFecha('mañana')).toBeNull();
  });

  it('lee las horas en 12 o 24 horas', () => {
    expect(leerHora('18:30')).toBe('18:30');
    expect(leerHora('6:30 p. m.')).toBe('18:30');
    expect(leerHora('6 pm')).toBe('18:00');
    expect(leerHora('12 a. m.')).toBe('00:00');
    expect(leerHora('12 m')).toBeNull();
    expect(leerHora('12pm')).toBe('12:00');
    expect(leerHora('630')).toBe('06:30');
    expect(leerHora('6')).toBe('06:00');
    expect(leerHora('25:00')).toBeNull();
    expect(leerHora('7:75')).toBeNull();
  });

  it('opera las fechas como texto sin cambiar de forma', () => {
    const a = adaptador();
    expect(a.addCalendarDays('2026-12-31', 1)).toBe('2027-01-01');
    expect(a.addCalendarMonths('2026-01-31', 1)).toBe('2026-02-28');
    expect(a.createDate(2026, 11, 10)).toBe('2026-12-10');
    expect(a.getDayOfWeek('2026-12-10')).toBe(4);
    expect(a.format('2026-12-10', FORMATOS_FECHA.display.dateInput)).toBe('10/12/2026');
    expect(a.deserialize('2026-12-10T05:00:00Z')).toBe('2026-12-10');
    expect(a.deserialize('')).toBeNull();
    expect(a.isValid(a.parse('31/13/2026', null)!)).toBe(false);
    expect(a.getFirstDayOfWeek()).toBe(1);
  });

  it('las horas quedan en HH:MM y no dan la vuelta al reloj', () => {
    const a = adaptador();
    expect(a.setTime(a.today(), 18, 30, 0)).toBe('18:30');
    expect(a.deserialize('08:00:00')).toBe('08:00');
    expect(a.addSeconds('23:30', 1800)).toBe('invalido');
    expect(a.isValid(a.addSeconds('23:30', 1800))).toBe(false);
    expect(a.addSeconds('08:00', 1800)).toBe('08:30');
    expect(a.compareTime('08:00', '18:30')).toBeLessThan(0);
    expect(a.sameDate('08:00', '22:00')).toBe(true);
  });

  it('el selector de horas genera las 48 medias horas del día', () => {
    const a = adaptador();
    let actual = a.setTime(a.today(), 0, 0, 0);
    const opciones: string[] = [];
    while (a.isValid(actual) && opciones.length < 100) {
      opciones.push(actual);
      actual = a.addSeconds(actual, 1800);
    }
    expect(opciones.length).toBe(48);
    expect(opciones.at(-1)).toBe('23:30');
  });
});
