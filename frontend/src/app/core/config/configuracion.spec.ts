import { describe, expect, it } from 'vitest';
import { ConfiguracionInvalida, validarConfiguracion } from './configuracion';

const valida = {
  apiUrl: 'https://api.pruebas.example.com/api/v1/',
  cognito: { region: 'us-east-1', userPoolId: 'us-east-1_pruebas', clientId: 'cliente-pruebas' },
};

describe('validarConfiguracion', () => {
  it('acepta una configuración completa y normaliza la URL', () => {
    expect(validarConfiguracion(valida).apiUrl).toBe('https://api.pruebas.example.com/api/v1');
  });

  it('rechaza campos faltantes', () => {
    expect(() => validarConfiguracion({ ...valida, cognito: { region: 'us-east-1' } })).toThrow(
      ConfiguracionInvalida,
    );
    expect(() => validarConfiguracion(null)).toThrow(ConfiguracionInvalida);
  });

  it('rechaza una apiUrl que no es http(s)', () => {
    expect(() => validarConfiguracion({ ...valida, apiUrl: 'ftp://servidor' })).toThrow(
      ConfiguracionInvalida,
    );
  });

  it('la actualización automática solo se activa con un true explícito', () => {
    expect(validarConfiguracion(valida).actualizacionAutomatica).toBe(false);
    expect(
      validarConfiguracion({ ...valida, actualizacionAutomatica: 'si' }).actualizacionAutomatica,
    ).toBe(false);
    expect(
      validarConfiguracion({ ...valida, actualizacionAutomatica: true }).actualizacionAutomatica,
    ).toBe(true);
  });

  it('la URL de la página pública es opcional y sin barra final', () => {
    expect(validarConfiguracion(valida).paginaPublicaUrl).toBeNull();
    expect(
      validarConfiguracion({ ...valida, paginaPublicaUrl: 'no es url' }).paginaPublicaUrl,
    ).toBeNull();
    expect(
      validarConfiguracion({ ...valida, paginaPublicaUrl: 'https://tucasa.com.co/' })
        .paginaPublicaUrl,
    ).toBe('https://tucasa.com.co');
  });
});
