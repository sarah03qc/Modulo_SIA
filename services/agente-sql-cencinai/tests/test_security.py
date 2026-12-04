import pytest
from src.services.security_check import evaluate_query

CONTEXT = {'dbo.Persona':{}, 'dbo.Region':{}}

@pytest.mark.parametrize('sql', [
 'SELECT COUNT(*) AS total FROM dbo.Persona',
 'SELECT TOP (20) p.Id FROM [dbo].[Persona] AS p ORDER BY p.Id',
 'WITH x AS (SELECT Id FROM dbo.Persona) SELECT COUNT(*) AS total FROM x',
 "SELECT 'DROP; DELETE' AS etiqueta FROM dbo.Persona",
 'SELECT p.Id FROM dbo.Persona p JOIN dbo.Region r ON p.RegionId=r.Id',
])
def test_readonly(sql):
 assert evaluate_query(sql, CONTEXT)[0]

@pytest.mark.parametrize('sql', [
 'DELETE FROM dbo.Persona', 'UPDATE dbo.Persona SET Id=1',
 'DROP TABLE dbo.Persona', 'EXEC dbo.Test', 'GRANT SELECT TO public',
 'SELECT * INTO dbo.Copia FROM dbo.Persona',
 'WITH x AS (SELECT Id FROM dbo.Persona) DELETE FROM dbo.Persona',
 'SELECT 1; SELECT 2', 'SELECT 1; EXEC dbo.Test',
 'SELECT * FROM master.sys.databases', 'SELECT * FROM sys.tables',
 'SELECT * FROM dbo.Otra', 'SELECT * FROM Persona',
 "SELECT * FROM OPENROWSET('SQLNCLI','server=x;','SELECT 1')",
 "SELECT * FROM OPENQUERY(linked, 'SELECT 1')",
 'SELECT dbo.peligrosa()', 'SELECT NEXT VALUE FOR dbo.secuencia',
 'SELECT @@VERSION', 'SELECT @variable = Id FROM dbo.Persona',
 'SELECT * FROM dbo.Persona WITH (UPDLOCK)',
 'SELECT * FROM dbo.Persona OPTION (MAXRECURSION 0)',
 'SELECT * FROM dbo.Persona LIMIT 10',
])
def test_blocks(sql):
 assert not evaluate_query(sql, CONTEXT)[0], sql
