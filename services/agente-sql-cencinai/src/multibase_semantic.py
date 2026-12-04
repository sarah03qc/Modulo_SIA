"""Build a review-only multibase catalog from schema and curated evidence."""
import copy
import json
from collections import Counter

from src.project_paths import ARTIFACTS_DIR, PROJECT_ROOT

OUTPUT = ARTIFACTS_DIR / "multibase"
KNOWLEDGE = PROJECT_ROOT / "src" / "knowledge" / "sia_multibase_semantics.json"


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path, value):
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temp.replace(path)


def build_proposal(raw, knowledge):
    """Overlay semantic fields only. Never overwrite technical metadata."""
    if set(knowledge) != set(raw):
        raise ValueError(f"Knowledge coverage mismatch: {sorted(set(raw) ^ set(knowledge))}")
    proposal = copy.deepcopy(raw)
    for name, info in proposal.items():
        semantic = knowledge[name]
        descriptions = semantic["columns"]
        known = {c["name"] for c in info["columns"]}
        if set(descriptions) - known:
            raise ValueError(f"Unknown columns: {name}: {set(descriptions) - known}")
        info.update(description=semantic["description"],
                    example_questions=semantic.get("examples", []),
                    status="pending_review",
                    recovery_active=semantic.get("recovery_active", True),
                    evidence=semantic.get("evidence", []))
        for key, value in semantic.items():
            if key not in {"description", "columns", "examples", "status", "example_questions", "recovery_active", "evidence"}:
                if key in raw[name]:
                    raise ValueError(f"Semantic field conflicts with metadata: {name}.{key}")
                info[key] = copy.deepcopy(value)
        for col in info["columns"]:
            col["description"] = descriptions.get(col["name"]) or (
                "NEEDS_VALIDATION: significado funcional no confirmado; "
                "conservar el tipo y nulabilidad declarados sin inferir reglas."
            )
    return proposal


def review_text(proposal, relations):
    from src.enrich_with_LLM_langchain import fingerprint
    lines = ["# Catálogo semántico multibase — revisión", "",
             "**Propuesta de desarrollo: PENDING_USER_APPROVAL. No activa.**",
             "El campo recovery_active indica elegibilidad semántica propuesta, no aprobación ni autorización para acceder a datos.",
             "", f"Huella del catálogo: {fingerprint(proposal)}",
             f"Huella de relaciones: {fingerprint(relations)}", "",
             "## Cobertura", ""]
    for db in sorted({v["database"] for v in proposal.values()}):
        objects = [v for v in proposal.values() if v["database"] == db]
        lines.append(f"- {db}: {len(objects)} objetos; {sum(v['recovery_active'] for v in objects)} elegibles.")
    constraints = [fk for info in proposal.values() for fk in info["foreign_key_constraints"]]
    pairs = sum(len(info["foreign_keys"]) for info in proposal.values())
    composites = sum(len(fk["columns"]) > 1 for fk in constraints)
    lines.extend(["", f"- Relaciones físicas conservadas por objeto: {len(constraints)} FK, "
                  f"{composites} compuestas, {pairs} pares de columnas.",
                  "- No ejecutar scripts.approve_catalog: es exclusivo del catálogo histórico.",
                  "", "## Relaciones lógicas (archivo separado)", ""])
    for rel in relations:
        lines.extend(["```json", json.dumps(rel, ensure_ascii=False, indent=2), "```", ""])
    for name, info in proposal.items():
        lines.extend([f"## {name}", "", info["description"],
                      f"- Elegible: {info['recovery_active']}"])
        if info.get("exclusion_reason"):
            lines.append(f"- Exclusión: {info['exclusion_reason']}")
        lines.extend(f"- Fuente: {item}" for item in info["evidence"])
        for note in info.get("review_notes", []):
            lines.append(f"- Revisión: {note}")
        lines.extend(["", "### Columnas", ""])
        lines.extend(f"- {col['name']}: {col['description']}" for col in info["columns"])
        lines.extend(["", "### Ejemplos", ""])
        lines.extend(f"- {q}" for q in info["example_questions"])
        lines.append("")
    return "\n".join(lines)


def validate_relations(raw, relations):
    """Fail closed for nonexistent objects/columns and unverified enabled links."""
    columns = {name: {c["name"] for c in info["columns"]} for name, info in raw.items()}
    seen = set()
    for relation in relations:
        source, target = relation["from_table"], relation["to_table"]
        pairs = tuple((p["from_column"], p["to_column"]) for p in relation["column_pairs"])
        key = (source, target, pairs)
        if not pairs or key in seen or source not in columns or target not in columns:
            raise ValueError("Invalid or duplicate semantic relationship")
        seen.add(key)
        if any(a not in columns[source] or b not in columns[target] for a, b in pairs):
            raise ValueError("Semantic relationship references unknown column")
        if relation["enabled"] and relation["status"] not in {"verified", "historically_approved"}:
            raise ValueError("Unverified relationship cannot be enabled")


def main():
    from src.multibase_history import reuse_history, logical_relationships
    raw = read_json(OUTPUT / "catalog_raw.json")
    knowledge = read_json(KNOWLEDGE)
    history = reuse_history(raw)
    if set(history) & set(knowledge):
        raise ValueError("Overlapping semantic sources")
    proposal = build_proposal(raw, {**knowledge, **history})
    relations = logical_relationships(raw)
    validate_relations(raw, relations)
    write_json(OUTPUT / "catalog_pending.json", proposal)
    write_json(OUTPUT / "semantic_relationships.json", relations)
    (OUTPUT / "semantic_review.md").write_text(review_text(proposal, relations), encoding="utf-8")
    print("Propuesta multibase NO aprobada:", dict(Counter(v["database"] for v in proposal.values())))
    print("Review: artifacts/multibase/semantic_review.md")


if __name__ == "__main__":
    main()
