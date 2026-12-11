// Proxy de `ng serve landing` (página de venta y páginas públicas de los conjuntos) para el
// entorno local con docker compose.
//
// - `/api` se reenvía al backend por el nombre del servicio en la red del compose
//   (API_URL_INTERNA, p. ej. http://api:8000), como hace la distribución en AWS con
//   /api/v1/publico.
// - `/config.json` se arma en tiempo de ejecución con la dirección del portal (PORTAL_URL),
//   para el botón «Ingresar».
//
// Todas las variables son obligatorias: si falta una, el servidor no arranca.

function requerida(nombre) {
  const valor = process.env[nombre];
  if (!valor) {
    throw new Error(`proxy-landing.conf.mjs: falta la variable de entorno ${nombre}`);
  }
  return valor;
}

const apiInterna = requerida('API_URL_INTERNA');
const configuracion = JSON.stringify({ portalUrl: requerida('PORTAL_URL') });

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
