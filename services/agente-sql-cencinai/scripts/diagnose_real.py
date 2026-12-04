"""Read-only acceptance diagnostics; never attempts DML, DDL, or procedure execution."""
import json
import os
import socket
from datetime import datetime, timezone
from pathlib import Path
from src.db import connection, verify_readonly
from src.project_paths import resolve_artifact_path

def quoted(name):
    return '['+name.replace(']',']]')+']'

def main():
    catalog=json.loads(resolve_artifact_path('catalog_raw.json').read_text(encoding='utf-8'))
    report={'checked_at_utc':datetime.now(timezone.utc).isoformat(), 'method':'Effective permissions and SELECT probes only; no DML/DDL attempts.'}
    with socket.create_connection(('localhost',1433),timeout=3):
        report['tcp_localhost_1433']=True
    with connection() as conn:
        verify_readonly(conn)
        cur=conn.cursor()
        cur.execute("SELECT DB_NAME(),USER_NAME(),CAST(1 AS int)")
        db,user,probe=cur.fetchone()
        assert db=='SIDINACC_LOCAL' and user=='cencinai_reader' and probe==1
        report.update(database=db,user=user,select_probe=True,readonly_effective_permissions=True)
        perms=['INSERT','UPDATE','DELETE','EXECUTE','ALTER','CONTROL','CREATE TABLE','CREATE VIEW','CREATE PROCEDURE','CREATE FUNCTION','CREATE SCHEMA','ALTER ANY SCHEMA','ALTER ANY USER','ALTER ANY ROLE','TAKE OWNERSHIP']
        rights={}
        for perm in perms:
            cur.execute("SELECT HAS_PERMS_BY_NAME(DB_NAME(),'DATABASE',%s)",(perm,))
            rights[perm]=cur.fetchone()[0]
        assert all(value==0 for value in rights.values()), 'Elevated or indeterminate permissions'
        report['database_mutation_permissions']=rights
        cur.execute("SELECT TABLE_SCHEMA,TABLE_NAME FROM INFORMATION_SCHEMA.TABLES WHERE TABLE_TYPE='BASE TABLE'")
        visible={f'{s}.{t}' for s,t in cur.fetchall()}
        assert visible==set(catalog)
        cur.execute("SELECT TABLE_SCHEMA,TABLE_NAME,COLUMN_NAME,DATA_TYPE,IS_NULLABLE FROM INFORMATION_SCHEMA.COLUMNS")
        cols={(f'{s}.{t}',n):(typ,nullable=='YES') for s,t,n,typ,nullable in cur.fetchall() if f'{s}.{t}' in catalog}
        assert len(cols)==sum(len(t['columns']) for t in catalog.values())
        for name,info in catalog.items():
            for col in info['columns']:
                assert cols[name,col['name']]==(col['type'],col['nullable'])
                obj=quoted(info['schema'])+'.'+quoted(info['name'])
                for perm in ('UPDATE',):
                    cur.execute("SELECT HAS_PERMS_BY_NAME(%s,'OBJECT',%s,%s,'COLUMN')",(obj,perm,col['name']))
                    assert cur.fetchone()[0]==0, 'Column write permissions or unknown'
        cur.execute("""SELECT k.TABLE_SCHEMA,k.TABLE_NAME,k.COLUMN_NAME FROM INFORMATION_SCHEMA.KEY_COLUMN_USAGE k
            JOIN INFORMATION_SCHEMA.TABLE_CONSTRAINTS tc ON tc.CONSTRAINT_SCHEMA=k.CONSTRAINT_SCHEMA AND tc.CONSTRAINT_NAME=k.CONSTRAINT_NAME
            WHERE tc.CONSTRAINT_TYPE='PRIMARY KEY'""")
        pk={(f'{s}.{t}',n) for s,t,n in cur.fetchall()}
        assert pk=={(name,c['name']) for name,info in catalog.items() for c in info['columns'] if c['is_pk']}
        cur.execute("SELECT CONSTRAINT_SCHEMA,CONSTRAINT_NAME FROM INFORMATION_SCHEMA.REFERENTIAL_CONSTRAINTS")
        fks={(s,n) for s,n in cur.fetchall()}
        actual={(info['schema'],fk['constraint_name']) for info in catalog.values() for fk in info['foreign_keys']}
        assert fks==actual
        cur.execute("""SELECT fk.name,ss.name,st.name,sc.name,ts.name,tt.name,tc.name,fkc.constraint_column_id,fk.is_disabled,fk.is_not_trusted
            FROM sys.foreign_keys fk JOIN sys.foreign_key_columns fkc ON fkc.constraint_object_id=fk.object_id
            JOIN sys.tables st ON st.object_id=fkc.parent_object_id JOIN sys.schemas ss ON ss.schema_id=st.schema_id
            JOIN sys.columns sc ON sc.object_id=st.object_id AND sc.column_id=fkc.parent_column_id
            JOIN sys.tables tt ON tt.object_id=fkc.referenced_object_id JOIN sys.schemas ts ON ts.schema_id=tt.schema_id
            JOIN sys.columns tc ON tc.object_id=tt.object_id AND tc.column_id=fkc.referenced_column_id WHERE st.is_ms_shipped=0""")
        fk_rows=cur.fetchall()
        mapped={(fk['constraint_name'],name,fk['from_column'],fk['to_table'],fk['to_column'],fk['ordinal']) for name,info in catalog.items() for fk in info['foreign_keys']}
        assert mapped=={(n,f'{ss}.{st}',sc,f'{ts}.{tt}',tc,ordinal) for n,ss,st,sc,ts,tt,tc,ordinal,disabled,untrusted in fk_rows}
        report['foreign_key_health']=[dict(name=row[0],disabled=bool(row[-2]),untrusted=bool(row[-1])) for row in fk_rows]
        report['schema_names_with_tables']=sorted({t['schema'] for t in catalog.values()})
        report['table_count']=len(catalog)
        report['column_count']=len(cols)
        report['primary_key_column_count']=len(pk)
        report['foreign_key_count']=len(fks)
        report['metadata_crosscheck']='sys.* matches INFORMATION_SCHEMA; FK endpoints and ordinals checked'
        report['table_select_probes']={}
        for name,info in catalog.items():
            cur.execute('SELECT TOP (1) 1 FROM '+quoted(info['schema'])+'.'+quoted(info['name']))
            cur.fetchall()
            report['table_select_probes'][name]=True
        proposals=[]
        candidates=[('dbo.CAF_CAT_OFICINA_LOCAL','CAT_idRegion','dbo.CAF_CAT_REGION','CAT_idRegion'),
            ('dbo.RCS_ESTABLECIMIENTO','CAT_idOficinaLocal','dbo.CAF_CAT_OFICINA_LOCAL','CAT_idOficinaLocal'),
            ('dbo.CAF_PERSONA_DETALLE','EST_idEstablecimientoActual','dbo.RCS_ESTABLECIMIENTO','EST_idEstablecimiento'),
            ('dbo.RCS_PERIODO','RCS_periodoAnterior','dbo.RCS_PERIODO','RCS_idPeriodo')]
        for source,col,target,key in candidates:
            src=catalog[source]; dst=catalog[target]
            cur.execute('SELECT COUNT_BIG(*),SUM(CASE WHEN s.'+quoted(col)+' IS NULL THEN CAST(1 AS bigint) ELSE 0 END),SUM(CASE WHEN s.'+quoted(col)+' IS NOT NULL AND t.'+quoted(key)+' IS NULL THEN CAST(1 AS bigint) ELSE 0 END) FROM '+quoted(src['schema'])+'.'+quoted(src['name'])+' s LEFT JOIN '+quoted(dst['schema'])+'.'+quoted(dst['name'])+' t ON s.'+quoted(col)+'=t.'+quoted(key))
            count,nulls,orphans=cur.fetchone()
            proposals.append(dict(from_table=source,from_column=col,to_table=target,to_column=key,
                source_type=next(c['type'] for c in src['columns'] if c['name']==col),target_type=next(c['type'] for c in dst['columns'] if c['name']==key),
                source_rows=count,null_rows=nulls or 0,orphan_rows=orphans or 0,status='pending_review',kind='inferred_not_declared',
                note='Coincidencia técnica de nombres y valores; no demuestra semántica de negocio ni constituye una FK.'))
        resolve_artifact_path('relationship_proposals.json').write_text(json.dumps(proposals,ensure_ascii=False,indent=2),encoding='utf-8')
        report['implicit_relationship_proposal_count']=len(proposals)
        report['column_write_permissions']=False
    from groq import Groq
    client=Groq(api_key=os.environ['GROQ_API_KEY'],timeout=20,max_retries=0)
    response=client.chat.completions.create(model=os.getenv('GROQ_EXECUTOR_MODEL','openai/gpt-oss-20b'),
        messages=[{'role':'user','content':'Responde solamente OK.'}],max_completion_tokens=256,temperature=0,reasoning_effort='low')
    assert response.choices[0].message.content, 'Empty Groq response'
    report['groq_minimal_completion']=True
    report['groq_completion_model']=response.model
    report['final_graph_or_index_built']=False
    resolve_artifact_path('diagnostic_real.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(report,ensure_ascii=True,indent=2))

if __name__=='__main__':
    try:
        main()
    except Exception as exc:
        print('Diagnóstico incompleto. Tipo de error:',type(exc).__name__)
        import traceback
        print('Local check line:',traceback.extract_tb(exc.__traceback__)[-1].lineno)
        raise SystemExit(1) from None
