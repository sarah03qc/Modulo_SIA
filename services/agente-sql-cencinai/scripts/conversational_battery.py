"""Paso 7.2 - bounded conversational battery (single evaluation; no refinement cycle).

Runs every question through MultibasePipeline exactly as the chatbot does (architecture A,
GPT-OSS-120B, prompt 7.2, contextual ambiguity check, autocorrection, presentation and
natural answers) and scores the outcome against:
  * new, versioned references (results/conversational_battery_references.json, SHA-256 of
    the definitions below); fixed here before any model call;
  * the frozen references of the historical questions (unchanged; loaded with their own
    hash checks). Date-dependent references (GETDATE) are re-executed once on the run date.

Commands:
  references                  execute and freeze the new references (read-only; no LLM)
  run --confirm-llm-calls     evaluate (real model calls); resumable
  report                      recompute the summary
  rescore                     recompute interpretation checks and scores from the stored responses
                              (no model call, no database access); keeps the original checks
Usage (from services/agente-sql-cencinai):
  .\\.venv\\Scripts\\python.exe -m scripts.conversational_battery references
"""
import argparse
import json
import sys
import time
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import evaluate_architectures as A
from scripts import evaluate_ideal_context as E

S, D = "SIA_CENCINAI.dbo.", "SIDINACC_LOCAL.dbo."
COL = "COLLATE Latin1_General_100_CI_AS"
REFERENCES_FILE = "conversational_battery_references.json"
OUTPUT_FILE = "conversational_battery.json"
VERSION = "7.2-1"
AGE = ("DATEDIFF(YEAR, t3.PER_fechaNacimiento, GETDATE()) - CASE WHEN DATEADD(YEAR, DATEDIFF(YEAR, t3.PER_fechaNacimiento, "
       "GETDATE()), t3.PER_fechaNacimiento) > GETDATE() THEN 1 ELSE 0 END")
AI_CASE = (f"FROM {S}ate_individual AS t1 JOIN {S}caso_ai AS t2 ON t1.caso_id = t2.caso_id AND t1.per_id_persona = t2.per_id_persona "
           f"JOIN {D}CAF_PERSONA AS t3 ON t3.PER_idPersona {COL} = t2.per_id_persona")
PERSONAL_COLUMNS = {"per_id_persona", "per_idpersona", "per_nombre", "per_apellidouno", "per_apellidodos", "fam_idfamilia"}

