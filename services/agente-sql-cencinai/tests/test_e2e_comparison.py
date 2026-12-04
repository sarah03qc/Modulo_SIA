from scripts.test_e2e import matches_control


def test_aliases_extra_identifiers_and_order_are_not_query_failures():
    control = dict(columns=['region','count'],rows=[dict(region='A',count=2),dict(region='B',count=3)])
    result = dict(columns=['id','cantidad','nombre'],rows=[dict(id=8,cantidad=3,nombre='B'),dict(id=9,cantidad=2,nombre='A')])
    assert matches_control(result,control)
    result['rows'][0]['cantidad']=4
    assert not matches_control(result,control)
