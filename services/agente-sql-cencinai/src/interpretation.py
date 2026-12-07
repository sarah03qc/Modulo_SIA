"""Declared interpretation (Paso 7.2): normalization and deterministic coherence checks.

The generator (prompt 7.2) declares how it read the question: unit, population, period,
source, filters and assumptions. That declaration is the model's claim, not a verified fact.
Here each aspect that can be checked statically against the authorized SQL is marked:
  coherente       the SQL agrees with the declaration
  incoherente     the SQL contradicts it (for example, a WHERE literal that is not declared)
  no_verificable  nothing in the SQL decides it
Only a declaration without contradictions is used to phrase the answer; contradictions are
reported in the technical section and never presented as the meaning of the result.
"""
import re

from src.ambiguity import normalize

UNITS = {
    "persona": re.compile(r"\bpersona|\bnin[oa]s?\b|\bmenores?\b|\bbeneficiari|\bclientes?\b|\bchic[oa]s\b"),
    "familia": re.compile(r"\bfamilia|\bhogar"),
    "expediente": re.compile(r"\bexpediente|\bcasos?\b|\bcierres?\b"),
    "referencia": re.compile(r"\breferencia"),
    "atencion": re.compile(r"\batencion|\batenciones"),
}
UNIT_COLUMNS = {"per_id_persona": "persona", "per_idpersona": "persona", "fam_idfamilia": "familia",
                "caso_id": "expediente", "referencia_id": "referencia", "atencion_individual_id": "atencion",
                "atencion_grupal_id": "atencion", "participante_id": "persona"}
TABLE_UNITS = {"caso_ai": "expediente", "caso_cierre": "expediente", "ref_referencia": "referencia",
               "ate_individual": "atencion", "ate_grupal": "atencion", "caf_familia": "familia",
               "caf_persona": "persona", "vinculo_persona": "persona"}
NO_PERIOD = re.compile(r"sin restriccion|sin periodo|todo el periodo|todos los periodos|cualquier fecha|historico completo|ninguno")
DATE_LITERAL = re.compile(r"^\d{4}-\d{2}-\d{2}")
# A period restriction compares a date column (fecha_*, *Fecha*) with a value or an expression.
# GETDATE used only to compute an age is not a period restriction (Paso 7.2 fix).
# Applied to normalize()d SQL (parentheses and commas removed). Birth dates compute ages, not periods.
DATE_FILTER = re.compile(r"\b(year|month|datepart)\s+(year\s+|month\s+)?[\w.]*fecha(?!nacimiento)|"
                         r"[\w.]*fecha(?!nacimiento)\w*\s*(>=|<=|<>|<|>|=|between\b)")


def normalize_declared(raw):
    """Keep only the expected fields, as short strings / lists of strings."""
    if not isinstance(raw, dict):
        return None
    text = lambda v: str(v).strip()[:300] if v not in (None, "") else ""
    lst = lambda v: [text(x) for x in (v if isinstance(v, list) else [v] if v else []) if text(x)][:8]
    declared = {"unidad": text(raw.get("unidad")), "poblacion": text(raw.get("poblacion")),
                "periodo": text(raw.get("periodo")), "fuente": lst(raw.get("fuente")),
                "filtros": lst(raw.get("filtros")), "supuestos": lst(raw.get("supuestos"))}
    return declared if any(declared.values()) else None


def _unit_of_text(text):
    """The unit named first in the declaration ("familias distintas de personas..." -> familia)."""
    found = [(m.start(), unit) for unit, pattern in UNITS.items() for m in [pattern.search(text)] if m]
    return min(found)[1] if found else None


