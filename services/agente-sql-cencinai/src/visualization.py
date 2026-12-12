"""Dynamic visualizations of the Asistente de datos (Paso 8.2).

Deterministic selection: the existing interpretation and shape intent + the structure of the
EXECUTED, authorized result (outer SELECT of the validated tree, the display table already sent to
the interface) + explicit rules below. No model call, no generated plotting code. The model never
decides whether a chart is valid.

The specification references the columns of table.display by header and the rows by index; it never
copies values. React draws it with ECharts; Node validates every reference against the same table.

Rules (in order; the first that applies decides):
  R1  status other than exito, no table, 0 rows            -> no chart (EMPTY)
  R2  1 row x 1 column                                       -> no chart (SCALAR): the value is shown as a figure
  R3  sensitive data (C4) in the query, or a displayed column that is personal -> no chart (PERSONAL_DATA);
      a personal column used only inside an aggregated subquery (ages, distinct persons) does not block it
  R4  no aggregate in the outer SELECT (individual rows)     -> no chart (INDIVIDUAL_ROWS)
  R5  truncated result                                       -> no chart (TRUNCATED): never presented as a whole
  R6  measures = numeric aggregate columns; numbers only (no reconstruction from text) -> else NO_NUMERIC_MEASURE
  R7  measures of different aggregate families (count vs avg vs sum) on one axis -> INCOMPATIBLE_UNITS
  R8  structure:
        (two category columns that correspond one to one, an identifier and its name, are one dimension)
        1 category + 1 measure      temporal -> line | ranking (TOP/ORDER BY) -> horizontal bars, SQL order
                                    ordinal numeric category -> columns | nominal -> horizontal bars, by value
        1 category + 2..4 measures  grouped bars (temporal -> line)
        2 categories + 1 measure    pivot (each cell = exactly one row): grouped bars, stacked columns for row counts,
                                    temporal axis -> lines
        1 row + 2..6 count measures columns whose categories are the measure names
        otherwise                   TOO_MANY_DIMENSIONS
  R9  limits: bars/columns 20 categories (60 for horizontal bars when the chart is requested, with scroll),
      donut 6, series 4, line points 120                     -> else TOO_MANY_CATEGORIES / TOO_MANY_SERIES / TOO_MANY_POINTS
  R10 donut only for a whole, mutually exclusive composition: COUNT(*) or SUM grouped by one column, non-negative,
      no TOP, not truncated, <= 6 parts. Never for COUNT(DISTINCT) (overlap cannot be excluded), averages or rankings.
  R11 an explicit request ("en un gráfico de anillos", "como tabla") selects among the compatible types; an
      incompatible request is answered with the compatible default and a short reason.
"""
import os
import re
import unicodedata

VERSION = "8.2-1"
TYPES = ("bar_h", "bar_v", "line", "donut", "grouped_h", "grouped_v", "stacked_v")


def _limit(name, default):
    try:
        value = int(os.environ.get(name, default))
    except ValueError:
        value = default
    return max(1, value)


LIMITS = {"bars": _limit("SIA_GRAFICO_MAX_CATEGORIAS", 20), "bars_requested": _limit("SIA_GRAFICO_MAX_CATEGORIAS_SOLICITADO", 60),
          "donut": _limit("SIA_GRAFICO_MAX_ANILLOS", 6), "series": _limit("SIA_GRAFICO_MAX_SERIES", 4),
          "points": _limit("SIA_GRAFICO_MAX_PUNTOS", 120)}
UNITS = {"persona": "personas", "expediente": "casos", "referencia": "referencias", "atencion": "atenciones",
         "familia": "familias"}
NULL_LABEL = "Sin valor registrado"
MONTHS = ("enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "setiembre", "octubre", "noviembre",
          "diciembre")