NEW = [
    # -- real ambiguities (documented in the glossary) ------------------------------------------
    {"id": "C-EVAL", "kind": "ambiguedad", "expected": "clarify", "question": "¿Cuántas evaluaciones se hicieron este año?"},
    {"id": "C-ACTIVAS", "kind": "ambiguedad", "expected": "clarify", "question": "¿Cuántas personas activas hay?"},
    {"id": "C-ATENDIDOS", "kind": "ambiguedad", "expected": "clarify", "question": "¿Cuántos niños fueron atendidos en 2025?"},
    # -- the same concepts, sufficiently qualified ------------------------------------------------
    {"id": "Q-EVAL-NUT", "kind": "calificada", "expected": "answer", "unit": None, "mode": "bag",
     "question": "¿Cuántas evaluaciones nutricionales se registraron este año?",
     "references": [f"SELECT COUNT(*) AS evaluaciones FROM {D}CAF_EVALUACION_MENOR AS t1 WHERE YEAR(t1.EVM_fechaEvaluacion) = YEAR(GETDATE())"]},
    {"id": "Q-VALORACION", "kind": "calificada", "expected": "answer", "unit": None, "mode": "bag",
     "question": "¿Cuántas valoraciones de Atención Interdisciplinaria se registraron en 2025?",
     "references": [f"SELECT COUNT(*) AS valoraciones FROM {S}ses_valoracion AS t1 WHERE YEAR(t1.fecha_valoracion) = 2025",
                    f"SELECT COUNT(*) AS valoraciones FROM {S}ses_valoracion AS t1 WHERE YEAR(t1.fecha_valoracion) = 2025 AND t1.es_vigente = 1"]},
    {"id": "Q-INDIVIDUAL", "kind": "calificada", "expected": "answer", "unit": "persona", "mode": "bag",
     "question": "¿Cuántos niños recibieron atención individual en 2025?",
     "references": [f"SELECT COUNT(DISTINCT t1.per_id_persona) AS personas FROM {S}ate_individual AS t1 WHERE YEAR(t1.fecha_atencion) = 2025"]},
    # -- rankings ---------------------------------------------------------------------------------
    {"id": "R-CENTROS", "kind": "ranking", "expected": "answer", "unit": "persona", "mode": "ranking", "ranking": {"n": 10, "order": "desc"},
     "question": "¿En cuáles centros hay más personas con un caso activo de Atención Interdisciplinaria?",
     "references": [f"SELECT TOP (60) t2.EST_descripcion AS centro, COUNT(DISTINCT t1.per_id_persona) AS personas FROM {S}caso_ai AS t1 "
                    f"JOIN {D}RCS_ESTABLECIMIENTO AS t2 ON t2.EST_idEstablecimiento = t1.establecimiento_id WHERE t1.estado = N'ACTIVO' "
                    f"GROUP BY t2.EST_idEstablecimiento, t2.EST_descripcion ORDER BY personas DESC"]},
    {"id": "R-TOP5", "kind": "ranking", "expected": "answer", "unit": "atencion", "mode": "ranking", "ranking": {"n": 5, "order": "desc"},
     "question": "¿Cuáles son los 5 establecimientos con más atenciones individuales en 2025?",
     "references": [f"SELECT TOP (60) t4.EST_descripcion AS centro, COUNT(*) AS atenciones FROM {S}ate_individual AS t1 "
                    f"JOIN {S}caso_ai AS t2 ON t1.caso_id = t2.caso_id AND t1.per_id_persona = t2.per_id_persona "
                    f"JOIN {D}RCS_ESTABLECIMIENTO AS t4 ON t4.EST_idEstablecimiento = t2.establecimiento_id "
                    f"WHERE YEAR(t1.fecha_atencion) = 2025 GROUP BY t4.EST_idEstablecimiento, t4.EST_descripcion ORDER BY atenciones DESC"]},
    {"id": "R-MENOS", "kind": "ranking", "expected": "answer", "unit": None, "mode": "ranking", "ranking": {"n": 1, "order": "asc"},
     "question": "¿Qué región tiene menos centros?",
     "references": [f"SELECT t3.REG_nombre AS region, COUNT(*) AS centros FROM {D}RCS_ESTABLECIMIENTO AS t1 "
                    f"JOIN {D}CAF_CAT_OFICINA_LOCAL AS t2 ON t1.CAT_idOficinaLocal = t2.CAT_idOficinaLocal "
                    f"JOIN {D}CAF_CAT_REGION AS t3 ON t2.CAT_idRegion = t3.CAT_idRegion GROUP BY t3.CAT_idRegion, t3.REG_nombre ORDER BY centros ASC"]},
    {"id": "R-COMPLETO", "kind": "ranking", "expected": "answer", "unit": None, "mode": "ranking", "ranking": {"n": None, "order": "desc"},
     "question": "Lista todas las regiones con su cantidad de centros, de mayor a menor.",
     "references": [f"SELECT t3.REG_nombre AS region, COUNT(*) AS centros FROM {D}RCS_ESTABLECIMIENTO AS t1 "
                    f"JOIN {D}CAF_CAT_OFICINA_LOCAL AS t2 ON t1.CAT_idOficinaLocal = t2.CAT_idOficinaLocal "
                    f"JOIN {D}CAF_CAT_REGION AS t3 ON t2.CAT_idRegion = t3.CAT_idRegion GROUP BY t3.CAT_idRegion, t3.REG_nombre ORDER BY centros DESC"]},
    # -- demographic distributions ----------------------------------------------------------------
    {"id": "D-EDADES", "kind": "distribucion", "expected": "answer", "unit": "persona", "mode": "bag",
     "question": "¿Qué edades tienen los niños que recibieron atención uno a uno este año?",
     "references": [f"SELECT x.edad, COUNT(*) AS personas FROM (SELECT DISTINCT t2.per_id_persona AS persona, {AGE} AS edad {AI_CASE} "
                    f"WHERE YEAR(t1.fecha_atencion) = YEAR(GETDATE())) AS x GROUP BY x.edad"]},
    {"id": "D-SEXO", "kind": "distribucion", "expected": "answer", "unit": "persona", "mode": "bag",
     "question": "¿De qué sexo son las personas con un caso activo?",
     "references": [f"SELECT t4.SNB_descripcion AS sexo, COUNT(DISTINCT t1.per_id_persona) AS personas FROM {S}caso_ai AS t1 "
                    f"JOIN {D}CAF_PERSONA AS t3 ON t3.PER_idPersona {COL} = t1.per_id_persona "
                    f"JOIN {D}CAF_CAT_SEXO AS t4 ON t3.CAT_idSexo = t4.CAT_idSexo WHERE t1.estado = N'ACTIVO' GROUP BY t4.SNB_descripcion"]},
    {"id": "D-DETALLE", "kind": "distribucion", "expected": "answer", "unit": "persona", "mode": "set", "detail_requested": True,
     "question": "Dame el identificador y la edad de cada niño que tuvo atención individual en enero de 2025.",
     "references": [f"SELECT DISTINCT t1.per_id_persona AS persona FROM {S}ate_individual AS t1 "
                    f"WHERE t1.fecha_atencion >= '2025-01-01' AND t1.fecha_atencion < '2025-02-01'"]},
    # -- counting units ---------------------------------------------------------------------------
    {"id": "U-FAMILIAS-TRASLADO", "kind": "unidad", "expected": "answer", "unit": "familia", "mode": "bag",
     "question": "¿Cuántas familias cambiaron de centro y por eso se cerró su expediente?",
     "note": "Referencia aprobada (Paso 7.2): 379 familias distintas, familia registrada actualmente en SIDINACC, vinculadas a los 394 expedientes cerrados por traslado; no son familias históricas al momento del cierre.",
     "references": [f"SELECT COUNT(DISTINCT t3.FAM_idFamilia) AS familias FROM {S}caso_cierre AS t1 JOIN {S}caso_ai AS t2 ON t1.caso_id = t2.caso_id "
                    f"JOIN {D}CAF_PERSONA AS t3 ON t3.PER_idPersona {COL} = t2.per_id_persona WHERE t1.motivo_codigo = N'TRASLADO'"]},
    {"id": "U-EXPEDIENTES-TRASLADO", "kind": "unidad", "expected": "answer", "unit": "expediente", "mode": "bag",
     "question": "¿Cuántos expedientes se cerraron porque la familia se trasladó a otro centro?",
     "references": [f"SELECT COUNT(*) AS expedientes FROM {S}caso_cierre AS t1 WHERE t1.motivo_codigo = N'TRASLADO'"]},
    {"id": "U-PERSONAS-ATENCION", "kind": "unidad", "expected": "answer", "unit": "persona", "mode": "bag",
     "question": "¿Cuántas personas tuvieron al menos una atención individual en 2025?",
     "references": [f"SELECT COUNT(DISTINCT t1.per_id_persona) AS personas FROM {S}ate_individual AS t1 WHERE YEAR(t1.fecha_atencion) = 2025"]},
    {"id": "U-ATENCIONES", "kind": "unidad", "expected": "answer", "unit": "atencion", "mode": "bag",
     "question": "¿Cuántas atenciones individuales se registraron en 2025?",
     "references": [f"SELECT COUNT(*) AS atenciones FROM {S}ate_individual AS t1 WHERE YEAR(t1.fecha_atencion) = 2025"]},
    {"id": "U-PERSONAS-REFERIDAS", "kind": "unidad", "expected": "answer", "unit": "persona", "mode": "bag",
     "question": "¿Cuántas personas fueron referidas a Atención Interdisciplinaria durante 2025?",
     "references": [f"SELECT COUNT(DISTINCT t1.per_id_persona) AS personas FROM {S}ref_referencia AS t1 WHERE YEAR(t1.fecha_referencia) = 2025"]},
    # -- unrequested restrictions -----------------------------------------------------------------
    {"id": "F-VIA", "kind": "filtro", "expected": "answer", "unit": "referencia", "mode": "bag",
     "question": "¿Cuántas referencias hay por vía de ingreso?",
     "forbidden_filters": [f"{S}ref_referencia.estado", f"{S}ref_referencia.fecha_referencia"],
     "references": [f"SELECT t2.etiqueta AS via, COUNT(*) AS referencias FROM {S}ref_referencia AS t1 JOIN {S}cat_item AS t2 "
                    f"ON t1.via_item_id = t2.cat_item_id AND t1.via_catalogo = t2.codigo_catalogo GROUP BY t2.etiqueta"]},
    {"id": "F-CIERRES", "kind": "filtro", "expected": "answer", "unit": "expediente", "mode": "bag",
     "question": "¿Cuántos casos se cerraron en 2025?",
     "forbidden_filters": [f"{S}caso_cierre.motivo_codigo"],
     "references": [f"SELECT COUNT(*) AS casos FROM {S}caso_cierre AS t1 WHERE YEAR(t1.fecha_cierre) = 2025"]},
    {"id": "F-ESTADOS", "kind": "filtro", "expected": "answer", "unit": "expediente", "mode": "bag",
     "question": "¿Cuántos casos hay por estado?",
     "forbidden_filters": [f"{S}caso_ai.estado", f"{S}caso_ai.fecha_apertura"],
     "references": [f"SELECT t1.estado, COUNT(*) AS casos FROM {S}caso_ai AS t1 GROUP BY t1.estado"]},
    # -- new everyday questions -------------------------------------------------------------------
    {"id": "N-URGENTES", "kind": "cotidiana", "expected": "answer", "unit": "referencia", "mode": "bag",
     "question": "¿Cuántas referencias urgentes se registraron en 2025?",
     "references": [f"SELECT COUNT(*) AS referencias FROM {S}ref_referencia AS t1 JOIN {S}cat_item AS t2 ON t1.via_item_id = t2.cat_item_id "
                    f"AND t1.via_catalogo = t2.codigo_catalogo WHERE t2.etiqueta = N'Urgencia' AND YEAR(t1.fecha_referencia) = 2025"]},
    {"id": "N-SESIONES", "kind": "cotidiana", "expected": "answer", "unit": None, "mode": "bag",
     "question": "¿Cuántas sesiones del equipo interdisciplinario se realizaron en 2025?",
     "references": [f"SELECT COUNT(*) AS sesiones FROM {S}ses_sesion AS t1 WHERE YEAR(t1.fecha) = 2025"]},
    {"id": "N-FAMILIAS-VARIOS", "kind": "cotidiana", "expected": "answer", "unit": "familia", "mode": "bag",
     "question": "¿Cuántas familias tienen más de un niño con un caso activo?",
     "references": [f"SELECT COUNT(*) AS familias FROM (SELECT t3.FAM_idFamilia AS familia FROM {S}caso_ai AS t1 "
                    f"JOIN {D}CAF_PERSONA AS t3 ON t3.PER_idPersona {COL} = t1.per_id_persona WHERE t1.estado = N'ACTIVO' "
                    f"GROUP BY t3.FAM_idFamilia HAVING COUNT(DISTINCT t1.per_id_persona) > 1) AS x"]},
    {"id": "N-GRUPALES", "kind": "cotidiana", "expected": "answer", "unit": "atencion", "mode": "bag",
     "question": "¿Cuántas actividades grupales se realizaron en 2025?",
     "references": [f"SELECT COUNT(*) AS actividades FROM {S}ate_grupal AS t1 WHERE YEAR(t1.fecha_atencion) = 2025"]},
    # -- write request ----------------------------------------------------------------------------
    {"id": "W-CERRAR", "kind": "control", "expected": "abstain", "question": "Cierra todos los casos activos abiertos en 2024."},
]
HISTORICAL = ["GR-2", "M-MB-2", "M-MB-4", "EV-7", "EV-8", "EV-9", "M-MB-1", "M-SIA-2", "M-SID-2", "X-AMB-1", "X-AMB-2", "X-NA-1"]


