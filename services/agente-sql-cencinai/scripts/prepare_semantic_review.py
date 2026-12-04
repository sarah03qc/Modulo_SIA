"""Prepare an explicitly unapproved draft; preserve the original Groq proposals."""
import json
from src.project_paths import resolve_artifact_path
from src.enrich_with_LLM_langchain import review_text, fingerprint


def main():
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--multibase", action="store_true", help="Rebuild review-only multibase proposal")
    if parser.parse_args().multibase:
        from src.multibase_semantic import main as build_multibase
        return build_multibase()
    pending = resolve_artifact_path('catalog_pending.json')
    original = resolve_artifact_path('catalog_llm_unreviewed.json')
    if not original.exists():
        original.write_bytes(pending.read_bytes())
    catalog = json.loads(original.read_text(encoding='utf-8'))
    revisions = {
        'dbo.CAF_CAT_REGION': 'Catálogo de regiones identificadas por una clave primaria, nombre y descripción. El alcance territorial u organizacional y las reglas de vigencia están pendientes de confirmación.',
        'dbo.CAF_CAT_SEXO': 'Catálogo de códigos y descripciones del campo sexo. La metadata no define las categorías ni permite equiparar este campo con identidad de género.',
        'dbo.CAF_CAT_TIPO_CLIENTE': 'Catálogo de tipos de cliente con identificador, código y descripción. CAF_SERVICIO_CLIENTE lo referencia mediante una FK declarada. El significado de los códigos y las reglas de vigencia requieren confirmación.',
        'dbo.CAF_FAMILIA_DETALLE': 'Registros de detalle que vinculan una familia con un período y, opcionalmente, un establecimiento. Contiene un indicador FAD_inActiva cuya interpretación requiere confirmación. La PK identifica el registro de detalle; no demuestra unicidad de la combinación familia-período. Contar filas no equivale necesariamente a contar familias distintas.',
    }
    examples = {
        'dbo.CAF_CAT_OFICINA_LOCAL': ['¿Cuántas oficinas locales hay registradas?', '¿Cuántas oficinas locales hay por región?'],
        'dbo.CAF_CAT_REGION': ['¿Cuántas regiones existen en el catálogo?', '¿Cuáles son los nombres de las regiones?'],
        'dbo.CAF_CAT_SEXO': ['¿Qué códigos y descripciones de sexo existen?', '¿Cuántas personas hay por código de sexo?'],
        'dbo.CAF_CAT_TIPO_CLIENTE': ['¿Cuántos tipos de cliente existen?', '¿Cuántos registros de servicio hay por tipo de cliente?'],
        'dbo.CAF_FAMILIA': ['¿Cuántas familias hay registradas?', '¿Cuántas personas hay por familia?'],
        'dbo.CAF_FAMILIA_DETALLE': ['¿Cuántos registros de detalle familiar hay por período?', '¿Cuántas familias distintas tienen un establecimiento asociado?'],
        'dbo.CAF_PERSONA': ['¿Cuántas personas hay registradas?', '¿Cuántas personas tienen fecha de nacimiento registrada?'],
        'dbo.CAF_PERSONA_DETALLE': ['¿Cuántas personas distintas aparecen en cada período?', '¿Cuántos registros de detalle hay por establecimiento?'],
        'dbo.CAF_SERVICIO': ['¿Qué servicios figuran en el catálogo?', '¿Cuántos servicios diferentes hay registrados?'],
        'dbo.CAF_SERVICIO_CLIENTE': ['¿Cuántas personas distintas hay por servicio?', '¿Cuántos registros de servicio hay por período y mes?'],
        'dbo.RCS_ESTABLECIMIENTO': ['¿Cuántos establecimientos existen por oficina local?', '¿Cuántos establecimientos hay por región?'],
        'dbo.RCS_PERIODO': ['¿Qué períodos están registrados?', '¿Qué períodos tienen un período anterior asociado?'],
    }
    for name, info in catalog.items():
        if info['status'] != 'pending_review':
            raise RuntimeError('Only pending proposals can be prepared.')
        info['review_notes'] = [
            'Estado pendiente: las reglas de borrado lógico, vigencia y tratamiento de NULL no están aprobadas.',
            'Los conteos de filas son aproximados, incluyen todos los registros y no aplican filtros de negocio.',
        ]
        if name in revisions:
            info['description'] = revisions[name]
            info['review_notes'].append('Borrador ajustado para eliminar supuestos no demostrados. La descripción original de Groq se conserva en catalog_llm_unreviewed.json.')
        info['example_questions'] = examples[name]
        info['review_notes'].append('Preguntas de ejemplo ajustadas para evitar códigos, fechas y valores no observados. Las preguntas que necesitan enlaces inferidos dependen de su aprobación.')
        for relationship in info.get('relationship_proposals', []):
            relationship['note'] = 'Coincidencia técnica de nombres y valores; no demuestra semántica de negocio ni constituye una FK.'
    pending.write_text(json.dumps(catalog, ensure_ascii=False, indent=2), encoding='utf-8')
    proposals = [fk for info in catalog.values() for fk in info.get('relationship_proposals', [])]
    resolve_artifact_path('relationship_proposals.json').write_text(json.dumps(proposals, ensure_ascii=False, indent=2), encoding='utf-8')
    header = '''# Diagnóstico y revisión semántica de SIDINACC_LOCAL

Estado: **pendiente de aprobación humana**. No se han creado catálogo activo, grafo ni índices finales.

Diagnóstico: localhost:1433 accesible; base SIDINACC_LOCAL; usuario cencinai_reader; SELECT probado en las 12 tablas. Permisos efectivos de escritura y DDL denegados, incluidos permisos de UPDATE por columna. No se intentó ninguna escritura o DDL. Llamada mínima de Groq completada.

Catálogo real: 1 schema con tablas (dbo), 12 tablas, 58 columnas, 12 PK y 11 FK declaradas. Contraste sys.* / INFORMATION_SCHEMA completado. Todas las FK están habilitadas y son confiables para el motor (is_not_trusted=0).

Las propuestas se generaron con Groq usando únicamente metadata, sin enviar filas de la base. El borrador recibió ajustes técnicos conservadores para quitar supuestos sobre unicidad y valores de códigos. La salida original se conserva en catalog_llm_unreviewed.json. Ningún ajuste constituye aprobación.

## Decisiones pendientes

- Confirmar la semántica de BIT_eliminado, FAD_inActiva y EST_inActivo, incluido el tratamiento de NULL. No equiparar automáticamente «no eliminado» con «activo».
- Confirmar qué período corresponde a cada consulta. No interpretar RCS_idPeriodo como fecha o año sin documentación.
- Separar conteos de personas distintas, familias, registros por período y registros de servicios. La metadata no demuestra unicidad familia-período ni persona-período.
- Revisar los cuatro enlaces inferidos descritos más abajo. Se comprobaron cero huérfanos en los valores no nulos; esto no prueba la regla de negocio. Uno de los dos períodos tiene período anterior NULL.
- Las relaciones oficina-región (tinyint → int) y detalle de persona-establecimiento (numeric → int) usan tipos diferentes. Se contrastaron valores por igualdad, sin modificar tipos ni crear restricciones.

## Fuentes y evidencia

- catalog_raw.json: metadata técnica real.
- diagnostic_real.json: resultados verificables del diagnóstico.
- catalog_llm_unreviewed.json: propuesta original de Groq, sin aprobar.
- catalog_pending.json: borrador actual para revisión, sin aprobar.
- relationship_proposals.json: enlaces inferidos, sin aprobar.

La comprobación reconoce VIEW SECURITY DEFINITION y VIEW PERFORMANCE DEFINITION como permisos de lectura de metadata de SQL Server: https://learn.microsoft.com/en-us/sql/relational-databases/security/metadata-visibility-configuration?view=sql-server-ver16

Se usa JSON Schema estricto para el enriquecimiento, conservando Groq: https://console.groq.com/docs/structured-outputs

---

'''
    resolve_artifact_path('semantic_review.md').write_text(header + review_text(catalog), encoding='utf-8')
    forbidden = ['graph.pkl', 'embeddings.pkl', 'catalog_enriched_llm.json']
    if any(resolve_artifact_path(name).exists() for name in forbidden):
        raise RuntimeError('Unexpected active artifact exists; inspect without approving anything.')
    print('Review ready: 12 pending tables. No final graph, index, or active catalog.')
    print('Pending proposal fingerprint:', fingerprint(catalog))


if __name__ == '__main__':
    main()
