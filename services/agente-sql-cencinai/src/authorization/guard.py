"""Deterministic authorization of generated SQL (Paso 7.3.1).

Runs after the existing validator (security_check + multibase _Checker), on the SQL the model
produced, and never asks the model anything:

  analyze()  every table instance must be readable for the profile; every column use is
             classified (join key, count, projection, grouping, ordering, filter, aggregate) and
             checked against the matrix: excluded columns do not exist, structural-only columns
             only join, personal data (C1) needs person.search and detail access, aggregate-only
             entities (A) can only be read in aggregated blocks and never by key or person.
             Literal territorial identifiers outside the scope are reported, not executed.
  rewrite()  every base table instance, in every CTE, subquery, EXISTS, IN and derived table,
             is replaced by a protected source with the SAME alias:
               (SELECT <guard columns> FROM <table> AS __sia_gN WHERE <scope predicate>) AS alias
             The predicate is built here from the verified context (integers validated by the
             contract, never text from the question or the model) and the approved relations of
             the graph; the model never sees nor writes it, so no correction can remove it.
  verify()   the emitted SQL is parsed again: one SELECT, every table instance is one of the
             recorded guard or anchor instances, every guard carries its predicate.

The executor only accepts a GuardedQuery sealed by this module (HMAC with a per-process key).
Anything that cannot be authorized or rewritten safely is rejected: no fallback to the
unrestricted query exists.
"""
import hashlib
import hmac
import itertools
import os
from dataclasses import dataclass

import sqlglot
from sqlglot import exp
from sqlglot.optimizer.scope import walk_in_scope

from src.authorization.matrix import load as load_matrix, relation_for
from src.services.multibase_validation import DATABASES, _Checker
from src.services.security_check import SecurityError, validate_query

RESERVED_PREFIX = "__sia_"
SIA, SID = "SIA_CENCINAI.dbo.", "SIDINACC_LOCAL.dbo."
TERRITORIAL_COLUMNS = {"region_id": "region", "cat_idregion": "region", "oficina_local_id": "oficina",
                       "cat_idoficinalocal": "oficina", "establecimiento_id": "establecimiento",
                       "est_idestablecimiento": "establecimiento", "est_idestablecimientoactual": "establecimiento"}
MESSAGES = {
    "UNAUTHORIZED_ENTITY": "Esa información no está disponible para su perfil.",
    "UNAUTHORIZED_COLUMN": "Esa información no está disponible para su perfil.",
    "UNAUTHORIZED_DETAIL": "Para su perfil esa información solo está disponible en cifras agregadas.",
    "OUT_OF_SCOPE_UNIT": "La información solicitada está fuera de su ámbito autorizado.",
    "RESERVED_IDENTIFIER": "La consulta usa identificadores reservados.",
    "GUARD_VERIFICATION_FAILED": "No se pudo aplicar el ámbito autorizado a la consulta.",
    "UNGUARDED_QUERY": "Solo se ejecutan consultas con el ámbito autorizado aplicado.",
}
_SEAL_KEY = os.urandom(32)


def _deny(code, details=None):
    raise SecurityError(MESSAGES[code], code, details or {})


def _qualified(table):
    return f"{table.catalog}.{table.db}.{table.name}".casefold()


def _unwrap(node):
    while isinstance(node, (exp.Paren, exp.Collate)):
        node = node.this
    return node


# ---- analysis ----------------------------------------------------------------------------------
@dataclass(frozen=True)
class Analysis:
    entities: tuple
    exposed: frozenset            # data classes shown to the user: C1 (personal), C4 (sensitive)
    aggregate_only: tuple


def _aggregated(select):
    """A block that collapses rows: GROUP BY or an aggregate in its own select list (window
    aggregates do not collapse rows; nested subqueries do not count)."""
    if not isinstance(select, exp.Select):
        return False
    if select.args.get("group"):
        return True
    stack = list(select.expressions)
    while stack:
        node = stack.pop()
        if isinstance(node, (exp.Subquery, exp.Select)):
            continue
        if isinstance(node, exp.AggFunc) and not isinstance(node.parent, exp.Window):
            return True
        stack.extend(node.iter_expressions())
    return False