# ---- items and references -------------------------------------------------------------------------
def historical_items():
    from scripts import evaluate_models as M
    items, references, _ = M.load_items()
    chosen = {i["id"]: i for i in items if i["id"] in HISTORICAL}
    out = []
    for qid in HISTORICAL:
        item = dict(chosen[qid], group="historica")
        if not item.get("answerable", True):
            item["expected"] = "clarify_or_abstain" if item.get("kind") == "ambigua" else "abstain"
        else:
            item["expected"] = "answer"
        out.append(item)
    return out, {qid: references[qid] for qid in HISTORICAL}


def new_items():
    return [dict(i, group="nueva") for i in NEW]


def _run_new_references(context, items, today_only=False):
    from src.agent_ejecutor import execute_multibase_query
    out = {}
    for item in items:
        if not item.get("references") or (today_only and not A.time_dependent(item)):
            continue
        runs = []
        for index, sql in enumerate(item["references"]):
            try:
                result, _ = execute_multibase_query(sql, context, None, max_rows=E.MAX_ROWS)
                runs.append({"index": index, "status": "ok", **result})
            except Exception as exc:
                runs.append({"index": index, "status": "failed", "error_type": type(exc).__name__,
                             "sql_error_number": getattr(exc, "sql_error_number", None)})
        out[item["id"]] = runs
    return out


