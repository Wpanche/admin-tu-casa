// Proxy de `ng serve` para el entorno local con docker compose.
//
// - `/api` se reenvía al backend por el nombre del servicio en la red del compose
//   (API_URL_INTERNA, p. ej. http://api:8000).
// - `/config.json` se arma en tiempo de ejecución con las variables de entorno del
//   contenedor, así no hay que escribir un archivo en el código ni quemar valores.
//
// Todas las variables son obligatorias: si falta una, el servidor no arranca.

function requerida(nombre) {
  const valor = process.env[nombre];
  if (!valor) {
    throw new Error(`proxy.conf.mjs: falta la variable de entorno ${nombre}`);
  }
  return valor;
}

const apiInterna = requerida('API_URL_INTERNA');
const configuracion = JSON.stringify({
  apiUrl: requerida('FRONTEND_API_URL'),
  cognito: {
    region: requerida('COGNITO_REGION'),
    userPoolId: requerida('COGNITO_USER_POOL_ID'),
    clientId: requerida('COGNITO_APP_CLIENT_ID'),
  },
  // Dónde se ven las páginas públicas de los conjuntos (servicio pagina-publica del compose).
  paginaPublicaUrl: requerida('PAGINA_PUBLICA_URL'),
});

export default {
  '/api': {
    target: apiInterna,
    changeOrigin: true,
  },
  '/config.json': {
    target: apiInterna,
    bypass(req, res) {
      res.setHeader('Content-Type', 'application/json');
      res.setHeader('Cache-Control', 'no-store');
      res.end(configuracion);
      return req.url;
    },
  },
};
