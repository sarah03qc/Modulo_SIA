"""Deterministic query-shape checks (Paso 7.2.1).

Recognizes, only when the wording is clear, three intentions of a question and checks the
authorized SQL against them:
  ranking       "¿cuáles/qué ... más/menos ...?", "los 5 ... con más ...", "¿qué región tiene menos ...?"
                -> TOP (n) with the requested amount (10 when none is given, 1 for a single element)
                   and ORDER BY in the requested direction; an explicit complete list needs no TOP.
  distribution  "¿qué edades tienen ...?", "¿de qué sexo son ...?", "distribución por ..."
                -> GROUP BY with an aggregate, no personal identifiers.
  detail        explicit request of individual records ("identificador", "lista de las personas",
                "cada niño", "quiénes") -> individual listing allowed.
Personal identifiers (per_id_persona, names, FAM_idFamilia) are flagged when projected without
an explicit detail request.

A shape problem is a recoverable diagnostic for the existing single correction call
(src/sql_autocorrection.py); nothing here rewrites SQL. Thresholds such as "más de un niño"
or counting questions ("¿cuántos ...?") are not rankings.
"""
import re

from src.ambiguity import normalize

NUMBERS = {"un": 1, "una": 1, "uno": 1, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5, "seis": 6, "siete": 7, "ocho": 8,
           "nueve": 9, "diez": 10, "quince": 15, "veinte": 20}
DEFAULT_TOP = 10
PERSONAL_COLUMNS = {"per_id_persona", "per_idpersona", "per_nombre", "per_apellidouno", "per_apellidodos", "fam_idfamilia",
                    "per_fechanacimiento"}
SHAPE_CODES = ("RANKING_SHAPE", "DISTRIBUTION_SHAPE", "PERSONAL_IDENTIFIER")

_COMPARATIVE = re.compile(r"\b(mas|menos|mayor(?:es)?|menor(?:es)?)\b(?!\s+(?:de|que)\b)")
_WHICH = re.compile(r"\b(cual(?:es)?|que|en cuales|donde|quien(?:es)?)\b|^\s*(?:los|las)\b|\btop\b|\branking\b|\bprimer(?:os|as)?\b")
_EXPLICIT_N = re.compile(r"\b(?:los|las|top|primer(?:os|as)?)\s+(\d+|" + "|".join(NUMBERS) + r")\b")
_SINGULAR = re.compile(r"\b(?:cual|que|quien)\s+(?:es\s+)?(?:el|la)?\s*\w+(?:\s+\w+){0,3}?\s+(?:tiene|registra|concentra|presenta|acumula|recibio|recibe|hay)\s+(?:mas|menos)\b"
                       r"|\b(?:cual|que)\s+(?:es\s+)?(?:el|la)\s+\w+(?:\s+\w+){0,3}?\s+con\s+(?:mas|menos|mayor|menor)\b"
                       r"|\b(?:cual|que)\s+\w+\s+(?:tiene|registra|concentra)\s+(?:mas|menos)\b")
_FULL = re.compile(r"\b(todas|todos|completo|completa)\b")
_LIST = re.compile(r"\b(lista|listado|listar|muestra|muestrame|dame|ordena|ordenad[oa]s?)\b")
_COUNT = re.compile(r"^\s*(cuant[oa]s|cuanto)\b")
_DETAIL = re.compile(r"\b(identificador(?:es)?|cedulas?|nombres? de (?:cada|las|los)|cada (?:nino|nina|persona|familia|menor|chico|chica)|"
                     r"uno por uno|(?:detalle|listado|registros?) individual(?:es)?|quienes|quien es)\b"
                     r"|\b(?:lista|listado|listar|dame|muestra|muestrame)\b.*\b(?:personas|ninos|ninas|familias|menores|chicos)\b"
                     r"|\b(?:que|cuales)\s+(?:personas|ninos|ninas|familias|menores|chicos)\b")
_DISTRIBUTION = re.compile(r"\bque edad(?:es)?\b|\bde que (?:sexo|edad(?:es)?|genero)\b|\bque sexo\b|\bdistribu|"
                           r"\bpor (?:edad(?:es)?|sexo|genero|rango de edad)\b|\bcomo se reparten\b|\bcuantos anos tienen\b")


def _number(token):
    return int(token) if token.isdigit() else NUMBERS.get(token)


