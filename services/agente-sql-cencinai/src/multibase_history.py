"""Reuse approved SIDINACC knowledge and documented cross-database links.

Only reads the approved historical artifact and its approval manifest.
Current technical catalog is authoritative for column and FK compatibility.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

ARTIFACTS = Path(__file__).resolve().parents[1] / "artifacts"
HISTORY_FILE = ARTIFACTS / "catalog_enriched_llm.json"
HISTORY_EVIDENCE = "artifacts/catalog_enriched_llm.json + artifacts/approval_manifest.json"
DIAGNOSIS = "docs/ETAPA-1-INFORME.md, secciones F y actualización del diagnóstico real 3/12/2026"
PREFIX = "SIDINACC_LOCAL."
SIG_FIELDS = ("type", "max_length", "precision", "scale", "nullable", "is_pk")


def _history():
    data = HISTORY_FILE.read_bytes()
    manifest = json.loads((ARTIFACTS / "approval_manifest.json").read_text(encoding="utf-8"))
    if hashlib.sha256(data).hexdigest() != manifest["files"][HISTORY_FILE.name]:
        raise ValueError("El catálogo histórico no coincide con el hash aprobado.")
    return json.loads(data)


def _columns(obj):
    return {column["name"]: column for column in obj["columns"]}


def _signature(column):
    return tuple(column.get(field) for field in SIG_FIELDS)


def _fk_key(fk, historical=False):
    prefix = PREFIX if historical else ""
    return (
        fk["constraint_name"], prefix + fk["from_table"], fk["from_column"],
        prefix + fk["to_table"], fk["to_column"], fk["ordinal"],
    )


# Descriptions of added fields are proposals anchored only to schema evidence.
# No clinical interpretation, indicator threshold or personal row is inferred.
CONTACT_FIELDS = {
    "FAD_direccion": "Dirección registrada en el detalle familiar del período; dato personal de acceso restringido.",
    "FAD_telefonoUno": "Primer teléfono registrado en el detalle familiar del período; dato personal de acceso restringido.",
    "FAD_telefonoDos": "Segundo teléfono registrado en el detalle familiar del período; dato personal de acceso restringido.",
}
UNCONFIRMED_DELETE = "Indicador asociado a eliminación lógica; no interpretar 0, 1 o NULL ni aplicar filtros predeterminados."
NEW_TABLES = {
    "CAF_MENOR": {
        "description": "Registro de menores por período con referencias a personas asociadas; no equivale a un caso SIA ni permite inferir convivencia o custodia.",
        "columns": {
            "MEN_idRegistroMenor": "Clave primaria del registro de menor.",
            "PER_idPersona": "Identificador de la persona menor en CAF_PERSONA.",
            "MEN_idMadre": "Identificador de la persona registrada como madre, referenciada en CAF_PERSONA.",
            "MEN_idPadre": "Identificador de la persona registrada como padre, referenciada en CAF_PERSONA.",
            "MEN_idEncargado": "Identificador de la persona registrada como encargada, referenciada en CAF_PERSONA.",
            "RCS_idPeriodo": "Identificador del período asociado a este registro; no implica período vigente.",
            "BIT_eliminado": UNCONFIRMED_DELETE,
        },
        "examples": ["¿Cuántas personas menores distintas aparecen registradas por período?"],
    },
    "CAF_EVALUACION_MENOR": {
        "description": "Registro de evaluaciones de menores con fecha, período y códigos de estado nutricional. Una persona puede tener varias evaluaciones. Los significados de los códigos y reglas clínicas requieren validación.",
        "columns": {
            "EVM_idEvaluacionMenor": "Clave primaria de la evaluación.",
            "PER_idPersona": "Identificador de la persona evaluada, referenciada en CAF_PERSONA.",
            "EVM_fechaEvaluacion": "Fecha y hora registradas para la evaluación.",
            "RCS_idPeriodo": "Identificador del período registrado para la evaluación.",
            "EVM_estadoNutricionalPe": "Código de estado nutricional peso para edad; interpretación del código por validar.",
            "EVM_estadoNutricionalPt": "Código de estado nutricional peso para talla; interpretación del código por validar.",
            "EVM_estadoNutricionalTe": "Código de estado nutricional talla para edad; interpretación del código por validar.",
            "EVM_estadoNutricionalImc": "Código de estado nutricional IMC; interpretación del código por validar.",
            "BIT_eliminado": UNCONFIRMED_DELETE,
        },
        "examples": ["¿Cuántas evaluaciones se registraron por período?", "¿Cuántas personas distintas tienen evaluaciones registradas?"],
        "semantic_rules": (
            "El lector de posibles referencias exige período explícito y aplica filtros locales de "
            "borrado lógico; su contrato y la vigencia histórica están pendientes de confirmación con UTIC. "
            "No extender esos filtros a consultas generales. HU-049/RF-127/RF-102: el mapeo institucional "
            "de códigos no está validado; no usar el mapeo sintético, convertir código desconocido en "
            "normal, interpretar NULL/0 como no aplicable ni producir decisiones clínicas."
        ),
        "functional_evidence": [
            "apps/api/src/modules/posibles-referencias/lector-evaluaciones.js",
            "apps/api/src/modules/posibles-referencias/configuracion-nutricion.js",
            "apps/api/src/modules/posibles-referencias/interprete-nutricional.js",
            "apps/api/src/modules/posibles-referencias/reglas-nutricion.js",
        ],
    },
    "CAF_INDICADOR_ANTROPOMETRICO": {
        "description": "Catálogo de indicadores antropométricos con área, clasificación y nomenclatura. No existe FK técnica que permita unir automáticamente sus filas con códigos de evaluación.",
        "columns": {
            "ANT_id": "Clave primaria del elemento del catálogo.",
            "ANT_area": "Área registrada para el indicador antropométrico; semántica del código por validar.",
            "ANT_clasificacion": "Clasificación registrada en el catálogo.",
            "ANT_nomenclatura": "Nomenclatura registrada para la clasificación.",
            "BIT_eliminado": UNCONFIRMED_DELETE,
        },
        "examples": ["¿Cuántos elementos del catálogo antropométrico hay por área registrada?"],
        "semantic_rules": "NEEDS_VALIDATION: UTIC debe confirmar si los códigos nutricionales son ANT_id globales o relativos a cada indicador; no asumir una relación con ANT_id.",
        "functional_evidence": ["apps/api/src/modules/posibles-referencias/configuracion-nutricion.js"],
    },
}


def reuse_history(raw):
    """Return semantic-only overlays keyed by qualified technical identifiers."""
    old = _history()
    output = {}
    for old_id, entry in old.items():
        key = PREFIX + old_id
        if key not in raw:
            continue  # Removed objects cannot be added to the active proposal.
        current = raw[key]
        current_cols = _columns(current)
        previous_cols = _columns(entry)
        compatible = {
            name for name, col in previous_cols.items()
            if name in current_cols and _signature(col) == _signature(current_cols[name])
        }
        missing_or_changed = sorted(set(previous_cols) - compatible)
        additions = sorted(set(current_cols) - set(previous_cols))
        previous_fks = {_fk_key(fk, historical=True) for fk in entry["foreign_keys"]}
        live_fks = {_fk_key(fk) for fk in current["foreign_keys"] if not fk.get("is_disabled") and not fk.get("is_not_trusted")}
        missing_fks = previous_fks - live_fks
        structurally_compatible = not missing_or_changed and not missing_fks
        columns = {
            name: previous_cols[name]["description"] for name in sorted(compatible)
            if previous_cols[name].get("description")
        }
        if old_id == "dbo.CAF_FAMILIA_DETALLE":
            columns.update({name: CONTACT_FIELDS[name] for name in additions if name in CONTACT_FIELDS})
        for name in additions:
            columns.setdefault(name, "Columna añadida; significado funcional pendiente de validación.")
        for name in missing_or_changed:
            if name in current_cols:
                columns[name] = "Metadatos modificados; significado histórico pendiente de revalidación."
        # Approved semantics remain reusable for compatible objects. In a future
        # incompatible schema, do not enable the old examples or table meaning.
        output[key] = {
            "description": entry["description"] if structurally_compatible else "Objeto histórico con cambios incompatibles; revisar su significado antes de habilitar la recuperación.",
            "columns": columns,
            "examples": entry["example_questions"] if structurally_compatible else [],
            "evidence": [HISTORY_EVIDENCE, DIAGNOSIS],
            "recovery_active": structurally_compatible,
            "semantic_rules": entry["semantic_rules"],
            "review_notes": [*entry["review_notes"], *(
                ["NEEDS_VALIDATION: validar significado y tratamiento de las columnas añadidas."] if additions else []
            ), *(
                ["NEEDS_VALIDATION: cambios incompatibles de columnas o FK históricas."] if not structurally_compatible else []
            )],
            "business_rules_status": entry["business_rules_status"],
            "historical_provenance": {
                "source_object": old_id,
                "source": HISTORY_EVIDENCE,
                "reused_columns": sorted(compatible),
                "added_columns": additions,
                "changed_or_removed_columns": missing_or_changed,
                "all_previous_fks_preserved": not missing_fks,
                "description_and_examples_reused": structurally_compatible,
            },
        }
        if not structurally_compatible:
            output[key]["exclusion_reason"] = "Metadatos históricos incompatibles, requiere revisión."
        if "historical_by_period" in entry:
            output[key]["historical_by_period"] = entry["historical_by_period"]

    for name, entry in NEW_TABLES.items():
        key = PREFIX + "dbo." + name
        if key not in raw:
            continue
        actual = _columns(raw[key])
        column_descriptions = {
            column: entry["columns"].get(column, "Significado funcional pendiente de validación.")
            for column in actual
        }
        output[key] = {
            **{k: v for k, v in entry.items() if k != "functional_evidence"},
            "columns": column_descriptions,
            "evidence": [DIAGNOSIS, "artifacts/multibase/catalog_raw.json", *entry.get("functional_evidence", [])],
            "recovery_active": True,
            "review_notes": ["NEEDS_VALIDATION: entidad incorporada después de la aprobación histórica; descripciones propuestas a partir de metadatos, sin validar interpretaciones clínicas o códigos."],
            "business_rules_status": "NEEDS_VALIDATION",
            "historical_provenance": {"source_object": None, "reused_columns": [], "added_columns": sorted(actual)},
        }
    return output


def _relation(raw, source, source_col, target, target_col, *, kind, status, cardinality,
              evidence, collation=None, note=None):
    # Unknown endpoints are hard errors rather than producing invented links.
    src = _columns(raw[source])[source_col]
    dst = _columns(raw[target])[target_col]
    if collation and src["collation"] != collation:
        raise ValueError("Intercalación de origen diferente de la condición verificada: " + source)
    if collation and (src["type"], dst["type"]) != ("nvarchar", "nvarchar"):
        raise ValueError("Tipos inesperados en el vínculo de personas")
    if kind == "verified_logical" and not collation and src["type"] != dst["type"]:
        raise ValueError("Tipos inesperados en el vínculo territorial")
    if status in {"verified", "historically_approved"} and not dst["is_pk"]:
        raise ValueError("La cardinalidad de destino requiere una clave primaria.")
    source_ref, target_ref = ("s", "t") if source == target else (source, target)
    return {
        "from_table": source,
        "to_table": target,
        "column_pairs": [{"from_column": source_col, "to_column": target_col, "ordinal": 1}],
        "kind": kind,
        "status": status,
        "enabled": status in {"verified", "historically_approved"},
        "is_declared_fk": False,
        "evidence": evidence,
        "cardinality": cardinality,
        "collation": {"side": "to", "column": target_col, "name": collation} if collation else None,
        "join_condition": (
            f"{target_ref}.{target_col} COLLATE {collation} = {source_ref}.{source_col}" if collation
            else f"{target_ref}.{target_col} = {source_ref}.{source_col}"
        ),
        "join_aliases": {"from": "s", "to": "t"} if source == target else None,
        "additional_join_conditions": [],
        "note": note,
    }


def logical_relationships(raw):
    """Verified cross-base relationships, historical inferences and disabled candidates."""
    old = _history()
    result = []
    for entry in old.values():
        for link in entry.get("inferred_relationships", []):
            source = PREFIX + link["from_table"]
            target = PREFIX + link["to_table"]
            if source not in raw or target not in raw:
                continue
            source_old = _columns(old[link["from_table"]]).get(link["from_column"])
            target_old = _columns(old[link["to_table"]]).get(link["to_column"])
            source_new = _columns(raw[source]).get(link["from_column"])
            target_new = _columns(raw[target]).get(link["to_column"])
            if source_new is None or target_new is None:
                continue
            compatible = (
                link["status"] == "approved" and source_old is not None and target_old is not None
                and _signature(source_old) == _signature(source_new)
                and _signature(target_old) == _signature(target_new)
            )
            result.append(_relation(
                raw, source, link["from_column"], target, link["to_column"],
                kind="inferred", status="historically_approved" if compatible else "pending_review",
                cardinality="many_to_one_optional",
                evidence=[HISTORY_EVIDENCE, link["note"]],
                note="Enlace semántico aprobado históricamente, no FK física ni nueva aprobación institucional.",
            ))
    person = "SIDINACC_LOCAL.dbo.CAF_PERSONA"
    case = "SIA_CENCINAI.dbo.caso_ai"
    person_collation = "Latin1_General_100_CI_AS"
    for source, cardinality in (
        ("SIA_CENCINAI.dbo.vinculo_persona", "one_to_one_optional"),
        (case, "many_to_one"),
    ):
        result.append(_relation(
            raw, source, "per_id_persona", person, "PER_idPersona",
            kind="verified_logical", status="verified", cardinality=cardinality,
            evidence=[DIAGNOSIS, "scripts/diagnose_stage1.py: controles de correspondencia de personas"],
            collation=person_collation,
            note="Persona institucional y vínculo operativo son distintos. No presupone un caso activo ni correspondencia futura de todos los registros.",
        ))
    result.append(_relation(
        raw, case, "establecimiento_id", "SIDINACC_LOCAL.dbo.RCS_ESTABLECIMIENTO", "EST_idEstablecimiento",
        kind="verified_logical", status="verified", cardinality="many_to_one",
        evidence=[DIAGNOSIS, "scripts/diagnose_stage1.py: casos_establecimiento"],
        note="Vínculo entre establecimiento del caso y catálogo de establecimientos; no sustituye el snapshot territorial del expediente.",
    ))
    for column, target, target_col, probe in (
        ("oficina_local_id", "CAF_CAT_OFICINA_LOCAL", "CAT_idOficinaLocal", "casos_oficina_candidata"),
        ("region_id", "CAF_CAT_REGION", "CAT_idRegion", "casos_region_candidata"),
    ):
        result.append(_relation(
            raw, case, column, PREFIX + "dbo." + target, target_col,
            kind="inferred", status="pending_review", cardinality="many_to_one_candidate",
            evidence=[DIAGNOSIS, "scripts/diagnose_stage1.py: " + probe],
            note="NEEDS_VALIDATION: coincidencia empírica sin confirmación semántica institucional. Deshabilitada.",
        ))
    return result
