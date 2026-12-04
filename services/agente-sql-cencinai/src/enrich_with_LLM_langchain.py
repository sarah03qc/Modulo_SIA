"""Schema-only semantic proposals; activation requires explicit human approval."""
import copy
import hashlib
import json
from pydantic import BaseModel, ConfigDict
from src.services.agent_services import build_llm, invoke_with_backoff
from src.project_paths import resolve_artifact_path

class ColumnDescription(BaseModel):
    model_config = ConfigDict(extra='forbid')
    column_name: str
    description: str

class Description(BaseModel):
    model_config = ConfigDict(extra='forbid')
    table_description: str
    column_descriptions: list[ColumnDescription]
    example_questions: list[str]

def fingerprint(catalog):
    return hashlib.sha256(json.dumps(catalog,sort_keys=True,ensure_ascii=False).encode()).hexdigest()

def enrich(catalog, completed=None, checkpoint=None):
    llm = build_llm('groq','openai/gpt-oss-20b').with_structured_output(
        Description, method='json_schema', strict=True)
    result = copy.deepcopy(catalog)
    for name, info in result.items():
        if completed and name in completed:
            result[name] = copy.deepcopy(completed[name])
            continue
        prompt = ('Propón documentación semántica en español para una base sintética de CEN-CINAI. '
            'Usa solo esta metadata. Expresa incertidumbre cuando los nombres no permitan concluir. '
            'No inventes relaciones ni significados de códigos. Da preguntas específicas de ejemplo. '
            'La documentación será revisada por un humano antes de activarse. '
            'Distingue personas únicas, registros por período, familias y servicios; no equipares sus conteos. '
            'Las relaciones propuestas no son FK declaradas ni han sido aprobadas. '
            'No supongas valores de códigos, significado de NULL ni reglas de vigencia o borrado lógico. '
            'No interpretes automáticamente período como año ni mes como fecha completa.\n' +
            json.dumps(dict(table=name, columns=info['columns'], foreign_keys=info['foreign_keys'],
                relationship_proposals=info.get('relationship_proposals', [])),ensure_ascii=False))
        doc = invoke_with_backoff(llm, prompt)
        info.update(description=doc.table_description, example_questions=doc.example_questions, status='pending_review')
        descriptions = {item.column_name: item.description for item in doc.column_descriptions}
        for col in info['columns']:
            col['description'] = descriptions.get(col['name'],'')
        if checkpoint is not None:
            checkpoint(name, info)
    return result

def review_text(catalog):
    lines = ['# Propuesta semántica pendiente de revisión', '', 'Revisa significados, relaciones y preguntas antes de aprobar.', '']
    for name, info in catalog.items():
        lines += [f'## {name}', f"Filas aproximadas: {info['row_count']:,}. Estado: pending_review.",
            info['description'], '', 'Relaciones declaradas:']
        if info.get('review_notes'):
            lines += ['', 'Observaciones para revisión:'] + [f'- {note}' for note in info['review_notes']] + ['']
        lines += [f"- {fk['from_column']} → {fk['to_table']}.{fk['to_column']} ({fk['constraint_name']}, posición {fk['ordinal']})" for fk in info['foreign_keys']] or ['- Ninguna FK declarada.']
        lines += ['', 'Preguntas propuestas:']+[f'- {q}' for q in info['example_questions']]+['']
        if info.get('relationship_proposals'):
            lines += ['Relaciones inferidas pendientes de aprobación (no son FK):']
            for fk in info['relationship_proposals']:
                lines.append(f"- {fk['from_table']}.{fk['from_column']} → {fk['to_table']}.{fk['to_column']}; "
                    f"huérfanos: {fk['orphan_rows']}; valores nulos: {fk['null_rows']}. "
                    f"Tipos: {fk['source_type']} → {fk['target_type']}. {fk['note']}")
            lines.append('')
    return '\n'.join(lines)

def main():
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--multibase", action="store_true",
                        help="Build review-only catalog from local evidence; retain historical artifacts")
    args = parser.parse_args()
    if args.multibase:
        from src.multibase_semantic import main as build_multibase
        return build_multibase()
    raw = json.loads(resolve_artifact_path('catalog_raw.json').read_text(encoding='utf-8'))
    proposals_path = resolve_artifact_path('relationship_proposals.json')
    if proposals_path.exists():
        for relationship in json.loads(proposals_path.read_text(encoding='utf-8')):
            raw[relationship['from_table']].setdefault('relationship_proposals', []).append(relationship)
    source_sha = fingerprint(raw)
    partial_path = resolve_artifact_path('catalog_semantic_partial.json')
    completed = {}
    if partial_path.exists():
        saved = json.loads(partial_path.read_text(encoding='utf-8'))
        if saved.get('source_sha256') == source_sha:
            completed = saved.get('tables', {})
    def save_table(name, info):
        completed[name] = copy.deepcopy(info)
        partial_path.write_text(json.dumps(dict(source_sha256=source_sha, tables=completed),
            ensure_ascii=False, indent=2), encoding='utf-8')
        print(f'Propuesta pendiente: {name} ({len(completed)}/{len(raw)})', flush=True)
    proposal = enrich(raw, completed=completed, checkpoint=save_table)
    resolve_artifact_path('catalog_pending.json').write_text(json.dumps(proposal,ensure_ascii=False,indent=2),encoding='utf-8')
    resolve_artifact_path('semantic_review.md').write_text(review_text(proposal),encoding='utf-8')
    print('Propuesta guardada en artifacts/semantic_review.md; NO está aprobada.')
    print('Huella para aprobación explícita:', fingerprint(proposal))

if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        print('Error category:', type(exc).__name__, 'HTTP:', getattr(exc, 'status_code', None))
        raise SystemExit('No se pudo generar la propuesta. Verifica el catálogo y la configuración Groq; no se activó ninguna descripción.') from None