_NOT_COMPARATIVE = re.compile(r"\b(al|por lo|a lo) menos\b|\bmas o menos\b")


def intent(question):
    """{"ranking": {"n", "order"} | None, "distribution": bool, "detail": bool}."""
    text = _NOT_COMPARATIVE.sub(" ", normalize(question))
    detail = bool(_DETAIL.search(text))
    ranking = None
    comparative = _COMPARATIVE.search(text)
    if comparative and not _COUNT.search(text) and _WHICH.search(text):
        order = "desc" if comparative.group(1).startswith(("mas", "mayor")) else "asc"
        explicit = _EXPLICIT_N.search(text)
        if explicit and _number(explicit.group(1)):
            n = _number(explicit.group(1))
        elif _FULL.search(text) and _LIST.search(text):
            n = None                                       # complete ordered list
        elif _SINGULAR.search(text):
            n = 1
        else:
            n = DEFAULT_TOP
        ranking = {"n": n, "order": order}
    elif _FULL.search(text) and _LIST.search(text) and re.search(r"de (mayor a menor|menor a mayor)", text):
        ranking = {"n": None, "order": "desc" if "de mayor a menor" in text else "asc"}
    distribution = bool(_DISTRIBUTION.search(text)) and not detail
    return {"ranking": ranking, "distribution": distribution, "detail": detail}


def expectation(spec):
    """Short Spanish description of the expected shape, for the correction request."""
    parts = []
    ranking = spec.get("ranking")
    if ranking:
        direction = "descendente (mayor primero)" if ranking["order"] == "desc" else "ascendente (menor primero)"
        parts.append(f"ranking ordenado de forma {direction} con TOP ({ranking['n']})" if ranking["n"]
                     else f"listado completo ordenado de forma {direction}, sin TOP")
    if spec.get("distribution"):
        parts.append("distribución agrupada por la característica preguntada con el conteo de la unidad, sin listar individuos")
    if not spec.get("detail"):
        parts.append("sin identificadores personales (no se pidió el detalle individual)")
    return "; ".join(parts)


def check(spec, sql, tree, context):
    """First shape problem as a recoverable diagnostic, or None."""
    from sqlglot import exp
    from src.response_composer import ranking_of
    from src.result_presentation import column_lineage
    ranking = spec.get("ranking")
    if ranking:
        actual = ranking_of(tree)
        order = tree.args.get("order")
        first = order.expressions[0] if order is not None and order.expressions else None
        direction = None if first is None else ("desc" if first.args.get("desc") else "asc")
        wanted_top = ranking["n"]
        ok = direction == ranking["order"] and (
            (wanted_top is None) or (actual is not None and actual["limite"] == wanted_top))
        if not ok:
            return _problem("RANKING_SHAPE", "La consulta no tiene la forma de ranking que pide la pregunta.",
                            {"esperado": {"top": wanted_top, "orden": ranking["order"]},
                             "obtenido": {"top": actual["limite"] if actual else None, "orden": direction}})
    lineage = column_lineage(tree, context)
    personal = sorted(alias for alias, (_, column) in lineage.items() if column.casefold() in PERSONAL_COLUMNS)
    if spec.get("distribution"):
        grouped = tree.args.get("group") is not None and tree.find(exp.Count, exp.Sum, exp.Avg) is not None
        if not grouped or personal:
            return _problem("DISTRIBUTION_SHAPE", "La pregunta pide una distribución agrupada, no un listado individual.",
                            {"agrupada": grouped, "identificadores_personales": personal})
    if personal and not spec.get("detail"):
        return _problem("PERSONAL_IDENTIFIER", "La consulta proyecta identificadores personales que la pregunta no pidió.",
                        {"columnas": personal})
    return None


def _problem(code, message, details):
    return {"ok": False, "code": code, "category": "recoverable", "message": message, "details": details}


class ShapeCheck:
    """Bound to one question; used by generate_with_autocorrection."""

    def __init__(self, question, context):
        self.spec, self.context = intent(question), context

    @property
    def active(self):
        return bool(self.spec["ranking"] or self.spec["distribution"] or not self.spec["detail"])

    def __call__(self, sql):
        from src.services.multibase_validation import validate_multibase_query
        try:
            tree = validate_multibase_query(sql, self.context)
            return check(self.spec, sql, tree, self.context)
        except Exception:                      # only called on validated SQL; never blocks it
            return None

    def expectation(self):
        return expectation(self.spec)
