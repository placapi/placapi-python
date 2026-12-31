"""Genera lo que sale del OpenAPI: `src/placapi/_endpoints.py` y la tabla de endpoints del README.

El OpenAPI de producción (https://placapi.com/openapi.json) es la fuente única. Este repo guarda
una copia versionada en `openapi/openapi.json`; nada de lo generado se edita a mano.

    python scripts/generar.py              # regenera desde openapi/openapi.json
    python scripts/generar.py --actualizar # baja primero el OpenAPI vigente de placapi.com
    python scripts/generar.py --check      # falla si lo generado no está al día (para CI)
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.request
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
OPENAPI = RAIZ / "openapi" / "openapi.json"
ENDPOINTS_PY = RAIZ / "src" / "placapi" / "_endpoints.py"
README = RAIZ / "README.md"
URL_OPENAPI = "https://placapi.com/openapi.json"

INICIO = "<!-- endpoints:inicio -->"
FIN = "<!-- endpoints:fin -->"

# Sufijo del operationId -> país. Lo que no lleva sufijo es de Colombia.
PAISES = {"pe": "Perú", "cl": "Chile", "mx": "México", "ec": "Ecuador", "br": "Brasil"}
ORDEN_PAISES = ["Perú", "Chile", "México", "Ecuador", "Brasil"]

# Endpoints con método propio en `PlacApi` (operationId -> nombre del método).
# Si se agrega uno en `_client.py`, se agrega aquí y el test lo vigila.
METODOS = {
    "consulta": "consulta",
    "consulta-full": "consulta_full",
    "consulta-placa": "consulta_placa",
    "vehiculo-basico": "vehiculo_basico",
    "apto-traspaso": "apto_traspaso",
    "multas": "multas",
    "comparendos": "comparendos",
    "licencia": "licencia",
    "impuestos": "impuestos",
    "avaluo": "avaluo",
    "avaluo-por-vin": "avaluo_por_vin",
    "perdida-total": "perdida_total",
    "reporte-hurto": "reporte_hurto",
    "garantias-rgm": "garantias_rgm",
    "pico-y-placa": "pico_y_placa",
    "rues": "rues",
    "cedula": "cedula",
}


def pais(operation_id: str) -> str:
    return PAISES.get(operation_id.rsplit("-", 1)[-1], "Colombia")


def leer_operaciones(spec: dict) -> list[dict]:
    ops = []
    for ruta, metodos in spec["paths"].items():
        for metodo, op in metodos.items():
            if metodo.lower() != "post":
                continue
            esquema = (
                op.get("requestBody", {})
                .get("content", {})
                .get("application/json", {})
                .get("schema", {})
            )
            tags = op.get("tags") or []
            ops.append(
                {
                    "id": op["operationId"],
                    "path": ruta,
                    "summary": (op.get("summary") or "").strip(),
                    "tag": tags[0] if tags else "",
                    "credits": int(op.get("x-credits", 1)),
                    "required": tuple(esquema.get("required") or ()),
                    "any_of": [r["required"][0] for r in esquema.get("anyOf", []) if len(r.get("required", [])) == 1],
                }
            )
    return ops


def generar_endpoints_py(spec: dict, ops: list[dict]) -> str:
    lineas = [
        '"""Catálogo de endpoints de PlacApi.',
        "",
        "Generado por `scripts/generar.py` desde `openapi/openapi.json`. No editar a mano.",
        '"""',
        "",
        "from __future__ import annotations",
        "",
        "from typing import Dict, NamedTuple, Tuple",
        "",
        f"OPENAPI_VERSION = {spec['info'].get('version', '')!r}",
        "",
        "",
        "class Endpoint(NamedTuple):",
        '    """Una operación de la API: ruta, resumen, grupo, créditos (`x-credits`) y campos obligatorios."""',
        "",
        "    path: str",
        "    summary: str",
        "    tag: str",
        "    credits: int",
        "    required: Tuple[str, ...]",
        "",
        "",
        "ENDPOINTS: Dict[str, Endpoint] = {",
    ]
    for op in ops:
        lineas.append(f"    {op['id']!r}: Endpoint(")
        lineas.append(f"        {op['path']!r},")
        lineas.append(f"        {op['summary']!r},")
        lineas.append(f"        {op['tag']!r},")
        lineas.append(f"        {op['credits']!r},")
        lineas.append(f"        {op['required']!r},")
        lineas.append("    ),")
    lineas.append("}")
    lineas.append("")
    return "\n".join(lineas)


def _celda(texto: str) -> str:
    return texto.replace("|", "\\|")


