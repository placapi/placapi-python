"""Cliente HTTP de PlacApi sobre `urllib.request`: sin dependencias.

Lo único que aporta sobre un `POST` a mano es lo que cuesta acertar contra esta API: reintentar
el 429 respetando `Retry-After` y el 502 (que no cobra), no reintentar el 404 (el resultado
sería el mismo) y entregar el 402 con el saldo a la vista.
"""

from __future__ import annotations

import http.client
import json
import os
import socket
import time
import urllib.error
import urllib.request
from typing import Any, Callable, Dict, Optional

from ._endpoints import ENDPOINTS
from ._errors import AuthError, PlacApiConnectionError, PlacApiError, error_desde_respuesta
from ._version import __version__

DEFAULT_BASE_URL = "https://placapi.com/api"
#: Segundos antes de abortar. Las fuentes oficiales son lentas: no bajarlo sin medir.
DEFAULT_TIMEOUT = 120.0
ENV_API_KEY = "PLACAPI_API_KEY"
ENV_BASE_URL = "PLACAPI_BASE_URL"
_ESPERA_MAXIMA = 8.0

Respuesta = Dict[str, Any]


def _json_o_texto(crudo: bytes) -> Any:
    texto = crudo.decode("utf-8", errors="replace")
    try:
        return json.loads(texto)
    except ValueError:
        return texto


