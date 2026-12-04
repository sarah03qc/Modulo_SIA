"""Safe diagnostic: statuses only, no secrets or exception payloads."""
import importlib.util
import os
import socket
from src.db import connection, verify_readonly, ConfigurationError, DatabaseError

def main():
    with socket.socket() as sock:
        sock.settimeout(3)
        reachable = sock.connect_ex((os.getenv('SQLSERVER_HOST','localhost'),int(os.getenv('SQLSERVER_PORT','1433')))) == 0
    print('SQL TCP:', 'accesible' if reachable else 'no accesible')
    for key in ('SQLSERVER_USER','SQLSERVER_PASSWORD','GROQ_API_KEY'):
        print(key+':', 'configurada' if os.getenv(key) else 'FALTA')
    if not os.getenv('SQLSERVER_USER') or not os.getenv('SQLSERVER_PASSWORD'):
        return 1
    try:
        with connection() as conn:
            verify_readonly(conn)
            print('SQL autenticación y permisos: OK (solo lectura)')
    except (ConfigurationError, DatabaseError) as exc:
        print(str(exc))
        return 1
    if os.getenv('GROQ_API_KEY'):
        try:
            from groq import Groq
            client = Groq(api_key=os.environ['GROQ_API_KEY'],timeout=10,max_retries=0)
            names = {m.id for m in client.models.list().data}
            for name in (os.getenv('GROQ_EXPLORER_MODEL','openai/gpt-oss-120b'),os.getenv('GROQ_GENERATOR_MODEL','openai/gpt-oss-120b'),os.getenv('GROQ_EXECUTOR_MODEL','openai/gpt-oss-20b')):
                if name not in names:
                    print('Groq: un modelo configurado no está disponible.')
                    return 1
            print('Groq: clave válida y modelos disponibles.')
        except Exception:
            print('Groq: no se pudo verificar la clave o la disponibilidad de modelos.')
            return 1
    else:
        return 1
    return 0

if __name__ == '__main__':
    raise SystemExit(main())
