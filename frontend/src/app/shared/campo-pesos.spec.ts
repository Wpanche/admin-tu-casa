import { Component, signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { FormControl, ReactiveFormsModule } from '@angular/forms';
import { CampoPesos, conMiles } from './campo-pesos';

@Component({
  imports: [CampoPesos, ReactiveFormsModule],
  template: `<input tcPesos [min]="min()" [formControl]="control" />`,
})
class Anfitrion {
  readonly control = new FormControl<number | null>(1250000);
  readonly min = signal<number | null>(1);
}

@Component({
  imports: [CampoPesos, ReactiveFormsModule],
  template: `<input tcPesos="texto" [formControl]="control" />`,
})
class AnfitrionTexto {
  readonly control = new FormControl('316046', { nonNullable: true });
}

function escribir(campo: HTMLInputElement, texto: string): void {
  campo.value = texto;
  campo.dispatchEvent(new Event('input'));
}

describe('CampoPesos', () => {
  it('conMiles agrupa de a tres con punto', () => {
    expect(conMiles(0)).toBe('0');
    expect(conMiles(999)).toBe('999');
    expect(conMiles(1000)).toBe('1.000');
    expect(conMiles(12641834)).toBe('12.641.834');
  });

  it('muestra el valor con puntos y guarda el número limpio', async () => {
    const fixture = TestBed.createComponent(Anfitrion);
    await fixture.whenStable();
    const campo: HTMLInputElement = fixture.nativeElement.querySelector('input');
    expect(campo.value).toBe('1.250.000');
    expect(campo.getAttribute('inputmode')).toBe('numeric');

    escribir(campo, '3500000');
    expect(campo.value).toBe('3.500.000');
    expect(fixture.componentInstance.control.value).toBe(3500000);

    escribir(campo, '$ 2.000abc');
    expect(campo.value).toBe('2.000');
    expect(fixture.componentInstance.control.value).toBe(2000);

    escribir(campo, '');
    expect(fixture.componentInstance.control.value).toBeNull();
  });

  it('valida el mínimo como el campo numérico nativo', async () => {
    const fixture = TestBed.createComponent(Anfitrion);
    await fixture.whenStable();
    const { control } = fixture.componentInstance;
    control.setValue(0);
    expect(control.errors).toEqual({ min: { min: 1, actual: 0 } });
    fixture.componentInstance.min.set(null);
    await fixture.whenStable();
    expect(control.errors).toBeNull();
  });

  it('con "texto" guarda los dígitos como texto', async () => {
    const fixture = TestBed.createComponent(AnfitrionTexto);
    await fixture.whenStable();
    const campo: HTMLInputElement = fixture.nativeElement.querySelector('input');
    expect(campo.value).toBe('316.046');
    escribir(campo, '320.0001');
    expect(campo.value).toBe('3.200.001');
    expect(fixture.componentInstance.control.value).toBe('3200001');
  });
});
