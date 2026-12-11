"""Authorization matrix of the SQL assistant and data profiles (Paso 7.3.1).

knowledge/authorization/matrix.json classifies every entity of the verified multibase graph
(diagnosis of Paso 7.3, section 4): how its rows reach a territorial anchor, which access each
level has (D detail, A aggregate only, - denied, P pending = denied), the capability that opens
it and which columns never exist for the assistant. validate() checks it against the graph at
start-up: an unclassified entity, an unknown column or a route that is not an enabled relation
stops the service.

A Profile is matrix x verified context: readable entities with their mode, guard columns and the
reduced MultibaseContext given to the generator (RF-107: data selection after authorization).
"""
import json
import re
from dataclasses import dataclass, field

from src.multibase_context import MultibaseContext
from src.project_paths import PROJECT_ROOT

MATRIX_PATH = PROJECT_ROOT / "knowledge" / "authorization" / "matrix.json"
ACCESS_CODES = ("D", "A", "-", "P")
ROUTE_TYPES = ("directa", "via", "via_cualquiera", "catalogo", "catalogo_establecimiento", "catalogo_oficina",
               "catalogo_region", "sidinacc_detalle_familiar", "sidinacc_persona", "sidinacc_familia",
               "sidinacc_persona_periodo", "ninguna")
PERSONAL_CAPABILITY = "person.search"
_IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_CACHE = {}


class MatrixError(RuntimeError):
    """The matrix does not match the verified graph; the service must not start."""


def load(path=None):
    path = path or MATRIX_PATH
    if str(path) not in _CACHE:
        _CACHE[str(path)] = json.loads(open(path, encoding="utf-8").read())
    return _CACHE[str(path)]


def _relation_pairs(context, a, b):
    """Every enabled relation between two entities, as sets of (column of a, column of b)."""
    found = []
    for relation in context.relationships:
        if relation["from_table"] == a and relation["to_table"] == b:
            found.append(({(p["from_column"], p["to_column"]) for p in relation["column_pairs"]}, relation))
        elif relation["from_table"] == b and relation["to_table"] == a:
            found.append(({(p["to_column"], p["from_column"]) for p in relation["column_pairs"]}, relation))
    return found


def relation_for(context, entity, target, pairs):
    """The enabled relation whose pairs are exactly `pairs` (entity column, target column)."""
    wanted = {tuple(p) for p in pairs}
    for candidate, relation in _relation_pairs(context, entity, target):
        if candidate == wanted:
            return relation
    return None


def validate(context, matrix=None, node=None):
    """Problems of the matrix against the verified context (empty list = coherent)."""
    from src.authorization.contract import load_node_contract
    matrix = matrix or load()
    node = node or load_node_contract()
    known_caps = set(node["catalogo_capacidades"]["capacidades"])
    problems = []
    entities = matrix.get("entidades", {})
    if set(entities) != set(context.entities):
        missing = sorted(set(context.entities) - set(entities))
        extra = sorted(set(entities) - set(context.entities))
        problems.append(f"entidades sin clasificar {missing} o inexistentes {extra}")
    for name, policy in entities.items():
        if name not in context.entities:
            continue
        columns = {c["name"] for c in context.entities[name]["columns"]}
        if set(policy["acceso"]) != set(matrix["niveles"]) or any(v not in ACCESS_CODES for v in policy["acceso"].values()):
            problems.append(f"{name}: acceso por nivel inválido")
        caps = policy["capacidad"]
        caps = list(caps.values()) if isinstance(caps, dict) else [caps]
        if any(c is not None and c not in known_caps for c in caps):
            problems.append(f"{name}: capacidad desconocida")
        listed = (policy["excluidas"] + list(policy["condicionadas"]) + policy["solo_relacion"] + policy["personales"]
                  + policy["sensibles"])
        for column in listed:
            if column not in columns:
                problems.append(f"{name}: columna inexistente {column}")
        if set(policy["excluidas"]) & (set(policy["personales"]) | set(policy["solo_relacion"]) | set(policy["condicionadas"])):
            problems.append(f"{name}: una columna excluida no puede tener otra clase")
        for column_caps in policy["condicionadas"].values():
            if not column_caps or any(c not in known_caps for c in column_caps):
                problems.append(f"{name}: capacidad condicionada desconocida")
        route = policy["ruta"]
        if route.get("tipo") not in ROUTE_TYPES:
            problems.append(f"{name}: ruta desconocida")
            continue
        if route["tipo"] == "directa":
            for key in ("establecimiento", "oficina", "region"):
                if route.get(key) and route[key] not in columns:
                    problems.append(f"{name}: columna territorial inexistente {route[key]}")
            if route.get("region_por_caso") and not route.get("oficina"):
                problems.append(f"{name}: region_por_caso requiere oficina")
        anchors = ([route] if route["tipo"] == "via" else route.get("anclas", []) if route["tipo"] == "via_cualquiera" else [])
        for anchor in anchors:
            target = anchor["destino"]
            if target not in entities or entities[target]["ruta"]["tipo"] in ("via_cualquiera", "ninguna"):
                problems.append(f"{name}: ancla {target} no utilizable")
            elif relation_for(context, name, target, anchor["pares"]) is None:
                problems.append(f"{name}: la ruta hacia {target} no es una relación habilitada con esos pares")
        for column in columns:
            if not _IDENT.match(column):
                problems.append(f"{name}: identificador de columna no admitido {column}")
    return problems