def _link_scope(scope):
    """The block is the subquery of `x IN (SELECT y ...)`: its single projection is a join key."""
    parent = scope.expression.parent
    if isinstance(parent, exp.Subquery):
        parent = parent.parent
    return isinstance(parent, exp.In) and parent.args.get("query") is not None


def _role(node, scope, link):
    child, parent = node, node.parent
    while parent is not None and child is not scope.expression:
        if isinstance(parent, exp.Count):
            return "count"
        if isinstance(parent, exp.AggFunc):
            return "aggregate"
        if isinstance(parent, exp.EQ):
            if isinstance(_unwrap(parent.left), exp.Column) and isinstance(_unwrap(parent.right), exp.Column):
                return "join"
        if isinstance(parent, exp.In) and parent.args.get("query") is not None and child is parent.this:
            return "join"
        if isinstance(parent, (exp.Where, exp.Having, exp.Join)):
            return "filter"
        if isinstance(parent, exp.Group):
            return "group"
        if isinstance(parent, exp.Order):
            return "order"
        child, parent = parent, parent.parent
    return "join" if link else "projection"


def _consumed_aggregated(scope, scopes, seen=None):
    """True when the rows of this block only reach the user through an aggregation."""
    if _aggregated(scope.expression):
        return True
    seen = seen or set()
    if id(scope) in seen:
        return False
    seen.add(id(scope))
    if scope.is_derived_table and scope.parent is not None:
        return _consumed_aggregated(scope.parent, scopes, seen)
    if scope.is_cte:
        consumers = [s for s in scopes for src in s.selected_sources.values()
                     if (src[1] if isinstance(src, tuple) else src) is scope]
        return bool(consumers) and all(_consumed_aggregated(c, scopes, seen) for c in consumers)
    return False


def _star_projection(select):
    for projection in getattr(select, "expressions", []):
        inner = projection.unalias() if isinstance(projection, exp.Alias) else projection
        if isinstance(inner, exp.Star) or (isinstance(inner, exp.Column) and isinstance(inner.this, exp.Star)):
            return True
    return False


def _literal_int(node):
    if isinstance(node, exp.Literal):
        text = node.this
        if isinstance(text, str) and text.strip().lstrip("-").isdigit():
            return int(text)
    return None