GENERIC_MEASURES = {"cantidad", "total", "conteo", "numero", "número", "n"}
MESSAGES = {
    "EMPTY": "No hay datos que graficar: la consulta no devolvió filas.",
    "SCALAR": "El resultado es un único valor; se muestra como cifra, sin gráfico.",
    "PERSONAL_DATA": "El resultado contiene datos personales; se muestra solo como tabla.",
    "INDIVIDUAL_ROWS": "El resultado es un listado de registros, no una cifra agregada; se muestra como tabla.",
    "TRUNCATED": "El resultado está truncado; un gráfico no representaría el total. Se muestra la tabla.",
    "NO_NUMERIC_MEASURE": "No hay una medida numérica agregada que se pueda graficar; se muestra la tabla.",
    "INCOMPATIBLE_UNITS": "Las columnas numéricas miden cosas distintas y no pueden compartir un eje; se muestra la tabla.",
    "TOO_MANY_DIMENSIONS": "El resultado tiene demasiadas dimensiones para un gráfico legible; se muestra la tabla.",
    "TOO_MANY_CATEGORIES": "Hay {n} categorías; un gráfico no sería legible (máximo {max}). Se muestra la tabla.",
    "TOO_MANY_SERIES": "Hay {n} series; un gráfico no sería legible (máximo {max}). Se muestra la tabla.",
    "TOO_MANY_POINTS": "Hay {n} períodos; la serie supera el máximo legible ({max}). Se muestra la tabla.",
    "NOT_UNIQUE": "Las filas no identifican una única celda por categoría; se muestra la tabla.",
    "SINGLE_CATEGORY": "Hay una sola categoría; un gráfico no aporta información adicional.",
}
TYPE_NAMES = {"bar_h": "barras horizontales", "bar_v": "columnas", "line": "líneas", "donut": "anillos",
              "grouped_h": "barras agrupadas", "grouped_v": "columnas agrupadas", "stacked_v": "columnas apiladas"}

_CHART_WORDS = re.compile(r"\b(grafic\w*|chart|visualiz\w*|represent\w*|diagrama|plot)\b")
_REQUESTS = (("stacked", re.compile(r"\bapilad[ao]s?\b")),
             ("grouped", re.compile(r"\bagrupad[ao]s?\b")),
             ("donut", re.compile(r"\b(anillos?|dona|donas|torta|pastel|circular|pie)\b")),
             ("line", re.compile(r"\blineas?\b|\bgrafico de evolucion\b")),
             ("bar_v", re.compile(r"\bcolumnas?\b|\bbarras verticales\b")),
             ("bar_h", re.compile(r"\bbarras?\b")))
_TABLE = re.compile(r"\b(en|como|una|la|forma de) tabla\b|\btabla\b(?!s? de (frecuencia|contingencia))")
_TEMPORAL_NAME = re.compile(r"(^|_|\b)(mes|meses|anio|ano|anios|year|month|fecha|periodo|trimestre|semana|dia)(\b|_|$)")


def _plain(text):
    text = unicodedata.normalize("NFD", (text or "").casefold())
    return "".join(ch for ch in text if unicodedata.category(ch) != "Mn")


def requested(*texts):
    """Explicit presentation request in the user's words: {"chart", "type", "table"}."""
    text = " ".join(_plain(t) for t in texts if t)
    found = next((kind for kind, pattern in _REQUESTS if pattern.search(text)), None)
    chart = bool(_CHART_WORDS.search(text)) or (found is not None and re.search(r"\b(grafico|en (un|una)|como|mediante)\b", text) is not None)
    table = bool(_TABLE.search(text)) and not chart
    return {"chart": chart, "type": found if chart else None, "table": table}


# ---- structure of the executed result ----------------------------------------------------------------
def _aggregate(expression):
    """Aggregate family of an outer projection: count_star | count_distinct | count | sum | avg | min | max | None."""
    from sqlglot import exp
    for node in expression.find_all(exp.AggFunc):
        if node.find_ancestor(exp.Subquery) is not None:
            continue
        if isinstance(node, exp.Count):
            if isinstance(node.this, exp.Star):
                return "count_star"
            return "count_distinct" if isinstance(node.this, exp.Distinct) else "count"
        return type(node).__name__.casefold()
    return None


def _is_temporal_expression(expression):
    from sqlglot import exp
    if any(isinstance(n, (exp.Year, exp.Month, exp.Quarter, exp.Week, exp.Day, exp.DateTrunc)) for n in expression.walk()):
        return True
    for node in expression.find_all(exp.Anonymous, exp.Func):
        if re.match(r"(datepart|datename|eomonth|datefromparts|format)$", (node.name or "").casefold()):
            return True
    return False


def _projections(tree):
    """{result column (casefold): {"aggregate", "temporal"}} for the outer SELECT."""
    out = {}
    for expression in tree.expressions:
        name = (expression.alias_or_name or "").casefold()
        out[name] = {"aggregate": _aggregate(expression), "temporal": _is_temporal_expression(expression)}
    return out


