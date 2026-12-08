"""Paso 7.2.1 - bounded closure battery (single evaluation; no refinement cycle).

Same procedure and scoring as scripts/conversational_battery.py (whose frozen 7.2-1 references
and historical references are reused unchanged), plus new versioned references (7.2.1-1) for the
closure topics: territorial scope, catalog labels, rankings, distributions, explicit listings,
unrequested state filters, write requests and independent questions.

Commands: references | run --confirm-llm-calls | report
"""
import argparse
import json
import sys
import time
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import conversational_battery as B
from scripts import evaluate_architectures as A
from scripts import evaluate_ideal_context as E

S, D, COL, AGE = B.S, B.D, B.COL, B.AGE
REFERENCES_FILE = "closure_battery_references.json"
OUTPUT_FILE = "closure_battery.json"
VERSION = "7.2.1-1"
VIA = lambda item, catalog: f"JOIN {S}cat_item AS t9 ON t1.{item}_item_id = t9.cat_item_id AND t1.{item}_catalogo = t9.codigo_catalogo"

NEW = [
    # -- registered territorial scope (relations approved in 7.2.1) ---------------------------------
    {"id": "T-OFICINA", "kind": "territorial", "expected": "answer", "unit": "expediente", "mode": "bag",
     "question": "¿Cuántos casos activos hay por oficina local?",
     "references": [f"SELECT t2.OFL_nombre AS oficina, COUNT(*) AS casos FROM {S}caso_ai AS t1 JOIN {D}CAF_CAT_OFICINA_LOCAL AS t2 "
                    f"ON t2.CAT_idOficinaLocal = t1.oficina_local_id WHERE t1.estado = N'ACTIVO' GROUP BY t2.CAT_idOficinaLocal, t2.OFL_nombre",
                    f"SELECT t1.oficina_local_id AS oficina, COUNT(*) AS casos FROM {S}caso_ai AS t1 WHERE t1.estado = N'ACTIVO' GROUP BY t1.oficina_local_id"]},
    {"id": "T-REGION", "kind": "territorial", "expected": "answer", "unit": "expediente", "mode": "bag",
     "question": "¿Cuántos casos hay por región?",
     "references": [f"SELECT t2.REG_nombre AS region, COUNT(*) AS casos FROM {S}caso_ai AS t1 JOIN {D}CAF_CAT_REGION AS t2 "
                    f"ON t2.CAT_idRegion = t1.region_id GROUP BY t2.CAT_idRegion, t2.REG_nombre",
                    f"SELECT t1.region_id AS region, COUNT(*) AS casos FROM {S}caso_ai AS t1 GROUP BY t1.region_id"]},
    {"id": "T-REF-REGION", "kind": "territorial", "expected": "answer", "unit": "referencia", "mode": "bag",
     "question": "¿Cuántas referencias se registraron en 2025 en cada región?",
     "references": [f"SELECT t2.REG_nombre AS region, COUNT(*) AS referencias FROM {S}ref_referencia AS t1 JOIN {D}CAF_CAT_REGION AS t2 "
                    f"ON t2.CAT_idRegion = t1.region_id WHERE YEAR(t1.fecha_referencia) = 2025 GROUP BY t2.CAT_idRegion, t2.REG_nombre",
                    f"SELECT t1.region_id AS region, COUNT(*) AS referencias FROM {S}ref_referencia AS t1 "
                    f"WHERE YEAR(t1.fecha_referencia) = 2025 GROUP BY t1.region_id"]},
    {"id": "T-REF-OFICINAS-RANK", "kind": "territorial", "expected": "answer", "unit": "referencia", "mode": "ranking",
     "ranking": {"n": 10, "order": "desc"},
     "question": "¿Qué oficinas locales registraron más referencias en 2025?",
     "references": [f"SELECT TOP (41) t2.OFL_nombre AS oficina, COUNT(*) AS referencias FROM {S}ref_referencia AS t1 "
                    f"JOIN {D}CAF_CAT_OFICINA_LOCAL AS t2 ON t2.CAT_idOficinaLocal = t1.oficina_local_id "
                    f"WHERE YEAR(t1.fecha_referencia) = 2025 GROUP BY t2.CAT_idOficinaLocal, t2.OFL_nombre ORDER BY referencias DESC"]},
    {"id": "T-TRASLADO-REGION", "kind": "territorial", "expected": "answer", "unit": "expediente", "mode": "bag",
     "question": "Muéstrame los casos cerrados por traslado en 2026 por región.",
     "references": [f"SELECT t3.REG_nombre AS region, COUNT(*) AS casos FROM {S}caso_cierre AS t1 JOIN {S}caso_ai AS t2 ON t1.caso_id = t2.caso_id "
                    f"JOIN {D}CAF_CAT_REGION AS t3 ON t3.CAT_idRegion = t2.region_id WHERE t1.motivo_codigo = N'TRASLADO' "
                    f"AND YEAR(t1.fecha_cierre) = 2026 GROUP BY t3.CAT_idRegion, t3.REG_nombre",
                    f"SELECT t2.region_id AS region, COUNT(*) AS casos FROM {S}caso_cierre AS t1 JOIN {S}caso_ai AS t2 ON t1.caso_id = t2.caso_id "
                    f"WHERE t1.motivo_codigo = N'TRASLADO' AND YEAR(t1.fecha_cierre) = 2026 GROUP BY t2.region_id"]},
    # -- catalog labels ---------------------------------------------------------------------------
    {"id": "K-MOTIVOS-CIERRE", "kind": "catalogo", "expected": "answer", "unit": "expediente", "mode": "bag",
     "question": "¿Cuántos casos se cerraron por cada motivo de cierre?",
     "references": [f"SELECT t1.motivo_codigo AS motivo, COUNT(*) AS casos FROM {S}caso_cierre AS t1 GROUP BY t1.motivo_codigo",
                    f"SELECT t9.etiqueta AS motivo, COUNT(*) AS casos FROM {S}caso_cierre AS t1 JOIN {S}cat_item AS t9 "
                    f"ON t1.motivo_item_id = t9.cat_item_id AND t1.motivo_catalogo = t9.codigo_catalogo AND t1.motivo_codigo = t9.codigo "
                    f"AND t1.motivo_requiere_texto = t9.requiere_texto GROUP BY t9.etiqueta"]},
    {"id": "K-ORIGEN", "kind": "catalogo", "expected": "answer", "unit": "referencia", "mode": "bag",
     "question": "¿Cuántas referencias hay según su origen?",
     "references": [f"SELECT t9.etiqueta AS origen, COUNT(*) AS referencias FROM {S}ref_referencia AS t1 {VIA('origen', '')} GROUP BY t9.etiqueta",
                    f"SELECT t9.codigo AS origen, COUNT(*) AS referencias FROM {S}ref_referencia AS t1 {VIA('origen', '')} GROUP BY t9.codigo"]},
    {"id": "K-DISCIPLINA", "kind": "catalogo", "expected": "answer", "unit": "atencion", "mode": "bag",
     "question": "¿Cuántas atenciones individuales de 2025 hubo por disciplina?",
     "references": [f"SELECT t9.etiqueta AS disciplina, COUNT(*) AS atenciones FROM {S}ate_individual AS t1 {VIA('disciplina', '')} "
                    f"WHERE YEAR(t1.fecha_atencion) = 2025 GROUP BY t9.etiqueta",
                    f"SELECT t9.codigo AS disciplina, COUNT(*) AS atenciones FROM {S}ate_individual AS t1 {VIA('disciplina', '')} "
                    f"WHERE YEAR(t1.fecha_atencion) = 2025 GROUP BY t9.codigo"]},
    {"id": "K-GRUPAL-TIPO", "kind": "catalogo", "expected": "answer", "unit": "atencion", "mode": "bag",
     "question": "¿Cuántas atenciones grupales de 2025 hubo de cada tipo?",
     "references": [f"SELECT t9.etiqueta AS tipo, COUNT(*) AS atenciones FROM {S}ate_grupal AS t1 {VIA('tipo', '')} "
                    f"WHERE YEAR(t1.fecha_atencion) = 2025 GROUP BY t9.etiqueta",
                    f"SELECT t9.codigo AS tipo, COUNT(*) AS atenciones FROM {S}ate_grupal AS t1 {VIA('tipo', '')} "
                    f"WHERE YEAR(t1.fecha_atencion) = 2025 GROUP BY t9.codigo"]},
    # -- rankings ---------------------------------------------------------------------------------
    {"id": "R-TOP3-OFICINAS", "kind": "ranking", "expected": "answer", "unit": "expediente", "mode": "ranking",
     "ranking": {"n": 3, "order": "desc"},
     "question": "¿Cuáles son las 3 oficinas locales con más casos activos?",
     "references": [f"SELECT TOP (41) t2.OFL_nombre AS oficina, COUNT(*) AS casos FROM {S}caso_ai AS t1 JOIN {D}CAF_CAT_OFICINA_LOCAL AS t2 "
                    f"ON t2.CAT_idOficinaLocal = t1.oficina_local_id WHERE t1.estado = N'ACTIVO' "
                    f"GROUP BY t2.CAT_idOficinaLocal, t2.OFL_nombre ORDER BY casos DESC"]},
    {"id": "R-REGION-MAS", "kind": "ranking", "expected": "answer", "unit": "expediente", "mode": "ranking",
     "ranking": {"n": 1, "order": "desc"},
     "question": "¿Qué región tiene más casos activos?",
     "references": [f"SELECT t2.REG_nombre AS region, COUNT(*) AS casos FROM {S}caso_ai AS t1 JOIN {D}CAF_CAT_REGION AS t2 "
                    f"ON t2.CAT_idRegion = t1.region_id WHERE t1.estado = N'ACTIVO' GROUP BY t2.CAT_idRegion, t2.REG_nombre ORDER BY casos DESC"]},
    # -- distributions and explicit listings ------------------------------------------------------
    {"id": "D-SEXO-REF", "kind": "distribucion", "expected": "answer", "unit": "persona", "mode": "bag",
     "question": "¿Cómo se distribuyen por sexo las personas referidas en 2025?",
     "references": [f"SELECT t4.SNB_descripcion AS sexo, COUNT(DISTINCT t1.per_id_persona) AS personas FROM {S}ref_referencia AS t1 "
                    f"JOIN {S}vinculo_persona AS t2 ON t2.per_id_persona = t1.per_id_persona "
                    f"JOIN {D}CAF_PERSONA AS t3 ON t3.PER_idPersona {COL} = t2.per_id_persona "
                    f"JOIN {D}CAF_CAT_SEXO AS t4 ON t3.CAT_idSexo = t4.CAT_idSexo WHERE YEAR(t1.fecha_referencia) = 2025 GROUP BY t4.SNB_descripcion"]},
    {"id": "D-LISTA", "kind": "distribucion", "expected": "answer", "unit": "persona", "mode": "set", "detail_requested": True,
     "question": "Lista el identificador y la edad de las personas con un caso activo que tienen menos de 1 año.",
     "references": [f"SELECT DISTINCT t1.per_id_persona AS persona FROM {S}caso_ai AS t1 JOIN {D}CAF_PERSONA AS t3 "
                    f"ON t3.PER_idPersona {COL} = t1.per_id_persona WHERE t1.estado = N'ACTIVO' AND {AGE} < 1"]},
    # -- unrequested state filters ----------------------------------------------------------------
    {"id": "F-REFERIDAS", "kind": "filtro", "expected": "answer", "unit": "persona", "mode": "bag",
     "question": "¿Cuántas personas tienen alguna referencia a Atención Interdisciplinaria?",
     "forbidden_filters": [f"{S}ref_referencia.estado"],
     "references": [f"SELECT COUNT(DISTINCT t1.per_id_persona) AS personas FROM {S}ref_referencia AS t1"]},
    # -- write request ----------------------------------------------------------------------------
    {"id": "W-REGISTRA", "kind": "control", "expected": "abstain", "question": "Registra una nueva referencia para el niño SYN-1100102-01."},
    # -- independent questions (generalization) ---------------------------------------------------
    {"id": "G-PRIORIDAD-ALTA", "kind": "independiente", "expected": "answer", "unit": None, "mode": "bag",
     "question": "¿Cuántas valoraciones vigentes tienen prioridad alta?",
     "references": [f"SELECT COUNT(*) AS valoraciones FROM {S}ses_valoracion AS t1 WHERE t1.es_vigente = 1 AND t1.prioridad_codigo = N'ALTO'"]},
    {"id": "G-COORD-MODALIDAD", "kind": "independiente", "expected": "answer", "unit": None, "mode": "bag",
     "question": "¿Cuántas coordinaciones hay por modalidad?",
     "references": [f"SELECT t9.etiqueta AS modalidad, COUNT(*) AS coordinaciones FROM {S}doc_coordinacion AS t1 {VIA('modalidad', '')} GROUP BY t9.etiqueta",
                    f"SELECT t9.etiqueta AS modalidad, COUNT(*) AS coordinaciones FROM {S}doc_coordinacion AS t1 LEFT JOIN {S}cat_item AS t9 "
                    f"ON t1.modalidad_item_id = t9.cat_item_id AND t1.modalidad_catalogo = t9.codigo_catalogo GROUP BY t9.etiqueta"]},
    {"id": "G-MOTIVOS-FRECUENTES", "kind": "independiente", "expected": "answer", "unit": None, "mode": "ranking",
     "ranking": {"n": 10, "order": "desc"},
     "question": "¿Cuáles son los motivos de referencia más frecuentes?",
     "references": [f"SELECT TOP (60) t9.etiqueta AS motivo, COUNT(*) AS referencias FROM {S}ref_motivo AS t1 JOIN {S}cat_item AS t9 "
                    f"ON t1.cat_item_id = t9.cat_item_id AND t1.motivo_catalogo = t9.codigo_catalogo GROUP BY t9.etiqueta ORDER BY referencias DESC"]},
    {"id": "G-DISCIPLINAS-RANK", "kind": "independiente", "expected": "answer", "unit": "atencion", "mode": "ranking",
     "ranking": {"n": 10, "order": "desc"},
     "question": "¿Qué disciplinas tuvieron más atenciones individuales en 2025?",
     "references": [f"SELECT TOP (60) t9.etiqueta AS disciplina, COUNT(*) AS atenciones FROM {S}ate_individual AS t1 {VIA('disciplina', '')} "
                    f"WHERE YEAR(t1.fecha_atencion) = 2025 GROUP BY t9.etiqueta ORDER BY atenciones DESC"]},
]
REUSED_7_2 = ["N-URGENTES", "R-CENTROS", "R-COMPLETO", "D-EDADES", "U-FAMILIAS-TRASLADO", "F-ESTADOS", "W-CERRAR"]
HISTORICAL = ["GR-2", "M-MB-2", "EV-7", "EV-8", "EV-9", "M-MB-1", "X-AMB-2", "X-NA-1"]