def analyze(tree, context, profile):
    """Raise SecurityError (category authorization or security) or return an Analysis."""
    for identifier in tree.find_all(exp.Identifier):
        if identifier.name.casefold().startswith(RESERVED_PREFIX):
            _deny("RESERVED_IDENTIFIER")
    canonical = {t.casefold(): t for t in context.entities}
    used = []
    for table in tree.find_all(exp.Table):
        if not table.catalog:
            continue                                   # CTE reference: protected inside the CTE
        name = canonical.get(_qualified(table))
        if name is None or profile.grant(name) is None:
            _deny("UNAUTHORIZED_ENTITY", {"reason": profile.denied.get(name, "fuera_de_contexto") if name else "fuera_de_contexto"})
        if name not in used:
            used.append(name)
    checker = _Checker(tree, context)
    exposed, aggregate_only = set(), {n for n in used if profile.grant(n).mode == "A"}
    restricted_star = any(profile.grant(n).mode == "A" or profile.grant(n).structural_only
                          or (profile.grant(n).personal and not profile.personal_exposure) for n in used)
    for scope in checker.scopes:
        link = _link_scope(scope)
        for node in walk_in_scope(scope.expression):
            if not isinstance(node, exp.Column) or isinstance(node.this, exp.Star):
                continue
            resolved = checker.resolve(node, scope)
            if resolved is None or resolved[1] is None:
                continue                               # select alias or computed value of a derived block
            table, column = resolved[1], resolved[2]
            grant = profile.grant(table)
            if grant is None:
                _deny("UNAUTHORIZED_ENTITY", {"reason": profile.denied.get(table, "fuera_de_contexto")})
            if column in profile.excluded.get(table, ()):
                _deny("UNAUTHORIZED_COLUMN")
            role = _role(node, scope, link)
            if column in grant.structural_only and role != "join":
                _deny("UNAUTHORIZED_COLUMN")
            if column in grant.personal and role not in ("join", "count"):
                if grant.mode == "A":
                    _deny("UNAUTHORIZED_DETAIL")
                if not profile.personal_exposure:
                    _deny("UNAUTHORIZED_COLUMN")
            if grant.mode == "A" and column in grant.primary_key and role not in ("join", "count"):
                _deny("UNAUTHORIZED_DETAIL")
            if role in ("projection", "group", "order", "aggregate"):
                if column in grant.personal:
                    exposed.add("C1")
                if column in grant.sensitive:
                    exposed.add("C4")
        for source in checker._sources(scope).values():
            if isinstance(source, exp.Table) and canonical.get(_qualified(source)) in aggregate_only:
                if not _consumed_aggregated(scope, checker.scopes):
                    _deny("UNAUTHORIZED_DETAIL")
        if restricted_star and _star_projection(scope.expression):
            _deny("UNAUTHORIZED_COLUMN")
        if _star_projection(scope.expression):
            for name in used:
                grant = profile.grant(name)
                exposed |= {"C1"} if grant.personal else set()
                exposed |= {"C4"} if grant.sensitive else set()
    _check_scope_literals(checker, profile.authorization)
    return Analysis(entities=tuple(sorted(used)), exposed=frozenset(exposed), aggregate_only=tuple(sorted(aggregate_only)))


def _check_scope_literals(checker, auth):
    """Positive comparisons of a territorial column with literal identifiers outside the scope
    (`region_id = 5`, `establecimiento_id IN (...)`). Only comparisons decidable from the context
    itself are reported; anything else is still restricted by the guard (the result is empty)."""
    if auth.level == "NACIONAL":
        return
    for scope in checker.scopes:
        for node in walk_in_scope(scope.expression):
            if isinstance(node, exp.EQ):
                sides = ((node.left, [node.right]), (node.right, [node.left]))
            elif isinstance(node, exp.In) and node.args.get("query") is None and node.expressions:
                sides = ((node.this, list(node.expressions)),)
            else:
                continue
            for column, values in sides:
                column = _unwrap(column)
                numbers = [_literal_int(_unwrap(v)) for v in values]
                if not isinstance(column, exp.Column) or any(n is None for n in numbers):
                    continue
                resolved = checker.resolve(column, scope)
                if not resolved or resolved[2] is None:
                    continue
                kind = TERRITORIAL_COLUMNS.get(resolved[2].casefold())
                outside = (
                    (kind == "region" and auth.region_id is not None and any(n != auth.region_id for n in numbers))
                    or (kind == "oficina" and auth.office_id is not None and any(n != auth.office_id for n in numbers))
                    or (kind == "establecimiento" and auth.level == "ESTABLECIMIENTO"
                        and any(n not in auth.establishment_ids for n in numbers)))
                if outside:
                    _deny("OUT_OF_SCOPE_UNIT", {"unidad": kind})


# ---- rewrite -----------------------------------------------------------------------------------
class GuardedQuery(str):
    """SQL text whose every table instance is a protected source. Only this module seals one."""

    level = None
    plan = None
    profile_key = None
    seal = None
    source = None                 # the validated model SQL it protects (diagnostics and test doubles)


def _mac(text, profile_key):
    return hmac.new(_SEAL_KEY, f"{profile_key}\n{text}".encode("utf-8"), hashlib.sha256).hexdigest()


def _seal(text, plan, level, profile_key, source):
    query = GuardedQuery(text)
    query.plan, query.level, query.profile_key, query.source = dict(plan), level, profile_key, source
    query.seal = _mac(text, profile_key)
    return query


