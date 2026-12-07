"""Presentation of executed results (Paso 7.1). Display only: the executed SQL, its rows and
the contract's raw table are never altered.

  * display_header      readable Spanish header for a result column (alias heuristics)
  * value_labels        readable labels for code-like state/priority values (ADMITIDA_AI)
  * resolve_labels      institutional descriptions for identifier columns, through relations
                        already enabled in the verified graph (or the catalog key itself) and
                        the explicit catalog list knowledge/presentation_labels.json; one
                        bounded, validated, read-only lookup per catalog
  * display_table       rows and headers ready for any interface (Streamlit now, React later)

Presentation preference vs intent: label resolution maps keys that the query already returned
to their catalog description. It never adds rows, groups, filters or relations. When the user
asks explicitly for identifiers or codes, or two keys share a description, the identifier stays
visible next to the description.
"""
import json
import re
import time
from functools import lru_cache

from src.project_paths import PROJECT_ROOT

LABELS_PATH = PROJECT_ROOT / "knowledge" / "presentation_labels.json"
NUMERIC_TYPES = {"int", "tinyint", "smallint", "bigint", "numeric", "decimal"}
TEXT_TYPES = {"varchar", "nvarchar", "char", "nchar"}
MAX_LOOKUP_VALUES = 500
EXPLICIT_IDENTIFIER = re.compile(r"\b(identificador(es)?|ids?|c[oó]digos?|n[uú]mero de (oficina|establecimiento|regi[oó]n))\b", re.I)

ACRONYMS = {"AI", "SIA", "CEN", "CINAI", "OL", "ATE", "DAF", "API", "UTIC", "CCSS", "PANI", "IMAS", "EBAIS", "DNCC", "MEP"}
WORDS = {
    "region": "región", "via": "vía", "atencion": "atención", "evaluacion": "evaluación", "evaluaciones": "evaluaciones",
    "numero": "número", "codigo": "código", "descripcion": "descripción", "categoria": "categoría", "periodo": "período",
    "poblacion": "población", "sesion": "sesión", "valoracion": "valoración", "nino": "niño", "ninos": "niños",
    "anos": "años", "ano": "año", "anio": "año", "anios": "años", "maximo": "máximo", "minimo": "mínimo",
    "informacion": "información", "situacion": "situación", "intervencion": "intervención", "genero": "género",
    "revision": "revisión", "gestion": "gestión", "reunion": "reunión", "coordinacion": "coordinación",
    "id": "identificador", "nac": "nacimiento", "cant": "cantidad", "num": "número", "conteo": "cantidad", "n": "cantidad",
    "telefonica": "telefónica", "electronico": "electrónico", "linea": "línea", "basica": "básica", "medica": "médica",
    "psicologia": "psicología", "nutricion": "nutrición", "atenciones": "atenciones", "disciplinas": "disciplinas",
}
FILLERS = {"nombre", "descripcion", "desc", "etiqueta", "label", "texto"}
MEASURES = {"total", "cantidad", "conteo", "numero", "num", "cant", "promedio", "n"}
DB_PREFIXES = {"per", "ofl", "reg", "snb", "cat", "est", "ser", "rcs", "fad", "bit", "sec", "nip", "fam", "men", "eva"}
PREFIX_MEANING = {"reg": "región", "ofl": "oficina local", "est": "establecimiento", "ser": "servicio", "per": "persona",
                  "rcs": "período"}
CONNECTOR = {"fecha": "Fecha de", "tipo": "Tipo de", "motivo": "Motivo de", "edad": "Edad en"}


# ---- headers and values -------------------------------------------------------------------------
def _tokens(name):
    name = re.sub(r"([a-záéíóú])([A-Z])", r"\1_\2", name)
    tokens = [t.casefold() for t in re.split(r"[_\s]+", name) if t]
    if len(tokens) > 1 and tokens[0] in DB_PREFIXES:
        if all(t in FILLERS for t in tokens[1:]) and tokens[0] in PREFIX_MEANING:
            return PREFIX_MEANING[tokens[0]].split()
        tokens = tokens[1:]
    return tokens


def _word(token):
    return WORDS.get(token, token)


def display_header(column):
    """Readable Spanish header: total_atenciones -> Total de atenciones; region_nombre -> Región."""
    tokens = _tokens(column)
    if not tokens:
        return column
    kept = [t for t in tokens if t not in FILLERS] or tokens
    if len(kept) > 1 and ("id" in kept or "identificador" in kept):
        rest = [t for t in kept if t not in ("id", "identificador")]
        if rest and not any(t in MEASURES for t in rest):
            return f"Identificador de {' '.join(_word(t) for t in rest)}"
    if len(kept) > 1 and (kept[0] in MEASURES or kept[-1] in MEASURES):
        measure = kept[0] if kept[0] in MEASURES else kept[-1]
        rest = kept[1:] if kept[0] == measure else kept[:-1]
        head = {"total": "Total", "promedio": "Promedio", "numero": "Número", "num": "Número"}.get(measure, "Cantidad")
        return f"{head} de {' '.join(_word(t) for t in rest)}"
    if len(kept) > 1 and kept[0] in CONNECTOR and kept[0] != "edad":
        return f"{CONNECTOR[kept[0]]} {' '.join(_word(t) for t in kept[1:])}"
    text = " ".join(_word(t) for t in kept)
    return text[:1].upper() + text[1:]