def _number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _temporal_key(value):
    """Sortable key of a period value, or None when it is not a recognizable period."""
    if _number(value) and float(value).is_integer():
        return (int(value),)
    if isinstance(value, str):
        match = re.fullmatch(r"(\d{4})(?:-(\d{1,2}))?(?:-(\d{1,2}))?(?:[ T].*)?", value.strip())
        if match:
            return tuple(int(g) for g in match.groups() if g is not None)
    return None


def _columns(table, display, tree):
    from src.result_presentation import display_plan
    plan = display_plan(table.columns, table.labels or {}, table.value_labels or {})
    projections = _projections(tree)
    labelled = {column for _, kind, column in plan if kind == "label"}
    rows = display["rows"]
    out = []
    for header, kind, column in plan:
        info = projections.get(column.casefold(), {"aggregate": None, "temporal": False})
        values = [row.get(header) for row in rows]
        present = [v for v in values if v is not None]
        numeric = bool(present) and all(_number(v) for v in present)
        identifier = kind == "raw" and column in labelled      # identifier shown next to its catalog label
        temporal = info["temporal"] or bool(_TEMPORAL_NAME.search(_plain(column.replace(" ", "_"))))
        if temporal and not all(_temporal_key(v) is not None for v in present):
            temporal = False
        out.append({"header": header, "column": column, "kind": kind, "aggregate": info["aggregate"],
                    "numeric": numeric, "identifier": identifier, "temporal": temporal, "values": values})
    return out


def _family(aggregate):
    return "count" if aggregate in ("count_star", "count_distinct", "count") else aggregate


def _unit(tree):
    from src.interpretation import sql_unit
    try:
        return UNITS.get(sql_unit(tree))
    except Exception:
        return None


def _series_label(column, unit):
    header = column["header"]
    if _plain(header) in GENERIC_MEASURES and unit and _family(column["aggregate"]) == "count":
        return f"Cantidad de {unit}"
    return header


def _lower_first(text):
    return text[:1].lower() + text[1:] if text[1:2].islower() else text


def _title(series, category, second=None):
    labels = [s["label"] for s in series]
    names = " y ".join([labels[0]] + [_lower_first(label) for label in labels[1:]])
    title = f"{names} por {category['label'][:1].lower()}{category['label'][1:]}"
    if second:
        title += f" y {second[:1].lower()}{second[1:]}"
    return title[:120]


def _none(reason, request, **values):
    message = MESSAGES[reason].format(**values) if values else MESSAGES[reason]
    return {"version": VERSION, "eligible": False, "reason": reason,
            "message": message if (request["chart"] or reason in ("TRUNCATED",)) else None,
            "requested": request["type"] or ("chart" if request["chart"] else None)}


def _pick(candidates, request, preference, default_first):
    """(type, rejected): the explicit request, else a compatible remembered preference, else the default."""
    wanted = request["type"]
    mapping = {"bar_h": ("bar_h", "grouped_h"), "bar_v": ("bar_v", "grouped_v"), "grouped": ("grouped_h", "grouped_v"),
               "stacked": ("stacked_v",), "donut": ("donut",), "line": ("line",)}
    if wanted:
        match = next((t for t in mapping[wanted] if t in candidates), None)
        if match:
            return match, None
        return default_first, wanted
    if preference in candidates:
        return preference, None
    return default_first, None


def _rejection(wanted, reason_text):
    name = {"stacked": "columnas apiladas", "grouped": "barras agrupadas"}.get(wanted, TYPE_NAMES.get(wanted, wanted))
    return {"type": wanted, "message": f"Un gráfico de {name} no es adecuado para este resultado: {reason_text}"}


