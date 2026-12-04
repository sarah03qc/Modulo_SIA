import json
from scripts import diagnose_stage1 as diagnostic


def test_padded_object_type_and_new_tables_do_not_invalidate_historical_schema(tmp_path, monkeypatch):
    monkeypatch.setattr(diagnostic, "PROJECT_ROOT", tmp_path)
    (tmp_path / "artifacts").mkdir()
    old = {"dbo.A": {"columns": [{"name": "id", "type": "int", "max_length": 4,
                                   "precision": 10, "scale": 0, "nullable": False, "is_pk": True}],
                     "foreign_keys": []}}
    (tmp_path / "artifacts" / "catalog_raw.json").write_text(json.dumps(old), encoding="utf8")
    col = dict(schema_name="dbo", object_name="A", object_type="U ", column_name="id",
               data_type="int", max_length=4, precision=10, scale=0, is_nullable=False)
    added = dict(col, object_name="B")
    keys = [{"schema_name":"dbo","object_name":t,"column_name":"id","is_primary_key":True} for t in ("A","B")]
    live = {"columns":[col, added], "foreign_keys":[], "unique_keys":keys}
    delta = diagnostic.compare_historical(live)
    assert delta["removed_columns"] == []
    assert delta["added_columns"] == [("dbo.B","id")]
    assert not diagnostic.historical_schema_incompatible(delta)
    live["columns"][0]["data_type"] = "bigint"
    assert diagnostic.historical_schema_incompatible(diagnostic.compare_historical(live))
