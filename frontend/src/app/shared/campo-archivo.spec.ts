import { Component, signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { aceptaArchivo, CampoArchivo, describirFormatos, tamanoLegible } from './campo-archivo';

describe('describirFormatos', () => {
  it('nombra los formatos sin repetir y en español', () => {
    expect(describirFormatos('application/pdf,image/jpeg,image/png')).toBe('PDF, JPG o PNG');
    expect(describirFormatos('.zip,.xml,application/zip,application/xml,text/xml')).toBe(
      'ZIP o XML',
    );
    expect(describirFormatos('application/pdf')).toBe('PDF');
    expect(describirFormatos('')).toBe('');
  });
});

describe('aceptaArchivo', () => {
  it('acepta por tipo, por extensión y por familia de tipos', () => {
    expect(aceptaArchivo({ name: 'acta.pdf', type: 'application/pdf' }, 'application/pdf')).toBe(
      true,
    );
    expect(aceptaArchivo({ name: 'Celdas.CSV', type: '' }, '.csv,text/csv')).toBe(true);
    expect(aceptaArchivo({ name: 'foto.heic', type: 'image/heic' }, 'image/*')).toBe(true);
    expect(
      aceptaArchivo({ name: 'nota.docx', type: 'application/msword' }, 'application/pdf'),
    ).toBe(false);
    expect(aceptaArchivo({ name: 'lo-que-sea.bin', type: '' }, '')).toBe(true);
  });
});

describe('tamanoLegible', () => {
  it('usa B, KB o MB', () => {
    expect(tamanoLegible(512)).toBe('512 B');
    expect(tamanoLegible(245_000)).toBe('245 KB');
    expect(tamanoLegible(2_400_000)).toBe('2,4 MB');
  });
});

@Component({
  imports: [CampoArchivo],
  template: `<tc-campo-archivo etiqueta="Acta" accept="application/pdf" [(archivo)]="archivo" />`,
})
class Anfitrion {
  readonly archivo = signal<File | null>(null);
}

describe('CampoArchivo', () => {
  function montar() {
    const fixture = TestBed.createComponent(Anfitrion);
    fixture.detectChanges();
    const raiz = fixture.nativeElement as HTMLElement;
    const entrada = raiz.querySelector<HTMLInputElement>('input[type=file]')!;
    return { fixture, raiz, entrada };
  }

  function elegir(entrada: HTMLInputElement, archivo: File): void {
    Object.defineProperty(entrada, 'files', { value: [archivo], configurable: true });
    entrada.dispatchEvent(new Event('change'));
  }

  it('se identifica como campo de archivo y dice qué formatos acepta', () => {
    const { raiz, entrada } = montar();
    expect(entrada.getAttribute('aria-label')).toBe('Acta');
    expect(raiz.textContent).toContain('Elegir archivo');
    expect(raiz.textContent).toContain('Formato: PDF');
  });

  it('muestra el archivo elegido y lo entrega a quien lo usa; se puede quitar', async () => {
    const { fixture, raiz, entrada } = montar();
    elegir(entrada, new File(['%PDF-1.4'], 'acta.pdf', { type: 'application/pdf' }));
    await fixture.whenStable();
    expect(fixture.componentInstance.archivo()?.name).toBe('acta.pdf');
    expect(raiz.textContent).toContain('acta.pdf');
    expect(raiz.textContent).toContain('Cambiar');

    raiz.querySelector<HTMLButtonElement>('button[aria-label="Quitar acta.pdf"]')!.click();
    await fixture.whenStable();
    expect(fixture.componentInstance.archivo()).toBeNull();
    expect(raiz.textContent).toContain('Elegir archivo');
  });

  it('rechaza un archivo de otro formato con un mensaje', async () => {
    const { fixture, raiz, entrada } = montar();
    elegir(entrada, new File(['x'], 'nota.docx', { type: 'application/msword' }));
    await fixture.whenStable();
    expect(fixture.componentInstance.archivo()).toBeNull();
    expect(raiz.querySelector('[role=alert]')?.textContent).toContain('Formato: PDF');
  });
});