@dataclass(frozen=True)
class EntityGrant:
    name: str
    mode: str                         # D | A
    guard_columns: tuple              # projected by the protected source
    structural_only: frozenset        # only as a key of an approved relation
    personal: frozenset
    sensitive: frozenset
    primary_key: frozenset


@dataclass
class Profile:
    """Readable data for one verified context."""
    authorization: object
    grants: dict                      # entity -> EntityGrant
    denied: dict                      # entity -> reason (denegado | pendiente | capacidad)
    context: MultibaseContext         # reduced context for the generator
    personal_exposure: bool
    matrix_version: str
    excluded: dict = field(default_factory=dict)   # entity -> columns that do not exist for this profile

    def grant(self, entity):
        return self.grants.get(entity)


def build_profile(full_context, authorization, matrix=None):
    matrix = matrix or load()
    level, caps = authorization.level, authorization.capabilities
    grants, denied, excluded = {}, {}, {}
    for name, policy in matrix["entidades"].items():
        mode = policy["acceso"][level]
        if mode in ("-", "P"):
            denied[name] = "pendiente" if mode == "P" else "denegado"
            continue
        required = policy["capacidad"]
        required = required.get(level) if isinstance(required, dict) else required
        if required is not None and required not in caps:
            denied[name] = "capacidad"
            continue
        columns = [c["name"] for c in full_context.entities[name]["columns"]]
        hidden = set(policy["excluidas"]) | {c for c, need in policy["condicionadas"].items() if not set(need) <= caps}
        excluded[name] = frozenset(hidden)
        grants[name] = EntityGrant(name=name, mode=mode, guard_columns=tuple(c for c in columns if c not in hidden),
                                   structural_only=frozenset(policy["solo_relacion"]), personal=frozenset(policy["personales"]),
                                   sensitive=frozenset(policy["sensibles"]),
                                   primary_key=frozenset(full_context.entities[name].get("primary_key") or ()))
    return Profile(authorization=authorization, grants=grants, denied=denied,
                   context=_reduced_context(full_context, grants), personal_exposure=PERSONAL_CAPABILITY in caps,
                   matrix_version=matrix["version"], excluded=excluded)


def _reduced_context(full, grants):
    """Generator context: only readable entities, only columns that exist for the profile and only
    relations whose every column is still present. Relations are the canonical graph copies."""
    entities = {}
    for name, grant in grants.items():
        entity = dict(full.entities[name])
        keep = set(grant.guard_columns)
        entity["columns"] = [c for c in full.entities[name]["columns"] if c["name"] in keep]
        entities[name] = entity
    relations = []
    for relation in full.relationships:
        a, b = relation["from_table"], relation["to_table"]
        if a not in grants or b not in grants:
            continue
        if all(p["from_column"] in grants[a].guard_columns and p["to_column"] in grants[b].guard_columns
               for p in relation["column_pairs"]):
            relations.append(relation)
    selected = {t: v for t, v in full.selected_columns.items() if t in entities}
    return MultibaseContext(question=full.question, strategy=full.strategy, entities=entities,
                            relationships=tuple(relations), selected_columns=selected, rules=full.rules, notes=full.notes)
