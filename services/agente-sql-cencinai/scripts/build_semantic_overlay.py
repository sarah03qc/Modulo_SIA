"""Paso 5.4.1 - build the semantic overlay and the audit report (no LLM, no SQL Server).

Corrections are derived deterministically from the verified graph (enabled relations are the
source of truth) plus a short list of reviewed textual corrections. Writes:
  knowledge/semantic_overlay.json   versioned corrections (old text, new text, justification)
  results/semantic_audit.json       findings before/after, overlay summary, context sizes
Usage (from services/agente-sql-cencinai): python -m scripts.build_semantic_overlay
"""
import json
import re
import sys
from collections import deque
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

VERSION = "7.2.1-1"          # 5.4.1-1 kept in knowledge/history/semantic_overlay-5.4.1-1.json
S, D = "SIA_CENCINAI.dbo.", "SIDINACC_LOCAL.dbo."
PERSON = D + "CAF_PERSONA"
SCOPE_TARGETS = {"establecimiento_id": D + "RCS_ESTABLECIMIENTO", "oficina_local_id": D + "CAF_CAT_OFICINA_LOCAL",
                 "region_id": D + "CAF_CAT_REGION"}
_REFERENCE = re.compile(r"Referencia a (\w+)\.dbo\.(\w+)\.(\w+); respetar todos los pares de la restricción si es compuesta\.")


def _short(table):
    return table.split(".")[-1]


def _hop(relation):
    pairs = relation["column_pairs"]
    text = " + ".join(p["from_column"] for p in pairs)
    notes = []
    if len(pairs) > 1:
        notes.append(f"clave compuesta {text}")
    if relation.get("collation"):
        notes.append("COLLATE")
    return f" ({', '.join(notes)})" if notes else ""


PERSON_COLUMNS = {"per_id_persona", "per_idpersona"}


def person_relations(relations_by_pair):
    """Only relations that carry the person identifier (identity routes), so the suggested
    path keeps the same person (e.g. not ref_referencia → caso_ai through referencia_id)."""
    out = {}
    for pair, rels in relations_by_pair.items():
        kept = [r for r in rels if any({p["from_column"].casefold(), p["to_column"].casefold()} & PERSON_COLUMNS
                                       for p in r["column_pairs"])]
        if kept:
            out[pair] = sorted(kept, key=lambda r: len(r["column_pairs"]))
    return out


def authorized_path(graph, relations_by_pair, start, goal):
    """Shortest path of enabled relations (undirected) from start to goal, as text. Ties are
    broken by the simplest hop (fewest column pairs), then by name."""
    neighbours = {}
    for (a, b), rels in relations_by_pair.items():
        width = len(rels[0]["column_pairs"])
        neighbours.setdefault(a, {})[b] = width
        neighbours.setdefault(b, {})[a] = width
    queue, previous = deque([start]), {start: None}
    while queue:
        node = queue.popleft()
        if node == goal:
            break
        for nxt in sorted(neighbours.get(node, {}), key=lambda n: (neighbours[node][n], n)):
            if nxt not in previous:
                previous[nxt] = node
                queue.append(nxt)
    if goal not in previous:
        return None
    nodes = [goal]
    while previous[nodes[-1]] is not None:
        nodes.append(previous[nodes[-1]])
    nodes.reverse()
    parts = [_short(nodes[0])]
    for a, b in zip(nodes, nodes[1:]):
        rel = relations_by_pair.get((a, b)) or relations_by_pair.get((b, a))
        parts.append(f"{_short(b)}{_hop(rel[0])}")
    return " → ".join(parts)


def relations_by_pair(graph):
    from src.services.explorer_tools import _edge_relations
    out = {}
    tables = sorted(graph)
    for i, a in enumerate(tables):
        for b in tables[i + 1:]:
            rels = _edge_relations(graph, a, b)
            if rels:
                # prefer the relation that carries per_id_persona or the shortest one
                rels = sorted(rels, key=lambda r: (not any("per_id_persona" in p["from_column"].casefold()
                                                            for p in r["column_pairs"]), len(r["column_pairs"])))
                out[(a, b)] = rels
    return out


