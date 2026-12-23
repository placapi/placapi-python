"""Tests sin red: `urllib.request.urlopen` va simulado."""

from __future__ import annotations

import email.message
import io
import json
import os
import socket
import subprocess
import sys
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

import placapi
from placapi import (
    ENDPOINTS,
    AuthError,
    BadRequestError,
    InsufficientCreditsError,
    NotFoundError,
    PlacApi,
    PlacApiConnectionError,
    PlacApiError,
    RateLimitError,
    ServerError,
)

RAIZ = Path(__file__).resolve().parent.parent
URLOPEN = "placapi._client.urllib.request.urlopen"


class RespuestaFalsa:
    def __init__(self, cuerpo: dict) -> None:
        self._crudo = json.dumps(cuerpo).encode("utf-8")

    def read(self) -> bytes:
        return self._crudo

    def __enter__(self) -> "RespuestaFalsa":
        return self

    def __exit__(self, *exc: object) -> None:
        return None


def ok(cuerpo: dict) -> RespuestaFalsa:
    return RespuestaFalsa(cuerpo)


def http_error(status: int, cuerpo: dict, retry_after: str | None = None) -> urllib.error.HTTPError:
    cabeceras = email.message.Message()
    if retry_after is not None:
        cabeceras["Retry-After"] = retry_after
    return urllib.error.HTTPError(
        "https://placapi.com/api/x", status, "error", cabeceras, io.BytesIO(json.dumps(cuerpo).encode())
    )


def cliente(**kwargs) -> PlacApi:
    c = PlacApi(api_key="pk_test_123", **kwargs)
    c._sleep = mock.Mock()  # sin esperas reales en los reintentos
    return c


class ArmaLaPeticion(unittest.TestCase):
    def test_url_header_json_y_timeout(self) -> None:
        with mock.patch(URLOPEN, return_value=ok({"data": {}})) as urlopen:
            respuesta = cliente().consulta("ABC123", "CC", "1020304050")

        self.assertEqual(respuesta, {"data": {}})
        peticion = urlopen.call_args.args[0]
        self.assertEqual(peticion.full_url, "https://placapi.com/api/consulta")
        self.assertEqual(peticion.get_method(), "POST")
        self.assertEqual(peticion.get_header("X-api-key"), "pk_test_123")
        self.assertEqual(peticion.get_header("Content-type"), "application/json")
        self.assertEqual(peticion.get_header("Accept"), "application/json")
        self.assertTrue(peticion.get_header("User-agent").startswith("placapi-python/"))
        self.assertEqual(
            json.loads(peticion.data), {"placa": "ABC123", "docType": "CC", "docNumber": "1020304050"}
        )
        self.assertEqual(urlopen.call_args.kwargs["timeout"], 120.0)

    def test_metodo_con_nombre_pasa_a_camel_case_y_omite_none(self) -> None:
        with mock.patch(URLOPEN, return_value=ok({})) as urlopen:
            cliente().consulta_full("ABC123", "CC", "1020304050", primer_apellido="PÉREZ", refresh=True)
        peticion = urlopen.call_args.args[0]
        self.assertEqual(peticion.full_url, "https://placapi.com/api/consulta-full")
        self.assertEqual(
            json.loads(peticion.data.decode("utf-8")),
            {
                "placa": "ABC123",
                "docType": "CC",
                "docNumber": "1020304050",
                "primerApellido": "PÉREZ",
                "refresh": True,
            },
        )

    def test_multas_solo_con_placa(self) -> None:
        with mock.patch(URLOPEN, return_value=ok({})) as urlopen:
            cliente().multas("ABC123")
        self.assertEqual(json.loads(urlopen.call_args.args[0].data), {"placa": "ABC123"})

    def test_call_generico_acepta_ruta_con_api_y_operation_id(self) -> None:
        with mock.patch(URLOPEN, return_value=ok({})) as urlopen:
            c = cliente()
            c.call("/api/decodificar-vin", vin="X")
            self.assertEqual(urlopen.call_args.args[0].full_url, "https://placapi.com/api/decodificar-vin")
            c.call("taxi-bogota-card", tarjeta="1")
            self.assertEqual(urlopen.call_args.args[0].full_url, "https://placapi.com/api/taxi-bogota/card")
            c.call("endpoint-nuevo", campo=1)
            self.assertEqual(urlopen.call_args.args[0].full_url, "https://placapi.com/api/endpoint-nuevo")

    def test_rues_exige_documento_o_nombre(self) -> None:
        with self.assertRaises(ValueError):
            cliente().rues()


