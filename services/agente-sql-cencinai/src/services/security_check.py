"""Fail-closed T-SQL validation and schema scope enforcement."""
import logging
import sqlglot
logging.getLogger("sqlglot").setLevel(logging.CRITICAL)
from sqlglot import exp
from sqlglot.optimizer.scope import traverse_scope

# Stable diagnostic codes (Paso 5.4.2). The message text is unchanged; callers may use
# .code / .category / .details instead of parsing messages. Categories:
#   security     violations that must never be auto-corrected (writes, sources, functions)
#   recoverable  query construction errors a model may fix (columns, joins, syntax)
#   internal     validator failures (fail closed, never auto-corrected)
#   authorization the query is valid but not authorized for the user context (Paso 7.3.1)
CODES = {
    "EMPTY_OR_TOO_LONG": "security", "FORBIDDEN_SYNTAX": "security", "NOT_SINGLE_SELECT": "security",
    "FORBIDDEN_CONSTRUCT": "security", "FORBIDDEN_FUNCTION": "security", "EXTERNAL_ACCESS": "security",
    "UNAUTHORIZED_DATABASE": "security", "UNAUTHORIZED_SOURCE": "security", "LOCAL_NAME_REQUIRED": "security",
    "NON_TSQL_SYNTAX": "recoverable", "PARSE_ERROR": "recoverable", "UNQUALIFIED_TABLE": "recoverable",
    "UNKNOWN_COLUMN": "recoverable", "AMBIGUOUS_COLUMN": "recoverable", "UNTRACEABLE_COLUMN": "recoverable",
    "OR_IN_JOIN": "recoverable", "COMPUTED_JOIN_KEY": "recoverable", "CARTESIAN_PRODUCT": "recoverable",
    "MISSING_COLLATE": "recoverable", "INCOMPLETE_COMPOSITE_KEY": "recoverable", "UNAPPROVED_JOIN": "recoverable",
    "NULL_REPLACEMENT": "recoverable", "IMPLICIT_STATE_FILTER": "recoverable", "MAX_PERIOD": "recoverable",
    "INTERNAL_ERROR": "internal", "SECURITY_VIOLATION": "security",
    # Paso 7.3.1: authorization of the verified user context (src/authorization/guard.py).
    # 'authorization' is never auto-corrected: a correction loop must not probe the profile.
    "UNAUTHORIZED_ENTITY": "authorization", "UNAUTHORIZED_COLUMN": "authorization",
    "UNAUTHORIZED_DETAIL": "authorization", "OUT_OF_SCOPE_UNIT": "authorization",
    "RESERVED_IDENTIFIER": "security", "GUARD_VERIFICATION_FAILED": "security", "UNGUARDED_QUERY": "security",
}


class SecurityError(ValueError):
    def __init__(self, message="", code="SECURITY_VIOLATION", details=None):
        super().__init__(message)
        self.code = code
        self.category = CODES.get(code, "security")     # unknown codes fail closed
        self.details = details or {}

def validate_query(query, allowed_tables=None, catalogs=None):
    """Fail-closed validation of one read-only T-SQL SELECT.

    Historical mode (catalogs=None): local schema.table names only, unchanged.
    Multibase mode: every table must be database.schema.table with the database in the
    fixed allowlist `catalogs`; every other restriction is identical.
    """
    if not query or len(query) > 20000:
        raise SecurityError("Consulta vacía o demasiado larga.", "EMPTY_OR_TOO_LONG")
    try:
        tokens = sqlglot.Dialect.get_or_raise('tsql').tokenizer().tokenize(query)
        names = {t.token_type.name for t in tokens}
        if names & {'PRAGMA','ATTACH','DETACH'}:
            raise SecurityError("La consulta contiene sintaxis ajena a T-SQL.", "FORBIDDEN_SYNTAX")
        if 'LIMIT' in names:
            raise SecurityError("La consulta contiene sintaxis ajena a T-SQL.", "NON_TSQL_SYNTAX")
        statements = sqlglot.parse(query, read='tsql')
    except sqlglot.errors.SqlglotError:
        raise SecurityError("La consulta no es T-SQL válido.", "PARSE_ERROR") from None
    if len(statements) != 1 or not isinstance(statements[0], exp.Select):
        raise SecurityError("Solo se permite una sentencia SELECT o WITH ... SELECT.", "NOT_SINGLE_SELECT")
    tree = statements[0]
    forbidden = {'Into','Insert','Update','Delete','Merge','Create','Drop','Alter','Command','Execute','Grant','Revoke','Transaction','Commit','Rollback','Lock','Parameter','SessionParameter','TableHint','WithTableHint','QueryOption','NextValueFor','Use','Set'}
    for node in tree.walk():
        if type(node).__name__ in forbidden:
            raise SecurityError("La consulta contiene operaciones o extensiones no permitidas.", "FORBIDDEN_CONSTRUCT")
        if isinstance(node, exp.Anonymous) and node.name.upper() not in {'COUNT_BIG', 'ISNULL', 'DATEDIFF', 'DATEADD', 'DATEPART', 'DATENAME', 'GETDATE', 'EOMONTH'}:
            raise SecurityError("No se permiten funciones no reconocidas ni funciones de usuario.", "FORBIDDEN_FUNCTION")
        if isinstance(node, exp.Dot):
            raise SecurityError("No se permiten funciones calificadas ni acceso externo.", "EXTERNAL_ACCESS")
    allowed = {k.casefold() for k in allowed_tables} if allowed_tables is not None else None
    allowed_catalogs = {c.casefold() for c in catalogs} if catalogs is not None else None
    for scope in traverse_scope(tree):
        for source in scope.sources.values():
            if not isinstance(source, exp.Table):
                continue
            if allowed_catalogs is None:
                if not isinstance(source.this, exp.Identifier) or source.catalog or not source.db:
                    raise SecurityError("Usa tablas locales con nombre schema.tabla.", "LOCAL_NAME_REQUIRED")
                name = f'{source.db}.{source.name}'.casefold()
            else:
                if (not isinstance(source.this, exp.Identifier) or not source.catalog or not source.db
                        or source.catalog.casefold() not in allowed_catalogs):
                    # Two-part names of a table are a recoverable naming error; any other
                    # database (master, tempdb, linked) is an unauthorized source.
                    code = ("UNQUALIFIED_TABLE" if isinstance(source.this, exp.Identifier) and not source.catalog
                            else "UNAUTHORIZED_DATABASE")
                    raise SecurityError("Usa tablas multibase autorizadas con nombre base.esquema.tabla.", code,
                                        {"table": source.sql(dialect="tsql")})
                name = f'{source.catalog}.{source.db}.{source.name}'.casefold()
            if source.db.casefold() in {'sys','information_schema'} or (allowed is not None and name not in allowed):
                raise SecurityError("La consulta utiliza tablas fuera del contexto autorizado.", "UNAUTHORIZED_SOURCE",
                                    {"table": source.sql(dialect="tsql")})
    return tree

def evaluate_query(query, allowed_tables=None, catalogs=None):
    try:
        validate_query(query, allowed_tables, catalogs)
        return True, ''
    except SecurityError as exc:
        return False, str(exc)