_CODE = re.compile(r"[A-ZÁÉÍÓÚÑ0-9]+(?:_[A-ZÁÉÍÓÚÑ0-9]+)+|[A-ZÁÉÍÓÚÑ]{4,}")


def humanize_value(value):
    """ADMITIDA_AI -> Admitida AI; PENDIENTE_REVISION -> Pendiente revisión. Other values unchanged."""
    if not isinstance(value, str) or not _CODE.fullmatch(value) or value in ACRONYMS:
        return value
    words = []
    for i, part in enumerate(value.split("_")):
        if part in ACRONYMS:
            words.append(part)
        else:
            word = _word(part.casefold())
            words.append(word[:1].upper() + word[1:] if i == 0 else word)
    return " ".join(words)


def value_labels(result, skip=()):
    """{column: {raw: label}} for text columns whose values look like codes."""
    labels = {}
    for column in result["columns"]:
        if column in skip:
            continue
        mapping = {}
        for row in result["rows"]:
            value = row.get(column)
            if isinstance(value, str):
                label = humanize_value(value)
                if label != value:
                    mapping[value] = label
        if mapping:
            labels[column] = mapping
    return labels


# ---- lineage and catalog labels ------------------------------------------------------------------
@lru_cache(maxsize=1)
def load_catalogs():
    data = json.loads(LABELS_PATH.read_text(encoding="utf-8"))
    return data["version"], {c["table"].casefold(): c for c in data["catalogs"]}


def validate_catalogs(context):
    """Every catalog must exist in the context with a single-column primary key and a text label."""
    problems = []
    for entry in load_catalogs()[1].values():
        entity = context.entities.get(entry["table"])
        if entity is None:
            problems.append(f"unknown catalog {entry['table']}")
            continue
        columns = {c["name"]: c for c in entity["columns"]}
        if entity.get("primary_key") != [entry["key"]]:
            problems.append(f"{entry['table']}: {entry['key']} is not the single-column primary key")
        if entry["label"] not in columns or columns[entry["label"]]["type"] not in TEXT_TYPES:
            problems.append(f"{entry['table']}: label {entry['label']} missing or not text")
    return problems


def column_lineage(tree, context):
    """{result column (casefold): (qualified table, column)} for top-level projections that are
    plain columns of a base table; anything computed, aggregated or from a CTE is left out."""
    from sqlglot import exp
    canonical = {name.casefold(): name for name in context.entities}
    index = context.column_index()
    aliases = {}
    sources = []
    origin = tree.args.get("from") or tree.args.get("from_")      # key name differs across sqlglot versions
    if origin is not None:
        sources.append(origin.this)
    sources += [join.this for join in tree.args.get("joins") or []]
    for source in sources:
        if isinstance(source, exp.Table):
            qualified = canonical.get(f"{source.catalog}.{source.db}.{source.name}".casefold())
            if qualified:
                aliases[source.alias_or_name.casefold()] = qualified
    lineage = {}
    for projection in tree.expressions:
        inner = projection.this if isinstance(projection, exp.Alias) else projection
        if not isinstance(inner, exp.Column):
            continue
        table = aliases.get(inner.table.casefold()) if inner.table else (next(iter(aliases.values())) if len(aliases) == 1 else None)
        column = index.get(table.casefold(), {}).get(inner.name.casefold()) if table else None
        if column:
            lineage[projection.alias_or_name.casefold()] = (table, column)
    return lineage


def catalog_for(table, column, context):
    """The labeled catalog reached by (table, column): the catalog key itself, or the target of a
    single-pair relation enabled in the context. None otherwise (nothing is inferred)."""
    catalogs = load_catalogs()[1]
    entry = catalogs.get(table.casefold())
    if entry and entry["key"].casefold() == column.casefold():
        return entry
    for relation in context.relationships:
        pairs = relation.get("column_pairs") or relation.get("columns") or []
        if (relation["from_table"].casefold() == table.casefold() and len(pairs) == 1
                and pairs[0]["from_column"].casefold() == column.casefold()):
            target = catalogs.get(relation["to_table"].casefold())
            if target and target["key"].casefold() == pairs[0]["to_column"].casefold():
                return target
    return None


def _literal(value, key_type):
    if value is None or isinstance(value, bool):
        return None
    text = str(value)
    if key_type in NUMERIC_TYPES:
        return text if re.fullmatch(r"-?\d+(?:\.0+)?", text) else None
    if key_type in TEXT_TYPES:
        return "N'" + text.replace("'", "''") + "'"
    return None


