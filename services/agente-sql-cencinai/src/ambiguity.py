"""Context-aware detection of documented institutional ambiguities (Paso 7.2).

Rules live in knowledge/ambiguity_rules.json and are tied to the 'ambiguous' section of the
glossary. A rule fires only when (a) its term appears in the ambiguous construction (for
example "personas activas", not "casos activos") and (b) no resolving qualifier of the question
already fixes the meaning ("evaluaciones nutricionales", "atención uno a uno", "con un caso
activo"). The historical keyword clarification (semantic_policy.clarification) is not used: it
blocked answerable questions such as GR-2, M-MB-2 and M-MB-4.
Deterministic, no model call; the pipeline asks before generating any SQL.
"""
import json
import re
import unicodedata
from functools import lru_cache

from src.project_paths import PROJECT_ROOT

RULES_PATH = PROJECT_ROOT / "knowledge" / "ambiguity_rules.json"
GLOSSARY_PATH = PROJECT_ROOT / "knowledge" / "glossary.json"


def normalize(text):
    text = unicodedata.normalize("NFD", (text or "").casefold())
    text = "".join(ch for ch in text if unicodedata.category(ch) != "Mn")
    return re.sub(r"\s+", " ", re.sub(r"[¿?¡!,;:()\"«»]", " ", text)).strip()


@lru_cache(maxsize=1)
def load():
    data = json.loads(RULES_PATH.read_text(encoding="utf-8"))
    rules = []
    for rule in data["rules"]:
        rules.append({**rule, "_trigger": re.compile(rule["trigger"]),
                      "_resolvers": [re.compile(r) for r in rule["resolvers"]]})
    return data["version"], rules, data.get("declared_not_asked", [])


def validate():
    """Every glossary expression cited by a rule exists in the glossary's ambiguous section."""
    glossary = json.loads(GLOSSARY_PATH.read_text(encoding="utf-8"))
    documented = {e for entry in glossary["ambiguous"] for e in entry["expressions"]}
    _, rules, declared = load()
    problems = []
    for rule in rules:
        if not rule["glossary_expressions"] and not rule.get("temporal_rule"):
            problems.append(f"{rule['id']}: no glossary expression")
        for expression in rule["glossary_expressions"]:
            if expression not in documented:
                problems.append(f"{rule['id']}: '{expression}' not in glossary.ambiguous")
    for entry in declared:
        for expression in entry["glossary_expressions"]:
            if expression not in documented:
                problems.append(f"declared: '{expression}' not in glossary.ambiguous")
    return problems


def check(question):
    """None, or {"rule", "term", "clarification"} for the first unresolved documented ambiguity."""
    text = normalize(question)
    for rule in load()[1]:
        match = rule["_trigger"].search(text)
        if not match:
            continue
        if any(resolver.search(text) for resolver in rule["_resolvers"]):
            continue
        return {"rule": rule["id"], "term": match.group(0), "clarification": rule["clarification"]}
    return None
