from contextlib import contextmanager
from src import extract_catalog as ext
import pytest


def column(table, name, pk=0, collation=None, object_type="U "):
    return dict(schema_name="dbo", table_name=table, object_type=object_type,
                column_name=name, data_type="nvarchar" if collation else "int",
                max_length=40 if collation else 4, precision=0, scale=0,
                is_nullable=False, collation_name=collation, pk_ordinal=pk,
                row_count=None if object_type.strip()=="V" else 2)


def fk(source, target, col, ordinal):
    return dict(constraint_name="FK_Composite", from_schema="dbo", from_name=source,
                from_column=col, to_schema="dbo", to_name=target, to_column=col,
                ordinal=ordinal, is_disabled=False, is_not_trusted=False)


def test_same_name_different_databases_and_collation():
    a = ext.catalog_from_metadata(ext.DATABASES[0], [column("Person", "id", 1, "Latin1_General_100_CI_AS")], [])
    b = ext.catalog_from_metadata(ext.DATABASES[1], [column("Person", "id", 1, "SQL_Latin1_General_CP1_CI_AS")], [])
    result = {**a, **b}
    assert len(result) == 2
    assert result["SIA_CENCINAI.dbo.Person"]["columns"][0]["collation"] == "Latin1_General_100_CI_AS"
    assert result["SIDINACC_LOCAL.dbo.Person"]["columns"][0]["collation"] == "SQL_Latin1_General_CP1_CI_AS"


def test_composite_keys_order_and_qualified_endpoints():
    cols = [column("Parent", "B", 2), column("Parent", "A", 1),
            column("Child", "A", 1), column("Child", "B", 2),
            column("Summary", "total", object_type="V ")]
    db = ext.DATABASES[0]
    result = ext.catalog_from_metadata(db, cols, [fk("Child", "Parent", "B", 2), fk("Child", "Parent", "A", 1)])
    parent, child = result[db+".dbo.Parent"], result[db+".dbo.Child"]
    assert parent["primary_key"] == ["A", "B"]
    assert len(child["foreign_keys"]) == 2
    assert child["foreign_key_constraints"][0]["columns"] == [
        dict(from_column="A", to_column="A", ordinal=1),
        dict(from_column="B", to_column="B", ordinal=2)]
    assert child["foreign_keys"][0]["to_table"] == db+".dbo.Parent"
    assert result[db+".dbo.Summary"]["object_type"] == "view"
    assert ext.summarize(result)[db]["foreign_keys"] == 1


def test_extract_both_with_fixed_context_and_permissions(monkeypatch):
    class Cursor:
        database = None
        statement = None
        def execute(self, sql):
            self.statement = sql
            if sql.startswith("USE "):
                self.database = sql[5:-1]
        def fetchone(self):
            return {"sia":1,"sid":1}
        def fetchall(self):
            return [column("Person","id",1)] if self.statement == ext.COLUMN_SQL else []
        def close(self):
            pass
    cursor = Cursor()
    class Conn:
        def cursor(self, as_dict=False):
            return cursor
    @contextmanager
    def connection():
        yield Conn()
    checked = []
    monkeypatch.setenv("SQLSERVER_USER","cencinai_reader")
    monkeypatch.setattr(ext,"connection",connection)
    monkeypatch.setattr(ext,"verify_readonly",lambda conn: checked.append(cursor.database))
    actual = ext.extract_catalog()
    assert checked == list(ext.DATABASES)
    assert set(actual) == {db+".dbo.Person" for db in ext.DATABASES}


def test_missing_foreign_key_endpoint_fails_closed():
    with pytest.raises(ValueError, match="extremo"):
        ext.catalog_from_metadata(ext.DATABASES[0], [column("Child","A")], [fk("Child","Missing","A",1)])
