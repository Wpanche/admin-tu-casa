import { abrirDescarga } from './descargas';

interface VentanaDoble {
  opener: unknown;
  closed: boolean;
  location: { href: string };
  close: ReturnType<typeof vi.fn>;
}

function ventanaDoble(): VentanaDoble {
  return { opener: window, closed: false, location: { href: '' }, close: vi.fn() };
}

describe('abrirDescarga', () => {
  afterEach(() => vi.restoreAllMocks());

  it('abre la pestaña en el mismo clic, antes de pedir la URL', async () => {
    const ventana = ventanaDoble();
    const abrir = vi.spyOn(window, 'open').mockReturnValue(ventana as unknown as Window);
    let resolver: (url: string) => void = () => undefined;
    const descarga = abrirDescarga(() => new Promise<string>((r) => (resolver = r)));

    // Síncrono: la pestaña ya está abierta aunque la URL no haya llegado.
    expect(abrir).toHaveBeenCalledWith('', '_blank');
    expect(ventana.opener).toBeNull();
    resolver('https://descargas.invalid/archivo.pdf');
    await descarga;
    expect(ventana.location.href).toBe('https://descargas.invalid/archivo.pdf');
  });

  it('cierra la pestaña vacía si la petición falla', async () => {
    const ventana = ventanaDoble();
    vi.spyOn(window, 'open').mockReturnValue(ventana as unknown as Window);
    await expect(abrirDescarga(() => Promise.reject(new Error('sin permiso')))).rejects.toThrow('sin permiso');
    expect(ventana.close).toHaveBeenCalled();
  });
});