def lookup_sql(entry, literals):
    return (f"SELECT t1.{entry['key']} AS clave, t1.{entry['label']} AS etiqueta FROM {entry['table']} AS t1 "
            f"WHERE t1.{entry['key']} IN ({', '.join(literals)})")


def resolve_labels(result, tree, context, execute, question=""):
    """{"labels": {column: {...}}, "lookups": n, "seconds": s, "errors": [...]}. Each lookup is
    validated and executed through the same read-only executor; failures leave the identifier."""
    started, labels, lookups, errors, skipped = time.perf_counter(), {}, 0, [], []
    if not result["rows"]:
        return {"labels": {}, "lookups": 0, "seconds": 0.0, "errors": [], "skipped": []}
    lineage = column_lineage(tree, context)
    explicit = bool(EXPLICIT_IDENTIFIER.search(question or ""))
    for column in result["columns"]:
        source = lineage.get(column.casefold())
        entry = catalog_for(*source, context) if source else None
        if entry is None:
            continue
        key_type = next(c["type"] for c in context.entities[entry["table"]]["columns"] if c["name"] == entry["key"])
        raw = list(dict.fromkeys(row.get(column) for row in result["rows"]))
        literals = [lit for lit in (_literal(v, key_type) for v in raw) if lit is not None]
        if not literals or len(literals) > MAX_LOOKUP_VALUES:
            continue
        try:
            lookups += 1
            found, _ = execute(lookup_sql(entry, list(dict.fromkeys(literals))), context, None)
        except Exception as exc:                 # presentation never breaks a valid answer
            errors.append({"column": column, "error": type(exc).__name__})
            continue
        values = {}
        for row in found["rows"]:
            key = str(row["clave"]).removesuffix(".0") if row["clave"] is not None else None
            if key is not None and row["etiqueta"] not in (None, ""):
                values[key] = str(row["etiqueta"]).strip()
        if not values:
            continue
        described = _already_described(result, column, values)
        if described:                            # the query already projects the description
            skipped.append({"column": column, "described_by": described})
            continue
        mapped = [values.get(_key(v)) for v in raw if v is not None]
        collision = len({m for m in mapped if m}) < len([m for m in mapped if m])
        labels[column] = {"header": entry["header"], "catalog": entry["table"], "values": values,
                          "keep_identifier": explicit or collision}
    return {"labels": labels, "lookups": lookups, "seconds": round(time.perf_counter() - started, 3), "errors": errors,
            "skipped": skipped}


def _already_described(result, column, values):
    """Another result column whose value equals the catalog description on every row."""
    keyed = [row for row in result["rows"] if row.get(column) is not None]
    for other in result["columns"]:
        if other != column and keyed and all(
                isinstance(row.get(other), str) and row[other].strip() == values.get(_key(row[column])) for row in keyed):
            return other
    return None


def _key(value):
    return str(value).removesuffix(".0")


# ---- display ------------------------------------------------------------------------------------
def _unique(header, used):
    name, n = header, 2
    while name in used:
        name, n = f"{header} ({n})", n + 1
    used.add(name)
    return name


def display_plan(columns, labels, values_map):
    """[(header, kind, column)] with kind raw | label | value."""
    plan, used = [], set()
    for column in columns:
        if column in labels:
            if labels[column]["keep_identifier"]:
                plan.append((_unique(display_header(column), used), "raw", column))
            plan.append((_unique(labels[column]["header"], used), "label", column))
        else:
            plan.append((_unique(display_header(column), used), "value" if column in values_map else "raw", column))
    return plan


def display_table(table):
    """{"columns": [...], "rows": [{header: value}]} from a contract table (dict or TableResult)."""
    data = table if isinstance(table, dict) else table.__dict__
    labels, values_map = data.get("labels") or {}, data.get("value_labels") or {}
    plan = display_plan(data["columns"], labels, values_map)
    rows = []
    for row in data["rows"]:
        out = {}
        for header, kind, column in plan:
            value = row.get(column)
            if kind == "label":
                label = labels[column]["values"].get(_key(value)) if value is not None else None
                out[header] = label if label is not None else (f"Sin descripción ({value})" if value is not None else None)
            elif kind == "value":
                out[header] = values_map[column].get(value, value)
            else:
                out[header] = value
        rows.append(out)
    return {"columns": [p[0] for p in plan], "rows": rows}


def is_single_value(table):
    data = table if isinstance(table, dict) else table.__dict__
    return data["row_count"] == 1 and len(data["columns"]) == 1


def rows_caption(table):
    data = table if isinstance(table, dict) else table.__dict__
    n = data["row_count"]
    if data["truncated"]:
        return f"Se muestran las primeras {n} filas de un resultado más amplio."
    return "1 fila" if n == 1 else f"{n} filas"