def build(*, table, display, tree, exposed, question="", resolved="", shape_spec=None, preference=None):
    """Visualization specification (dict). Never raises for data reasons: ineligible results get
    {"eligible": False, "reason"} and keep the table. `preference` is a remembered type (Paso 8.1 memory)."""
    from src.response_composer import ranking_of
    request = requested(question, resolved)
    if preference == "tabla" and not request["chart"] and not request["type"]:
        request["table"] = True
    # a remembered chart (Paso 8.1 memory) keeps the limits of a requested chart (scroll), not the request itself
    chart_asked = request["chart"] or bool(preference and preference != "tabla" and not request["table"])
    if table is None or not table.rows or table.row_count == 0:
        return _none("EMPTY", request)
    if table.row_count == 1 and len(table.columns) == 1:
        return _none("SCALAR", request)
    if exposed:
        return _none("PERSONAL_DATA", request)
    columns = _columns(table, display, tree)
    if not any(c["aggregate"] for c in columns):
        return _none("INDIVIDUAL_ROWS", request)
    if table.truncated:
        return _none("TRUNCATED", request)
    measures = [c for c in columns if c["aggregate"] and c["numeric"]]
    if not measures:
        return _none("NO_NUMERIC_MEASURE", request)
    families = {_family(m["aggregate"]) for m in measures}
    if len(families) > 1:
        return _none("INCOMPATIBLE_UNITS", request)
    # A label column replaces its identifier; aggregates that are not numbers cannot be plotted
    categories = [c for c in columns if not c["aggregate"] and not c["identifier"]]
    if any(c["aggregate"] and not c["numeric"] for c in columns):
        return _none("NO_NUMERIC_MEASURE", request)
    unit = _unit(tree) if len(measures) == 1 else None
    series = [{"field": m["header"], "label": _series_label(m, unit), "aggregate": _family(m["aggregate"]),
               "unit": unit if _family(m["aggregate"]) == "count" else None} for m in measures]
    ranking = ranking_of(tree) is not None or bool((shape_spec or {}).get("ranking"))
    ordered = tree.args.get("order") is not None
    n_rows = len(display["rows"])
    notes = []
    missing = sum(1 for m in measures for v in m["values"] if v is None)
    if missing:
        notes.append(f"{missing} valor(es) sin dato no se representan como cero.")
    spec = {"version": VERSION, "eligible": True, "is_partial": False, "requested": request["type"] or (
        "table" if request["table"] else ("chart" if request["chart"] else None)), "requested_rejected": None}

    # -- 1 row, several count measures: the measures are the categories ------------------------------------
    if not categories:
        if n_rows != 1 or not 2 <= len(measures) <= LIMITS["donut"] or families != {"count"}:
            return _none("TOO_MANY_DIMENSIONS", request)
        candidates = ["bar_v", "bar_h"]
        chosen, rejected = _pick(candidates, request, preference, "bar_v")
        spec.update(type=chosen, alternatives=candidates, title=" frente a ".join(s["label"] for s in series)[:120],
                    category={"field": None, "label": "Medida", "kind": "measure_names", "labels": [s["label"] for s in series]},
                    series=series, layout="measures", row_indices=[0], sort="sql")
        return _finish(spec, rejected, "la comparación es entre medidas de una sola fila, no una composición.", request)

    categories = _same_dimension(categories)
    if len(categories) > 2:
        return _none("TOO_MANY_DIMENSIONS", request)

    # -- long format: 2 categories + 1 measure ----------------------------------------------------------------
    if len(categories) == 2:
        if len(measures) != 1:
            return _none("TOO_MANY_DIMENSIONS", request)
        temporal = [c for c in categories if c["temporal"]]
        if len(temporal) == 2:                     # year + month: one chronological axis, labels composed
            return _composite_period(spec, temporal, series, measures[0], display, request, preference)
        first, second = categories
        distinct = lambda c: list(dict.fromkeys(_key(v) for v in c["values"]))  # noqa: E731
        axis, serie = (second, first) if temporal == [second] else (first, second)
        if not temporal and len(distinct(first)) < len(distinct(second)):
            axis, serie = second, first
        pairs = [(_key(a), _key(b)) for a, b in zip(axis["values"], serie["values"])]
        if len(set(pairs)) != len(pairs):
            return _none("NOT_UNIQUE", request)
        series_values = distinct(serie)
        if len(series_values) > LIMITS["series"]:
            return _none("TOO_MANY_SERIES", request, n=len(series_values), max=LIMITS["series"])
        if axis["temporal"]:
            order = sorted(distinct(axis), key=lambda v: _temporal_key(v[1] if isinstance(v, tuple) else v) or ())
            limit, candidates, kind = LIMITS["points"], ["line", "grouped_v"], "temporal"
        else:
            order, limit, kind = distinct(axis), LIMITS["bars"], "nominal"
            candidates = ["grouped_h", "grouped_v"] + (["stacked_v"] if measures[0]["aggregate"] in ("count_star", "sum") else [])
        if len(order) > limit:
            return _none("TOO_MANY_CATEGORIES" if kind != "temporal" else "TOO_MANY_POINTS", request, n=len(order), max=limit)
        chosen, rejected = _pick(candidates, request, preference, candidates[0])
        spec.update(type=chosen, alternatives=candidates, title=_title(series, {"label": axis["header"]}, serie["header"]),
                    category={"field": axis["header"], "label": axis["header"], "kind": kind, "order": [_unkey(v) for v in order]},
                    series=series, layout="pivot", series_field=serie["header"], series_values=[_unkey(v) for v in series_values],
                    row_indices=list(range(n_rows)), sort="chronological" if kind == "temporal" else "sql")
        if any(v is None for v in axis["values"] + serie["values"]):
            notes.append(f"Las filas sin categoría se muestran como «{NULL_LABEL}».")
        spec["notes"] = notes
        return _finish(spec, rejected, "las series no forman partes de un total verificable.", request)

    # -- 1 category ---------------------------------------------------------------------------------------------
    category = categories[0]
    values = category["values"]
    if len(set(_key(v) for v in values)) != len(values):
        return _none("NOT_UNIQUE", request)
    if n_rows < 2:
        return _none("SINGLE_CATEGORY", request)
    if len(measures) > LIMITS["series"]:
        return _none("TOO_MANY_SERIES", request, n=len(measures), max=LIMITS["series"])
    indices = list(range(n_rows))
    multi = len(measures) > 1
    if category["temporal"]:
        if n_rows > LIMITS["points"]:
            return _none("TOO_MANY_POINTS", request, n=n_rows, max=LIMITS["points"])
        indices.sort(key=lambda i: _temporal_key(values[i]) or ())
        candidates, kind, sort = (["line", "grouped_v"] if multi else ["line", "bar_v"]), "temporal", "chronological"
        gap = _gap_note([_temporal_key(v) for v in values if v is not None and len(_temporal_key(v)) == 1])
        if gap:
            notes.append(gap)
    else:
        ordinal = all(_number(v) for v in values if v is not None)
        kind = "ordinal" if ordinal else "nominal"
        if ranking or ordered:
            sort = "sql"
        elif ordinal:
            indices.sort(key=lambda i: (values[i] is None, values[i] if values[i] is not None else 0))
            sort = "category"
        elif not multi:
            first = measures[0]["values"]
            indices.sort(key=lambda i: (first[i] is None, -(first[i] or 0)))
            sort = "desc"
        else:
            sort = "sql"
        if multi:
            candidates = ["grouped_h", "grouped_v"] if not ordinal else ["grouped_v", "grouped_h"]
        elif ranking:
            candidates = ["bar_h", "bar_v"]
        else:
            candidates = ["bar_v", "bar_h"] if ordinal else ["bar_h", "bar_v"]
        aggregate = measures[0]["aggregate"]
        whole = (not multi and not ranking and aggregate in ("count_star", "sum") and n_rows <= LIMITS["donut"]
                 and all(v is None or v >= 0 for v in measures[0]["values"]) and not table.truncated)
        if whole:
            candidates.append("donut")
        limit = LIMITS["bars_requested"] if chart_asked else LIMITS["bars"]
        if n_rows > limit:
            return _none("TOO_MANY_CATEGORIES", request, n=n_rows, max=limit)
        if n_rows > LIMITS["bars"]:                # requested: horizontal bars only, the chart scrolls
            candidates = [c for c in candidates if c in ("bar_h", "grouped_h")]
            notes.append(f"Se representan las {n_rows} categorías; el gráfico se desplaza verticalmente.")
        default = candidates[0]
        if whole and n_rows <= 4 and re.search(r"distribu|proporci|porcentaj|composici|reparte", _plain(question + " " + resolved)):
            default = "donut"
    if any(v is None for v in values):
        notes.append(f"Las filas sin categoría se muestran como «{NULL_LABEL}».")
    chosen, rejected = _pick(candidates, request, preference, candidates[0] if category["temporal"] else default)
    reason = ("el resultado es un ranking parcial, no la totalidad." if ranking else
              "las partes no forman un total verificable (conteos distintos o categorías que pueden superponerse)."
              if "donut" not in candidates else "el tipo pedido no corresponde a la estructura del resultado.")
    if category["temporal"] and rejected == "donut":
        reason = "una serie temporal no es una composición de partes."
    spec.update(type=chosen, alternatives=candidates, title=_title(series, {"label": category["header"]}),
                category={"field": category["header"], "label": category["header"], "kind": kind},
                series=series, layout="rows", row_indices=indices, sort=sort, notes=notes)
    if kind == "temporal" and any(isinstance(v, int) and 1 <= v <= 12 for v in values) and re.search(r"\bmes", _plain(category["header"])):
        spec["category"]["labels"] = [MONTHS[values[i] - 1] if isinstance(values[i], int) and 1 <= values[i] <= 12 else values[i]
                                      for i in indices]
    return _finish(spec, rejected, reason, request)