def build(graph):
    from src.multibase_context import _entity
    from src.semantic_overlay import column_relations
    relations = column_relations(graph)
    pairs = relations_by_pair(graph)
    corrections = []

    def add(category, target, table, column, old, new, justification, evidence="verificado"):
        corrections.append({"id": f"{category}:{_short(table)}{'.' + column if column else ''}", "category": category,
                            "target": target, "table": table, "column": column, "old": old, "new": new,
                            "justification": justification, "evidence": evidence})

    for table in sorted(graph):
        entity = _entity(graph, table)
        for column in entity["columns"]:
            name, old = column["name"], column.get("description") or ""
            related = relations.get((table, name), [])
            partners = {r["to_table"] if r["from_table"] == table else r["from_table"] for r in related}
            # C1 identity vs relation: per_id_persona without an enabled relation to CAF_PERSONA
            if name == "per_id_persona" and "CAF_PERSONA" in old and PERSON not in partners:
                path = authorized_path(graph, person_relations(pairs), table, PERSON)
                route = (f"Ruta autorizada: {path}." if path
                         else "La entidad no tiene relaciones autorizadas: no unir por esta columna.")
                add("identidad_sin_relacion", "column", table, name, old,
                    "Identificador institucional de persona (mismo concepto que CAF_PERSONA.PER_idPersona); sin relación "
                    f"autorizada directa con CAF_PERSONA. {route}",
                    "La descripción decía 'vinculado a CAF_PERSONA.PER_idPersona', pero el grafo no habilita esa relación "
                    f"desde {_short(table)}; solo caso_ai y vinculo_persona tienen relación verificada (con COLLATE).")
                continue
            # C2 composite / single references stated explicitly from the graph
            match = _REFERENCE.fullmatch(old)
            if match:
                target_table = f"{match.group(1)}.dbo.{match.group(2)}"
                own = [r for r in related if r["from_table"] == table and r["to_table"] == target_table
                       and any(p["from_column"] == name for p in r["column_pairs"])]
                if own:
                    rel = own[0]
                    if len(rel["column_pairs"]) > 1:
                        others = " + ".join(p["from_column"] for p in rel["column_pairs"] if p["from_column"] != name)
                        new = f"ref compuesta {_short(target_table)}.{match.group(3)}, junto con {others}"
                    else:
                        new = f"ref {_short(target_table)}.{match.group(3)}"
                    add("compuesta_explicita", "column", table, name, old, new,
                        "La frase 'respetar todos los pares si es compuesta' no decía si lo era; la serialización compacta "
                        "la reducía a 'ref tabla.columna', sugiriendo una unión por una sola columna. Se indica la "
                        "estructura real de la relación del grafo.")
                    continue
            # C4 operational scope identifiers: same concept as SIDINACC catalogs, relation only where enabled
            base = name.replace("destino_", "")
            if base in SCOPE_TARGETS and table.startswith(S):
                target = SCOPE_TARGETS[base]
                prefix = "Destino del traslado: identificador" if name.startswith("destino_") else "Identificador"
                kind = {"establecimiento_id": "establecimiento", "oficina_local_id": "oficina local", "region_id": "región"}[base]
                from src.territorial_relations import DESCRIPTIONS as REGISTERED
                if (_short(table), name) in REGISTERED and target in partners:
                    # Paso 7.2.1: approved territorial scope registered at referral time
                    add("relacion_registrada", "column", table, name, old, REGISTERED[(_short(table), name)],
                        "Relación verified_logical aprobada en el Paso 7.2.1: el backend copia al caso el ámbito de la "
                        "referencia, tomado de SIDINACC al referir. Significa el ámbito registrado, no necesariamente la "
                        "ubicación actual (establecimiento → oficina local → región). Evidencia: "
                        "docs/PASO-7.2-REFINAMIENTO-FUNCIONAL.md §2.")
                    continue
                if target in partners:
                    new = f"{prefix} de {kind} del ámbito operativo; relación autorizada con {_short(target)}."
                else:
                    new = f"{prefix} de {kind} del ámbito operativo; sin relación autorizada con {_short(target)}."
                if new != old:
                    add("identificador_sin_relacion" if target not in partners else "relacion_explicita", "column",
                        table, name, old, new,
                        "Mismo concepto que la clave del catálogo de SIDINACC; el grafo habilita caso_ai.establecimiento_id "
                        "→ RCS_ESTABLECIMIENTO y, desde el Paso 7.2.1, la oficina y la región registradas de caso_ai y "
                        "ref_referencia. En las demás entidades la oficina y la región institucionales se obtienen por "
                        "establecimiento → oficina local → región.")
    # C3 descriptions that deny relations approved in the graph
    reviewed = {
        (D + "CAF_CAT_OFICINA_LOCAL", "CAT_idRegion"):
            "Identificador de la región a la que pertenece la oficina local; enlace aprobado (inferido, no FK física) "
            "con CAF_CAT_REGION.CAT_idRegion.",
        (D + "RCS_ESTABLECIMIENTO", "CAT_idOficinaLocal"):
            "Identificador de la oficina local asociada; enlace aprobado (inferido, no FK física) con "
            "CAF_CAT_OFICINA_LOCAL.CAT_idOficinaLocal.",
        (D + "CAF_PERSONA", "FAM_idFamilia"):
            "Identificador de la familia a la que pertenece la persona; relación declarada con CAF_FAMILIA.FAM_idFamilia.",
        (D + "CAF_PERSONA_DETALLE", "EST_idEstablecimientoActual"):
            "Identificador del establecimiento actual del registro; enlace aprobado (inferido, no FK física) con "
            "RCS_ESTABLECIMIENTO.EST_idEstablecimiento. El significado exacto del valor no está confirmado; puede ser nulo.",
        (D + "RCS_PERIODO", "RCS_periodoAnterior"):
            "Período anterior; enlace aprobado (inferido, no FK física) con RCS_PERIODO.RCS_idPeriodo (autorrelación). "
            "Puede ser NULL. No define un período vigente.",
    }
    for (table, column), new in reviewed.items():
        old = next(c.get("description") or "" for c in _entity(graph, table)["columns"] if c["name"] == column)
        rel = relations.get((table, column), [])
        add("relacion_negada", "column", table, column, old, new,
            f"La descripción negaba o ponía en duda una relación que el grafo habilita ({rel[0]['kind']}).")
    old = _entity(graph, D + "RCS_PERIODO")["description"]
    add("relacion_negada", "entity", D + "RCS_PERIODO", None, old,
        old.replace("La columna RCS_periodoAnterior sugiere una relación con otro período, pero su significado exacto no "
                    "está garantizado por la metadata.",
                    "RCS_periodoAnterior tiene un enlace aprobado (inferido) con el período anterior; no define un período vigente."),
        "La descripción de la entidad ponía en duda la autorrelación aprobada en el grafo.")
    # C5 historical state vs current state
    old = next(c["description"] for c in _entity(graph, S + "caso_estado_historial")["columns"] if c["name"] == "estado")
    add("estado_historico", "column", S + "caso_estado_historial", "estado", old,
        "Estado del caso registrado en este cambio histórico; no es el estado vigente (usar caso_ai.estado).",
        "La descripción genérica no distinguía historia y estado vigente, aunque la entidad lo advierte; contar casos "
        "por estado en el historial produce 'alguna vez ACTIVO' en lugar del estado actual.", "inferencia")
    rules = [
        {"old": "Si se pregunta por activos, eliminados, vigentes o período actual, solicitar aclaración de la regla, sin adivinar.",
         "new": "Si se pregunta por activos, eliminados, vigentes o período actual según indicadores de SIDINACC sin semántica "
                "confirmada (BIT_eliminado, FAD_inActiva, EST_inActivo, RCS_idPeriodo), solicitar aclaración; los estados "
                "documentados con valores (por ejemplo caso_ai.estado ACTIVO/CERRADO) se usan cuando la pregunta los pide.",
         "justification": "La regla general contradecía estados documentados en SIA (caso_ai.estado), lo que provocaba "
                          "aclaraciones innecesarias sobre casos activos o expedientes sin cerrar."},
        {"old": "No hay regla de período vigente. No usar MAX(RCS_idPeriodo), 2026 ni la fecha del sistema como período actual implícito.",
         "new": "No hay regla de período vigente. No usar MAX(RCS_idPeriodo), un año fijo ni la fecha del sistema como "
                "RCS_idPeriodo actual implícito; las expresiones de calendario explícitas ('este año') se aplican sobre la "
                "fecha funcional de la entidad.",
         "justification": "La regla prohibía la fecha de ejecución en general y contradecía el glosario temporal para "
                          "fechas funcionales de SIA (fecha_atencion, fecha_referencia)."},
    ]
    return {"version": VERSION, "description": "Capa semántica versionada: corrige descripciones que contradicen las "
            "relaciones habilitadas del grafo. No crea ni habilita relaciones. 7.2.1-1: describe el ámbito registrado "
            "(oficina_local_id, region_id) de caso_ai y ref_referencia con su relación aprobada en el Paso 7.2.1.",
            "corrections": corrections, "rules": rules}


