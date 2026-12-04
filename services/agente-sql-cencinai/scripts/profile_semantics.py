"""SELECT-only evidence. Observed values do not establish business meanings."""
import json
from datetime import datetime, timezone
from src.db import connection, verify_readonly
from src.project_paths import resolve_artifact_path


def main():
    catalog = json.loads(resolve_artifact_path('catalog_raw.json').read_text(encoding='utf-8'))
    report = {'checked_at_utc': datetime.now(timezone.utc).isoformat(), 'distributions': []}
    with connection() as conn:
        verify_readonly(conn)
        cur = conn.cursor()
        for table, info in catalog.items():
            for column in info['columns']:
                name = column['name']
                if name not in {'BIT_eliminado', 'FAD_inActiva', 'EST_inActivo'}:
                    continue
                obj = '['+info['schema']+'].['+info['name']+']'
                sql = f'SELECT [{name}], COUNT_BIG(*) AS filas FROM {obj} GROUP BY [{name}] ORDER BY [{name}]'
                cur.execute(sql)
                rows = [dict(value=int(r[0]) if isinstance(r[0], bool) else r[0], rows=r[1]) for r in cur.fetchall()]
                report['distributions'].append(dict(table=table, column=name, sql=sql, values=rows,
                    interpretation='Observed values only; 0, 1 and NULL meanings remain unconfirmed.'))
        sql = 'SELECT [RCS_idPeriodo],[RCS_descripcion],[RCS_periodoAnterior],[BIT_eliminado] FROM [dbo].[RCS_PERIODO] ORDER BY [RCS_idPeriodo]'
        cur.execute(sql)
        report['periods'] = [dict(zip(['id','description','previous_id','BIT_eliminado'], r)) for r in cur.fetchall()]
        report['period_sql'] = sql
        report['period_notes'] = 'No current-period flag or rule established. MAX(id) must not be treated as current.'
    resolve_artifact_path('semantic_evidence.json').write_text(json.dumps(report, default=str, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(report, default=str, ensure_ascii=True, indent=2))


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        raise SystemExit('Profile failed: '+type(exc).__name__) from None
