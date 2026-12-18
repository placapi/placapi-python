"""Cliente oficial de PlacApi para Python.

Consulta el RUNT, las multas del SIMIT, el SOAT, la revisión tecnomecánica, el avalúo
FASECOLDA, el impuesto vehicular y el registro mercantil (RUES) de Colombia desde Python, en
JSON. Además cubre Perú, Chile, México, Ecuador y Brasil con la misma API key.

    from placapi import PlacApi

    placapi = PlacApi()  # lee PLACAPI_API_KEY
    multas = placapi.multas("ABC123")

Documentación: https://placapi.com/docs
Especificación: https://placapi.com/openapi.json
"""

from ._client import DEFAULT_BASE_URL, DEFAULT_TIMEOUT, PlacApi
from ._endpoints import ENDPOINTS, OPENAPI_VERSION, Endpoint
from ._errors import (
    AuthError,
    BadRequestError,
    InsufficientCreditsError,
    NotFoundError,
    PlacApiConnectionError,
    PlacApiError,
    RateLimitError,
    ServerError,
)
from ._version import __version__

__all__ = [
    "DEFAULT_BASE_URL",
    "DEFAULT_TIMEOUT",
    "ENDPOINTS",
    "OPENAPI_VERSION",
    "AuthError",
    "BadRequestError",
    "Endpoint",
    "InsufficientCreditsError",
    "NotFoundError",
    "PlacApi",
    "PlacApiConnectionError",
    "PlacApiError",
    "RateLimitError",
    "ServerError",
    "__version__",
]