def _key(table):
    return {"RCS_ESTABLECIMIENTO": "EST_idEstablecimiento", "CAF_CAT_OFICINA_LOCAL": "CAT_idOficinaLocal",
            "CAF_CAT_REGION": "CAT_idRegion"}[_short(table)]


def context_sizes():
    """Full-schema generator request before (5.3.1) and after (overlay + prompt 5.4.1)."""
    from scripts.build_full_schema_context import load_verified_graph
    from src.agent_generator_langchain import SQLQueryGeneratorAgent
    from src.multibase_context import full_schema_context
    from scripts.evaluate_architectures import tool_schema_bytes
    graph = load_verified_graph()
    context = full_schema_context(graph, "¿Cuántos casos hay?")
    generator = SQLQueryGeneratorAgent.__new__(SQLQueryGeneratorAgent)
    schema = tool_schema_bytes()
    out = {}
    for label, overlay in (("sin_capa", False), ("con_capa", True)):
        messages = generator.build_multibase_messages(context.question, context, overlay=overlay)
        size = sum(len(m.content.encode("utf-8")) for m in messages) + schema
        out[label] = {"bytes": size, "estimated_tokens": (size + 3) // 4}
    out["delta_bytes"] = out["con_capa"]["bytes"] - out["sin_capa"]["bytes"]
    return out


def main():
    from scripts.build_full_schema_context import load_verified_graph
    from src.project_paths import resolve_results_path
    from src import semantic_knowledge, semantic_overlay
    graph = load_verified_graph()
    overlay = build(graph)
    path = semantic_overlay.OVERLAY_PATH
    path.write_text(json.dumps(overlay, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    semantic_overlay.load.cache_clear()
    glossary = semantic_knowledge.load()[0]
    history = Path(semantic_knowledge.KNOWLEDGE_DIR) / "history" / "glossary-5.3.1-1.json"
    old_glossary = json.loads(history.read_text(encoding="utf-8")) if history.exists() else glossary
    before = semantic_overlay.audit(graph, glossary=old_glossary)
    after = semantic_overlay.audit(graph, overlay=semantic_overlay.load(), glossary=glossary)
    counts = {}
    for c in overlay["corrections"]:
        counts[c["category"]] = counts.get(c["category"], 0) + 1
    report = {"overlay": semantic_overlay.version(), "corrections_by_category": counts,
              "rule_corrections": len(overlay["rules"]), "findings_before": before, "findings_after": after,
              "findings_before_by_category": _count(before), "findings_after_by_category": _count(after),
              "validate": semantic_overlay.validate(graph), "context_sizes": context_sizes()}
    resolve_results_path("semantic_audit.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({k: report[k] for k in ("overlay", "corrections_by_category", "findings_before_by_category",
                                             "findings_after_by_category", "validate", "context_sizes")}, ensure_ascii=False, indent=1))
    return 0 if not after else 2


def _count(findings):
    out = {}
    for f in findings:
        out[f["category"]] = out.get(f["category"], 0) + 1
    return out


if __name__ == "__main__":
    raise SystemExit(main())