def _fila(op: dict) -> str:
    metodo = METODOS.get(op["id"])
    ruta = op["path"].lstrip("/")
    python = f"`{metodo}()`" if metodo else f'`call("{ruta}", …)`'
    grupos = [f"`{c}`" for c in op["required"]]
    if op["any_of"]:
        grupos.append(" o ".join(f"`{c}`" for c in op["any_of"]))
    campos = ", ".join(grupos) or "—"
    return f"| `{ruta}` | {_celda(op['summary'])} | {op['credits']} | {campos} | {python} |"


CABECERA = [
    "| Endpoint | Qué devuelve | Créditos | Campos obligatorios | En Python |",
    "|---|---|---|---|---|",
]


def generar_tabla(spec: dict, ops: list[dict]) -> str:
    orden_tags = [t["name"] for t in spec.get("tags", [])]
    colombia: dict[str, list[dict]] = {}
    otros: dict[str, list[dict]] = {}
    for op in ops:
        p = pais(op["id"])
        if p == "Colombia":
            colombia.setdefault(op["tag"] or "Otros", []).append(op)
        else:
            otros.setdefault(p, []).append(op)

    def clave_tag(tag: str) -> int:
        return orden_tags.index(tag) if tag in orden_tags else len(orden_tags)

    salida = [
        INICIO,
        "",
        f"Generada desde el OpenAPI {spec['info'].get('version', '')} de producción "
        f"({sum(1 for _ in ops)} endpoints). Créditos según `x-credits`.",
        "",
        "### Colombia",
    ]
    for tag in sorted(colombia, key=clave_tag):
        salida += ["", f"#### {tag}", "", *CABECERA, *(_fila(op) for op in colombia[tag])]

    resto = [p for p in ORDEN_PAISES if p in otros]
    salida += [
        "",
        "### Además: " + ", ".join(resto[:-1]) + (" y " + resto[-1] if len(resto) > 1 else resto[0]),
        "",
        "<details>",
        "<summary>Ver los endpoints de los otros países</summary>",
    ]
    for p in resto:
        salida += ["", f"#### {p}", "", *CABECERA, *(_fila(op) for op in otros[p])]
    salida += ["", "</details>", "", FIN]
    return "\n".join(salida)


def reemplazar_tabla(readme: str, tabla: str) -> str:
    patron = re.compile(re.escape(INICIO) + r".*?" + re.escape(FIN), re.S)
    if not patron.search(readme):
        raise SystemExit(f"README.md no tiene los marcadores {INICIO} … {FIN}")
    return patron.sub(lambda _: tabla, readme)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--actualizar", action="store_true", help="baja el OpenAPI vigente antes de generar")
    parser.add_argument("--check", action="store_true", help="no escribe; falla si algo está desactualizado")
    args = parser.parse_args()

    if args.actualizar:
        with urllib.request.urlopen(URL_OPENAPI, timeout=60) as resp:
            crudo = resp.read()
        json.loads(crudo)  # que sea JSON válido antes de pisar la copia
        OPENAPI.write_bytes(crudo)
        print(f"OpenAPI actualizado desde {URL_OPENAPI}")

    spec = json.loads(OPENAPI.read_text(encoding="utf-8"))
    ops = leer_operaciones(spec)

    faltan = sorted(set(METODOS) - {op["id"] for op in ops})
    if faltan:
        print(f"Estos métodos apuntan a endpoints que ya no están en el OpenAPI: {faltan}", file=sys.stderr)
        return 1

    nuevo_py = generar_endpoints_py(spec, ops)
    nuevo_readme = reemplazar_tabla(README.read_text(encoding="utf-8"), generar_tabla(spec, ops))

    cambios = []
    if not ENDPOINTS_PY.exists() or ENDPOINTS_PY.read_text(encoding="utf-8") != nuevo_py:
        cambios.append(ENDPOINTS_PY)
    if README.read_text(encoding="utf-8") != nuevo_readme:
        cambios.append(README)

    if args.check:
        if cambios:
            nombres = ", ".join(str(c.relative_to(RAIZ)) for c in cambios)
            print(f"Desactualizado: {nombres}. Corre `python scripts/generar.py`.", file=sys.stderr)
            return 1
        print(f"Al día: {len(ops)} endpoints.")
        return 0

    ENDPOINTS_PY.write_text(nuevo_py, encoding="utf-8")
    README.write_text(nuevo_readme, encoding="utf-8")
    print(f"Generado: {len(ops)} endpoints ({', '.join(str(c.relative_to(RAIZ)) for c in cambios) or 'sin cambios'}).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
