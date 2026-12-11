"""Controlled SQL self-correction (Paso 5.4.2).

One initial generation; if the validator rejects it with a *recoverable* structured
diagnostic, at most one additional model call receives the original question, the same
authorized context, the rejected SQL, the diagnostic and the pertinent authorized routes.
The corrected SQL is validated again in full. Nothing here executes SQL: the caller runs
only `final["sql"]` when `final["valid"]` is true (and the executor validates again).

Never corrected: security violations (writes, unauthorized sources, functions, external
access), internal validator errors, model abstentions (ambiguity or missing information)
and provider failures. Configurable and disableable (SQL_AUTOCORRECTION=0).
"""
import os
import time
from dataclasses import dataclass

from src.services.multibase_validation import diagnose_multibase_query
from src.sql_routes import relevant_routes

MAX_CORRECTIONS = 1           # hard limit: no iterative loops


@dataclass(frozen=True)
class AutocorrectionConfig:
    enabled: bool = True

    @classmethod
    def from_env(cls, environ=None):
        value = (environ if environ is not None else os.environ).get("SQL_AUTOCORRECTION", "1").strip().casefold()
        return cls(enabled=value not in ("0", "false", "no", "off"))


def _attempt(result, diagnostic, seconds):
    return {"generated": result["success"], "sql": result["sql"], "generator_error": result["error"],
            "usage": result.get("usage", {}), "seconds": round(seconds, 3), "diagnostic": diagnostic,
            "valid": bool(diagnostic and diagnostic["ok"]),
            "interpretation": result.get("interpretation"),       # Paso 7.2 (prompt 7.2 only)
            "interaction": result.get("interaction"), "resolved_question": result.get("resolved_question")}  # Paso 8.1


def generate_with_autocorrection(generator, question, context, config=AutocorrectionConfig(), shape=None, diagnose=None):
    """Returns {"first", "correction", "final"}; final = {"valid", "sql", "status", "source", ...}.

    shape (Paso 7.2.1, optional): callable sql -> shape problem (src/query_shape.ShapeCheck). A shape
    problem of a *valid* query is a recoverable diagnostic for the same single correction call;
    if the correction is declined, fails or is rejected, the first (valid, authorized) query is kept
    and the remaining problem is reported (status shape_unresolved). Never more than one call.

    diagnose (Paso 7.3.1, optional): callable (sql, context, question) -> diagnostic; the pipeline
    passes the authorization-aware diagnostic (src/authorization/guard.diagnose_authorized). Its
    'authorization' category is not recoverable, so it is never sent back to the model.
    """
    diagnose = diagnose or diagnose_multibase_query
    started = time.perf_counter()
    first_result = generator.generate_from_context(question, context)
    diagnostic = diagnose(first_result["sql"], context, question) if first_result["success"] else None
    first = _attempt(first_result, diagnostic, time.perf_counter() - started)
    record = {"first": first, "correction": None, "corrections_attempted": 0}
    if not first_result["success"]:
        record["final"] = {"valid": False, "sql": "", "status": "abstention_or_generation_error", "source": "first"}
        return record
    if diagnostic["ok"]:
        problem = shape(first_result["sql"]) if shape else None
        first["shape"] = problem
        if problem is None:
            record["final"] = {"valid": True, "sql": first_result["sql"], "status": "valid_first", "source": "first"}
            return record
        keep_first = {"valid": True, "sql": first_result["sql"], "status": "shape_unresolved", "source": "first",
                      "shape_problem": problem}
        if not config.enabled:
            record["final"] = keep_first
            return record
        corrected, second, routes = _correct(generator, question, context, first_result["sql"], problem, record, shape, diagnose)
        if corrected["success"] and second["ok"]:
            remaining = shape(corrected["sql"])
            record["correction"]["shape"] = remaining
            record["final"] = {"valid": True, "sql": corrected["sql"], "source": "correction",
                               "status": "valid_after_shape_correction" if remaining is None else "shape_unresolved",
                               "shape_problem": remaining}
        else:                                   # never execute a rejected correction: keep the valid first query
            record["final"] = dict(keep_first, correction_outcome="declined" if not corrected["success"] else second["code"])
        return record
    if not config.enabled or diagnostic["category"] != "recoverable":
        reason = "autocorrection_disabled" if not config.enabled else f"not_recoverable_{diagnostic['category']}"
        record["final"] = {"valid": False, "sql": "", "status": reason, "source": "first", "code": diagnostic["code"]}
        return record
    corrected, second, routes = _correct(generator, question, context, first_result["sql"], diagnostic, record, shape, diagnose)
    if not corrected["success"]:
        record["final"] = {"valid": False, "sql": "", "status": "correction_declined_or_failed", "source": "correction"}
    elif second["ok"]:
        record["final"] = {"valid": True, "sql": corrected["sql"], "status": "valid_after_correction", "source": "correction"}
        if shape is not None:
            remaining = shape(corrected["sql"])
            record["correction"]["shape"] = remaining
            record["final"]["shape_problem"] = remaining
    else:
        record["final"] = {"valid": False, "sql": "", "status": "rejected_after_correction", "source": "correction",
                           "code": second["code"]}
    return record


def _correct(generator, question, context, rejected_sql, diagnostic, record, shape, diagnose=diagnose_multibase_query):
    """The single correction call. With a shape check, the expected shape travels with any
    diagnostic so that one call can fix both the relation and the shape."""
    if shape is not None and hasattr(shape, "expectation") and shape.expectation():
        diagnostic = dict(diagnostic, details=dict(diagnostic.get("details") or {}, forma_esperada=shape.expectation()))
    routes = relevant_routes(context, diagnostic)
    started = time.perf_counter()
    corrected = generator.correct_from_diagnostic(question, context, rejected_sql, diagnostic, routes)
    record["corrections_attempted"] = 1
    second = diagnose(corrected["sql"], context, question) if corrected["success"] else None
    record["correction"] = dict(_attempt(corrected, second, time.perf_counter() - started), routes=routes,
                                reason=diagnostic["code"])
    return corrected, second, routes


def controlled_error(record):
    """User-facing message for a final failure (no SQL, no internals)."""
    status = record["final"]["status"]
    if status.startswith("not_recoverable_security"):
        return "La consulta generada no cumple las políticas de seguridad y no se ejecutó."
    if status == "abstention_or_generation_error":
        return record["first"]["generator_error"] or "No se pudo generar una consulta para la pregunta."
    return "No se pudo construir una consulta válida con las relaciones autorizadas; no se ejecutó ninguna consulta."