def _same_dimension(categories):
    """Two category columns that correspond one to one in the rows (an identifier and its name, as
    "region_id, REG_nombre") are one dimension: the textual column is kept, the other stays in the table."""
    if len(categories) != 2:
        return categories
    first, second = categories
    pairs = set(zip((_key(v) for v in first["values"]), (_key(v) for v in second["values"])))
    one_to_one = (len(pairs) == len({a for a, _ in pairs}) == len({b for _, b in pairs}))
    if not one_to_one or first["temporal"] or second["temporal"]:
        return categories
    if first["numeric"] and not second["numeric"]:
        return [second]
    if second["numeric"] and not first["numeric"]:
        return [first]
    return categories


def _gap_note(keys):
    """Periods are shown only where rows exist: a jump between consecutive keys is said, never filled."""
    ordered = sorted(k for k in keys if k)
    if len(ordered) < 2:
        return None
    def step(a, b):
        if len(a) == 2 and len(b) == 2:
            return (b[0] - a[0]) * 12 + (b[1] - a[1])
        return b[0] - a[0] if len(a) == 1 and len(b) == 1 else 1
    if any(step(a, b) > 1 for a, b in zip(ordered, ordered[1:])):
        return "Solo se muestran los períodos con registros; los períodos intermedios sin registros no aparecen y no se representan como cero."
    return None


