"""Excepciones de PlacApi, una por cada respuesta que pide una reacción distinta.

| HTTP | Excepción                   | ¿Reintentar?                                  |
|------|-----------------------------|-----------------------------------------------|
| 400  | `BadRequestError`           | No: corrige el cuerpo                         |
| 401  | `AuthError`                 | No: falta la API key o no es válida           |
| 402  | `InsufficientCreditsError`  | No: recarga créditos (`comprar`)              |
| 404  | `NotFoundError`             | No: la fuente respondió y no hay registro     |
| 429  | `RateLimitError`            | Sí, el cliente ya respeta `Retry-After`       |
| 5xx  | `ServerError`               | Sí; el 502 `source_error` no consume créditos |
| —    | `PlacApiConnectionError`    | Sí, salvo que sea un timeout                  |

Todas heredan de `PlacApiError`, así que un solo `except PlacApiError` las cubre.
"""

from __future__ import annotations

from typing import Any, Dict, Mapping, Optional, Type


class PlacApiError(Exception):
    """Error de la API. `status` es el código HTTP; `code`, el código de PlacApi (p. ej. `source_error`)."""

    def __init__(
        self,
        message: str,
        *,
        status: Optional[int] = None,
        code: Optional[str] = None,
        body: Any = None,
        retry_after: Optional[float] = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.status = status
        self.code = code
        self.body = body
        self.retry_after = retry_after

    @property
    def retriable(self) -> bool:
        """`True` si vale la pena reintentar: 429 y 5xx. El 404 no: el resultado sería el mismo."""
        return self.status is not None and (self.status == 429 or self.status >= 500)

    def __str__(self) -> str:
        if self.status is None:
            return self.message
        etiqueta = f"{self.status} {self.code}" if self.code else str(self.status)
        return f"[{etiqueta}] {self.message}"


class BadRequestError(PlacApiError):
    """400: el cuerpo no es válido (placa o documento con formato incorrecto, campo faltante)."""


class AuthError(PlacApiError):
    """401/403: falta la API key, no es válida o no tiene acceso a ese endpoint."""


class InsufficientCreditsError(PlacApiError):
    """402: no hay créditos para la consulta. No se cobró nada.

    `costo` son los créditos que pide la consulta, `saldo` los que tiene la cuenta y `comprar`
    la URL para recargar. Si la key tiene un tope fijado por el dueño de la cuenta, `code` es
    `key_limit_reached` y vienen `tope` y `restante` en lugar de `saldo` y `comprar`.
    """

    def __init__(self, message: str, **kwargs: Any) -> None:
        super().__init__(message, **kwargs)
        datos: Mapping[str, Any] = self.body if isinstance(self.body, dict) else {}
        self.costo: Optional[int] = datos.get("costo")
        self.saldo: Optional[int] = datos.get("saldo")
        self.comprar: Optional[str] = datos.get("comprar")
        self.desde: Optional[str] = datos.get("desde")
        self.tope: Optional[int] = datos.get("tope")
        self.restante: Optional[int] = datos.get("restante")


class NotFoundError(PlacApiError):
    """404: la fuente oficial respondió y no hay datos (`propietario_no_coincide`,
    `vehiculo_no_registrado`, `consulta_sin_resultado`). No se reintenta."""

    def __init__(self, message: str, **kwargs: Any) -> None:
        super().__init__(message, **kwargs)
        datos: Mapping[str, Any] = self.body if isinstance(self.body, dict) else {}
        self.charged: Optional[bool] = datos.get("charged")


class RateLimitError(PlacApiError):
    """429: se pasó el límite por minuto de la key. Trae `retry_after` en segundos."""


class ServerError(PlacApiError):
    """5xx. El 502 (`source_error`) es la fuente oficial que no respondió: no cobra y suele
    resolverse al reintentar."""


class PlacApiConnectionError(PlacApiError):
    """No hubo respuesta HTTP: red caída, DNS o timeout (`timeout=True`)."""

    def __init__(self, message: str, *, timeout: bool = False) -> None:
        super().__init__(message)
        self.timeout = timeout

    @property
    def retriable(self) -> bool:
        # Un timeout no se reintenta solo: la consulta pudo seguir en curso del lado del servidor.
        return not self.timeout


_POR_STATUS: Dict[int, Type[PlacApiError]] = {
    400: BadRequestError,
    401: AuthError,
    402: InsufficientCreditsError,
    403: AuthError,
    404: NotFoundError,
    429: RateLimitError,
}


def _segundos(valor: Optional[str]) -> Optional[float]:
    if not valor:
        return None
    try:
        segundos = float(valor)
    except ValueError:
        return None
    return segundos if segundos >= 0 else None


def error_desde_respuesta(status: int, body: Any, retry_after: Optional[str] = None) -> PlacApiError:
    """Construye la excepción que corresponde a una respuesta HTTP de error."""
    datos: Mapping[str, Any] = body if isinstance(body, dict) else {}
    mensaje = str(datos.get("error") or datos.get("message") or f"PlacApi respondió {status}")
    code = datos.get("code")
    clase = _POR_STATUS.get(status) or (ServerError if status >= 500 else PlacApiError)
    return clase(
        mensaje,
        status=status,
        code=str(code) if code is not None else None,
        body=body,
        retry_after=_segundos(retry_after),
    )
