# Cambios

## 0.1.3

- `notificaciones-internacionales` (notificaciones rojas de INTERPOL por nombre) ya está disponible:
  `call("notificaciones-internacionales", nombres="…", apellidos="…")`, 1 crédito.
- Catálogo al día con el OpenAPI vigente.
- README: ejemplo de notificaciones rojas en el sandbox, con datos ficticios, y guía en inglés.

## 0.1.2

- Endpoints nuevos en el catálogo: `vehiculo-mx` (ficha de un vehículo mexicano por placa) y `soat-mx`
  (reporte de robo por VIN), con `call("vehiculo-mx", …)` y `call("soat-mx", …)`.

## 0.1.1

- Endpoint nuevo en el catálogo: `sarlaft` (listas de sanciones, PEP y antecedentes de una contraparte
  en una llamada), con `call("sarlaft", …)`.
- Costos al día: `consulta-full` 4 créditos (3 si tu cuenta es anterior al 24 de diciembre de 2026) y
  `certificado-antecedentes` 8.

## 0.1.0

- Primera versión: cliente `PlacApi` sobre `urllib.request`, sin dependencias.
- `call(endpoint, **campos)` para cualquier endpoint y métodos con nombre para los más usados
  (`consulta`, `consulta_full`, `consulta_placa`, `multas`, `licencia`, `avaluo`, `rues`,
  `cedula`, entre otros).
- Excepciones tipadas: `AuthError`, `InsufficientCreditsError` (con `costo`, `saldo` y
  `comprar`), `NotFoundError`, `RateLimitError`, `ServerError`, `PlacApiConnectionError`.
- Reintentos automáticos ante 429 (respetando `Retry-After`), 5xx y cortes de red.
- Catálogo `ENDPOINTS` generado desde el OpenAPI de producción.