class ApiKeyYConfiguracion(unittest.TestCase):
    def test_lee_la_api_key_y_la_base_url_del_entorno(self) -> None:
        entorno = {"PLACAPI_API_KEY": "pk_env", "PLACAPI_BASE_URL": "http://localhost:3000/api/"}
        with mock.patch.dict(os.environ, entorno), mock.patch(URLOPEN, return_value=ok({})) as urlopen:
            PlacApi().multas("ABC123")
        peticion = urlopen.call_args.args[0]
        self.assertEqual(peticion.get_header("X-api-key"), "pk_env")
        self.assertEqual(peticion.full_url, "http://localhost:3000/api/multas")

    def test_sin_api_key_falla_antes_de_llamar(self) -> None:
        with mock.patch.dict(os.environ, {}, clear=True), mock.patch(URLOPEN) as urlopen:
            with self.assertRaises(AuthError):
                PlacApi()
        urlopen.assert_not_called()

    def test_repr_no_muestra_la_key(self) -> None:
        self.assertNotIn("pk_test_123", repr(cliente()))


class MapeaErrores(unittest.TestCase):
    def test_401_auth_error_sin_reintento(self) -> None:
        cuerpo = {"error": "API key inválida o revocada.", "code": "unauthorized"}
        with mock.patch(URLOPEN, side_effect=http_error(401, cuerpo)) as urlopen:
            with self.assertRaises(AuthError) as ctx:
                cliente().multas("ABC123")
        self.assertEqual(urlopen.call_count, 1)
        self.assertEqual(ctx.exception.status, 401)
        self.assertEqual(ctx.exception.code, "unauthorized")
        self.assertEqual(ctx.exception.message, "API key inválida o revocada.")
        self.assertFalse(ctx.exception.retriable)

    def test_402_conserva_costo_saldo_y_comprar(self) -> None:
        cuerpo = {
            "error": "Sin créditos suficientes: esta consulta cuesta 3 y tienes 1.",
            "code": "no_credits",
            "costo": 3,
            "saldo": 1,
            "comprar": "https://placapi.com/comprar?reason=no_credits",
        }
        with mock.patch(URLOPEN, side_effect=http_error(402, cuerpo)) as urlopen:
            with self.assertRaises(InsufficientCreditsError) as ctx:
                cliente().consulta_full("ABC123", "CC", "1020304050")
        e = ctx.exception
        self.assertEqual(urlopen.call_count, 1)
        self.assertEqual((e.status, e.code, e.costo, e.saldo), (402, "no_credits", 3, 1))
        self.assertEqual(e.comprar, "https://placapi.com/comprar?reason=no_credits")
        self.assertIsInstance(e, PlacApiError)

    def test_402_tope_de_la_key(self) -> None:
        cuerpo = {"error": "Sin tope.", "code": "key_limit_reached", "costo": 1, "tope": 100, "restante": 0}
        with mock.patch(URLOPEN, side_effect=http_error(402, cuerpo)):
            with self.assertRaises(InsufficientCreditsError) as ctx:
                cliente().multas("ABC123")
        self.assertEqual((ctx.exception.code, ctx.exception.tope, ctx.exception.restante), ("key_limit_reached", 100, 0))

    def test_400_y_404_no_se_reintentan(self) -> None:
        for status, clase in ((400, BadRequestError), (404, NotFoundError)):
            with self.subTest(status=status):
                cuerpo = {"error": "x", "code": "propietario_no_coincide", "charged": False}
                with mock.patch(URLOPEN, side_effect=http_error(status, cuerpo)) as urlopen:
                    with self.assertRaises(clase):
                        cliente().consulta("ABC123", "CC", "1")
                self.assertEqual(urlopen.call_count, 1)

    def test_404_trae_charged(self) -> None:
        with mock.patch(URLOPEN, side_effect=http_error(404, {"code": "vehiculo_no_registrado", "charged": False})):
            with self.assertRaises(NotFoundError) as ctx:
                cliente().consulta_placa("ABC123")
        self.assertIs(ctx.exception.charged, False)
        self.assertEqual(ctx.exception.code, "vehiculo_no_registrado")

    def test_502_reintenta_y_luego_falla(self) -> None:
        errores = [http_error(502, {"error": "La fuente no respondió", "code": "source_error"}) for _ in range(3)]
        c = cliente()
        with mock.patch(URLOPEN, side_effect=errores) as urlopen:
            with self.assertRaises(ServerError) as ctx:
                c.multas("ABC123")
        self.assertEqual(urlopen.call_count, 3)  # 1 + max_retries
        self.assertEqual([llamada.args[0] for llamada in c._sleep.call_args_list], [1.0, 2.0])
        self.assertEqual(ctx.exception.code, "source_error")
        self.assertTrue(ctx.exception.retriable)

    def test_502_y_luego_200(self) -> None:
        with mock.patch(URLOPEN, side_effect=[http_error(502, {"code": "source_error"}), ok({"data": 1})]):
            self.assertEqual(cliente().multas("ABC123"), {"data": 1})

    def test_429_respeta_retry_after(self) -> None:
        c = cliente()
        with mock.patch(
            URLOPEN, side_effect=[http_error(429, {"code": "rate_limited"}, retry_after="3"), ok({"ok": True})]
        ):
            self.assertEqual(c.multas("ABC123"), {"ok": True})
        c._sleep.assert_called_once_with(3.0)

    def test_429_agota_reintentos(self) -> None:
        with mock.patch(URLOPEN, side_effect=[http_error(429, {"code": "rate_limited"}, "1")] * 2):
            with self.assertRaises(RateLimitError) as ctx:
                cliente(max_retries=1).multas("ABC123")
        self.assertEqual(ctx.exception.retry_after, 1.0)

    def test_500_con_cuerpo_no_json(self) -> None:
        error = urllib.error.HTTPError("u", 500, "x", email.message.Message(), io.BytesIO(b"<html>"))
        with mock.patch(URLOPEN, side_effect=[error]):
            with self.assertRaises(ServerError) as ctx:
                cliente(max_retries=0).multas("ABC123")
        self.assertEqual(ctx.exception.body, "<html>")
        self.assertEqual(ctx.exception.message, "PlacApi respondió 500")

    def test_timeout_no_se_reintenta(self) -> None:
        with mock.patch(URLOPEN, side_effect=socket.timeout("timed out")) as urlopen:
            with self.assertRaises(PlacApiConnectionError) as ctx:
                cliente().consulta_full("ABC123", "CC", "1")
        self.assertTrue(ctx.exception.timeout)
        self.assertEqual(urlopen.call_count, 1)

    def test_corte_de_red_se_reintenta(self) -> None:
        corte = urllib.error.URLError(ConnectionResetError("reset"))
        with mock.patch(URLOPEN, side_effect=[corte, ok({"data": 2})]) as urlopen:
            self.assertEqual(cliente().multas("ABC123"), {"data": 2})
        self.assertEqual(urlopen.call_count, 2)