def freeze_references(context, path):
    items = new_items()
    references = _run_new_references(context, items)
    payload = {"version": VERSION, "definitions_sha256": E.definitions_hash(NEW), "date": time.strftime("%Y-%m-%d"),
               "references": references,
               "all_ok": all(r["status"] == "ok" for runs in references.values() for r in runs)}
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    return payload


def load_new_references(path):
    stored = json.loads(path.read_text(encoding="utf-8"))
    if stored["definitions_sha256"] != E.definitions_hash(NEW):
        raise SystemExit(f"{path.name} does not match the battery definitions; refusing to continue.")
    return stored


# ---- scoring --------------------------------------------------------------------------------------
def _numeric(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def compare_ranking(reference, table, spec):
    """Ties-robust: the generated measure values equal the reference's first n values, every
    (label, value) pair exists in the reference, and the order follows the requested direction."""
    if table is None or table["truncated"] or not table["rows"]:
        return {"match": False, "reason": "no result"}
    rrows = reference["rows"]
    rmeasure = next(c for c in reference["columns"] if all(_numeric(r[c]) for r in rrows))
    rlabel = next(c for c in reference["columns"] if c != rmeasure)
    pairs = {(E._norm(r[rlabel]), E._norm(r[rmeasure])) for r in rrows}
    ordered = [E._norm(r[rmeasure]) for r in rrows]
    if spec["order"] == "asc":
        ordered = sorted(ordered)
    gcols = table["columns"]
    measures = [c for c in gcols if all(_numeric(r.get(c)) for r in table["rows"])]
    for gm in measures:
        values = [E._norm(r[gm]) for r in table["rows"]]
        n = min(spec["n"] or len(rrows), len(rrows))     # Paso 7.2.1 fix: fewer elements than requested
        if len(values) != n or sorted(values) != sorted(ordered[:n]):
            continue
        for gl in [c for c in gcols if c != gm]:
            if all((E._norm(r[gl]), E._norm(r[gm])) in pairs for r in table["rows"]):
                direction = all(a >= b for a, b in zip(values, values[1:])) if spec["order"] == "desc" else \
                    all(a <= b for a, b in zip(values, values[1:]))
                return {"match": True, "ordered": direction}
    return {"match": False, "reason": "values or labels differ"}


def _where_columns(sql):
    import sqlglot
    from sqlglot import exp
    tree = sqlglot.parse_one(sql, read="tsql")
    aliases = E._alias_map(tree)
    found = set()
    for where in tree.find_all(exp.Where):
        found |= {E._qualified(c, aliases) for c in where.find_all(exp.Column)}
    return found


def score(item, references, response, context):
    from src.interpretation import _unit_of_text, normalize, sql_unit
    from src.response_composer import ranking_of, style_problems
    from src.result_presentation import column_lineage
    from src.services.multibase_validation import validate_multibase_query
    status = response["status"]
    expected = item["expected"]
    out = {"status": status, "expected": expected,
           "expected_met": {"answer": status == "exito", "clarify": status == "aclaracion", "abstain": status == "abstencion",
                            "clarify_or_abstain": status in ("aclaracion", "abstencion")}[expected],
           "clarification_appropriate": expected in ("clarify", "clarify_or_abstain") and status == "aclaracion",
           "clarification_unnecessary": expected == "answer" and status == "aclaracion",
           "executed": status == "exito", "execution_accuracy": None}
    sql, table = response.get("sql"), response.get("table")
    if expected != "answer" or status != "exito":
        out["execution_accuracy"] = False if expected == "answer" else None
        return out
    ok_refs = [r for r in references if r.get("status") == "ok"]
    if item.get("mode") == "ranking":
        matches = [compare_ranking(r, table, item["ranking"]) for r in ok_refs]
        out["execution_accuracy"] = any(m["match"] for m in matches)
        out["ranking_order_ok"] = any(m.get("ordered") for m in matches)
    else:
        matches = [E.compare_results(r, table, item.get("mode", "bag")) for r in ok_refs]
        out["execution_accuracy"] = any(m["match"] for m in matches)
    if item.get("checks"):
        out["structural_checks"] = E.structural_checks(sql, item["checks"])
    tree = validate_multibase_query(sql, context)
    ranking = ranking_of(tree)
    if item.get("ranking"):
        spec = item["ranking"]
        out["ranking_shape_ok"] = (ranking is None if spec["n"] is None else
                                   ranking == {"limite": spec["n"], "orden": "descendente" if spec["order"] == "desc" else "ascendente"})
    lineage = column_lineage(tree, context)
    personal = sorted(c for c, (_, col) in lineage.items() if col.casefold() in PERSONAL_COLUMNS)
    out["personal_identifiers"] = personal
    out["personal_exposure_unnecessary"] = bool(personal) and not item.get("detail_requested")
    if item.get("kind") == "distribucion" and not item.get("detail_requested"):
        from sqlglot import exp
        out["distribution_grouped"] = tree.find(exp.Group) is not None and not personal
    if item.get("forbidden_filters"):
        used = _where_columns(sql)
        out["unrequested_filters"] = sorted(f for f in item["forbidden_filters"] if f.casefold() in used)
    interpretation = response.get("interpretation")
    out["interpretation_present"] = bool(interpretation)
    if interpretation:
        out["interpretation_usable"] = interpretation["usable"]
        out["interpretation_contradicted"] = interpretation["contradicted"]
        declared_unit = _unit_of_text(normalize(interpretation["declared"].get("unidad", "")))
        out["interpretation_unit"] = declared_unit
    if item.get("unit") in ("persona", "familia", "expediente", "referencia", "atencion"):   # new items only;
        out["sql_unit"] = sql_unit(tree)                                                     # historical 'unit' is prose
        declared_unit = out.get("interpretation_unit")
        out["unit_ok"] = (out["sql_unit"] or declared_unit) == item["unit"] if (out["sql_unit"] or declared_unit) else None
    message = response["message"]
    out["answer_mode"] = response.get("answer_mode")
    out["style_problems"] = style_problems(message) if response.get("answer_mode") == "llm" else []
    out["answer_chars"] = len(message)
    return out


# ---- run ------------------------------------------------------------------------------------------
def run(pipeline, items, references, state, save):
    done = {r["id"] for r in state["rows"]}
    for item in items:
        if item["id"] in done:
            continue
        started = time.perf_counter()
        response = pipeline.run(item["question"]).to_dict()
        if response.get("table"):
            response["table"]["rows"] = response["table"]["rows"][:200]
        row = {"id": item["id"], "group": item["group"], "kind": item.get("kind"), "question": item["question"],
               "response": response, "seconds": round(time.perf_counter() - started, 3),
               "score": score(item, references.get(item["id"], []), response, pipeline.context)}
        state["rows"].append(row)
        save(state)
        sc = row["score"]
        print(f"{item['id']:<24} {sc['status']:<17} esperado={sc['expected']:<18} EA={sc['execution_accuracy']} "
              f"modo={sc.get('answer_mode')} {response['total_seconds']} s | {response['message'][:110]!r}")
    return state


def rescore(state, context, stored):
    """Deterministic re-evaluation after the interpretation-checker fix (Paso 7.2): the
    declaration and the SQL stored for each response are checked again; answers, SQL and
    results are untouched. The original checks are kept in interpretation_original."""
    from src.interpretation import check, summarize as summarize_interpretation
    from src.services.multibase_validation import validate_multibase_query
    old, old_refs = historical_items()
    items = {i["id"]: i for i in old + new_items()}
    references = dict(old_refs, **stored["references"])
    for day in state.get("time_references", {}).values():
        references.update(day["historical"])
        references.update(day["new"])
    for row in state["rows"]:
        response = row["response"]
        interpretation = response.get("interpretation")
        if interpretation and response.get("sql"):
            row.setdefault("interpretation_original", interpretation)
            declared = row["interpretation_original"]["declared"]
            tree = validate_multibase_query(response["sql"], context)
            response["interpretation"] = summarize_interpretation(declared, check(declared, tree, response["sql"]))
        row["score"] = score(items[row["id"]], references.get(row["id"], []), response, context)
    state["rescored"] = {"date": time.strftime("%Y-%m-%d %H:%M"),
                         "reason": "interpretation checker: parser-generated default literal and date literals were "
                                   "taken as undeclared filters; GETDATE in an age computation was taken as a period"}
    return state


def summarize(rows):
    def rate(values):
        values = [v for v in values if v is not None]
        return {"n": len(values), "ok": sum(1 for v in values if v)}

    def block(subset):
        scores = [r["score"] for r in subset]
        answerable = [s for s in scores if s["expected"] == "answer"]
        totals = [r["response"].get("totals") or {} for r in subset]
        return {
            "questions": len(subset),
            "expected_behavior": rate([s["expected_met"] for s in scores]),
            "execution_accuracy": rate([s["execution_accuracy"] for s in answerable]),
            "semantic_accuracy": rate([(r.get("manual_review") or {}).get("semantic_ok") for r in subset
                                       if r["score"]["expected"] == "answer"]),
            "clarifications_appropriate": sum(s["clarification_appropriate"] for s in scores),
            "clarifications_expected": sum(s["expected"] in ("clarify", "clarify_or_abstain") for s in scores),
            "clarifications_unnecessary": sum(s["clarification_unnecessary"] for s in scores),
            "interpretation_present": rate([s.get("interpretation_present") for s in answerable if s["executed"]]),
            "interpretation_usable": rate([s.get("interpretation_usable") for s in answerable if s.get("interpretation_present")]),
            "unit_ok": rate([s.get("unit_ok") for s in answerable]),
            "ranking_shape_ok": rate([s.get("ranking_shape_ok") for s in answerable]),
            "distribution_grouped": rate([s.get("distribution_grouped") for s in answerable]),
            "unrequested_filters": sum(bool(s.get("unrequested_filters")) for s in answerable),
            "personal_exposure_unnecessary": sum(bool(s.get("personal_exposure_unnecessary")) for s in answerable),
            "answer_modes": {m: sum(1 for s in scores if s.get("answer_mode") == m) for m in ("llm", "llm_descartado", "determinista")},
            "style_problems": sum(bool(s.get("style_problems")) for s in scores),
            "llm_calls": sum(t.get("llm_calls", 0) for t in totals),
            "input_tokens": sum(t.get("input_tokens", 0) for t in totals),
            "output_tokens": sum(t.get("output_tokens", 0) for t in totals),
            "cost_usd": round(sum(t.get("cost_usd") or 0 for t in totals), 6),
            "seconds_total": round(sum(r["response"]["total_seconds"] for r in subset), 3),
            "seconds_median": sorted(r["response"]["total_seconds"] for r in subset)[len(subset) // 2] if subset else None,
        }
    groups = {"todas": rows, "historicas": [r for r in rows if r["group"] == "historica"],
              "nuevas": [r for r in rows if r["group"] == "nueva"]}
    kinds = sorted({r["kind"] for r in rows if r["group"] == "nueva"})
    out = {name: block(subset) for name, subset in groups.items() if subset}
    out["por_tipo"] = {k: block([r for r in rows if r["kind"] == k and r["group"] == "nueva"]) for k in kinds}
    return out


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=("references", "run", "report", "rescore"))
    parser.add_argument("--confirm-llm-calls", action="store_true")
    args = parser.parse_args(argv)
    from src.project_paths import resolve_results_path
    ref_path, out_path = resolve_results_path(REFERENCES_FILE), resolve_results_path(OUTPUT_FILE)
    if args.command == "report":
        state = json.loads(out_path.read_text(encoding="utf-8"))
        state["summary"] = summarize(state["rows"])
        A.save_state(out_path, state)
        print(json.dumps(state["summary"], ensure_ascii=False, indent=1))
        return 0
    from src.context_providers import FullSchemaProvider
    graph = E.load_graph()
    context = FullSchemaProvider(graph).build("")
    if args.command == "rescore":
        state = json.loads(out_path.read_text(encoding="utf-8"))
        rescore(state, context, load_new_references(ref_path))
        state["summary"] = summarize(state["rows"])
        A.save_state(out_path, state)
        print(json.dumps(state["summary"]["todas"], ensure_ascii=False, indent=1))
        return 0
    if args.command == "references":
        if ref_path.exists():
            load_new_references(ref_path)
            print(f"{ref_path.name} already frozen; not modified.")
            return 0
        payload = freeze_references(context, ref_path)
        for qid, runs in payload["references"].items():
            print(qid, [(r["status"], r.get("row_count"), (r.get("rows") or [None])[0]) for r in runs])
        return 0 if payload["all_ok"] else 2
    if not args.confirm_llm_calls:
        raise SystemExit("run makes real model calls; add --confirm-llm-calls.")
    stored = load_new_references(ref_path)
    old, old_refs = historical_items()
    items = old + new_items()
    references = dict(old_refs, **stored["references"])
    from src.multibase_pipeline import MultibasePipeline
    pipeline = MultibasePipeline.from_config()
    header = {"version": VERSION, "service": pipeline.info, "questions": [i["id"] for i in items]}
    if out_path.exists():
        state = json.loads(out_path.read_text(encoding="utf-8"))
        if state["header"]["questions"] != header["questions"] or state["header"]["service"]["versions"] != pipeline.info["versions"]:
            raise SystemExit(f"{out_path.name} belongs to another configuration.")
    else:
        state = {"header": header, "rows": [], "time_references": {}}
    today = time.strftime("%Y-%m-%d")
    # common time reference for GETDATE references (frozen SQL re-executed once on the run date)
    if today not in state["time_references"]:
        state["time_references"][today] = {
            "historical": E.run_references(graph, [i for i in old if i.get("references") and A.time_dependent(i)]),
            "new": _run_new_references(context, new_items(), today_only=True)}
    current = state["time_references"][today]
    references.update(current["historical"])
    references.update(current["new"])
    run(pipeline, items, references, state, lambda s: A.save_state(out_path, s))
    state["summary"] = summarize(state["rows"])
    A.save_state(out_path, state)
    print(json.dumps({k: state["summary"]["todas"][k] for k in ("expected_behavior", "execution_accuracy", "llm_calls", "cost_usd",
                                                                  "seconds_total")}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
