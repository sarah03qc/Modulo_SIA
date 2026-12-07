"""Natural-language presentation of executed multibase results (Paso 6).

Grounded only in the executed result:
  * deterministic text for results that need no interpretation (no rows, one row, indicator
    distributions, truncated results);
  * optional LLM synthesis (reusing the historical executor prompt) for multi-row results,
    configurable and recorded apart from SQL generation;
  * every figure of an LLM answer must appear in the result (or be its row count, a list
    position or a number written in the question); otherwise the LLM text is discarded and
    the deterministic text is used.
Never: absence as zero, extrapolation of truncated results, invented figures.
"""
from decimal import Decimal, InvalidOperation
import re
import time

from src.agent_ejecutor import build_response_messages, literal_indicator_answer

NUMBER = re.compile(r"(?<![\w.])-?\d+(?:[.,  ]\d{3})*(?:[.,]\d+)?%?")
LIST_MARKER = re.compile(r"^\s*(\d+)[.)]\s", re.M)


def _label(column):
    return column.replace("_", " ").strip()


def _value(value):
    if value is None:
        return "sin valor registrado (NULL)"
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def truncation_note(result, max_rows):
    return (f"Resultado truncado: la consulta alcanzó el límite de {max_rows} filas, por lo que puede haber más "
            "filas que no se muestran. No deduzcas totales ni conclusiones generales a partir de esta tabla.")


def deterministic_answer(result, max_rows):
    rows, columns = result["rows"], result["columns"]
    if not rows:
        text = ("La consulta se ejecutó correctamente y no devolvió filas: ningún registro cumple los criterios "
                "en las bases consultadas.")
    elif len(rows) == 1 and len(columns) == 1:
        value = rows[0][columns[0]]
        text = f"Resultado ({_label(columns[0])}): **{_value(value)}**."
        if value is None:
            text += " Un valor NULL no equivale a cero."
    elif len(rows) == 1:
        text = "Resultado:\n" + "\n".join(f"- {_label(c)}: **{_value(rows[0][c])}**" for c in columns)
    else:
        text = (f"La consulta devolvió {result['row_count']} filas con las columnas "
                + ", ".join(_label(c) for c in columns) + ". Se muestran en la tabla.")
    if result.get("truncated"):
        text += "\n\n" + truncation_note(result, max_rows)
    return text


# ---- grounding ----------------------------------------------------------------------------------
def _candidates(token):
    """Decimal readings of a number written in Spanish or English notation."""
    raw = token.rstrip("%").replace(" ", " ").replace(" ", "")
    readings = {raw.replace(".", "").replace(",", ""), raw.replace(",", ""), raw.replace(".", "").replace(",", ".")}
    out = set()
    for reading in readings:
        try:
            out.add(Decimal(reading))
        except InvalidOperation:
            pass
    return out


def _allowed(result, question):
    allowed = {Decimal(result["row_count"]), Decimal(len(result["columns"]))}
    texts = [question]
    for row in result["rows"]:
        for value in row.values():
            if isinstance(value, bool) or value is None:
                continue
            if isinstance(value, (int, float)):
                number = Decimal(str(value))
                allowed.add(number)
                for places in (0, 1, 2):
                    allowed.add(round(number, places))
            else:
                texts.append(str(value))
    for text in texts:
        for token in NUMBER.findall(text):
            allowed |= _candidates(token)
        allowed |= {Decimal(part) for part in re.findall(r"\d+", text)}
    return allowed


def unsupported_numbers(answer, result, question=""):
    """Figures in `answer` not traceable to the executed result."""
    allowed = _allowed(result, question)
    positions = {Decimal(n) for n in LIST_MARKER.findall(answer) if int(n) <= max(1, result["row_count"])}
    text = LIST_MARKER.sub(" ", answer)
    missing = []
    for token in NUMBER.findall(text):
        readings = _candidates(token)
        if not readings or not (readings & (allowed | positions)):
            missing.append(token)
    return missing


class ResponseComposer:
    """mode: auto (deterministic when no interpretation is needed, LLM for multi-row results),
    determinista (never calls a model) or llm (LLM for every non-empty, non-truncated result)."""

    def __init__(self, mode="auto", llm=None, model=None, max_rows=200):
        self.mode, self.llm, self.model, self.max_rows = mode, llm, model, max_rows

    def _wants_llm(self, result, literal):
        if self.llm is None or self.mode == "determinista" or not result["rows"] or result["truncated"] or literal:
            return False
        return self.mode == "llm" or len(result["rows"]) > 1

    def compose(self, question, sql, result, tree=None):
        """{"answer", "mode", "usage": {...}, "grounding": {...}}."""
        literal = literal_indicator_answer(sql, result, None, tree) if (tree is not None and result["rows"]) else None
        fallback = literal or deterministic_answer(result, self.max_rows)
        if literal and result["truncated"]:
            fallback += "\n\n" + truncation_note(result, self.max_rows)
        usage = {"seconds": 0.0, "llm_calls": 0, "input_tokens": 0, "output_tokens": 0, "model": None}
        if not self._wants_llm(result, literal):
            return {"answer": fallback, "mode": "determinista", "usage": usage, "grounding": None}
        messages, sample = build_response_messages(question, sql, result)
        started = time.perf_counter()
        usage.update(llm_calls=1, model=self.model)
        try:
            response = self.llm.invoke(messages)
        except Exception as exc:                       # provider failure: the result is still valid
            usage["seconds"] = round(time.perf_counter() - started, 3)
            return {"answer": fallback, "mode": "determinista", "usage": usage,
                    "grounding": {"llm_error": type(exc).__name__}}
        usage["seconds"] = round(time.perf_counter() - started, 3)
        meta = getattr(response, "usage_metadata", None) or {}
        usage.update(input_tokens=meta.get("input_tokens", 0) or 0, output_tokens=meta.get("output_tokens", 0) or 0)
        answer = (getattr(response, "content", "") or "").strip()
        missing = unsupported_numbers(answer, result, question) if answer else ["<vacío>"]
        if missing:
            return {"answer": fallback, "mode": "llm_descartado", "usage": usage,
                    "grounding": {"unsupported": missing[:10], "rows_sent": len(sample)}}
        return {"answer": answer, "mode": "llm", "usage": usage,
                "grounding": {"unsupported": [], "rows_sent": len(sample)}}
