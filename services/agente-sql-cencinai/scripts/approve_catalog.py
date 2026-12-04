"""Run only after the human has reviewed semantic_review.md and catalog_pending.json."""
import argparse
import json
import pickle
import hashlib
from datetime import datetime, timezone
from pathlib import Path
import networkx as nx
from src.project_paths import resolve_artifact_path
from src.enrich_with_LLM_langchain import fingerprint
from src.build_graph import build_graph, build_embedding_index, embedding_model_location
from src.semantic_policy import RULES

def main():
    parser = argparse.ArgumentParser(description='Activar una propuesta revisada; la huella impide aprobar otra versión por accidente.')
    parser.add_argument('--approve-sha256', required=True)
    args = parser.parse_args()
    catalog = json.loads(resolve_artifact_path('catalog_pending.json').read_text(encoding='utf-8'))
    if args.approve_sha256 != fingerprint(catalog):
        raise SystemExit('La huella no coincide. Revisa la propuesta actual antes de aprobar.')
    evidence = json.loads(resolve_artifact_path('semantic_evidence.json').read_text(encoding='utf-8'))
    column_rules = {
        'BIT_eliminado': 'Indicador asociado a eliminación lógica. No se confirma significado de 0, 1 o NULL; no filtrar por defecto.',
        'FAD_inActiva': 'Indicador de estado/actividad del registro familiar. Semántica de 0, 1 y NULL no confirmada.',
        'EST_inActivo': 'Indicador relacionado con actividad del establecimiento. No se ha definido su combinación con BIT_eliminado.',
    }
    inferred = []
    for info in catalog.values():
        if not info.get('description'):
            raise SystemExit('Hay descripciones vacías; revisa el catálogo.')
        info['status'] = 'active'
        info['semantic_rules'] = RULES
        info['business_rules_status'] = 'partially_unresolved'
        info['review_notes'] = ['Descripciones y relaciones aprobadas explícitamente por el usuario; reglas de estado, NULL y período vigente aún sin confirmar.']
        info['inferred_relationships'] = []
        for relation in info.pop('relationship_proposals', []):
            approved = dict(relation, status='approved', kind='inferred', is_declared_fk=False,
                constraint_name=None, approval_source='Explicit user approval in this chat')
            info['inferred_relationships'].append(approved)
            inferred.append(approved)
        for col in info['columns']:
            if col['name'] in column_rules:
                col['description'] = column_rules[col['name']]
                observed = next((row['values'] for row in evidence['distributions']
                    if row['table'] == info['table'] and row['column'] == col['name']), [])
                col['observed_distribution'] = [dict(value=int(v['value']) if isinstance(v['value'], bool) else v['value'], rows=v['rows']) for v in observed]
            if col['name'] == 'RCS_idPeriodo':
                col['description'] = 'Identificador de período. No implica orden cronológico ni período vigente; no usar MAX como regla de vigencia.'
        if info['table'] in {'dbo.CAF_FAMILIA_DETALLE','dbo.CAF_PERSONA_DETALLE'}:
            info['historical_by_period'] = True
            info['description'] += ' Tabla historizada por período. Un registro de detalle no equivale necesariamente a una entidad distinta; no hay regla de período vigente.'
    assert len(catalog) == 12 and len(inferred) == 4
    graph = build_graph(catalog)
    # Build all assets before publishing an active catalog.
    index = build_embedding_index(graph)
    for filename, payload in [('graph.pkl',graph),('embeddings.pkl',index)]:
        resolve_artifact_path(filename).write_bytes(pickle.dumps(payload))
    resolve_artifact_path('catalog_enriched_llm.json').write_text(json.dumps(catalog,ensure_ascii=False,indent=2),encoding='utf-8')
    resolve_artifact_path('graph.json').write_text(json.dumps(nx.node_link_data(graph), ensure_ascii=False, indent=2), encoding='utf-8')
    resolve_artifact_path('approved_inferred_relationships.json').write_text(json.dumps(inferred, ensure_ascii=False, indent=2), encoding='utf-8')
    record = dict(approved_at_utc=datetime.now(timezone.utc).isoformat(), approval='Explicit user approval of 12 tables, 11 physical FKs and 4 inferred links, subject to unresolved semantic rules.',
        pending_sha256=args.approve_sha256, semantic_rules=RULES, physical_foreign_keys=11, inferred_links=4,
        embedding_model='paraphrase-multilingual-MiniLM-L12-v2', tables=12,
        files={name:hashlib.sha256(resolve_artifact_path(name).read_bytes()).hexdigest()
            for name in ['catalog_enriched_llm.json','graph.pkl','graph.json','embeddings.pkl','semantic_evidence.json']})
    model_manifest = Path(embedding_model_location('paraphrase-multilingual-MiniLM-L12-v2')) / 'download_manifest.json'
    if model_manifest.exists():
        model = json.loads(model_manifest.read_text(encoding='utf-8'))
        record['embedding_model_revision'] = model['revision']
        record['embedding_weights_sha256'] = model['files']['model.safetensors']['sha256']
    resolve_artifact_path('approval_manifest.json').write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding='utf-8')
    print(f'Catálogo aprobado: {len(catalog)} tablas; grafo e índice generados.')

if __name__ == '__main__':
    main()
