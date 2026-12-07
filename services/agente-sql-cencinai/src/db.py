"""SQL Server access using the bundled FreeTDS driver; never logs connection strings."""
import logging
import os
from contextlib import contextmanager
from dotenv import load_dotenv
import pymssql
from src.project_paths import PROJECT_ROOT

load_dotenv(PROJECT_ROOT / ".env", override=False)

class ConfigurationError(RuntimeError):
    pass

class DatabaseError(RuntimeError):
    """Controlled error: the message stays generic for the end user. sql_error_number and
    category are kept for local diagnostics only (never the server message, which may name
    objects or values, nor connection data)."""

    def __init__(self, message, sql_error_number=None, category=None):
        super().__init__(message)
        self.sql_error_number = sql_error_number
        self.category = category


_LOG = logging.getLogger(__name__)

# Fixed classification of common SQL Server / FreeTDS error numbers (diagnostics only).
ERROR_CATEGORIES = {
    102: "syntax", 105: "syntax", 156: "syntax", 170: "syntax", 4145: "syntax",
    207: "invalid_column", 208: "invalid_object", 209: "ambiguous_column", 4104: "invalid_multipart_identifier",
    229: "permission", 230: "permission", 262: "permission", 297: "permission", 300: "permission",
    245: "conversion", 8114: "conversion", 8115: "overflow", 8134: "divide_by_zero",
    468: "collation_conflict", 1222: "lock_timeout", 8120: "grouping", 130: "aggregate",
    18456: "login", 20002: "connection", 20003: "timeout", 20009: "connection", 20047: "connection",
}


def sql_error_number(exc):
    """First SQL Server/DB-Lib error number carried by a pymssql exception, if any."""
    number = getattr(exc, "number", None)
    if isinstance(number, int):
        return number
    stack = list(getattr(exc, "args", ()))
    while stack:
        item = stack.pop(0)
        if isinstance(item, bool):
            continue
        if isinstance(item, int):
            return item
        if isinstance(item, (tuple, list)):
            stack = list(item) + stack
    return None

def limits():
    return max(1, min(int(os.getenv("SQLSERVER_MAX_ROWS", "200")), 1000)), max(1, min(int(os.getenv("SQLSERVER_TIMEOUT", "10")), 60))

@contextmanager
def connection():
    user, password = os.getenv("SQLSERVER_USER"), os.getenv("SQLSERVER_PASSWORD")
    if not user or not password:
        raise ConfigurationError("Faltan SQLSERVER_USER y SQLSERVER_PASSWORD en .env; utiliza una cuenta dedicada de solo lectura.")
    if user.casefold() == "sa":
        raise ConfigurationError("La aplicación no admite la cuenta sa. Configura una cuenta dedicada de solo lectura.")
    conn = None
    try:
        conn = pymssql.connect(server=os.getenv("SQLSERVER_HOST", "localhost"),
            port=os.getenv("SQLSERVER_PORT", "1433"), user=user, password=password,
            database=os.getenv("SQLSERVER_DATABASE", "SIDINACC_LOCAL"),
            login_timeout=5, timeout=limits()[1], autocommit=False, charset="UTF-8",
            appname="CENCINAI readonly experiment", tds_version="7.4")
        yield conn
    except pymssql.Error as exc:
        number = sql_error_number(exc)
        category = ERROR_CATEGORIES.get(number, "other") if number is not None else "unknown"
        _LOG.warning("SQL Server error number=%s category=%s", number, category)
        raise DatabaseError("No se pudo completar la operación en SQL Server. Comprueba conexión, permisos y timeout con el diagnóstico.",
                            sql_error_number=number, category=category) from None
    finally:
        if conn is not None:
            try:
                conn.rollback()
            except pymssql.Error:
                pass
            finally:
                conn.close()

def verify_readonly(conn):
    """Fail closed on elevated roles or effective permissions, including object grants."""
    cur = conn.cursor()
    cur.execute("SELECT IS_SRVROLEMEMBER('sysadmin'), IS_MEMBER('db_owner'), IS_MEMBER('db_datareader')")
    admin, owner, reader = cur.fetchone()
    if admin != 0 or owner != 0 or reader != 1:
        raise ConfigurationError("Se exige db_datareader y una cuenta sin sysadmin ni db_owner.")
    cur.execute("SELECT permission_name FROM sys.fn_my_permissions(NULL, 'DATABASE')")
    allowed = {"CONNECT", "SELECT", "VIEW DEFINITION", "VIEW ANY COLUMN ENCRYPTION KEY DEFINITION", "VIEW ANY COLUMN MASTER KEY DEFINITION", "VIEW SECURITY DEFINITION", "VIEW PERFORMANCE DEFINITION"}
    if any(row[0] not in allowed for row in cur.fetchall()):
        raise ConfigurationError("La cuenta tiene permisos de base adicionales a la lectura. Usa una cuenta dedicada.")
    cur.execute("SELECT permission_name FROM sys.fn_my_permissions(NULL, 'SERVER')")
    if any(row[0] not in {"CONNECT SQL", "VIEW ANY DATABASE"} for row in cur.fetchall()):
        raise ConfigurationError("La cuenta tiene permisos elevados en el servidor.")
    cur.execute("SELECT name FROM sys.schemas WHERE schema_id < 16384 AND name NOT IN ('sys','INFORMATION_SCHEMA')")
    for (schema,) in cur.fetchall():
        cur.execute("SELECT permission_name FROM sys.fn_my_permissions(%s, 'SCHEMA')", (schema,))
        if any(row[0] not in allowed for row in cur.fetchall()):
            raise ConfigurationError("La cuenta tiene permisos de esquema adicionales a la lectura.")
    cur.execute("SELECT QUOTENAME(SCHEMA_NAME(schema_id))+'.'+QUOTENAME(name) FROM sys.objects WHERE is_ms_shipped=0")
    for (name,) in cur.fetchall():
        cur.execute("SELECT permission_name FROM sys.fn_my_permissions(%s, 'OBJECT')", (name,))
        if any(row[0] not in allowed for row in cur.fetchall()):
            raise ConfigurationError("La cuenta tiene permisos de objeto adicionales a la lectura.")
