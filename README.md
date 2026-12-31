# placapi

Cliente oficial de **[PlacApi](https://placapi.com)** para Python.

Consulta el **RUNT** por placa, las multas del **SIMIT**, el **SOAT** y la **revisión
tecnomecánica**, el avalúo **FASECOLDA**, el impuesto vehicular, las prendas y el registro
mercantil (**RUES**) de Colombia desde tu backend, en JSON. Además, con la misma API key, cubre
Perú, Chile, México, Ecuador y Brasil.

Sin dependencias: solo la biblioteca estándar. Python 3.9 o superior.

[English below](#english)

## Instalación

```bash
pip install placapi
```

También se instala directo desde GitHub, útil para probar una rama antes de que salga a PyPI:

```bash
pip install git+https://github.com/placapi/placapi-python
```

## Primeros pasos

La API key (`pk_live_…`) se genera en <https://placapi.com/integracion>. El cliente la lee de la
variable `PLACAPI_API_KEY`, o se la pasas al crearlo:

```python
from placapi import PlacApi

placapi = PlacApi()                        # lee PLACAPI_API_KEY
# placapi = PlacApi(api_key="pk_live_…")

multas = placapi.multas("ABC123")
print(multas["data"]["totalMultas"], multas["data"]["totalDeuda"])
```

Cada método devuelve el JSON de la respuesta como `dict`, con los mismos nombres de campo de la
[documentación](https://placapi.com/docs).

### Placa sola o placa + documento

La mayoría de las consultas del RUNT piden la placa **y** el documento del propietario activo:
es el control de privacidad de la fuente oficial y la API lo respeta. Con la placa sola
funcionan las multas del SIMIT (`multas`), la ficha técnica con SOAT y tecnomecánica
(`consulta_placa`, sin datos del propietario), los siniestros (`perdida_total`), el reporte de
hurto (`reporte_hurto`) y las prendas (`garantias_rgm`).

## Casos de uso

### 1. Revisar un carro usado antes de recibirlo

Una compraventa o un concesionario que recibe un carro en retoma necesita saber, antes de
firmar, si arrastra multas, prendas, impuestos atrasados o una pérdida total. `consulta_full`
lo trae en una sola llamada, con la placa y el documento del propietario que lo vende:

```python
from placapi import PlacApi

placapi = PlacApi()
r = placapi.consulta_full("ABC123", "CC", "1020304050")


def bloque(nombre):
    """Cada fuente llega con su propio status; si una no respondió, su `data` viene vacía."""
    return (r.get(nombre) or {}).get("data") or {}


vehiculo, soat, rtm = bloque("vehicle"), bloque("soat"), bloque("rtm")
simit, antecedentes = bloque("simit"), bloque("antecedentes")
impuestos, fasecolda, siniestros = bloque("impuestos"), bloque("fasecolda"), bloque("siniestros")

print(vehiculo.get("marca"), vehiculo.get("linea"), vehiculo.get("modelo"))
print("SOAT vigente:", soat.get("vigente"), "| tecnomecánica vigente:", rtm.get("vigente"))
print("Multas SIMIT:", simit.get("totalMultas"), "por", simit.get("totalDeuda"))
print("Prendas:", len(antecedentes.get("prendas") or []),
      "| embargos:", len(antecedentes.get("embargos") or []))
print("Impuesto pendiente:", impuestos.get("totalPendiente"))
print("Pérdida total reportada:", siniestros.get("perdidaTotal"))
print("Valor FASECOLDA:", fasecolda.get("valorComercial"))
```

Si solo hace falta saber si el carro se puede traspasar, `apto_traspaso` responde
`aptoTraspaso` y la lista de `bloqueos`.

### 2. Vencimientos de SOAT y tecnomecánica de una flota

Un vehículo con el SOAT o la revisión vencidos es un vehículo inmovilizado. Para una flota a
nombre de la empresa, `consulta` con el NIT trae el histórico de SOAT y de tecnomecánica de cada
placa:

```python
from datetime import date, datetime

from placapi import PlacApi, PlacApiError

placapi = PlacApi()
NIT = "900123456"  # NIT de la empresa propietaria, sin dígito de verificación
FLOTA = ["ABC123", "DEF456", "GHI789"]


def ultimo_vencimiento(registros):
    fechas = []
    for registro in registros or []:
        try:
            fechas.append(datetime.strptime(registro["fechaVencimiento"], "%d/%m/%Y").date())
        except (KeyError, TypeError, ValueError):
            pass
    return max(fechas, default=None)


hoy = date.today()
for placa in FLOTA:
    try:
        data = placapi.consulta(placa, "NIT", NIT)["data"]
    except PlacApiError as e:
        print(placa, "→", e)
        continue
    for nombre, campo in (("SOAT", "soat"), ("Tecnomecánica", "tecnoMecanica")):
        vence = ultimo_vencimiento(data.get(campo))
        if vence is None:
            print(f"{placa}  {nombre}: sin registro")
        elif (vence - hoy).days <= 30:
            print(f"{placa}  {nombre}: vence el {vence:%d/%m/%Y} ({(vence - hoy).days} días)")
```

Para flotas grandes, las placas se pueden repartir en un `ThreadPoolExecutor` con pocas
conexiones a la vez (2 a 4). Si la key se pasa del límite por minuto, el cliente reintenta el
429 solo.

### 3. Verificar una empresa por NIT

Antes de darle crédito a un cliente o de contratar a un proveedor, `rues` confirma que la empresa
existe, que la matrícula está activa y renovada, y quién es el representante legal:

```python
from placapi import PlacApi

placapi = PlacApi()
r = placapi.rues("900123456")  # NIT sin dígito de verificación

for empresa in r["data"]["empresas"]:
    print(empresa["razonSocial"], "|", empresa["estadoMatricula"],
          "| renovó", empresa["ultimoAnoRenovado"],
          "| representante legal:", empresa["representanteLegal"])
```

Con el NIT y el documento del representante legal se encadenan los estados financieros, la
contratación con el Estado (SECOP II), los procesos judiciales y los antecedentes: están en la
[tabla de endpoints](#endpoints).

### 4. Consultar notificaciones rojas por nombre

Para probar la [API de notificaciones rojas de INTERPOL](https://placapi.com/api-interpol-colombia)
con una ficha ficticia, configura `PLACAPI_API_KEY` y usa el sandbox.

```python
from placapi import PlacApi

sandbox = PlacApi(base_url="https://sandbox.placapi.com/api")
respuesta = sandbox.call("notificaciones-internacionales", nombres="JUAN", apellidos="PEREZ GOMEZ")
print(respuesta["data"]["totalCoincidencias"])
```

Envía al menos uno de los dos campos. Una coincidencia por nombre requiere revisión humana.
En producción, cero coincidencias también cuenta como resultado. Consulta los
[casos de prueba y errores](https://placapi.com/docs/notificaciones-internacionales#datos-de-prueba).

## Errores y saldo

```python
from placapi import (
    AuthError,
    InsufficientCreditsError,
    NotFoundError,
    PlacApi,
    PlacApiError,
)

placapi = PlacApi()
try:
    r = placapi.consulta("ABC123", "CC", "1020304050")
except InsufficientCreditsError as e:
    # 402: no se cobró nada. `costo` son los créditos que pide la consulta; `saldo`, los que quedan.
    print(f"Faltan créditos: la consulta cuesta {e.costo} y quedan {e.saldo}. Recarga en {e.comprar}")
except NotFoundError as e:
    # 404: la fuente respondió y no hay registro. Reintentar da lo mismo.
    print("Sin resultado:", e.code)  # p. ej. propietario_no_coincide
except AuthError:
    print("Falta la API key o no es válida")
except PlacApiError as e:
    print(e.status, e.code, e.message)
```

| HTTP | Excepción | Qué pasó | ¿Reintentar? |
|---|---|---|---|
| 400 | `BadRequestError` | Placa o documento con formato inválido | No |
| 401 | `AuthError` | Falta la API key o no es válida | No |
| 402 | `InsufficientCreditsError` | Sin créditos (`no_credits`) o sin cupo en el tope de la key (`key_limit_reached`, con `tope` y `restante`). No cobra | No: recargar |
| 404 | `NotFoundError` | La fuente oficial no tiene ese registro | No |
| 429 | `RateLimitError` | Límite por minuto de la key | Sí, automático con `Retry-After` |
| 5xx | `ServerError` | El 502 `source_error` es la fuente oficial que no respondió. No cobra | Sí, automático |
| — | `PlacApiConnectionError` | Red caída o timeout | Sí, salvo el timeout |

El cliente reintenta solo los 429, los 5xx y los cortes de red hasta `max_retries` veces (2 por
defecto), respetando `Retry-After` y con espera exponencial de hasta 8 segundos. Todas las
excepciones heredan de `PlacApiError`.

## Cualquier endpoint con `call`

```python
placapi.call("decodificar-vin", vin="9GAJC6915FB040270")
placapi.call("accidentes-bogota", placa="ABC123")
placapi.call("consulta", placa="ABC123", docType="CC", docNumber="1020304050", refresh=True)
```

`call` usa los nombres de campo de la API tal cual (`docType`, `primerApellido`). Los métodos con
nombre aceptan esos mismos campos extra como argumentos de palabra clave:
`placapi.consulta("ABC123", "CC", "1020304050", refresh=True)`.

El catálogo y el costo de cada endpoint también vienen en el paquete:

```python
from placapi import ENDPOINTS

ENDPOINTS["consulta-full"].credits   # 4
ENDPOINTS["consulta"].required       # ('placa', 'docType', 'docNumber')
```

## Endpoints

<!-- endpoints:inicio -->

Generada desde el OpenAPI 1.0.0 de producción (92 endpoints). Créditos según `x-credits`.

### Colombia

#### Consulta solo con la placa

| Endpoint | Qué devuelve | Créditos | Campos obligatorios | En Python |
|---|---|---|---|---|
| `consulta-placa` | Ficha técnica, SOAT y tecnomecánica por placa | 10 | `placa` | `consulta_placa()` |

#### Reporte completo

| Endpoint | Qué devuelve | Créditos | Campos obligatorios | En Python |
|---|---|---|---|---|
| `consulta-full` | Consulta full (todo en uno) | 4 | `placa`, `docType`, `docNumber` | `consulta_full()` |

#### Vehículo (RUNT)

| Endpoint | Qué devuelve | Créditos | Campos obligatorios | En Python |
|---|---|---|---|---|
| `consulta` | Consulta vehicular (RUNT) | 1 | `placa`, `docType`, `docNumber` | `consulta()` |
| `decodificar-vin` | Decodificar VIN | 1 | `vin` | `call("decodificar-vin", …)` |
| `consulta-por-vin` | Consulta vehicular por VIN | 1 | `vin` | `call("consulta-por-vin", …)` |
| `apto-traspaso` | Apto para traspaso | 1 | `placa`, `docType`, `docNumber` | `apto_traspaso()` |
| `vehiculo-basico` | Vehículo básico (liviano) | 1 | `placa`, `docType`, `docNumber` | `vehiculo_basico()` |
| `perdida-total` | Pérdida total / siniestros | 2 | `placa` | `perdida_total()` |
| `accidentes-bogota` | Accidentes de tránsito en Bogotá | 1 | `placa` | `call("accidentes-bogota", …)` |
| `reporte-hurto` | Reporte de hurto del vehículo | 1 | `placa` | `reporte_hurto()` |

#### Multas y comparendos (SIMIT)

| Endpoint | Qué devuelve | Créditos | Campos obligatorios | En Python |
|---|---|---|---|---|
| `multas` | Multas SIMIT | 1 | `placa` | `multas()` |
| `comparendos` | Comparendos por cédula | 1 | `docType`, `docNumber` | `comparendos()` |
| `comparendo` | Detalle de comparendo | 1 | `docType`, `docNumber`, `numeroComparendo` | `call("comparendo", …)` |
| `acuerdos-pago` | Acuerdos de pago | 1 | `docType`, `docNumber` | `call("acuerdos-pago", …)` |
| `resoluciones` | Resoluciones de tránsito | 1 | `docType`, `docNumber` | `call("resoluciones", …)` |
| `estado-cuenta-transito` | Estado de cuenta de tránsito | 2 | `docType`, `docNumber` | `call("estado-cuenta-transito", …)` |
| `paz-salvo` | Paz y salvo de tránsito | 1 | `docType`, `docNumber` | `call("paz-salvo", …)` |

#### Licencias de conducción

| Endpoint | Qué devuelve | Créditos | Campos obligatorios | En Python |
|---|---|---|---|---|
| `suspension-licencia` | Suspensión de licencia | 1 | `docType`, `docNumber` | `call("suspension-licencia", …)` |
| `licencia` | Licencias de conducción | 1 | `docType`, `docNumber` | `licencia()` |

#### Avalúos (FASECOLDA y base gravable)

| Endpoint | Qué devuelve | Créditos | Campos obligatorios | En Python |
|---|---|---|---|---|
| `avaluo` | Avalúo FASECOLDA | 1 | `placa`, `docType`, `docNumber` | `avaluo()` |
| `avaluo-por-codigo` | Avalúo FASECOLDA por código | 1 | `codeFasecolda` | `call("avaluo-por-codigo", …)` |
| `avaluo-por-vin` | Avalúo FASECOLDA por VIN | 1 | `vin` | `avaluo_por_vin()` |
| `avaluo-base-gravable` | Avalúo base gravable (Ministerio de Transporte) | 1 | — | `call("avaluo-base-gravable", …)` |
| `catalogo` | Catálogo de marcas, modelos y versiones | 1 | — | `call("catalogo", …)` |

#### Impuestos y movilidad

| Endpoint | Qué devuelve | Créditos | Campos obligatorios | En Python |
|---|---|---|---|---|
| `impuestos` | Impuesto vehicular | 2 | `placa`, `docType`, `docNumber` | `impuestos()` |
| `derechos-transito-barranquilla` | Derechos de tránsito de Barranquilla | 1 | `placa` | `call("derechos-transito-barranquilla", …)` |
| `pico-y-placa` | Pico y placa | 1 | — | `pico_y_placa()` |

#### Antecedentes de personas

| Endpoint | Qué devuelve | Créditos | Campos obligatorios | En Python |
|---|---|---|---|---|
| `antecedentes-disciplinarios` | Antecedentes disciplinarios | 1 | `docType`, `docNumber` | `call("antecedentes-disciplinarios", …)` |
| `antecedentes-fiscales` | Antecedentes fiscales | 1 | `docType`, `docNumber` | `call("antecedentes-fiscales", …)` |
| `antecedentes-judiciales` | Antecedentes judiciales | 2 | `docType`, `docNumber` | `call("antecedentes-judiciales", …)` |
| `antecedentes-rnmc` | Medidas correctivas (RNMC) | 1 | `docNumber` | `call("antecedentes-rnmc", …)` |
| `listas-restrictivas` | Listas restrictivas (OFAC) | 1 | `nombre` | `call("listas-restrictivas", …)` |
| `listas-internacionales` | Listas internacionales (OFAC + ONU + FBI + DEA + Europol) | 2 | `nombre` | `call("listas-internacionales", …)` |
| `notificaciones-internacionales` | Notificaciones rojas (INTERPOL) | 1 | `nombres` o `apellidos` | `call("notificaciones-internacionales", …)` |
| `cedula` | Nombre por documento | 1 | `docType`, `docNumber` | `cedula()` |
| `sisben` | Clasificación social (Sisbén y RUI) | 1 | `docType`, `docNumber` | `call("sisben", …)` |
| `rui` | Registro Universal de Ingresos (RUI) | 1 | `docType`, `docNumber` | `call("rui", …)` |
| `puesto-votacion` | Puesto de votación | 1 | `docType`, `docNumber` | `call("puesto-votacion", …)` |
| `ruaf` | Afiliaciones a seguridad social | 2 | `docNumber`, `fechaExpedicion` | `call("ruaf", …)` |
| `eps` | Afiliación en salud (ADRES) | 1 | `docNumber` | `call("eps", …)` |
| `arl-sura` | Afiliación a ARL SURA (riesgos laborales) | 1 | `docNumber` | `call("arl-sura", …)` |
| `rethus` | Registro de talento humano en salud (RETHUS) | 1 | `docNumber` | `call("rethus", …)` |
| `situacion-militar` | Situación militar (libreta militar) | 1 | `docNumber` | `call("situacion-militar", …)` |
| `tarjeta-profesional-contador` | Tarjeta profesional de contador público | 1 | `docNumber` | `call("tarjeta-profesional-contador", …)` |
| `tarjeta-profesional-abogado` | Tarjeta profesional de abogado | 1 | `docNumber` | `call("tarjeta-profesional-abogado", …)` |
| `tarjeta-profesional-ingeniero` | Matrícula profesional de ingeniero | 1 | `docNumber` | `call("tarjeta-profesional-ingeniero", …)` |

#### Certificados en PDF

| Endpoint | Qué devuelve | Créditos | Campos obligatorios | En Python |
|---|---|---|---|---|
| `certificado-antecedentes` | Certificados de antecedentes en PDF | 8 | — | `call("certificado-antecedentes", …)` |
| `certificado-tecnomecanica` | Certificado de tecnomecánica en PDF | 2 | `placa`, `docType`, `docNumber` | `call("certificado-tecnomecanica", …)` |

#### Empresas y Estado

| Endpoint | Qué devuelve | Créditos | Campos obligatorios | En Python |
|---|---|---|---|---|
| `sarlaft` | Verificación SARLAFT | 7 | — | `call("sarlaft", …)` |
| `secop` | Contratación estatal (SECOP II) | 1 | — | `call("secop", …)` |
| `rama-judicial` | Procesos judiciales | 1 | — | `call("rama-judicial", …)` |
| `sigep` | Declaraciones de bienes y rentas | 1 | — | `call("sigep", …)` |
| `rues` | Registro mercantil | 1 | — | `rues()` |
| `invima` | Registros sanitarios (INVIMA) | 1 | — | `call("invima", …)` |
| `estados-financieros` | Estados financieros por NIT | 1 | `nit` | `call("estados-financieros", …)` |

#### Otros

| Endpoint | Qué devuelve | Créditos | Campos obligatorios | En Python |
|---|---|---|---|---|
| `garantias-rgm` | Prendas / garantías mobiliarias | 1 | `placa` | `garantias_rgm()` |
| `deudores-morosos` | Deudores morosos de Bogotá (distrital) | 1 | `tipoDocumento`, `documento` | `call("deudores-morosos", …)` |
| `rama-juzgado` | Procesos judiciales por juzgado/ponente | 1 | `ponente`, `claseProceso` | `call("rama-juzgado", …)` |
| `taxi-bogota/card` | Taxi de Bogotá por tarjeta de control | 1 | `tarjeta` | `call("taxi-bogota/card", …)` |
| `taxi-bogota/plate` | Taxi de Bogotá por placa | 1 | `placa` | `call("taxi-bogota/plate", …)` |
| `telefono` | Fecha de creación probable de una línea móvil | 1 | `numero` | `call("telefono", …)` |
| `correo` | Fecha de creación probable de un correo | 1 | `email` | `call("correo", …)` |
| `copnia-matricula` | Matrícula profesional de ingeniero (por matrícula) | 1 | `matricula` | `call("copnia-matricula", …)` |
| `sena-certificados` | Certificados de formación (SENA) | 1 | — | `call("sena-certificados", …)` |

### Además: Perú, Chile, México, Ecuador y Brasil

<details>
<summary>Ver los endpoints de los otros países</summary>

#### Perú

| Endpoint | Qué devuelve | Créditos | Campos obligatorios | En Python |
|---|---|---|---|---|
| `identidad-pe` | Identidad Perú (DNI/CE) | 1 | `documento` | `call("identidad-pe", …)` |
| `empresa-pe` | Empresa Perú (SUNARP) | 1 | — | `call("empresa-pe", …)` |
| `company-pe` | Empresa Perú por RUC (SUNAT) | 1 | `ruc` | `call("company-pe", …)` |
| `vehiculo-pe` | Vehículo Perú | 1 | `placa` | `call("vehiculo-pe", …)` |
| `revision-tecnica-pe` | Revisión técnica Perú | 1 | `placa` | `call("revision-tecnica-pe", …)` |
| `soat-pe` | SOAT Perú | 1 | `placa` | `call("soat-pe", …)` |
| `multas-pe` | Papeletas Perú | 1 | `placa` | `call("multas-pe", …)` |
| `licencia-pe` | Licencia Perú | 1 | `documento` | `call("licencia-pe", …)` |

#### Chile

| Endpoint | Qué devuelve | Créditos | Campos obligatorios | En Python |
|---|---|---|---|---|
| `contribuyente-cl` | Contribuyente Chile (RUT) | 1 | `documento` | `call("contribuyente-cl", …)` |
| `rnt-cl` | Registro Nacional de Transporte (Chile) | 1 | `placa` | `call("rnt-cl", …)` |
| `vehiculo-cl` | Consulta vehicular Chile | 1 | `placa` | `call("vehiculo-cl", …)` |
| `revision-tecnica-cl` | Revisión técnica Chile | 1 | `placa` | `call("revision-tecnica-cl", …)` |
| `soap-cl` | SOAP Chile | 1 | `placa`, `poliza` | `call("soap-cl", …)` |
| `multas-cl` | Multas Chile | 1 | `placa` | `call("multas-cl", …)` |
| `encargo-robo-cl` | Encargo por robo Chile | 1 | — | `call("encargo-robo-cl", …)` |
| `recall-cl` | Recalls Chile | 1 | — | `call("recall-cl", …)` |
| `tasacion-cl` | Tasación y permiso de circulación Chile | 1 | — | `call("tasacion-cl", …)` |

#### México

| Endpoint | Qué devuelve | Créditos | Campos obligatorios | En Python |
|---|---|---|---|---|
| `identidad-mx` | Identidad México (CURP) | 2 | `documento` | `call("identidad-mx", …)` |
| `cedula-profesional-mx` | Cédula profesional México (SEP) | 1 | `documento` | `call("cedula-profesional-mx", …)` |
| `ine-mx` | Validación INE México (Finanzas CDMX) | 1 | `documento` | `call("ine-mx", …)` |
| `vehiculo-mx` | Vehículo México | 1 | `placa` | `call("vehiculo-mx", …)` |
| `multas-mx` | Multas México (CDMX) | 1 | `placa` | `call("multas-mx", …)` |
| `verificacion-mx` | Verificación México (CDMX) | 1 | `placa` | `call("verificacion-mx", …)` |
| `licencia-mx` | Licencia México (CDMX, GRO, MIC, PUE y BCN) | 1 | `curp` | `call("licencia-mx", …)` |
| `soat-mx` | Reporte de robo México (VIN) | 1 | `vin` | `call("soat-mx", …)` |

#### Ecuador

| Endpoint | Qué devuelve | Créditos | Campos obligatorios | En Python |
|---|---|---|---|---|
| `vehiculo-ec` | Consulta vehicular Ecuador | 1 | `placa` | `call("vehiculo-ec", …)` |
| `multas-ec` | Multas Ecuador | 1 | — | `call("multas-ec", …)` |

#### Brasil

| Endpoint | Qué devuelve | Créditos | Campos obligatorios | En Python |
|---|---|---|---|---|
| `identidad-br` | Identidad Brasil (CPF) | 1 | `documento` | `call("identidad-br", …)` |

</details>

<!-- endpoints:fin -->

El costo es el `x-credits` de cada endpoint y se cobra cuando la consulta devuelve datos; algunos
varían según los campos (por ejemplo, `licencia` cuesta 2 sin `primerApellido`). La referencia
completa, con todos los campos y las respuestas, está en <https://placapi.com/docs>.

## Opciones

```python
PlacApi(
    api_key="pk_live_…",                  # o la variable PLACAPI_API_KEY
    timeout=120,                          # segundos; las fuentes oficiales son lentas
    max_retries=2,                        # reintentos ante 429, 5xx y cortes de red
    base_url="https://placapi.com/api",   # o la variable PLACAPI_BASE_URL
)
```

Para probar sin gastar créditos, usa `base_url="https://sandbox.placapi.com/api"` con tu misma API key: responde solo los
[datos de prueba](https://placapi.com/docs/sandbox), uno por cada respuesta posible, y nunca cobra.

## Créditos

Cada consulta cuesta los créditos de su endpoint (columna «Créditos» de la tabla: 1 la mayoría,
4 la `consulta_full`, o 3 si tu cuenta es anterior al 24 de diciembre de 2026) y se cobra cuando devuelve datos. Un 502 de la fuente no consume créditos.
Los créditos se compran por adelantado, no vencen y no hay mensualidad:
<https://placapi.com/comprar>.

## Enlaces

- Sitio: <https://placapi.com>
- Documentación: <https://placapi.com/docs>
- Especificación OpenAPI: <https://placapi.com/openapi.json> (copia versionada en
  [`openapi/openapi.json`](https://github.com/placapi/placapi-python/blob/main/openapi/openapi.json))
- API key: <https://placapi.com/integracion>
- Cliente para Node.js y TypeScript: [placapi/placapi-node](https://github.com/placapi/placapi-node)
- OpenAPI y colección de Postman: [placapi/placapi-openapi](https://github.com/placapi/placapi-openapi)
- Guía de las fuentes oficiales: [placapi/runt-simit-colombia](https://github.com/placapi/runt-simit-colombia)

PlacApi no es una entidad oficial del Gobierno colombiano.

## Desarrollo

```bash
python -m unittest discover -s tests -v
python scripts/generar.py --actualizar   # baja el OpenAPI vigente y regenera el catálogo y la tabla
python scripts/generar.py --check        # lo que corre CI: falla si lo generado está desactualizado
```

## English

For public INTERPOL Red Notices, use `call("notificaciones-internacionales", nombres="JUAN", apellidos="PEREZ GOMEZ")` on a sandbox client.
The [English guide](https://github.com/placapi/placapi-openapi/blob/main/interpol-red-notices.md) covers input fields, name collisions and error handling.

Official Python client for [PlacApi](https://placapi.com), a REST API over Colombian vehicle,
person and business records: the **RUNT** vehicle registry, **SIMIT** traffic fines, **SOAT**
mandatory insurance, technical inspection (RTM), **FASECOLDA** valuation, vehicle tax, liens and
the **RUES** business registry. The same API key also covers Peru, Chile, Mexico, Ecuador and
Brazil.

```bash
pip install placapi
```

```python
from placapi import PlacApi, InsufficientCreditsError

placapi = PlacApi()  # reads PLACAPI_API_KEY; get a key at https://placapi.com/integracion

fines = placapi.multas("ABC123")                          # SIMIT fines, plate only
record = placapi.consulta("ABC123", "CC", "1020304050")   # RUNT record: plate + owner ID
company = placapi.rues("900123456")                       # business registry by NIT

try:
    placapi.consulta_full("ABC123", "CC", "1020304050")
except InsufficientCreditsError as e:
    print(f"Needs {e.costo} credits, balance {e.saldo}. Top up at {e.comprar}")
```

- Zero dependencies (standard library only), Python 3.9+, typed.
- Every call returns the JSON response as a `dict`, with the field names used in the
  [docs](https://placapi.com/docs). `call(endpoint, **fields)` reaches any of the endpoints.
- Typed exceptions: `AuthError` (401), `InsufficientCreditsError` (402, with `costo`, `saldo`
  and `comprar`), `NotFoundError` (404), `RateLimitError` (429), `ServerError` (5xx). 429 and 5xx
  are retried automatically, honoring `Retry-After`.
- Most RUNT lookups require the plate **and** the current owner's ID number; a plate alone
  never returns owner data.
- Prepaid credits per query, priced per endpoint (see the «Créditos» column above). Credits do
  not expire.

PlacApi is not a government entity.

## Licencia

MIT. El servicio que consume tiene sus propios [términos](https://placapi.com/terminos).