def is_sealed(query):
    return (isinstance(query, GuardedQuery) and isinstance(query.seal, str)
            and hmac.compare_digest(query.seal, _mac(str(query), query.profile_key)))


def _int(value):
    if type(value) is not int or not 0 < value < 10 ** 12:
        raise SecurityError(MESSAGES["GUARD_VERIFICATION_FAILED"], "GUARD_VERIFICATION_FAILED")
    return str(value)


class _Predicates:
    """Scope predicates per route type and level; SQL built only from validated identifiers of the
    graph/matrix and validated integers of the verified context."""

    def __init__(self, context, profile, matrix, counter, plan):
        self.context, self.profile, self.matrix = context, profile, matrix
        self.auth = profile.authorization
        self.counter, self.plan = counter, plan

    def anchor(self, table):
        alias = f"{RESERVED_PREFIX}a{next(self.counter)}"
        self.plan[alias] = (table, False)
        return alias

    def ids(self):
        return ", ".join(_int(i) for i in self.auth.establishment_ids)

    def of(self, name, alias):
        level = self.auth.level
        if level == "NACIONAL":
            return None
        route = self.matrix["entidades"][name]["ruta"]
        kind = route["tipo"]
        if kind == "catalogo":
            return None
        if kind == "directa":
            return self._direct(route, alias)
        if kind == "via":
            return self._via(name, route, alias)
        if kind == "via_cualquiera":
            options = [self._via(name, a, alias) for a in route["anclas"] if self.profile.grant(a["destino"]) is not None]
            return "(" + " OR ".join(options) + ")" if options else "1 = 0"
        if kind == "catalogo_establecimiento":
            return self._est_catalog(alias)
        if kind == "catalogo_oficina":
            return self._office_catalog(alias)
        if kind == "catalogo_region":
            return self._region_catalog(alias)
        if kind == "sidinacc_detalle_familiar":
            return self._membership(alias)
        if kind == "sidinacc_persona":
            # ClausulasDeAmbito (sidinacc-person-reader.js) always excludes deleted persons: a deleted
            # person has no territorial membership below Nacional (validated against SQL Server, 7.3.1).
            return (f"COALESCE({alias}.[BIT_eliminado], 0) = 0 AND "
                    + self._person(f"{alias}.[FAM_idFamilia]", None))
        if kind == "sidinacc_familia":
            return self._family(f"{alias}.[FAM_idFamilia]", _int(self.auth.period_id))
        if kind == "sidinacc_persona_periodo":
            return self._person_period(alias)
        raise SecurityError(MESSAGES["GUARD_VERIFICATION_FAILED"], "GUARD_VERIFICATION_FAILED")

    def _fail(self):
        raise SecurityError(MESSAGES["GUARD_VERIFICATION_FAILED"], "GUARD_VERIFICATION_FAILED")

    def _direct(self, route, alias):
        level, a = self.auth.level, self.auth
        if level == "ESTABLECIMIENTO":
            if not route.get("establecimiento"):
                self._fail()
            return f"{alias}.[{route['establecimiento']}] IN ({self.ids()})"
        if level == "OFICINA_LOCAL":
            if not route.get("oficina"):
                self._fail()
            parts = [f"{alias}.[{route['oficina']}] = {_int(a.office_id)}"]
            if route.get("region"):
                parts.append(f"{alias}.[{route['region']}] = {_int(a.region_id)}")
            return " AND ".join(parts)
        if route.get("region"):
            return f"{alias}.[{route['region']}] = {_int(a.region_id)}"
        if route.get("region_por_caso"):
            # Same rule as ClausulaGrupal (reportería): cases of the same office in the region
            c = self.anchor(SIA + "caso_ai")
            return (f"EXISTS (SELECT 1 FROM {SIA}caso_ai AS {c} WHERE {c}.[oficina_local_id] = {alias}.[{route['oficina']}]"
                    f" AND {c}.[region_id] = {_int(a.region_id)})")
        self._fail()

    def _via(self, name, route, alias):
        target = route["destino"]
        relation = relation_for(self.context, name, target, route["pares"])
        if relation is None:
            self._fail()
        collation = (relation.get("collation") or {}).get("name")
        a = self.anchor(target)
        conditions = []
        for own, other in route["pares"]:
            left = f"{alias}.[{own}]" + (f" COLLATE {collation}" if collation else "")
            conditions.append(f"{a}.[{other}] = {left}")
        inner = self.of(target, a)
        if inner:
            conditions.append(inner)
        return f"EXISTS (SELECT 1 FROM {target} AS {a} WHERE {' AND '.join(conditions)})"

    # SIDINACC territorial catalogs (rows of the catalog itself are never filtered by flags)
    def _est_catalog(self, alias):
        level, a = self.auth.level, self.auth
        if level == "ESTABLECIMIENTO":
            return f"{alias}.[EST_idEstablecimiento] IN ({self.ids()})"
        if level == "OFICINA_LOCAL":
            return f"{alias}.[CAT_idOficinaLocal] = {_int(a.office_id)}"
        o = self.anchor(SID + "CAF_CAT_OFICINA_LOCAL")
        return (f"EXISTS (SELECT 1 FROM {SID}CAF_CAT_OFICINA_LOCAL AS {o} WHERE {o}.[CAT_idOficinaLocal] = {alias}.[CAT_idOficinaLocal]"
                f" AND {o}.[CAT_idRegion] = {_int(a.region_id)})")

    def _office_catalog(self, alias):
        level, a = self.auth.level, self.auth
        if level == "ESTABLECIMIENTO":
            e = self.anchor(SID + "RCS_ESTABLECIMIENTO")
            return (f"EXISTS (SELECT 1 FROM {SID}RCS_ESTABLECIMIENTO AS {e} WHERE {e}.[CAT_idOficinaLocal] = {alias}.[CAT_idOficinaLocal]"
                    f" AND {e}.[EST_idEstablecimiento] IN ({self.ids()}))")
        if level == "OFICINA_LOCAL":
            return f"{alias}.[CAT_idOficinaLocal] = {_int(a.office_id)}"
        return f"{alias}.[CAT_idRegion] = {_int(a.region_id)}"

    def _region_catalog(self, alias):
        level, a = self.auth.level, self.auth
        if level == "ESTABLECIMIENTO":
            o, e = self.anchor(SID + "CAF_CAT_OFICINA_LOCAL"), self.anchor(SID + "RCS_ESTABLECIMIENTO")
            return (f"EXISTS (SELECT 1 FROM {SID}CAF_CAT_OFICINA_LOCAL AS {o} WHERE {o}.[CAT_idRegion] = {alias}.[CAT_idRegion]"
                    f" AND EXISTS (SELECT 1 FROM {SID}RCS_ESTABLECIMIENTO AS {e} WHERE {e}.[CAT_idOficinaLocal] = {o}.[CAT_idOficinaLocal]"
                    f" AND {e}.[EST_idEstablecimiento] IN ({self.ids()})))")
        return f"{alias}.[CAT_idRegion] = {_int(a.region_id)}"

    # SIDINACC people: the backend rule of sidinacc-person-reader.js (PERSON_FROM + ClausulasDeAmbito)
    def _membership(self, fd):
        """The family detail row `fd` points to an active, non-deleted establishment whose office and
        region are not deleted and fall inside the scope."""
        level, a = self.auth.level, self.auth
        e, o, r = (self.anchor(SID + "RCS_ESTABLECIMIENTO"), self.anchor(SID + "CAF_CAT_OFICINA_LOCAL"),
                   self.anchor(SID + "CAF_CAT_REGION"))
        est = f" AND {e}.[EST_idEstablecimiento] IN ({self.ids()})" if level == "ESTABLECIMIENTO" else ""
        office = ""
        if level == "OFICINA_LOCAL":
            office = f" AND {o}.[CAT_idOficinaLocal] = {_int(a.office_id)} AND {o}.[CAT_idRegion] = {_int(a.region_id)}"
        elif level == "REGION":
            office = f" AND {o}.[CAT_idRegion] = {_int(a.region_id)}"
        return (f"EXISTS (SELECT 1 FROM {SID}RCS_ESTABLECIMIENTO AS {e} WHERE {e}.[EST_idEstablecimiento] = {fd}.[EST_idEstablecimientoActual]"
                f" AND {e}.[EST_inActivo] = 1 AND COALESCE({e}.[BIT_eliminado], 0) = 0{est}"
                f" AND EXISTS (SELECT 1 FROM {SID}CAF_CAT_OFICINA_LOCAL AS {o} WHERE {o}.[CAT_idOficinaLocal] = {e}.[CAT_idOficinaLocal]"
                f" AND COALESCE({o}.[BIT_eliminado], 0) = 0{office}"
                f" AND EXISTS (SELECT 1 FROM {SID}CAF_CAT_REGION AS {r} WHERE {r}.[CAT_idRegion] = {o}.[CAT_idRegion]"
                f" AND COALESCE({r}.[BIT_eliminado], 0) = 0)))")

    def _family(self, family_column, period_sql):
        fd = self.anchor(SID + "CAF_FAMILIA_DETALLE")
        return (f"EXISTS (SELECT 1 FROM {SID}CAF_FAMILIA_DETALLE AS {fd} WHERE {fd}.[FAM_idFamilia] = {family_column}"
                f" AND {fd}.[RCS_idPeriodo] = {period_sql} AND COALESCE({fd}.[BIT_eliminado], 0) = 0 AND {self._membership(fd)})")

    def _person(self, family_column, period_sql):
        return self._family(family_column, period_sql or _int(self.auth.period_id))

    def _person_period(self, alias):
        p = self.anchor(SID + "CAF_PERSONA")
        return (f"EXISTS (SELECT 1 FROM {SID}CAF_PERSONA AS {p} WHERE {p}.[PER_idPersona] = {alias}.[PER_idPersona]"
                f" AND COALESCE({p}.[BIT_eliminado], 0) = 0"
                f" AND {self._family(f'{p}.[FAM_idFamilia]', f'{alias}.[RCS_idPeriodo]')})")