def _composite_period(spec, temporal, series, measure, display, request, preference):
    """Year + month columns: one chronological axis whose labels are composed (values untouched)."""
    year = next((c for c in temporal if re.search(r"an|year", _plain(c["column"]))), temporal[0])
    month = temporal[1] if year is temporal[0] else temporal[0]
    n = len(display["rows"])
    if n > LIMITS["points"]:
        return _none("TOO_MANY_POINTS", request, n=n, max=LIMITS["points"])
    keys = [(year["values"][i], month["values"][i]) for i in range(n)]
    if len(set(keys)) != n or not all(_number(y) and _number(m) for y, m in keys):
        return _none("NOT_UNIQUE", request)
    indices = sorted(range(n), key=lambda i: keys[i])
    chosen, rejected = _pick(["line", "bar_v"], request, preference, "line")
    gap = _gap_note([(int(y), int(m)) for y, m in keys])
    spec.update(type=chosen, alternatives=["line", "bar_v"], title=_title(series, {"label": "Período"}),
                category={"field": month["header"], "label": "Período", "kind": "temporal",
                          "labels": [f"{int(keys[i][0])}-{int(keys[i][1]):02d}" for i in indices]},
                series=series, layout="rows", row_indices=indices, sort="chronological", notes=[gap] if gap else [])
    return _finish(spec, rejected, "una serie temporal no es una composición de partes.", request)


def _finish(spec, rejected, reason, request):
    spec.setdefault("notes", [])
    if rejected:
        spec["requested_rejected"] = _rejection(rejected, reason)
    spec["initial_view"] = "table" if request["table"] else "chart"
    return spec


def _key(value):
    return ("n", None) if value is None else (type(value).__name__, value)


def _unkey(value):
    return value[1] if isinstance(value, tuple) else value


def preference_of(spec):
    """Presentation preference kept in the conversation state (Paso 8.1 memory): only what the user asked."""
    if not spec or spec.get("requested") in (None, "chart"):
        return None
    if spec.get("requested") == "table":
        return {"tipo": "tabla"}
    return {"tipo": spec["type"]} if spec.get("eligible") and not spec.get("requested_rejected") else None
