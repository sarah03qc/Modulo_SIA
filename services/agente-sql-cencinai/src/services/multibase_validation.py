"""Multibase SQL validation over a MultibaseContext (Paso 5.1).

Layered on top of security_check.validate_query (unchanged restrictions) in multibase
mode: database.schema.table names from the fixed allowlist only. This module adds:
  * every referenced column exists in an entity of the context;
  * every equality between columns of two table instances (JOIN ... ON, WHERE,
    correlated EXISTS, IN (subquery)) is backed by an enabled relationship of the
    context, with ALL its composite pairs and its COLLATE when the relation requires one;
  * every table instance of a query block is connected through such relationships
    (no cartesian products, no comma joins, no OR inside join conditions).
SQL Server permissions remain the real enforcement; this is an additional guard.
"""
from sqlglot import exp
from sqlglot.optimizer.scope import traverse_scope, walk_in_scope, Scope

from src.semantic_policy import check_semantics
from src.services.security_check import SecurityError, validate_query

DATABASES = ("SIA_CENCINAI", "SIDINACC_LOCAL")


def validate_multibase_query(sql, context, question=None):
    """Return the parsed tree or raise SecurityError. `question` enables business rules."""
    allowed = [table for table in context.entities]
    tree = validate_query(sql, allowed, catalogs=DATABASES)
    try:
        _Checker(tree, context).run()
    except RecursionError:           # defensive: an untraceable query is never approved
        raise SecurityError("No se pudo verificar el linaje de las columnas de la consulta.", "INTERNAL_ERROR") from None
    if question is not None:
        check_semantics(tree, question)
    return tree


def diagnose_multibase_query(sql, context, question=None):
    """Structured outcome (Paso 5.4.2) with the same validation as validate_multibase_query:
    {"ok", "code", "category", "message", "details"}. Unexpected exceptions fail closed as
    INTERNAL_ERROR; nothing is relaxed."""
    try:
        validate_multibase_query(sql, context, question)
        return {"ok": True, "code": None, "category": None, "message": "", "details": {}}
    except SecurityError as exc:
        return {"ok": False, "code": getattr(exc, "code", "SECURITY_VIOLATION"),
                "category": getattr(exc, "category", "security"), "message": str(exc),
                "details": getattr(exc, "details", {}) or {}}
    except Exception as exc:          # noqa: BLE001 - any validator failure rejects the query
        return {"ok": False, "code": "INTERNAL_ERROR", "category": "internal",
                "message": "Error interno del validador; consulta no aprobada.", "details": {"type": type(exc).__name__}}


def evaluate_multibase_query(sql, context, question=None):
    try:
        validate_multibase_query(sql, context, question)
        return True, ""
    except SecurityError as exc:
        return False, str(exc)


def _qualified(table):
    return f"{table.catalog}.{table.db}.{table.name}".casefold()