def rewrite(tree, context, profile, matrix=None, source=None):
    """GuardedQuery for an analyzed tree. Raises SecurityError GUARD_VERIFICATION_FAILED."""
    matrix = matrix or load_matrix()
    source = source if source is not None else tree.sql(dialect="tsql")
    tree = tree.copy()
    canonical = {t.casefold(): t for t in context.entities}
    counter, plan = itertools.count(1), {}
    builder = _Predicates(context, profile, matrix, counter, plan)
    for table in [t for t in tree.find_all(exp.Table) if t.catalog]:
        name = canonical.get(_qualified(table))
        grant = profile.grant(name) if name else None
        if grant is None or not grant.guard_columns:
            _deny("GUARD_VERIFICATION_FAILED")
        alias = table.alias or table.name
        guard = f"{RESERVED_PREFIX}g{next(counter)}"
        predicate = builder.of(name, guard)
        plan[guard] = (name, predicate is not None)
        columns = ", ".join(f"{guard}.[{c}] AS [{c}]" for c in grant.guard_columns)
        text = f"SELECT {columns} FROM {name} AS {guard}" + (f" WHERE {predicate}" if predicate else "")
        try:
            select = sqlglot.parse_one(text, read="tsql")
        except sqlglot.errors.SqlglotError:
            _deny("GUARD_VERIFICATION_FAILED")
        table.replace(exp.Subquery(this=select, alias=exp.TableAlias(this=exp.to_identifier(alias))))
    text = tree.sql(dialect="tsql")
    verify(text, context, plan, profile.authorization.level)
    return _seal(text, plan, profile.authorization.level, repr(profile.authorization.scope_key()), source)


