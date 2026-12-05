"""Fail-closed T-SQL validation and schema scope enforcement."""
import logging
import sqlglot
logging.getLogger("sqlglot").setLevel(logging.CRITICAL)
from sqlglot import exp
from sqlglot.optimizer.scope import traverse_scope

class SecurityError(ValueError):
    pass

def validate_query(query, allowed_tables=None, catalogs=None):
    """Fail-closed validation of one read-only T-SQL SELECT.

    Historical mode (catalogs=None): local schema.table names only, unchanged.
    Multibase mode: every table must be database.schema.table with the database in the
    fixed allowlist `catalogs`; every other restriction is identical.
    """
    if not query or len(query) > 20000:
        raise SecurityError("Consulta vacía o demasiado larga.")
    try:
        tokens = sqlglot.Dialect.get_or_raise('tsql').tokenizer().tokenize(query)
        if any(t.token_type.name in {'LIMIT','PRAGMA','ATTACH','DETACH'} for t in tokens):
            raise SecurityError("La consulta contiene sintaxis ajena a T-SQL.")
        statements = sqlglot.parse(query, read='tsql')
    except sqlglot.errors.SqlglotError:
        raise SecurityError("La consulta no es T-SQL válido.") from None
    if len(statements) != 1 or not isinstance(statements[0], exp.Select):
        raise SecurityError("Solo se permite una sentencia SELECT o WITH ... SELECT.")
    tree = statements[0]
    forbidden = {'Into','Insert','Update','Delete','Merge','Create','Drop','Alter','Command','Execute','Grant','Revoke','Transaction','Commit','Rollback','Lock','Parameter','SessionParameter','TableHint','WithTableHint','QueryOption','NextValueFor','Use','Set'}
    for node in tree.walk():
        if type(node).__name__ in forbidden:
            raise SecurityError("La consulta contiene operaciones o extensiones no permitidas.")
        if isinstance(node, exp.Anonymous) and node.name.upper() not in {'COUNT_BIG', 'ISNULL', 'DATEDIFF', 'DATEADD', 'DATEPART', 'DATENAME', 'GETDATE', 'EOMONTH'}:
            raise SecurityError("No se permiten funciones no reconocidas ni funciones de usuario.")
        if isinstance(node, exp.Dot):
            raise SecurityError("No se permiten funciones calificadas ni acceso externo.")
    allowed = {k.casefold() for k in allowed_tables} if allowed_tables is not None else None
    allowed_catalogs = {c.casefold() for c in catalogs} if catalogs is not None else None
    for scope in traverse_scope(tree):
        for source in scope.sources.values():
            if not isinstance(source, exp.Table):
                continue
            if allowed_catalogs is None:
                if not isinstance(source.this, exp.Identifier) or source.catalog or not source.db:
                    raise SecurityError("Usa tablas locales con nombre schema.tabla.")
                name = f'{source.db}.{source.name}'.casefold()
            else:
                if (not isinstance(source.this, exp.Identifier) or not source.catalog or not source.db
                        or source.catalog.casefold() not in allowed_catalogs):
                    raise SecurityError("Usa tablas multibase autorizadas con nombre base.esquema.tabla.")
                name = f'{source.catalog}.{source.db}.{source.name}'.casefold()
            if source.db.casefold() in {'sys','information_schema'} or (allowed is not None and name not in allowed):
                raise SecurityError("La consulta utiliza tablas fuera del contexto autorizado.")
    return tree

def evaluate_query(query, allowed_tables=None, catalogs=None):
    try:
        validate_query(query, allowed_tables, catalogs)
        return True, ''
    except SecurityError as exc:
        return False, str(exc)