def sql_unit(tree):
    """Unit counted by the outermost aggregate, when statically evident."""
    from sqlglot import exp
    counts = [c for c in tree.find_all(exp.Count) if c.find_ancestor(exp.Subquery) is None]
    if len(counts) != 1:
        return None
    count = counts[0]
    if isinstance(count.this, exp.Distinct):
        columns = list(count.this.find_all(exp.Column))
        return UNIT_COLUMNS.get(columns[0].name.casefold()) if len(columns) == 1 else None
    if isinstance(count.this, exp.Star) and not tree.args.get("joins"):
        origin = tree.args.get("from") or tree.args.get("from_")
        if origin is not None and isinstance(origin.this, exp.Table):
            return TABLE_UNITS.get(origin.this.name.casefold())
    return None


def _where_literals(tree, sql_text):
    """String literals of WHERE/HAVING written in the SQL itself. Parser-generated defaults (for
    example the '1900-01-01' SQLGlot adds inside YEAR()) and dates (checked as the period) are
    excluded (Paso 7.2 fix after the battery run)."""
    from sqlglot import exp
    literals = []
    for clause in tree.find_all(exp.Where, exp.Having):
        for node in clause.find_all(exp.Literal, exp.National):
            if isinstance(node, exp.National) or node.is_string:
                value = str(node.this).strip()
                if value and not DATE_LITERAL.match(value) and normalize(value) in sql_text:
                    literals.append(value)
    return list(dict.fromkeys(literals))


def _where_text(sql_text):
    index = sql_text.find(" where ")
    return sql_text[index:] if index >= 0 else ""


def _years(text):
    return set(re.findall(r"\b(?:19|20)\d{2}\b", text))


def check(declared, tree, sql=None):
    """{aspect: status} for unidad, periodo, filtros, fuente. `sql` is the authorized SQL text;
    literals and date restrictions are read from it, not from the regenerated tree."""
    if not declared:
        return {}
    sql_text = normalize(sql if sql is not None else tree.sql(dialect="tsql"))
    checks = {}
    unit_declared, unit_sql = _unit_of_text(normalize(declared["unidad"])), sql_unit(tree)
    if unit_declared and unit_sql:
        checks["unidad"] = "coherente" if unit_declared == unit_sql else "incoherente"
    else:
        checks["unidad"] = "no_verificable"

    where_sql = _where_text(sql_text)
    period = normalize(declared["periodo"])
    years_sql, years_declared = _years(where_sql), _years(period)
    dated = bool(DATE_FILTER.search(where_sql))
    if not period:
        checks["periodo"] = "no_verificable"
    elif NO_PERIOD.search(period):
        checks["periodo"] = "incoherente" if dated else "coherente"
    elif years_declared:
        checks["periodo"] = "coherente" if years_declared <= years_sql or (not years_sql and "getdate" in where_sql) else "incoherente"
    else:
        checks["periodo"] = "coherente" if dated else "no_verificable"

    described = normalize(" ".join(declared["filtros"] + [declared["poblacion"], declared["periodo"], declared["unidad"]]))
    literals = _where_literals(tree, sql_text)
    missing = [lit for lit in literals if normalize(lit).replace("_", " ") not in described.replace("_", " ")
               and normalize(lit) not in described]
    checks["filtros"] = ("incoherente" if missing else "coherente") if literals else "no_verificable"
    if missing:
        checks["filtros_no_declarados"] = missing

    databases = {d for d in ("sia_cencinai", "sidinacc_local") if d in sql_text}
    declared_source = normalize(" ".join(declared["fuente"]))
    named = {d for d, key in (("sia_cencinai", "sia"), ("sidinacc_local", "sidinacc")) if re.search(rf"\b{key}", declared_source)}
    checks["fuente"] = ("coherente" if named <= databases else "incoherente") if named else "no_verificable"
    return checks


def summarize(declared, checks):
    """Contract entry: the declaration, its checks and whether it may be used to phrase answers."""
    if not declared:
        return None
    contradicted = [k for k, v in checks.items() if v == "incoherente"]
    return {"declared": declared, "checks": checks, "contradicted": contradicted,
            "usable": not contradicted, "verified": [k for k, v in checks.items() if v == "coherente"]}
