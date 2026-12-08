"""Approved territorial relations (Paso 7.2.1), shared by the relationship generator
(src/multibase_history.logical_relationships) and scripts/enable_territorial_relations.

Meaning: territorial scope registered when the referral was made (copied into the case), not
necessarily the current location (establishment -> local office -> region).
"""
VERSION = "7.2.1-territorial"
SIA, SID = "SIA_CENCINAI.dbo.", "SIDINACC_LOCAL.dbo."
EVIDENCE = [
    "docs/PASO-7.2-REFINAMIENTO-FUNCIONAL.md, sección 2 (diagnóstico territorial, 2026-12-07)",
    "scripts/diagnose_territorial.py → results/territorial_diagnosis.json: cobertura total, 0 sin correspondencia, "
    "0 diferencias con la ruta por establecimiento en 1 447 casos",
    "apps/api/src/modules/proceso-interdisciplinario/repositorio-proceso.js: INSERT caso_ai copia el ámbito de la referencia",
    "apps/api/src/modules/references/reference-snapshot.js e infrastructure/integrations/sidinacc-person-reader.js: "
    "ámbito tomado de SIDINACC (establecimiento → oficina local → región) al referir",
]
NOTE = ("Ámbito territorial registrado al momento de la referencia (copiado al caso); no necesariamente la ubicación "
        "actual, que se obtiene por establecimiento → oficina local → región.")
TARGETS = {"oficina_local_id": ("CAF_CAT_OFICINA_LOCAL", "CAT_idOficinaLocal", "oficina local"),
           "region_id": ("CAF_CAT_REGION", "CAT_idRegion", "región")}
DESCRIPTIONS = {
    ("caso_ai", "oficina_local_id"): "Oficina local del ámbito territorial registrado del caso, copiado de su referencia; "
                                      "relación autorizada con CAF_CAT_OFICINA_LOCAL. No es necesariamente la oficina actual del establecimiento.",
    ("caso_ai", "region_id"): "Región del ámbito territorial registrado del caso, copiado de su referencia; relación "
                               "autorizada con CAF_CAT_REGION. No es necesariamente la región actual del establecimiento.",
    ("ref_referencia", "oficina_local_id"): "Oficina local del ámbito territorial registrado al momento de la referencia "
                                             "(tomado de SIDINACC); relación autorizada con CAF_CAT_OFICINA_LOCAL. No es necesariamente la oficina actual.",
    ("ref_referencia", "region_id"): "Región del ámbito territorial registrado al momento de la referencia (tomado de "
                                      "SIDINACC); relación autorizada con CAF_CAT_REGION. No es necesariamente la región actual.",
}


def relation(source_table, column):
    target, target_column, _ = TARGETS[column]
    return {
        "from_table": SIA + source_table, "to_table": SID + target,
        "column_pairs": [{"from_column": column, "to_column": target_column, "ordinal": 1}],
        "kind": "verified_logical", "status": "verified", "enabled": True, "is_declared_fk": False,
        "evidence": EVIDENCE, "cardinality": "many_to_one", "collation": None,
        "join_condition": f"{SID}{target}.{target_column} = {SIA}{source_table}.{column}",
        "join_aliases": None, "additional_join_conditions": [], "note": NOTE,
        "approval": {"step": "7.2.1", "date": "2026-12-07", "meaning": "ambito_registrado_al_referir"},
    }



APPROVED = [(table, column) for table in ("caso_ai", "ref_referencia") for column in ("oficina_local_id", "region_id")]