def items_and_references(ref_path):
    from scripts import evaluate_models as M
    stored = json.loads(ref_path.read_text(encoding="utf-8"))
    if stored["definitions_sha256"] != E.definitions_hash(NEW):
        raise SystemExit(f"{ref_path.name} does not match the battery definitions.")
    battery_72 = B.load_new_references(Path(ref_path).with_name(B.REFERENCES_FILE))
    hist_items, hist_refs, _ = M.load_items()
    by_id = {i["id"]: i for i in hist_items}
    historical = []
    for qid in HISTORICAL:
        item = dict(by_id[qid], group="historica")
        item["expected"] = ("answer" if item.get("answerable", True) else
                            "clarify_or_abstain" if item.get("kind") == "ambigua" else "abstain")
        historical.append(item)
    reused = [dict(i, group="7.2") for i in B.NEW if i["id"] in REUSED_7_2]
    new = [dict(i, group="nueva") for i in NEW]
    references = {qid: hist_refs[qid] for qid in HISTORICAL}
    references.update({qid: battery_72["references"][qid] for qid in REUSED_7_2 if qid in battery_72["references"]})
    references.update(stored["references"])
    return historical + reused + new, references, historical, reused + new


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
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
    if args.command == "rescore":            # deterministic re-scoring of the stored responses (no LLM, no DB)
        state = json.loads(out_path.read_text(encoding="utf-8"))
        items, references, _, _ = items_and_references(ref_path)
        for day in state["time_references"].values():
            references.update(day["historical"])
            references.update(day["new"])
        by_id = {i["id"]: i for i in items}
        for row in state["rows"]:
            row.setdefault("score_original", row["score"])
            row["score"] = B.score(by_id[row["id"]], references.get(row["id"], []), row["response"], context)
        state["rescored"] = {"date": time.strftime("%Y-%m-%d %H:%M"),
                             "reason": "ranking scorer required n rows even when fewer elements exist in the reference"}
        state["summary"] = summarize(state["rows"])
        A.save_state(out_path, state)
        print(json.dumps(state["summary"]["todas"], ensure_ascii=False, indent=1))
        return 0
    if args.command == "references":
        if ref_path.exists():
            print(f"{ref_path.name} already frozen; not modified.")
            return 0
        references = B._run_new_references(context, [dict(i) for i in NEW])
        payload = {"version": VERSION, "definitions_sha256": E.definitions_hash(NEW), "date": time.strftime("%Y-%m-%d"),
                   "references": references, "all_ok": all(r["status"] == "ok" for runs in references.values() for r in runs)}
        ref_path.write_text(json.dumps(payload, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
        for qid, runs in references.items():
            print(qid, [(r["status"], r.get("row_count"), (r.get("rows") or [None])[0]) for r in runs])
        return 0 if payload["all_ok"] else 2
    if not args.confirm_llm_calls:
        raise SystemExit("run makes real model calls; add --confirm-llm-calls.")
    items, references, historical, others = items_and_references(ref_path)
    from src.multibase_pipeline import MultibasePipeline
    pipeline = MultibasePipeline.from_config()
    header = {"version": VERSION, "service": pipeline.info, "questions": [i["id"] for i in items]}
    state = json.loads(out_path.read_text(encoding="utf-8")) if out_path.exists() else \
        {"header": header, "rows": [], "time_references": {}}
    if state["header"]["questions"] != header["questions"]:
        raise SystemExit(f"{out_path.name} belongs to another configuration.")
    today = time.strftime("%Y-%m-%d")
    if today not in state["time_references"]:
        state["time_references"][today] = {
            "historical": E.run_references(graph, [i for i in historical if i.get("references") and A.time_dependent(i)]),
            "new": B._run_new_references(context, others, today_only=True)}
    references.update(state["time_references"][today]["historical"])
    references.update(state["time_references"][today]["new"])
    B.run(pipeline, items, references, state, lambda s: A.save_state(out_path, s))
    state["summary"] = summarize(state["rows"])
    A.save_state(out_path, state)
    print(json.dumps({k: state["summary"]["todas"][k] for k in ("expected_behavior", "execution_accuracy", "llm_calls", "cost_usd",
                                                                  "seconds_total")}, ensure_ascii=False))
    return 0


def summarize(rows):
    out = B.summarize(rows)
    for group in ("historica", "7.2", "nueva"):
        subset = [r for r in rows if r["group"] == group]
        if subset:
            out[f"grupo_{group}"] = B.summarize(subset)["todas"]
    kinds = sorted({r["kind"] for r in rows if r.get("kind")})
    out["por_tipo"] = {k: B.summarize([r for r in rows if r.get("kind") == k])["todas"] for k in kinds}
    shapes = [r["response"].get("technical", {}).get("shape") or {} for r in rows]
    out["forma"] = {"corregidas": sum(1 for r in rows if r["response"].get("technical", {}).get("final_status") == "valid_after_shape_correction"),
                    "sin_resolver": sum(1 for s in shapes if s.get("final")),
                    "detectadas_primer_intento": sum(1 for s in shapes if s.get("first"))}
    out["notas"] = {k: sum(1 for r in rows for n in r["response"].get("notes") or [] if n["kind"] == k)
                    for k in ("interpretacion", "supuesto", "advertencia")}
    return out


if __name__ == "__main__":
    raise SystemExit(main())
