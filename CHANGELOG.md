# Cambios

## 0.1.0

- Primera versión: cliente `PlacApi` sobre `urllib.request`, sin dependencias.
- `call(endpoint, **campos)` para cualquier endpoint y métodos con nombre para los más usados
  (`consulta`, `consulta_full`, `consulta_placa`, `multas`, `licencia`, `avaluo`, `rues`,
  `cedula`, entre otros).
- Excepciones tipadas: `AuthError`, `InsufficientCreditsError` (con `costo`, `saldo` y
  `comprar`), `NotFoundError`, `RateLimitError`, `ServerError`, `PlacApiConnectionError`.
- Reintentos automáticos ante 429 (respetando `Retry-After`), 5xx y cortes de red.
- Catálogo `ENDPOINTS` generado desde el OpenAPI de producción.