class _Checker:
    def __init__(self, tree, context):
        self.tree = tree
        self.columns = context.column_index()
        self.names = {t.casefold(): t for t in context.entities}
        self.relations = list(context.relationships)
        self.scopes = list(traverse_scope(tree))
        self.by_expression = {id(scope.expression): scope for scope in self.scopes}
        self._resolving = set()          # (derived scope, column) being traced: cycle guard

    # ---- source and column resolution -------------------------------------------
    @staticmethod
    def _sources(scope):
        """Table instances this block actually reads (FROM/JOIN), keyed by alias.

        Paso 5.3.1: scope.sources also lists every CTE visible in the block (used or not)
        and keeps a CTE's own name next to its alias, which made the connectivity check
        report false cartesian products. selected_sources holds only the referenced
        instances; every one of them must still be linked by approved relationships.
        """
        return {alias.casefold(): (selected[1] if isinstance(selected, tuple) else selected)
                for alias, selected in scope.selected_sources.items()}

    @staticmethod
    def _outputs(scope):
        expression = scope.expression
        selects = expression.selects if hasattr(expression, "selects") else []
        return {s.alias_or_name.casefold(): s for s in selects}

    def _has(self, source, name):
        if isinstance(source, exp.Table):
            return name.casefold() in self.columns.get(_qualified(source), {})
        if isinstance(source, Scope):
            return name.casefold() in self._outputs(source)
        return False

    def _from_source(self, scope, alias, source, name):
        """(instance key, base table or None, base column or None)."""
        key = (id(scope), alias)
        if isinstance(source, exp.Table):
            columns = self.columns.get(_qualified(source), {})
            if name.casefold() not in columns:
                table = self.names.get(_qualified(source), source.name)
                raise SecurityError(f"La columna {name} no existe en {table}.", "UNKNOWN_COLUMN",
                                    {"column": name, "table": table})
            return key, self.names[_qualified(source)], columns[name.casefold()]
        projection = self._outputs(source).get(name.casefold())
        if projection is None:
            raise SecurityError(f"La columna {name} no existe en la subconsulta {alias}.", "UNTRACEABLE_COLUMN",
                                {"column": name, "subquery": alias})
        inner = projection.unalias()
        if isinstance(inner, exp.Column) and not isinstance(inner.this, exp.Star):
            # Paso 5.3.3: an unqualified projection that does not exist inside the derived
            # source used to resolve upward to that same source and recurse forever. A cycle
            # means the column cannot be traced to a base table: reject (fail closed).
            trace = (id(source), inner.name.casefold())
            if trace in self._resolving:
                raise SecurityError(f"La columna {name} no existe en la subconsulta {alias}.", "UNTRACEABLE_COLUMN",
                                    {"column": name, "subquery": alias})
            self._resolving.add(trace)
            try:
                resolved = self.resolve(inner, source)
            finally:
                self._resolving.discard(trace)
            if resolved is not None and resolved[1] is not None:
                return key, resolved[1], resolved[2]
        return key, None, None          # computed value of a derived source

    def resolve(self, column, scope):
        """Resolve a column through the scope chain (correlated references included)."""
        name, qualifier = column.name, column.table.casefold() if column.table else None
        current = scope
        while current is not None:
            sources = self._sources(current)
            if qualifier:
                if qualifier in sources:
                    return self._from_source(current, qualifier, sources[qualifier], name)
            else:
                matches = [(a, s) for a, s in sources.items() if self._has(s, name)]
                if len(matches) > 1:
                    raise SecurityError(f"La columna {name} es ambigua; califícala con el alias de la tabla.",
                                        "AMBIGUOUS_COLUMN", {"column": name})
                if matches:
                    return self._from_source(current, *matches[0], name)
            current = current.parent
        return None

    # ---- checks -------------------------------------------------------------------
    def run(self):
        for scope in self.scopes:
            self._check_columns(scope)
            self._check_joins(scope)

    def _check_columns(self, scope):
        aliases = set(self._outputs(scope))
        for node in walk_in_scope(scope.expression):
            if not isinstance(node, exp.Column) or isinstance(node.this, exp.Star):
                continue
            if self.resolve(node, scope) is None:
                if not node.table and node.name.casefold() in aliases:
                    continue          # ORDER BY / GROUP BY on a select alias
                raise SecurityError(f"La columna {node.sql(dialect='tsql')} no existe en las entidades autorizadas.",
                                    "UNKNOWN_COLUMN", {"column": node.sql(dialect="tsql")})

    @staticmethod
    def _unwrap(node):
        collation = None
        while isinstance(node, (exp.Paren, exp.Collate)):
            if isinstance(node, exp.Collate):
                collation = node.expression.name if isinstance(node.expression, (exp.Var, exp.Identifier, exp.Column)) \
                    else node.expression.sql()
                node = node.this
            else:
                node = node.this
        return node, collation

    def _predicates(self, scope):
        """Equality predicates of this block between two columns, plus IN (subquery)."""
        for node in walk_in_scope(scope.expression):
            if isinstance(node, exp.Join) and node.args.get("on") is not None and node.args["on"].find(exp.Or):
                raise SecurityError("Las condiciones JOIN con OR no se pueden verificar contra relaciones aprobadas.",
                                    "OR_IN_JOIN")
            if isinstance(node, exp.EQ):
                left, lcol = self._unwrap(node.left)
                right, rcol = self._unwrap(node.right)
                if isinstance(left, exp.Column) and isinstance(right, exp.Column):
                    yield left, scope, right, scope, lcol or rcol
            elif isinstance(node, exp.In) and node.args.get("query") is not None:
                left, lcol = self._unwrap(node.this)
                query = node.args["query"]
                select = query.this if isinstance(query, exp.Subquery) else query
                child = self.by_expression.get(id(select))
                if isinstance(left, exp.Column) and child is not None and len(select.selects) == 1:
                    right, rcol = self._unwrap(select.selects[0].unalias())
                    if isinstance(right, exp.Column):
                        yield left, scope, right, child, lcol or rcol

    def _check_joins(self, scope):
        observed = {}                    # (key_a, key_b) -> list of pairs
        for left, lscope, right, rscope, collation in self._predicates(scope):
            a, b = self.resolve(left, lscope), self.resolve(right, rscope)
            if a is None or b is None or a[0] == b[0]:
                continue                 # unknown is reported by _check_columns; same instance = filter
            if a[1] is None or b[1] is None:
                raise SecurityError("No se pudo verificar una condición de unión sobre un valor calculado.",
                                    "COMPUTED_JOIN_KEY")
            ordered = (a, b) if a[0] <= b[0] else (b, a)
            observed.setdefault((ordered[0][0], ordered[1][0]), []).append(
                (ordered[0][1], ordered[0][2], ordered[1][1], ordered[1][2], collation))
        linked = {}
        for (key_a, key_b), pairs in observed.items():
            self._match(pairs)
            linked.setdefault(key_a, set()).add(key_b)
            linked.setdefault(key_b, set()).add(key_a)
        instances = [(id(scope), alias) for alias, source in self._sources(scope).items()]
        if len(instances) > 1:
            seen, stack = set(), [instances[0]]
            while stack:
                current = stack.pop()
                if current in seen:
                    continue
                seen.add(current)
                stack.extend(linked.get(current, ()))
            if not set(instances) <= seen:
                sources = self._sources(scope)
                def name(instance):
                    source = sources.get(instance[1])
                    return self.names.get(_qualified(source), instance[1]) if isinstance(source, exp.Table) else instance[1]
                raise SecurityError("Todas las tablas deben unirse mediante relaciones aprobadas (sin productos cartesianos).",
                                    "CARTESIAN_PRODUCT", {"linked": sorted({name(i) for i in seen}),
                                                          "unlinked": sorted({name(i) for i in set(instances) - seen})})

    def _match(self, pairs):
        """The column pairs between two instances must equal the pairs of one enabled relation."""
        table_a, table_b = pairs[0][0], pairs[0][2]
        found = {(ta.casefold(), ca.casefold(), tb.casefold(), cb.casefold()): col for ta, ca, tb, cb, col in pairs}
        partial = False
        for relation in self.relations:
            if {relation["from_table"].casefold(), relation["to_table"].casefold()} != {
                    table_a.casefold(), table_b.casefold()}:
                continue
            for first, first_key, second, second_key in (
                    (relation["from_table"], "from_column", relation["to_table"], "to_column"),
                    (relation["to_table"], "to_column", relation["from_table"], "from_column")):
                expected = {(first.casefold(), p[first_key].casefold(), second.casefold(), p[second_key].casefold())
                            for p in relation["column_pairs"]}
                if set(found) == expected:
                    collation = relation.get("collation")
                    if collation and any((c or "").casefold() != collation["name"].casefold()
                                         for c in found.values()):
                        raise SecurityError(
                            f"La relación {relation['join_condition']} requiere COLLATE {collation['name']}.",
                            "MISSING_COLLATE", {"tables": [table_a, table_b], "relation": relation,
                                                "collation": collation["name"]})
                    return relation
                partial = partial or set(found) < expected
        used = [{"from": f"{ta}.{ca}", "to": f"{tb}.{cb}", "collate": col} for ta, ca, tb, cb, col in pairs]
        if partial:
            candidates = [r for r in self.relations if {r["from_table"].casefold(), r["to_table"].casefold()}
                          == {table_a.casefold(), table_b.casefold()}]
            raise SecurityError("La condición JOIN omite columnas de una clave compuesta aprobada.",
                                "INCOMPLETE_COMPOSITE_KEY", {"tables": [table_a, table_b], "used_pairs": used,
                                                             "relations": candidates})
        raise SecurityError(f"La unión entre {table_a} y {table_b} no corresponde a una relación aprobada del contexto.",
                            "UNAPPROVED_JOIN", {"tables": [table_a, table_b], "used_pairs": used})
