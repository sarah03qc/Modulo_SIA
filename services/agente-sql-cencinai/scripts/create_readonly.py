"""Explicit operator-only provisioning. Passwords remain in memory; never in command arguments."""
import getpass
import os
import pymssql
from src.db import limits

def main():
    print('Configuración explícita de una cuenta dedicada. No modifica filas de SIDINACC_LOCAL.')
    admin = input('Usuario administrador SQL Server: ').strip()
    admin_password = getpass.getpass('Contraseña del administrador (oculta): ')
    password = getpass.getpass('Nueva contraseña para cencinai_reader (oculta): ')
    confirm = getpass.getpass('Repite la nueva contraseña (oculta): ')
    if password != confirm or len(password)<16:
        raise SystemExit('Las contraseñas deben coincidir y tener al menos 16 caracteres.')
    conn = None
    try:
        conn = pymssql.connect(server=os.getenv('SQLSERVER_HOST','localhost'),port=os.getenv('SQLSERVER_PORT','1433'),
            user=admin,password=admin_password,database='master',login_timeout=5,timeout=10,autocommit=True)
        cur = conn.cursor()
        cur.execute("SELECT name FROM sys.server_principals WHERE name=%s", ('cencinai_reader',))
        if cur.fetchone():
            raise SystemExit('Ya existe cencinai_reader. No se cambió su contraseña ni sus permisos. Revisa esa cuenta.')
        escaped = password.replace("'", "''")
        cur.execute("CREATE LOGIN [cencinai_reader] WITH PASSWORD=N'"+escaped+"', CHECK_POLICY=ON, DEFAULT_DATABASE=[SIDINACC_LOCAL]")
        cur.execute("USE [SIDINACC_LOCAL]")
        cur.execute("CREATE USER [cencinai_reader] FOR LOGIN [cencinai_reader]")
        cur.execute("ALTER ROLE [db_datareader] ADD MEMBER [cencinai_reader]")
        cur.execute("GRANT VIEW DEFINITION TO [cencinai_reader]")
        cur.execute("DENY INSERT, UPDATE, DELETE, EXECUTE TO [cencinai_reader]")
        print('Cuenta creada. Configura SQLSERVER_USER=cencinai_reader y su contraseña en .env; ejecuta el diagnóstico.')
    except pymssql.Error:
        raise SystemExit('No se pudo completar la configuración. Un administrador debe revisar el login y usuario cencinai_reader; no se imprimen detalles que puedan contener secretos.') from None
    finally:
        if conn is not None:
            conn.close()

if __name__ == '__main__':
    main()
