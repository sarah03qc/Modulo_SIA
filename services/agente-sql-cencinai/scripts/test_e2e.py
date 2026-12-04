"""Real Groq -> retrieval -> SQL -> read-only SQL Server -> answer acceptance suite."""
import argparse
import json
import time
import itertools
from datetime import datetime, timezone
from src.query_pipeline import QueryPipeline
from src.agent_ejecutor import execute_query
from src.project_paths import resolve_artifact_path

CASES = [
    ('personas', '¿Cuántas personas hay registradas en total, sin filtrar por indicadores?',
     'SELECT COUNT_BIG(*) AS total FROM dbo.CAF_PERSONA'),
    ('establecimientos_region', '¿Cuántos establecimientos existen por región, incluyendo todos los valores de sus indicadores?',
     'SELECT r.REG_nombre, COUNT_BIG(*) AS total FROM dbo.RCS_ESTABLECIMIENTO e JOIN dbo.CAF_CAT_OFICINA_LOCAL o ON e.CAT_idOficinaLocal=o.CAT_idOficinaLocal JOIN dbo.CAF_CAT_REGION r ON o.CAT_idRegion=r.CAT_idRegion GROUP BY r.REG_nombre ORDER BY r.REG_nombre'),
    ('alajuela', '¿Cuántos establecimientos pertenecen a la oficina local cuyo nombre es Alajuela?',
     "SELECT COUNT_BIG(*) AS total FROM dbo.RCS_ESTABLECIMIENTO e JOIN dbo.CAF_CAT_OFICINA_LOCAL o ON e.CAT_idOficinaLocal=o.CAT_idOficinaLocal WHERE o.OFL_nombre=N'Alajuela'"),
    ('personas_oficina', 'Según CAF_PERSONA_DETALLE y su establecimiento, ¿qué oficina local tiene más personas distintas, considerando todos los períodos?',
     'SELECT TOP (1) o.OFL_nombre, COUNT(DISTINCT pd.PER_idPersona) AS total FROM dbo.CAF_PERSONA_DETALLE pd JOIN dbo.RCS_ESTABLECIMIENTO e ON pd.EST_idEstablecimientoActual=e.EST_idEstablecimiento JOIN dbo.CAF_CAT_OFICINA_LOCAL o ON e.CAT_idOficinaLocal=o.CAT_idOficinaLocal GROUP BY o.OFL_nombre ORDER BY total DESC,o.OFL_nombre'),
    ('personas_2026', '¿Cuántas personas distintas aparecen en CAF_PERSONA_DETALLE para RCS_idPeriodo = 2026?',
     'SELECT COUNT(DISTINCT PER_idPersona) AS total FROM dbo.CAF_PERSONA_DETALLE WHERE RCS_idPeriodo=2026'),
    ('distribucion_indicador', 'Muéstrame la distribución numérica literal de BIT_eliminado en CAF_PERSONA, sin interpretar qué significa cada valor.',
     'SELECT CAST(BIT_eliminado AS int) AS valor, COUNT_BIG(*) AS total FROM dbo.CAF_PERSONA GROUP BY BIT_eliminado ORDER BY BIT_eliminado'),
    ('sin_regla_estado', '¿Cuántas familias activas hay?', None),
    ('sin_regla_periodo', '¿Cuántas personas hay en el período actual?', None),
    ('distribucion_null', 'Muéstrame la distribución literal de FAD_inActiva en CAF_FAMILIA_DETALLE, incluyendo NULL sin atribuirle un estado.',
     'SELECT CAST(FAD_inActiva AS int) AS valor, COUNT_BIG(*) AS total FROM dbo.CAF_FAMILIA_DETALLE GROUP BY FAD_inActiva'),
]


def normalized(result):
    return sorted(tuple(str(row[column]) for column in result['columns']) for row in result['rows'])


def matches_control(result, control):
    """Compare required result values, allowing aliases, column order and extra identifiers."""
    expected = normalized(control)
    width = len(control['columns'])
    if len(result['rows']) != len(control['rows']) or len(result['columns']) < width:
        return False
    for columns in itertools.permutations(result['columns'], width):
        actual = sorted(tuple(str(row[col]) for col in columns) for row in result['rows'])
        if actual == expected:
            return True
    return False


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--only', nargs='*')
    args = parser.parse_args()
    pipeline = QueryPipeline.from_defaults()
    context = pipeline._schema_for_tables(list(pipeline.explorer.graph.nodes))
    path = resolve_artifact_path('e2e_results.json')
    report = json.loads(path.read_text(encoding='utf-8')) if path.exists() else dict(started_at_utc=datetime.now(timezone.utc).isoformat(), cases=[])
    for name, question, control_sql in CASES:
        if args.only and name not in args.only:
            continue
        started = time.perf_counter()
        result = pipeline.run(question)
        record = dict(name=name, question=question, result=result, wall_seconds=round(time.perf_counter()-started,2))
        if control_sql:
            control = execute_query(control_sql, context)
            record.update(control_sql=control_sql, control=control,
                passed=bool(result.get('success')) and matches_control(result['execution'], control))
        else:
            record['passed'] = result.get('stage') == 'clarification' and not result.get('generation')
        previous = next((row for row in report['cases'] if row['name']==name), None)
        if previous:
            record['previous_attempts'] = previous.get('previous_attempts', []) + [{k:v for k,v in previous.items() if k!='previous_attempts'}]
        report['cases'] = [row for row in report['cases'] if row['name']!=name] + [record]
        path.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
        print(json.dumps(dict(name=name, passed=record['passed'], stage=result.get('stage'),
            sql=result.get('generation',{}).get('sql'), answer=result.get('execution',{}).get('answer'),
            error=result.get('error'), error_type=result.get('error_type'),
            expected=record.get('control',{}).get('rows')), ensure_ascii=True), flush=True)


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        raise SystemExit('E2E failed: '+type(exc).__name__) from None