TIENE_FUENTES = (RAIZ / "openapi" / "openapi.json").exists() and (RAIZ / "scripts" / "generar.py").exists()


class Catalogo(unittest.TestCase):
    def test_catalogo_generado_del_openapi(self) -> None:
        self.assertGreaterEqual(len(ENDPOINTS), 80)
        self.assertEqual(ENDPOINTS["consulta-full"].path, "/consulta-full")
        self.assertEqual(ENDPOINTS["consulta-full"].credits, 4)
        self.assertEqual(ENDPOINTS["sarlaft"].credits, 7)
        self.assertEqual(ENDPOINTS["consulta"].required, ("placa", "docType", "docNumber"))
        self.assertEqual(ENDPOINTS["consulta-placa"].required, ("placa",))

    @unittest.skipUnless(TIENE_FUENTES, "sin openapi/ ni scripts/ (sdist)")
    def test_cada_metodo_con_nombre_apunta_a_un_endpoint_que_existe(self) -> None:
        sys.path.insert(0, str(RAIZ / "scripts"))
        try:
            import generar  # type: ignore[import-not-found]
        finally:
            sys.path.pop(0)
        for endpoint, metodo in generar.METODOS.items():
            with self.subTest(endpoint=endpoint):
                self.assertIn(endpoint, ENDPOINTS)
                self.assertTrue(callable(getattr(PlacApi, metodo, None)), metodo)

    @unittest.skipUnless(TIENE_FUENTES, "sin openapi/ ni scripts/ (sdist)")
    def test_lo_generado_esta_al_dia(self) -> None:
        r = subprocess.run(
            [sys.executable, str(RAIZ / "scripts" / "generar.py"), "--check"],
            capture_output=True,
            text=True,
        )
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_version(self) -> None:
        self.assertRegex(placapi.__version__, r"^\d+\.\d+\.\d+")


if __name__ == "__main__":
    unittest.main()