def verify(text, context, plan, level):
    """Re-parse the emitted SQL and check that it is exactly the guarded query: a single SELECT
    under the existing security validation, every table instance recorded (guard or anchor), each
    guard the only source of its own block and, below Nacional, with its scope predicate."""
    try:
        validate_query(text, list(context.entities), catalogs=DATABASES)
        tree = sqlglot.parse_one(text, read="tsql")
    except (SecurityError, sqlglot.errors.SqlglotError):
        _deny("GUARD_VERIFICATION_FAILED")
    canonical = {t.casefold(): t for t in context.entities}
    seen = set()
    for table in tree.find_all(exp.Table):
        if not table.catalog:
            continue
        alias = table.alias
        if alias not in plan or alias in seen or canonical.get(_qualified(table)) != plan[alias][0]:
            _deny("GUARD_VERIFICATION_FAILED")
        seen.add(alias)
        if alias.startswith(f"{RESERVED_PREFIX}g"):
            select = table.parent.parent if isinstance(table.parent, exp.From) else None
            if (not isinstance(select, exp.Select) or select.args.get("joins") or not isinstance(select.parent, exp.Subquery)
                    or (plan[alias][1] and select.args.get("where") is None)):
                _deny("GUARD_VERIFICATION_FAILED")
            if level != "NACIONAL" and not plan[alias][1]:
                name = plan[alias][0]
                if load_matrix()["entidades"][name]["ruta"]["tipo"] != "catalogo":
                    _deny("GUARD_VERIFICATION_FAILED")
    if seen != set(plan):
        _deny("GUARD_VERIFICATION_FAILED")
    for identifier in tree.find_all(exp.TableAlias):
        name = identifier.name
        if name.startswith(RESERVED_PREFIX) and name not in plan:
            _deny("GUARD_VERIFICATION_FAILED")
    return tree


