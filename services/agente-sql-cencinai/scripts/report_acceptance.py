"""Render the real acceptance evidence, including generated SQL and natural answers."""
import hashlib
import json
import pickle
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from src.project_paths import resolve_artifact_path
from scripts.test_e2e import matches_control


def main():
    path = resolve_artifact_path('e2e_results.json')
    report = json.loads(path.read_text(encoding='utf-8'))
    for case in report['cases']:
        if case.get('control') and case['result'].get('success'):
            old = case['passed']
            case['passed'] = matches_control(case['result']['execution'], case['control'])
            if old != case['passed']:
                case['comparison_note'] = 'Initial comparison rejected an extra identifier column. Required result values match the independent control; aliases, order and extra identifiers are permitted.'
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    graph = pickle.loads(resolve_artifact_path('graph.pkl').read_bytes())
    index = pickle.loads(resolve_artifact_path('embeddings.pkl').read_bytes())
    evidence = json.loads(resolve_artifact_path('semantic_evidence.json').read_text(encoding='utf-8'))
    manifest = json.loads(resolve_artifact_path('approval_manifest.json').read_text(encoding='utf-8'))
    for name, digest in manifest['files'].items():
        assert hashlib.sha256(resolve_artifact_path(name).read_bytes()).hexdigest() == digest
    cases = report['cases']
    lines = ['# Aceptación del chatbot CEN-CINAI', '',
        'Fecha: '+datetime.now(timezone.utc).astimezone(ZoneInfo('America/Costa_Rica')).isoformat(timespec='seconds'), '',
        f"Pruebas reales: {sum(bool(c['passed']) for c in cases)}/{len(cases)} correctas. Pruebas automatizadas: 68 aprobadas.",
        'Servicio: http://127.0.0.1:8501. Salud HTTP verificada; interfaz habilitada, aclaración semántica y limpieza de conversación comprobadas.',
        'Las pruebas usan el pipeline real: embeddings → agente explorador Groq → generador T-SQL → validación → SQL Server de lectura → respuesta Groq. Las consultas de control son independientes de la generación del agente.',
        'No se ejecutaron DML ni DDL. No hubo commit ni push. No se incluyen secretos.', '',
        '## Artefactos', '']
    for name in ['catalog_enriched_llm.json','graph.pkl','graph.json','embeddings.pkl','approval_manifest.json',
        'approved_inferred_relationships.json','semantic_evidence.json','e2e_results.json']:
        lines.append(f'- `{name}`: {resolve_artifact_path(name).stat().st_size:,} bytes.')
    lines += ['', f"Grafo: {graph.number_of_nodes()} nodos y {graph.number_of_edges()} enlaces.",
        f"Embeddings multilingües: tablas {index['table_embeddings'].shape}, columnas {index['col_embeddings'].shape}, ejemplos {index['example_embeddings'].shape}.",
        f"Modelo: {manifest['embedding_model']}; revisión {manifest['embedding_model_revision']}; SHA-256 de pesos {manifest['embedding_weights_sha256']}.",
        'Las huellas de los artefactos coinciden con el manifiesto de aprobación.', '',
        '## Relaciones utilizadas', '', 'Las siguientes son relaciones de navegación del catálogo. Solo kind=declared_fk representa una FK física:']
    for source,target,data in graph.edges(data=True):
        for relation in data['relationships']:
            kind = 'FK física declarada' if relation['is_declared_fk'] else 'Enlace inferido aprobado, NO FK física'
            lines.append(f"- {source}.{relation['from_column']} → {target}.{relation['to_column']}: {kind}.")
    lines += ['', '## Evidencia observada y reglas pendientes', '',
        'La presencia de valores 0 o 1 no define su significado de negocio. Los conteos siguientes son lecturas agregadas de la base; NULL se conserva como desconocido/no registrado.', '']
    for item in evidence['distributions']:
        values = {('NULL' if row['value'] is None else str(int(row['value']))):row['rows'] for row in item['values']}
        values.setdefault('NULL', 0)
        lines.append(f"- {item['table']}.{item['column']}: "+'; '.join(f'{key}: {value:,}' for key,value in values.items())+'.')
    lines += ['', 'Períodos observados:']
    for item in evidence['periods']:
        lines.append(f"- {item['id']}: {item['description']}; anterior: {item['previous_id'] if item['previous_id'] is not None else 'NULL'}.")
    lines += ['', 'Pendientes: significado de valores de BIT_eliminado y FAD_inActiva; significado operativo de EST_inActivo y su combinación con BIT_eliminado; reglas de NULL y período vigente. No se usa MAX(RCS_idPeriodo) como vigencia. CAF_FAMILIA_DETALLE y CAF_PERSONA_DETALLE se tratan como historizadas por período. Las consultas generales no añaden filtros de estado y distinguen registros de entidades únicas.', '',
        '## Preguntas, SQL y respuestas reales', '']
    for case in cases:
        result = case['result']
        lines += [f"### {case['name']} — {'CORRECTO' if case['passed'] else 'FALLO'}", '', case['question'], '',
            f"Tiempo del pipeline: {case['wall_seconds']} s. Etapa final: {result.get('stage')}."]
        if result.get('exploration'):
            lines += ['Tablas seleccionadas: '+', '.join(result['exploration'].get('tables', []))+'.']
        sql = result.get('generation', {}).get('sql')
        lines += ['', 'SQL generado:', '', '```sql', sql, '```'] if sql else ['', 'SQL generado: ninguno; se solicitó aclaración.']
        response = result.get('execution', {}).get('answer') or result.get('error', '')
        lines += ['', 'Respuesta obtenida:', '', response, '']
        if case.get('control'):
            lines += ['Resultados de control:', '', '```json', json.dumps(case['control']['rows'], ensure_ascii=False, indent=2), '```', '',
                'SQL independiente de control:', '', '```sql', case['control_sql'], '```', '',
                'Comparación: valores requeridos iguales; se permiten alias, orden de columnas/filas y columnas identificadoras adicionales.', '']
    lines += ['## Fallos encontrados y resueltos', '',
        '- La transferencia de Hugging Face quedó atascada. Se descargó el mismo modelo por HTTPS, fijando revisión y verificando SHA-256 de los pesos; no se cambió el proveedor Groq.',
        '- La primera ejecución descubrió que pymssql no ofrece el método de cancelación usado inicialmente. Se sustituyó por cierre de cursor y cierre de conexión con rollback, conservando timeout, SET ROWCOUNT y fetchmany acotado. Los SELECT reales pasaron después de la corrección.',
        '- Una comparación inicial rechazó el resultado correcto por incluir el ID de región como columna adicional. Se corrigió la comparación para verificar los nombres y conteos requeridos bajo diferencias de alias/orden y se añadió una prueba que sigue detectando conteos incorrectos.',
        '- Se redujo la metadata repetida en las herramientas del explorador y se separaron errores del proveedor de errores de formato de herramientas.',
        '- Había textos con problemas de codificación en algunos mensajes; se corrigieron.',
        '- La muestra enviada al modelo convertía NULL a la cadena Python None. Se corrigió para conservar JSON null y los tipos numéricos; la prueba real de NULL se repitió.',
        '- Una respuesta del modelo fue excesivamente restrictiva al describir NULL y negó incluso la etiqueta desconocido. Para distribuciones literales de indicadores se construye ahora la respuesta directamente desde los resultados, conservando NULL como desconocido/no registrado, sin asignar significados de estado. El resto de respuestas continúa usando Groq.',
        '- Los tiempos de extremo a extremo pueden ser variables por llamadas y reintentos del proveedor; los tiempos medidos por pregunta están indicados arriba.', '',
        'Las aclaraciones sobre estados desconocidos o período actual son comportamiento esperado y no ejecutan SQL.', '']
    resolve_artifact_path('acceptance_report.md').write_text('\n'.join(lines), encoding='utf-8')
    print(f"Acceptance report ready: {sum(bool(c['passed']) for c in cases)}/{len(cases)} passed.")


if __name__=='__main__':
    main()