class PlacApi:
    """Cliente de PlacApi.

    >>> from placapi import PlacApi
    >>> placapi = PlacApi()  # lee la API key de PLACAPI_API_KEY
    >>> placapi.multas("ABC123")["data"]["totalDeuda"]  # doctest: +SKIP

    Cada método devuelve el JSON de la respuesta como `dict`. Los errores llegan como
    excepciones de `placapi` (ver `PlacApiError` y sus subclases).
    """

    def __init__(
        self,
        api_key: Optional[str] = None,
        *,
        base_url: Optional[str] = None,
        timeout: float = DEFAULT_TIMEOUT,
        max_retries: int = 2,
    ) -> None:
        clave = (api_key or os.environ.get(ENV_API_KEY) or "").strip()
        if not clave:
            raise AuthError(
                "Falta la API key: pásala como PlacApi(api_key=...) o en la variable de entorno "
                f"{ENV_API_KEY}. Se genera en https://placapi.com/integracion"
            )
        self._api_key = clave
        self.base_url = (base_url or os.environ.get(ENV_BASE_URL) or DEFAULT_BASE_URL).rstrip("/")
        self.timeout = timeout
        self.max_retries = max(0, int(max_retries))
        self._sleep: Callable[[float], None] = time.sleep

    def __repr__(self) -> str:
        return f"PlacApi(base_url={self.base_url!r}, timeout={self.timeout!r})"

    # ------------------------------------------------------------------ genérico

    def call(self, endpoint: str, /, **body: Any) -> Respuesta:
        """Llama cualquier endpoint del catálogo con los campos tal como los nombra la API.

        >>> placapi.call("decodificar-vin", vin="9GAJC6915FB040270")  # doctest: +SKIP
        >>> placapi.call("rues", documento="900123456")                  # doctest: +SKIP

        `endpoint` es la ruta sin `/api/` (`"consulta-full"`) o el `operationId` del OpenAPI.
        Los campos en `None` no se envían.
        """
        url = f"{self.base_url}/{self._ruta(endpoint)}"
        cuerpo = json.dumps(
            {k: v for k, v in body.items() if v is not None}, ensure_ascii=False
        ).encode("utf-8")

        intento = 0
        while True:
            try:
                return self._post(url, cuerpo)
            except PlacApiError as error:
                if not error.retriable or intento >= self.max_retries:
                    raise
                espera = error.retry_after
                if espera is None:
                    espera = min(2.0**intento, _ESPERA_MAXIMA)
            self._sleep(espera)
            intento += 1

    @staticmethod
    def _ruta(endpoint: str) -> str:
        ruta = (endpoint or "").strip().strip("/")
        if ruta.startswith("api/"):
            ruta = ruta[len("api/") :]
        if not ruta:
            raise ValueError("Falta el endpoint, por ejemplo 'consulta' o 'multas'.")
        conocido = ENDPOINTS.get(ruta)
        return conocido.path.lstrip("/") if conocido else ruta

    def _post(self, url: str, cuerpo: bytes) -> Respuesta:
        peticion = urllib.request.Request(
            url,
            data=cuerpo,
            method="POST",
            headers={
                "x-api-key": self._api_key,
                "content-type": "application/json",
                "accept": "application/json",
                "user-agent": f"placapi-python/{__version__}",
            },
        )
        try:
            with urllib.request.urlopen(peticion, timeout=self.timeout) as respuesta:
                crudo = respuesta.read()
        except urllib.error.HTTPError as e:
            try:
                crudo_error = e.read()
            except Exception:  # noqa: BLE001 - el cuerpo del error es opcional
                crudo_error = b""
            finally:
                e.close()
            cabeceras = e.headers
            raise error_desde_respuesta(
                e.code,
                _json_o_texto(crudo_error),
                cabeceras.get("Retry-After") if cabeceras is not None else None,
            ) from None
        except (socket.timeout, TimeoutError) as e:
            raise self._timeout() from e
        except urllib.error.URLError as e:
            if isinstance(e.reason, (socket.timeout, TimeoutError)):
                raise self._timeout() from e
            raise PlacApiConnectionError(f"No se pudo conectar con PlacApi: {e.reason}") from e
        except (OSError, http.client.HTTPException) as e:
            raise PlacApiConnectionError(f"Se cortó la conexión con PlacApi: {e}") from e

        datos = _json_o_texto(crudo)
        if not isinstance(datos, dict):
            raise PlacApiError("La respuesta de PlacApi no es un objeto JSON.", status=200, body=datos)
        return datos

    def _timeout(self) -> PlacApiConnectionError:
        return PlacApiConnectionError(
            f"PlacApi no respondió en {self.timeout:g} s. Sube `timeout` si consultas fuentes lentas.",
            timeout=True,
        )

    # --------------------------------------------- vehículo: placa + documento

    def consulta(self, placa: str, doc_type: str, doc_number: str, **extra: Any) -> Respuesta:
        """Ficha del RUNT: datos del vehículo, histórico de SOAT y de tecnomecánica, pólizas,
        limitaciones y garantías. Pide el documento del propietario activo."""
        return self.call("consulta", placa=placa, docType=doc_type, docNumber=doc_number, **extra)

    def consulta_full(
        self,
        placa: str,
        doc_type: str,
        doc_number: str,
        *,
        primer_apellido: Optional[str] = None,
        ciudad: Optional[str] = None,
        **extra: Any,
    ) -> Respuesta:
        """Reporte completo en una llamada: RUNT, SOAT, tecnomecánica, prendas y embargos,
        multas del SIMIT, impuesto, avalúo FASECOLDA, siniestros, pico y placa y la licencia
        del propietario."""
        return self.call(
            "consulta-full",
            placa=placa,
            docType=doc_type,
            docNumber=doc_number,
            primerApellido=primer_apellido,
            ciudad=ciudad,
            **extra,
        )

    def vehiculo_basico(self, placa: str, doc_type: str, doc_number: str, **extra: Any) -> Respuesta:
        """Subconjunto liviano de la ficha: marca, línea, modelo, clase, servicio, estado."""
        return self.call("vehiculo-basico", placa=placa, docType=doc_type, docNumber=doc_number, **extra)

    def apto_traspaso(self, placa: str, doc_type: str, doc_number: str, **extra: Any) -> Respuesta:
        """¿Se puede traspasar? Devuelve `aptoTraspaso` y los bloqueos que lo impiden."""
        return self.call("apto-traspaso", placa=placa, docType=doc_type, docNumber=doc_number, **extra)

    def impuestos(self, placa: str, doc_type: str, doc_number: str, **extra: Any) -> Respuesta:
        """Impuesto vehicular por año y total pendiente."""
        return self.call("impuestos", placa=placa, docType=doc_type, docNumber=doc_number, **extra)

    def avaluo(self, placa: str, doc_type: str, doc_number: str, **extra: Any) -> Respuesta:
        """Avalúo FASECOLDA por placa: código, valor comercial y ficha técnica."""
        return self.call("avaluo", placa=placa, docType=doc_type, docNumber=doc_number, **extra)

    # ------------------------------------------------------- vehículo: solo placa

    def consulta_placa(self, placa: str, **extra: Any) -> Respuesta:
        """Ficha técnica, SOAT y tecnomecánica con la placa sola. No trae datos del propietario."""
        return self.call("consulta-placa", placa=placa, **extra)

    def multas(
        self,
        placa: str,
        doc_type: Optional[str] = None,
        doc_number: Optional[str] = None,
        **extra: Any,
    ) -> Respuesta:
        """Multas y comparendos del SIMIT de la placa. Con el documento del propietario suma
        también las multas de esa persona en otras placas."""
        return self.call("multas", placa=placa, docType=doc_type, docNumber=doc_number, **extra)

    def perdida_total(self, placa: str, **extra: Any) -> Respuesta:
        """Reclamaciones ante aseguradoras: pérdidas totales y siniestros indemnizados."""
        return self.call("perdida-total", placa=placa, **extra)

    def reporte_hurto(self, placa: str, **extra: Any) -> Respuesta:
        """Reporte de hurto del vehículo."""
        return self.call("reporte-hurto", placa=placa, **extra)

    def garantias_rgm(self, placa: str, **extra: Any) -> Respuesta:
        """Prendas y garantías mobiliarias inscritas sobre el vehículo."""
        return self.call("garantias-rgm", placa=placa, **extra)

    def avaluo_por_vin(self, vin: str, **extra: Any) -> Respuesta:
        """Avalúo FASECOLDA por VIN."""
        return self.call("avaluo-por-vin", vin=vin, **extra)

    def pico_y_placa(
        self,
        placa: Optional[str] = None,
        *,
        ciudad: Optional[str] = None,
        tipo_vehiculo: Optional[str] = None,
        **extra: Any,
    ) -> Respuesta:
        """Restricción de pico y placa hoy y mañana. Sin `ciudad` trae todas las monitoreadas."""
        return self.call("pico-y-placa", placa=placa, ciudad=ciudad, tipoVehiculo=tipo_vehiculo, **extra)

    # ------------------------------------------------------- persona y empresa

    def licencia(
        self,
        doc_type: str,
        doc_number: str,
        *,
        primer_apellido: Optional[str] = None,
        **extra: Any,
    ) -> Respuesta:
        """Licencias de conducción del documento. Con `primer_apellido` cuesta menos (ver docs)."""
        return self.call(
            "licencia", docType=doc_type, docNumber=doc_number, primerApellido=primer_apellido, **extra
        )

    def comparendos(self, doc_type: str, doc_number: str, **extra: Any) -> Respuesta:
        """Comparendos del SIMIT asociados a un documento."""
        return self.call("comparendos", docType=doc_type, docNumber=doc_number, **extra)

    def cedula(
        self,
        doc_type: str,
        doc_number: str,
        *,
        primer_nombre: Optional[str] = None,
        **extra: Any,
    ) -> Respuesta:
        """Nombre completo del titular de un documento colombiano."""
        return self.call(
            "cedula", docType=doc_type, docNumber=doc_number, primerNombre=primer_nombre, **extra
        )

    def rues(
        self,
        documento: Optional[str] = None,
        *,
        nombre: Optional[str] = None,
        **extra: Any,
    ) -> Respuesta:
        """Registro mercantil (RUES) por NIT/cédula o por nombre: estado de la matrícula,
        renovación, CIIU y representante legal. El NIT va sin dígito de verificación."""
        if not documento and not nombre:
            raise ValueError("rues() necesita `documento` (NIT o cédula) o `nombre`.")
        return self.call("rues", documento=documento, nombre=nombre, **extra)