def verify_for_execution(query, context):
    """Executor gate: only a sealed GuardedQuery that still verifies."""
    if not is_sealed(query):
        _deny("UNGUARDED_QUERY")
    return verify(str(query), context, query.plan, query.level)


def authorize_sql(sql, context, profile, question=None):
    """Full path for an SQL text (label lookups and tests): existing validation, analysis, rewrite.
    Returns (validated tree, Analysis, GuardedQuery)."""
    from src.services.multibase_validation import validate_multibase_query
    tree = validate_multibase_query(sql, context, question)
    analysis = analyze(tree, context, profile)
    return tree, analysis, rewrite(tree, context, profile, source=sql)


def diagnose_authorized(sql, context, profile, question=None):
    """Diagnostic used by the generation/correction loop (same shape as diagnose_multibase_query).
    Order: security parse, readable entities, existing structural validation, authorization
    analysis. Authorization outcomes have category 'authorization' and are never corrected."""
    from src.services.multibase_validation import validate_multibase_query
    try:
        parsed = validate_query(sql, list(context.entities), catalogs=DATABASES)
        canonical = {t.casefold(): t for t in context.entities}
        for table in parsed.find_all(exp.Table):
            if table.catalog:
                name = canonical.get(_qualified(table))
                if name is not None and profile.grant(name) is None:
                    _deny("UNAUTHORIZED_ENTITY", {"reason": profile.denied.get(name)})
        tree = validate_multibase_query(sql, context, question)
        analyze(tree, context, profile)
        return {"ok": True, "code": None, "category": None, "message": "", "details": {}}
    except SecurityError as exc:
        return {"ok": False, "code": exc.code, "category": exc.category, "message": str(exc), "details": exc.details or {}}
    except Exception as exc:          # noqa: BLE001 - fail closed
        return {"ok": False, "code": "INTERNAL_ERROR", "category": "internal",
                "message": "Error interno del validador; consulta no aprobada.", "details": {"type": type(exc).__name__}}
