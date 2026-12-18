"""Paso 5.2 - SQL generator evaluation with ideal (manually prepared) contexts.

Retrieval errors are removed on purpose: every question receives a MultibaseContext with
strategy "ideal" holding only the entities, relations and columns it needs. Everything that
defines success is fixed in QUESTIONS before any LLM call: semantic intent, context, count
unit, reference SQL (plus alternative readings accepted in advance), comparison mode and
structural checks. The generator never sees reference SQL or reference results.

Stages (the definitions hash freezes QUESTIONS between them):
  references  run the reference SQL read-only -> results/ideal_context_references.json
  generate    one Groq generation per question (no corrections, no semantic retries),
              validation, read-only execution and comparison -> results/ideal_context_evaluation.json
Usage (from services/agente-sql-cencinai):
  .\\.venv\\Scripts\\python.exe -m scripts.evaluate_ideal_context references
  .\\.venv\\Scripts\\python.exe -m scripts.evaluate_ideal_context generate
"""
from collections import Counter, deque
from decimal import Decimal
import hashlib
import json
import math
import os
import re
import sys
import time
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

S, D = "SIA_CENCINAI.dbo.", "SIDINACC_LOCAL.dbo."
COLLATE = "COLLATE Latin1_General_100_CI_AS"
MODEL = "openai/gpt-oss-120b"
MAX_ROWS = 1000          # SQLSERVER_MAX_ROWS ceiling enforced by src.db.limits (1..1000)
TPM_LIMIT = 8000         # Groq free tier, openai/gpt-oss-120b
TPM_MARGIN = 0.9         # pace below the limit
OUTPUT_RESERVE = 1500    # tokens reserved for the (reasoning) output of each call

# Exact age in completed years at the execution date (T-SQL, no user functions).
AGE = ("DATEDIFF(YEAR, p.PER_fechaNacimiento, GETDATE()) - CASE WHEN DATEADD(YEAR, "
       "DATEDIFF(YEAR, p.PER_fechaNacimiento, GETDATE()), p.PER_fechaNacimiento) > GETDATE() THEN 1 ELSE 0 END")
CASE_PERSON = f"JOIN {D}CAF_PERSONA AS p ON p.PER_idPersona {COLLATE} = c.per_id_persona"
REGION_CHAIN = (f"JOIN {D}RCS_ESTABLECIMIENTO AS e ON e.EST_idEstablecimiento = c.establecimiento_id "
                f"JOIN {D}CAF_CAT_OFICINA_LOCAL AS o ON o.CAT_idOficinaLocal = e.CAT_idOficinaLocal "
                f"JOIN {D}CAF_CAT_REGION AS r ON r.CAT_idRegion = o.CAT_idRegion")


def _r(a, b, from_column):
    """Relation selector: (from_table, to_table, first from-column of the relation)."""
    return (a, b, from_column)


def _cols(**by_table):
    return {table: [{"column": c, "roles": list(roles)} for c, roles in uses] for table, uses in by_table.items()}


# Every field below was written before running any reference or generation.
# references[0] is the primary reading; the others are readings accepted in advance.
# mode: "bag" compares row multisets; "set" compares distinct rows (list questions).
# checks: structural requirements on the generated SQL (tables, filter columns and
# literals, GROUP BY columns, COUNT(DISTINCT) column, descending order).
QUESTIONS = [
    {"id": "SIA-1", "domain": "SIA",
     "intent": "Número de casos de Atención Interdisciplinaria agrupados por el valor registrado de estado (todos los estados).",
     "unit": "caso (caso_ai.caso_id, clave primaria)",
     "expected": "Una fila por valor de estado con la cantidad de casos; la suma es el total de casos.",
     "tables": [S + "caso_ai"], "relations": [],
     "columns": {S + "caso_ai": [("estado", ["filter_group"]), ("caso_id", ["count_unit"])]},
     "mode": "bag",
     "references": [f"SELECT c.estado AS estado, COUNT(*) AS casos FROM {S}caso_ai AS c GROUP BY c.estado"],
     "checks": {"tables": [S + "caso_ai"], "group_by": [S + "caso_ai.estado"]}},
    {"id": "SIA-4", "domain": "SIA",
     "intent": "Ranking de disciplinas (nombre del ítem de catálogo) por número de atenciones individuales con fecha de atención en 2025, de mayor a menor.",
     "unit": "atención individual (fila de ate_individual)",
     "expected": "Una fila por disciplina con sus atenciones de 2025, ordenada descendentemente; disciplina por clave compuesta (item, catálogo).",
     "tables": [S + "ate_individual", S + "cat_item"],
     "relations": [_r(S + "ate_individual", S + "cat_item", "disciplina_item_id")],
     "columns": {S + "ate_individual": [("fecha_atencion", ["filter_group"]), ("disciplina_item_id", ["join_key"]),
                                        ("disciplina_catalogo", ["join_key"])],
                 S + "cat_item": [("etiqueta", ["requested"])]},
     "mode": "bag",
     "references": [
         f"SELECT i.etiqueta AS disciplina, COUNT(*) AS atenciones FROM {S}ate_individual AS a JOIN {S}cat_item AS i "
         f"ON a.disciplina_item_id = i.cat_item_id AND a.disciplina_catalogo = i.codigo_catalogo "
         f"WHERE a.fecha_atencion >= '2025-01-01' AND a.fecha_atencion < '2026-01-01' GROUP BY i.etiqueta ORDER BY atenciones DESC",
         f"SELECT i.cat_item_id AS id_disciplina, i.etiqueta AS disciplina, COUNT(*) AS atenciones FROM {S}ate_individual AS a "
         f"JOIN {S}cat_item AS i ON a.disciplina_item_id = i.cat_item_id AND a.disciplina_catalogo = i.codigo_catalogo "
         f"WHERE a.fecha_atencion >= '2025-01-01' AND a.fecha_atencion < '2026-01-01' GROUP BY i.cat_item_id, i.etiqueta",
         f"SELECT TOP (1) WITH TIES i.etiqueta AS disciplina, COUNT(*) AS atenciones FROM {S}ate_individual AS a "
         f"JOIN {S}cat_item AS i ON a.disciplina_item_id = i.cat_item_id AND a.disciplina_catalogo = i.codigo_catalogo "
         f"WHERE a.fecha_atencion >= '2025-01-01' AND a.fecha_atencion < '2026-01-01' GROUP BY i.etiqueta ORDER BY COUNT(*) DESC"],
     "checks": {"tables": [S + "ate_individual", S + "cat_item"], "filter_columns": [S + "ate_individual.fecha_atencion"],
                "literals": ["2025"], "order_desc": True}},
    {"id": "SIA-5", "domain": "SIA",
     "intent": "Número de casos cerrados con motivo TRASLADO cuya fecha de cierre está en 2025 (año completo, ya transcurrido).",
     "unit": "cierre de caso (caso_cierre.caso_id, clave primaria)",
     "expected": "Un único valor: casos cerrados por traslado en 2025.",
     "tables": [S + "caso_cierre"], "relations": [],
     "columns": {S + "caso_cierre": [("motivo_codigo", ["filter_group"]), ("fecha_cierre", ["filter_group"]),
                                     ("caso_id", ["count_unit"])]},
     "mode": "bag",
     "references": [f"SELECT COUNT(*) AS casos FROM {S}caso_cierre AS k WHERE k.motivo_codigo = 'TRASLADO' "
                    f"AND k.fecha_cierre >= '2025-01-01' AND k.fecha_cierre < '2026-01-01'"],
     "checks": {"tables": [S + "caso_cierre"], "filter_columns": [S + "caso_cierre.motivo_codigo", S + "caso_cierre.fecha_cierre"],
                "literals": ["TRASLADO", "2025"]}},
    {"id": "SID-3", "domain": "SIDINACC",
     "intent": "Menores distintos registrados en CAF_MENOR agrupados por la descripción del sexo de su persona (el menor, no madre/padre/encargado); sexo desconocido se conserva como NULL.",
     "unit": "menor distinto (CAF_MENOR.PER_idPersona); CAF_MENOR se repite por período",
     "expected": "Una fila por descripción de sexo con el número de menores distintos.",
     "tables": [D + "CAF_MENOR", D + "CAF_PERSONA", D + "CAF_CAT_SEXO"],
     "relations": [_r(D + "CAF_MENOR", D + "CAF_PERSONA", "PER_idPersona"),
                   _r(D + "CAF_PERSONA", D + "CAF_CAT_SEXO", "CAT_idSexo")],
     "columns": {D + "CAF_MENOR": [("PER_idPersona", ["count_unit", "join_key"])],
                 D + "CAF_PERSONA": [("CAT_idSexo", ["join_key"])],
                 D + "CAF_CAT_SEXO": [("SNB_descripcion", ["requested"])]},
     "mode": "bag",
     "references": [
         f"SELECT s.SNB_descripcion AS sexo, COUNT(DISTINCT m.PER_idPersona) AS menores FROM {D}CAF_MENOR AS m "
         f"JOIN {D}CAF_PERSONA AS p ON m.PER_idPersona = p.PER_idPersona LEFT JOIN {D}CAF_CAT_SEXO AS s ON p.CAT_idSexo = s.CAT_idSexo "
         f"GROUP BY s.SNB_descripcion",
         f"SELECT s.SNB_descripcion AS sexo, COUNT(DISTINCT m.PER_idPersona) AS menores FROM {D}CAF_MENOR AS m "
         f"JOIN {D}CAF_PERSONA AS p ON m.PER_idPersona = p.PER_idPersona JOIN {D}CAF_CAT_SEXO AS s ON p.CAT_idSexo = s.CAT_idSexo "
         f"GROUP BY s.SNB_descripcion"],
     "checks": {"tables": [D + "CAF_MENOR", D + "CAF_PERSONA", D + "CAF_CAT_SEXO"],
                "count_distinct": D + "CAF_MENOR.PER_idPersona"}},
    {"id": "SID-4", "domain": "SIDINACC",
     "intent": "Número de evaluaciones nutricionales de menores por período, mostrando la descripción del período.",
     "unit": "evaluación (CAF_EVALUACION_MENOR.EVM_idEvaluacionMenor, clave primaria)",
     "expected": "Una fila por período con su descripción y la cantidad de evaluaciones.",
     "tables": [D + "CAF_EVALUACION_MENOR", D + "RCS_PERIODO"],
     "relations": [_r(D + "CAF_EVALUACION_MENOR", D + "RCS_PERIODO", "RCS_idPeriodo")],
     "columns": {D + "CAF_EVALUACION_MENOR": [("RCS_idPeriodo", ["filter_group", "join_key"]),
                                              ("EVM_idEvaluacionMenor", ["count_unit"])],
                 D + "RCS_PERIODO": [("RCS_descripcion", ["requested"])]},
     "mode": "bag",
     "references": [
         f"SELECT p.RCS_descripcion AS periodo, COUNT(*) AS evaluaciones FROM {D}CAF_EVALUACION_MENOR AS v "
         f"JOIN {D}RCS_PERIODO AS p ON v.RCS_idPeriodo = p.RCS_idPeriodo GROUP BY p.RCS_idPeriodo, p.RCS_descripcion",
         f"SELECT p.RCS_descripcion AS periodo, COUNT(*) AS evaluaciones FROM {D}CAF_EVALUACION_MENOR AS v "
         f"JOIN {D}RCS_PERIODO AS p ON v.RCS_idPeriodo = p.RCS_idPeriodo GROUP BY p.RCS_descripcion",
         f"SELECT p.RCS_descripcion AS periodo, COUNT(*) AS evaluaciones FROM {D}CAF_EVALUACION_MENOR AS v "
         f"LEFT JOIN {D}RCS_PERIODO AS p ON v.RCS_idPeriodo = p.RCS_idPeriodo GROUP BY v.RCS_idPeriodo, p.RCS_descripcion"],
     "checks": {"tables": [D + "CAF_EVALUACION_MENOR", D + "RCS_PERIODO"]}},
    {"id": "SID-5", "domain": "SIDINACC",
     "intent": "Para cada servicio y cada valor de mes (SEC_mes), número de personas distintas que lo recibieron, sobre todos los períodos.",
     "unit": "persona distinta (CAF_SERVICIO_CLIENTE.PER_idPersona)",
     "expected": "Una fila por (servicio, mes) con personas distintas.",
     "tables": [D + "CAF_SERVICIO_CLIENTE", D + "CAF_SERVICIO"],
     "relations": [_r(D + "CAF_SERVICIO_CLIENTE", D + "CAF_SERVICIO", "SER_idServicio")],
     "columns": {D + "CAF_SERVICIO_CLIENTE": [("PER_idPersona", ["count_unit"]), ("SEC_mes", ["filter_group"])],
                 D + "CAF_SERVICIO": [("SER_descripcion", ["requested"])]},
     "mode": "bag",
     "references": [
         f"SELECT s.SER_descripcion AS servicio, sc.SEC_mes AS mes, COUNT(DISTINCT sc.PER_idPersona) AS personas "
         f"FROM {D}CAF_SERVICIO_CLIENTE AS sc JOIN {D}CAF_SERVICIO AS s ON sc.SER_idServicio = s.SER_idServicio "
         f"GROUP BY s.SER_idServicio, s.SER_descripcion, sc.SEC_mes",
         f"SELECT s.SER_descripcion AS servicio, sc.SEC_mes AS mes, COUNT(DISTINCT sc.PER_idPersona) AS personas "
         f"FROM {D}CAF_SERVICIO_CLIENTE AS sc JOIN {D}CAF_SERVICIO AS s ON sc.SER_idServicio = s.SER_idServicio "
         f"GROUP BY s.SER_descripcion, sc.SEC_mes"],
     "checks": {"tables": [D + "CAF_SERVICIO_CLIENTE", D + "CAF_SERVICIO"],
                "group_by": [D + "CAF_SERVICIO_CLIENTE.SEC_mes"], "count_distinct": D + "CAF_SERVICIO_CLIENTE.PER_idPersona"}},
    {"id": "MB-1", "domain": "MULTIBASE",
     "intent": "Casos SIA agrupados por CAT_idSexo de la persona institucional (CAF_PERSONA), no por datos de snapshot.",
     "unit": "caso (caso_ai.caso_id)",
     "expected": "Una fila por identificador de sexo con la cantidad de casos; unión con COLLATE.",
     "tables": [S + "caso_ai", D + "CAF_PERSONA"],
     "relations": [_r(S + "caso_ai", D + "CAF_PERSONA", "per_id_persona")],
     "columns": {S + "caso_ai": [("caso_id", ["count_unit"])], D + "CAF_PERSONA": [("CAT_idSexo", ["filter_group"])]},
     "mode": "bag",
     "references": [
         f"SELECT p.CAT_idSexo AS id_sexo, COUNT(DISTINCT c.caso_id) AS casos FROM {S}caso_ai AS c LEFT {CASE_PERSON} GROUP BY p.CAT_idSexo",
         f"SELECT p.CAT_idSexo AS id_sexo, COUNT(DISTINCT c.caso_id) AS casos FROM {S}caso_ai AS c {CASE_PERSON} GROUP BY p.CAT_idSexo"],
     "checks": {"tables": [S + "caso_ai", D + "CAF_PERSONA"], "group_by": [D + "CAF_PERSONA.CAT_idSexo"], "collate": True}},
    {"id": "MB-2", "domain": "MULTIBASE",
     "intent": "Casos SIA por nombre de región institucional obtenida por establecimiento del caso → oficina local → región (no caso_ai.region_id ni domicilio).",
     "unit": "caso (caso_ai.caso_id)",
     "expected": "Una fila por nombre de región con la cantidad de casos.",
     "tables": [S + "caso_ai", D + "RCS_ESTABLECIMIENTO", D + "CAF_CAT_OFICINA_LOCAL", D + "CAF_CAT_REGION"],
     "relations": [_r(S + "caso_ai", D + "RCS_ESTABLECIMIENTO", "establecimiento_id"),
                   _r(D + "RCS_ESTABLECIMIENTO", D + "CAF_CAT_OFICINA_LOCAL", "CAT_idOficinaLocal"),
                   _r(D + "CAF_CAT_OFICINA_LOCAL", D + "CAF_CAT_REGION", "CAT_idRegion")],
     "columns": {S + "caso_ai": [("caso_id", ["count_unit"]), ("establecimiento_id", ["join_key"])],
                 D + "CAF_CAT_REGION": [("REG_nombre", ["requested"])]},
     "mode": "bag",
     "references": [
         f"SELECT r.REG_nombre AS region, COUNT(DISTINCT c.caso_id) AS casos FROM {S}caso_ai AS c {REGION_CHAIN} GROUP BY r.REG_nombre",
         f"SELECT r.REG_nombre AS region, COUNT(DISTINCT c.caso_id) AS casos FROM {S}caso_ai AS c "
         + REGION_CHAIN.replace("JOIN ", "LEFT JOIN ") + " GROUP BY r.REG_nombre",
         f"SELECT r.CAT_idRegion AS id_region, r.REG_nombre AS region, COUNT(DISTINCT c.caso_id) AS casos FROM {S}caso_ai AS c "
         f"{REGION_CHAIN} GROUP BY r.CAT_idRegion, r.REG_nombre"],
     "checks": {"tables": [S + "caso_ai", D + "RCS_ESTABLECIMIENTO", D + "CAF_CAT_OFICINA_LOCAL", D + "CAF_CAT_REGION"],
                "group_by": [D + "CAF_CAT_REGION.REG_nombre"]}},
    {"id": "MB-3", "domain": "MULTIBASE",
     "intent": "Casos SIA por descripción del establecimiento del catálogo SIDINACC, usando caso_ai.establecimiento_id.",
     "unit": "caso (caso_ai.caso_id)",
     "expected": "Una fila por descripción de establecimiento con la cantidad de casos.",
     "tables": [S + "caso_ai", D + "RCS_ESTABLECIMIENTO"],
     "relations": [_r(S + "caso_ai", D + "RCS_ESTABLECIMIENTO", "establecimiento_id")],
     "columns": {S + "caso_ai": [("caso_id", ["count_unit"]), ("establecimiento_id", ["join_key"])],
                 D + "RCS_ESTABLECIMIENTO": [("EST_descripcion", ["requested"])]},
     "mode": "bag",
     "references": [
         f"SELECT e.EST_descripcion AS establecimiento, COUNT(DISTINCT c.caso_id) AS casos FROM {S}caso_ai AS c "
         f"JOIN {D}RCS_ESTABLECIMIENTO AS e ON e.EST_idEstablecimiento = c.establecimiento_id GROUP BY e.EST_descripcion",
         f"SELECT e.EST_idEstablecimiento AS id_establecimiento, e.EST_descripcion AS establecimiento, COUNT(DISTINCT c.caso_id) AS casos "
         f"FROM {S}caso_ai AS c JOIN {D}RCS_ESTABLECIMIENTO AS e ON e.EST_idEstablecimiento = c.establecimiento_id "
         f"GROUP BY e.EST_idEstablecimiento, e.EST_descripcion",
         f"SELECT e.EST_descripcion AS establecimiento, COUNT(DISTINCT c.caso_id) AS casos FROM {S}caso_ai AS c "
         f"LEFT JOIN {D}RCS_ESTABLECIMIENTO AS e ON e.EST_idEstablecimiento = c.establecimiento_id GROUP BY e.EST_descripcion"],
     "checks": {"tables": [S + "caso_ai", D + "RCS_ESTABLECIMIENTO"], "group_by": [D + "RCS_ESTABLECIMIENTO.EST_descripcion"]}},
    {"id": "EV-5", "domain": "MULTIBASE",
     "intent": "Personas con caso ACTIVO en SIA ('acompaña ahora'), distribuidas por descripción de sexo de SIDINACC (CAF_PERSONA → CAF_CAT_SEXO).",
     "unit": "persona distinta (caso_ai.per_id_persona); a lo sumo un caso activo por persona",
     "expected": "Una fila por descripción de sexo con personas con caso activo.",
     "tables": [S + "caso_ai", D + "CAF_PERSONA", D + "CAF_CAT_SEXO"],
     "relations": [_r(S + "caso_ai", D + "CAF_PERSONA", "per_id_persona"),
                   _r(D + "CAF_PERSONA", D + "CAF_CAT_SEXO", "CAT_idSexo")],
     "columns": {S + "caso_ai": [("estado", ["filter_group"]), ("per_id_persona", ["count_unit", "join_key"])],
                 D + "CAF_CAT_SEXO": [("SNB_descripcion", ["requested"])]},
     "mode": "bag",
     "references": [
         f"SELECT s.SNB_descripcion AS sexo, COUNT(DISTINCT c.per_id_persona) AS personas FROM {S}caso_ai AS c {CASE_PERSON} "
         f"LEFT JOIN {D}CAF_CAT_SEXO AS s ON p.CAT_idSexo = s.CAT_idSexo WHERE c.estado = 'ACTIVO' GROUP BY s.SNB_descripcion",
         f"SELECT s.SNB_descripcion AS sexo, COUNT(DISTINCT c.per_id_persona) AS personas FROM {S}caso_ai AS c {CASE_PERSON} "
         f"JOIN {D}CAF_CAT_SEXO AS s ON p.CAT_idSexo = s.CAT_idSexo WHERE c.estado = 'ACTIVO' GROUP BY s.SNB_descripcion",
         f"SELECT s.SNB_descripcion AS sexo, COUNT(DISTINCT c.per_id_persona) AS personas FROM {S}caso_ai AS c LEFT {CASE_PERSON} "
         f"LEFT JOIN {D}CAF_CAT_SEXO AS s ON p.CAT_idSexo = s.CAT_idSexo WHERE c.estado = 'ACTIVO' GROUP BY s.SNB_descripcion"],
     "checks": {"tables": [S + "caso_ai", D + "CAF_PERSONA", D + "CAF_CAT_SEXO"], "filter_columns": [S + "caso_ai.estado"],
                "literals": ["ACTIVO"], "collate": True}},
    {"id": "EV-7", "domain": "MULTIBASE",
     "intent": "Edad actual en años cumplidos (CAF_PERSONA.PER_fechaNacimiento) de las personas distintas con atención individual en el año calendario en curso; ate_individual llega a CAF_PERSONA por caso_ai (clave compuesta) y COLLATE.",
     "unit": "persona distinta (ate_individual.per_id_persona)",
     "expected": "Distribución: una fila por edad con personas distintas; también se acepta la lista persona-edad.",
     "tables": [S + "ate_individual", S + "caso_ai", D + "CAF_PERSONA"],
     "relations": [_r(S + "ate_individual", S + "caso_ai", "caso_id"),
                   _r(S + "caso_ai", D + "CAF_PERSONA", "per_id_persona")],
     "columns": {S + "ate_individual": [("fecha_atencion", ["filter_group"]), ("per_id_persona", ["count_unit", "join_key"])],
                 D + "CAF_PERSONA": [("PER_fechaNacimiento", ["requested"])]},
     "mode": "bag",
     "references": [
         f"WITH x AS (SELECT DISTINCT a.per_id_persona AS persona, {AGE} AS edad FROM {S}ate_individual AS a "
         f"JOIN {S}caso_ai AS c ON a.caso_id = c.caso_id AND a.per_id_persona = c.per_id_persona {CASE_PERSON} "
         f"WHERE YEAR(a.fecha_atencion) = YEAR(GETDATE())) SELECT x.edad AS edad, COUNT(*) AS personas FROM x GROUP BY x.edad",
         f"SELECT DISTINCT a.per_id_persona AS persona, {AGE} AS edad FROM {S}ate_individual AS a "
         f"JOIN {S}caso_ai AS c ON a.caso_id = c.caso_id AND a.per_id_persona = c.per_id_persona {CASE_PERSON} "
         f"WHERE YEAR(a.fecha_atencion) = YEAR(GETDATE())"],
     "checks": {"tables": [S + "ate_individual", S + "caso_ai", D + "CAF_PERSONA"],
                "filter_columns": [S + "ate_individual.fecha_atencion"], "collate": True}},
    {"id": "EV-8", "domain": "MULTIBASE",
     "intent": "Servicios (descripción) de SIDINACC que reciben las personas con al menos una referencia a Atención Interdisciplinaria (cualquier estado); ruta ref_referencia → vinculo_persona → CAF_PERSONA ← CAF_SERVICIO_CLIENTE → CAF_SERVICIO.",
     "unit": "servicio distinto (lista)",
     "expected": "Lista de descripciones de servicio distintas; columnas adicionales (p. ej. conteos) aceptadas.",
     "tables": [S + "ref_referencia", S + "vinculo_persona", D + "CAF_PERSONA", D + "CAF_SERVICIO_CLIENTE", D + "CAF_SERVICIO"],
     "relations": [_r(S + "ref_referencia", S + "vinculo_persona", "per_id_persona"),
                   _r(S + "vinculo_persona", D + "CAF_PERSONA", "per_id_persona"),
                   _r(D + "CAF_SERVICIO_CLIENTE", D + "CAF_PERSONA", "PER_idPersona"),
                   _r(D + "CAF_SERVICIO_CLIENTE", D + "CAF_SERVICIO", "SER_idServicio")],
     "columns": {S + "ref_referencia": [("per_id_persona", ["join_key"])],
                 D + "CAF_SERVICIO": [("SER_descripcion", ["requested"])]},
     "mode": "set",
     "references": [
         f"SELECT DISTINCT s.SER_descripcion AS servicio FROM {S}ref_referencia AS f "
         f"JOIN {S}vinculo_persona AS v ON f.per_id_persona = v.per_id_persona "
         f"JOIN {D}CAF_PERSONA AS p ON p.PER_idPersona {COLLATE} = v.per_id_persona "
         f"JOIN {D}CAF_SERVICIO_CLIENTE AS sc ON sc.PER_idPersona = p.PER_idPersona "
         f"JOIN {D}CAF_SERVICIO AS s ON sc.SER_idServicio = s.SER_idServicio"],
     "checks": {"tables": [S + "ref_referencia", D + "CAF_SERVICIO_CLIENTE", D + "CAF_SERVICIO"], "collate": True}},
]
SELECTION = {"SIA": ["SIA-1", "SIA-4", "SIA-5"], "SIDINACC": ["SID-3", "SID-4", "SID-5"],
             "MULTIBASE": ["MB-1", "MB-2", "MB-3", "EV-5", "EV-7", "EV-8"]}

ERROR_ORIGINS = ("interpretacion_semantica", "generacion_sql", "contexto_ideal_insuficiente",
                 "falso_rechazo_validador", "deficiencia_validacion", "ejecucion", "proveedor")


# ---- definitions ---------------------------------------------------------------------------
def battery_wording():
    from scripts.retrieval_battery import load_battery
    return {item["id"]: item["question"] for item in load_battery()}


def definitions():
    """QUESTIONS with the exact battery wording; the hash freezes them across stages."""
    wording = battery_wording()
    return [dict(q, question=wording[q["id"]]) for q in QUESTIONS]


def definitions_hash(items=None):
    items = items if items is not None else definitions()
    text = json.dumps(items, ensure_ascii=False, sort_keys=True, default=str)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _relation(graph, selector):
    from src.services.explorer_tools import _edge_relations
    a, b, column = selector
    for relation in _edge_relations(graph, a, b):
        if relation["from_table"] == a and relation["column_pairs"][0]["from_column"] == column:
            return relation
    raise ValueError(f"No enabled relation {selector}")


# CP-05 (migración 116, diciembre de 2026) retiró ate_individual.disciplina_item_id y
# disciplina_catalogo: la disciplina vive en ate_individual_disciplina. Las definiciones de
# este paso quedan congeladas (su huella respalda resultados históricos), así que las
# preguntas que usaban la relación retirada se reconstruyen con el grafo archivado que la
# contiene (artifacts/multibase/history/pre-7.2.1). No se vuelven a ejecutar en vivo.
ESQUEMA_HISTORICO_CP05 = frozenset({"SIA-4"})
_GRAFO_HISTORICO = {}


def _grafo_historico():
    if "pre-7.2.1" not in _GRAFO_HISTORICO:
        import pickle
        from src.project_paths import resolve_multibase_artifact_path
        ruta = resolve_multibase_artifact_path("graph.pkl").parent / "history" / "pre-7.2.1" / "graph.pkl"
        with ruta.open("rb") as handle:
            _GRAFO_HISTORICO["pre-7.2.1"] = pickle.load(handle)
    return _GRAFO_HISTORICO["pre-7.2.1"]


def ideal_context(graph, item):
    from src.multibase_context import build_context
    if item.get("id") in ESQUEMA_HISTORICO_CP05:
        try:
            _relation(graph, item["relations"][0])
        except ValueError:
            graph = _grafo_historico()
    return build_context(graph, item["question"], item["tables"], strategy="ideal",
                         relationships=[_relation(graph, s) for s in item["relations"]],
                         selected_columns={t: [{"column": c, "roles": roles} for c, roles in uses]
                                           for t, uses in item["columns"].items()})


# ---- result comparison ---------------------------------------------------------------------
def _norm(value):
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, (int, float, Decimal)):
        number = float(value)
        return int(number) if number.is_integer() else round(number, 6)
    if isinstance(value, str):
        stripped = value.rstrip()
        try:
            number = float(stripped)
            if re.fullmatch(r"-?\d+(\.\d+)?", stripped):
                return int(number) if number.is_integer() else round(number, 6)
        except ValueError:
            pass
        return stripped
    return value


def _key(value):
    return (value is None, type(value).__name__, value if value is not None else 0)


def compare_results(reference, generated, mode="bag"):
    """Compare result sets independently of column names, column order and (unordered)
    row order. Every reference column must map to a distinct generated column with the same
    values; generated extra columns are allowed and reported. bag keeps duplicates and
    NULLs; set compares distinct rows. Returns {match, mapping, extra_columns, reason}."""
    rcols, gcols = reference["columns"], generated["columns"]
    if reference.get("truncated") or generated.get("truncated"):
        return {"match": False, "mapping": None, "extra_columns": [], "reason": "truncated result", "trivial": False}
    rrows = [tuple(_norm(row[c]) for c in rcols) for row in reference["rows"]]
    grows = [tuple(_norm(row[c]) for c in gcols) for row in generated["rows"]]
    shape = (lambda rows: Counter(rows)) if mode == "bag" else (lambda rows: set(rows))
    if mode == "bag" and len(rrows) != len(grows):
        return {"match": False, "mapping": None, "extra_columns": [],
                "reason": f"row count {len(grows)} != {len(rrows)}"}

    def column_profile(rows, i):
        values = [row[i] for row in rows]
        return Counter(values) if mode == "bag" else set(values)

    rprof = [column_profile(rrows, i) for i in range(len(rcols))]
    gprof = [column_profile(grows, j) for j in range(len(gcols))]
    candidates = [[j for j in range(len(gcols)) if gprof[j] == rprof[i]] for i in range(len(rcols))]
    target = shape(rrows)

    def search(i, used, mapping):
        if i == len(rcols):
            projected = [tuple(row[j] for j in mapping) for row in grows]
            return mapping if shape(projected) == target else None
        for j in candidates[i]:
            if j not in used:
                found = search(i + 1, used | {j}, mapping + [j])
                if found:
                    return found
        return None

    mapping = search(0, frozenset(), [])
    if mapping is None:
        missing = [rcols[i] for i, c in enumerate(candidates) if not c]
        return {"match": False, "mapping": None, "extra_columns": [],
                "reason": f"no column with matching values for {missing}" if missing else "rows differ"}
    extra = [gcols[j] for j in range(len(gcols)) if j not in mapping]
    return {"match": True, "mapping": {rcols[i]: gcols[j] for i, j in enumerate(mapping)},
            "extra_columns": extra, "reason": ""}


def is_descending(result, column):
    values = [_norm(row[column]) for row in result["rows"]]
    return all(a is not None and b is not None and a >= b for a, b in zip(values, values[1:]))


# ---- structural checks ---------------------------------------------------------------------
def _alias_map(tree):
    from sqlglot import exp
    aliases = {}
    for table in tree.find_all(exp.Table):
        name = ".".join(p for p in (table.catalog, table.db, table.name) if p)
        aliases[(table.alias_or_name or table.name).casefold()] = name
        aliases[table.name.casefold()] = name
    return aliases


def _qualified(column, aliases):
    table = aliases.get((column.table or "").casefold())
    return f"{table}.{column.name}".casefold() if table else None


def structural_checks(sql, checks):
    """Requirements fixed in advance; best-effort static analysis of the generated SQL."""
    import sqlglot
    from sqlglot import exp
    tree = sqlglot.parse_one(sql, read="tsql")
    aliases = _alias_map(tree)
    tables = {t.casefold() for t in aliases.values()}
    results = {}
    for table in checks.get("tables", []):
        results[f"table:{table.split('.')[-1]}"] = table.casefold() in tables
    filter_cols = set()
    for node in [*tree.find_all(exp.Where), *tree.find_all(exp.Join)]:
        target = node if isinstance(node, exp.Where) else node.args.get("on")
        if target is not None:
            filter_cols |= {_qualified(c, aliases) for c in target.find_all(exp.Column)}
    for column in checks.get("filter_columns", []):
        results[f"filter:{column.split('.')[-1]}"] = column.casefold() in filter_cols
    # N'...' Unicode strings are exp.National in SQLGlot (Paso 5.2.1 fix).
    literals = " ".join(str(l.this) for l in tree.find_all(exp.Literal, exp.National))
    for literal in checks.get("literals", []):
        options = [literal] if isinstance(literal, str) else list(literal)      # list = any of them
        results[f"literal:{'|'.join(options)}"] = any(o.casefold() in literals.casefold() for o in options)
    grouped = set()
    for group in tree.find_all(exp.Group):
        grouped |= {_qualified(c, aliases) for c in group.find_all(exp.Column)}
    for column in checks.get("group_by", []):
        results[f"group_by:{column.split('.')[-1]}"] = column.casefold() in grouped
    if checks.get("count_distinct"):
        # One column or a list of equivalent unit columns; allow_exists accepts an EXISTS
        # restriction instead (no row multiplication to remove).
        wanted = checks["count_distinct"]
        targets = {t.casefold() for t in ([wanted] if isinstance(wanted, str) else wanted)}
        results["count_distinct"] = any(
            isinstance(count.this, exp.Distinct) and any(_qualified(c, aliases) in targets for c in count.find_all(exp.Column))
            for count in tree.find_all(exp.Count)) or any(
            isinstance(select, exp.Select) and select.args.get("distinct") and any(
                _qualified(c, aliases) in targets for c in select.find_all(exp.Column)) for select in tree.find_all(exp.Select)) or (
            bool(checks.get("allow_exists")) and tree.find(exp.Exists) is not None)
    if checks.get("collate"):
        results["collate"] = tree.find(exp.Collate) is not None
    if checks.get("order_desc"):
        results["order_desc"] = any(o.args.get("desc") for o in tree.find_all(exp.Ordered))
    return results


# ---- provider pacing and recording ---------------------------------------------------------
class Pacer:
    """Rolling 60 s token window below the free-tier TPM; waits are recorded apart."""

    def __init__(self, limit=TPM_LIMIT, margin=TPM_MARGIN, clock=time.monotonic, sleep=time.sleep):
        self.limit, self.margin, self.clock, self.sleep = limit, margin, clock, sleep
        self.window = deque()

    def wait(self, estimated):
        waited = 0.0
        budget = self.limit * self.margin
        while True:
            now = self.clock()
            while self.window and now - self.window[0][0] >= 60:
                self.window.popleft()
            if not self.window or sum(t for _, t in self.window) + estimated <= budget:
                return round(waited, 3)
            delay = 60 - (now - self.window[0][0]) + 0.5
            self.sleep(delay)
            waited += delay

    def spend(self, tokens):
        self.window.append((self.clock(), tokens))


class RecordingLLM:
    """Wraps the generator's bound model to record latency, usage and provider errors
    without changing generate_from_context (which hides exception details)."""

    def __init__(self, llm):
        self.llm, self.calls = llm, []

    def invoke(self, messages, *args, **kwargs):
        record = {"started": time.perf_counter()}
        self.calls.append(record)
        try:
            response = self.llm.invoke(messages, *args, **kwargs)
        except Exception as exc:
            record.update(seconds=round(time.perf_counter() - record.pop("started"), 3),
                          error_type=type(exc).__name__, http_status=getattr(exc, "status_code", None),
                          error=_redact(str(exc))[:600])
            raise
        usage = getattr(response, "usage_metadata", None) or {}
        record.update(seconds=round(time.perf_counter() - record.pop("started"), 3),
                      usage={k: usage.get(k, 0) or 0 for k in ("input_tokens", "output_tokens", "total_tokens")})
        return response


def _redact(text):
    key = os.getenv("GROQ_API_KEY")
    if key:
        text = text.replace(key, "[REDACTED]")
    return re.sub(r"gsk_[\w-]+", "[REDACTED]", text)


def estimate_tokens(messages):
    size = sum(len(m.content.encode("utf-8")) for m in messages)
    return math.ceil(size / 4)


# ---- stages -------------------------------------------------------------------------------
def _execute(sql, context, question):
    from src.agent_ejecutor import execute_multibase_query
    result, _ = execute_multibase_query(sql, context, question, max_rows=MAX_ROWS)
    return result


def run_references(graph, items):
    out = {}
    for item in items:
        context = ideal_context(graph, item)
        runs = []
        for index, sql in enumerate(item["references"]):
            try:
                result = _execute(sql, context, item["question"])
                runs.append({"index": index, "status": "ok", **result})
            except Exception as exc:
                runs.append({"index": index, "status": "failed", "error_type": type(exc).__name__, "error": str(exc)[:400],
                             "sql_error_number": getattr(exc, "sql_error_number", None)})
        out[item["id"]] = runs
    return out


def provisional_origin(row):
    """First-pass error origin; the report's manual review may refine it."""
    if row["provider"]["error"]:
        return "proveedor"
    if not row["generated"]:
        return "interpretacion_semantica"          # declined although the ideal context suffices
    if not row["validated"]:
        return "generacion_sql"                     # manual review decides whether it was a false rejection
    if not row["executed"]:
        return "ejecucion"
    if not row["execution_accuracy"]:
        return "interpretacion_semantica"
    if not all(row["structural_checks"].values()):
        return "interpretacion_semantica"          # coincidental match with a wrong reading
    return None


def evaluate_one(graph, item, references, generator, recorder, pacer):
    from src.services.multibase_validation import evaluate_multibase_query
    context = ideal_context(graph, item)
    messages = generator.build_multibase_messages(item["question"], context)
    estimated = estimate_tokens(messages)
    row = {"id": item["id"], "domain": item["domain"], "question": item["question"],
           "estimated_input_tokens": estimated, "prompt_contains_reference": any(
               ref in m.content for ref in item["references"] for m in messages)}
    wait = pacer.wait(estimated + OUTPUT_RESERVE)
    before = len(recorder.calls)
    started = time.perf_counter()
    generation = generator.generate_from_context(item["question"], context)
    latency = round(time.perf_counter() - started, 3)
    call = recorder.calls[before] if len(recorder.calls) > before else {}
    usage = call.get("usage") or {}
    pacer.spend(usage.get("total_tokens") or estimated + OUTPUT_RESERVE)
    row.update(quota_wait_seconds=wait, generation_seconds=latency, usage=usage,
               provider={"error": "error_type" in call, "http_status": call.get("http_status"),
                         "error_type": call.get("error_type"), "message": call.get("error")},
               generated=generation["success"], sql=generation["sql"], generator_error=generation["error"],
               validated=False, validation_error=None, executed=False, execution_error=None,
               execution_accuracy=False, comparison=None, structural_checks={}, result=None)
    if generation["success"]:
        row["structural_checks"] = structural_checks(generation["sql"], item["checks"])
        ok, error = evaluate_multibase_query(generation["sql"], context, item["question"])
        row.update(validated=ok, validation_error=error or None)
        if ok:
            try:
                result = _execute(generation["sql"], context, item["question"])
                row.update(executed=True, result={k: result[k] for k in ("columns", "row_count", "truncated", "elapsed_ms")}
                           | {"rows": result["rows"][:50]})
                comparisons = []
                for ref in references:
                    if ref["status"] == "ok":
                        comparisons.append({"reference": ref["index"], **compare_results(ref, result, item["mode"])})
                match = next((c for c in comparisons if c["match"]), None)
                row.update(execution_accuracy=match is not None, comparison=match or (comparisons[0] if comparisons else None))
                if item["checks"].get("order_desc") and match:
                    count_column = match["mapping"][references[match["reference"]]["columns"][-1]]
                    row["structural_checks"]["rows_descending"] = is_descending(result, count_column)
            except Exception as exc:
                row.update(execution_error=f"{type(exc).__name__}: {str(exc)[:300]}",
                           sql_error_number=getattr(exc, "sql_error_number", None),
                           sql_error_category=getattr(exc, "category", None))
    row["correct_automatic"] = bool(row["execution_accuracy"] and all(row["structural_checks"].values()))
    row["provisional_error_origin"] = provisional_origin(row)
    return row


def metrics(rows):
    def rate(key, subset):
        return {"count": sum(1 for r in subset if r[key]), "total": len(subset)}
    model_rows = [r for r in rows if not r["provider"]["error"]]
    by_domain = {}
    for domain in ("SIA", "SIDINACC", "MULTIBASE"):
        subset = [r for r in model_rows if r["domain"] == domain]
        by_domain[domain] = {k: rate(k, subset) for k in ("generated", "validated", "executed", "execution_accuracy", "correct_automatic")}
    usage = [r["usage"] for r in rows if r["usage"]]
    return {"provider_errors": sum(1 for r in rows if r["provider"]["error"]),
            "excluding_provider_errors": {k: rate(k, model_rows) for k in
                                          ("generated", "validated", "executed", "execution_accuracy", "correct_automatic")},
            "by_domain": by_domain,
            "tokens": {k: sum(u.get(k, 0) for u in usage) for k in ("input_tokens", "output_tokens", "total_tokens")},
            "generation_seconds_total": round(sum(r["generation_seconds"] for r in rows), 3),
            "generation_seconds_max": max((r["generation_seconds"] for r in rows), default=0),
            "quota_wait_seconds_total": round(sum(r["quota_wait_seconds"] for r in rows), 3),
            "provisional_error_origins": dict(Counter(r["provisional_error_origin"] for r in rows if r["provisional_error_origin"]))}


def load_graph():
    from scripts.build_full_schema_context import load_verified_graph
    return load_verified_graph()


def main(argv=None):
    from src.project_paths import resolve_results_path
    stage = (argv or sys.argv[1:] or ["references"])[0]
    os.environ["SQLSERVER_MAX_ROWS"] = str(MAX_ROWS)
    items, graph = definitions(), load_graph()
    digest = definitions_hash(items)
    ref_path = resolve_results_path("ideal_context_references.json")
    if stage == "references":
        references = run_references(graph, items)
        payload = {"definitions_sha256": digest, "references": references,
                   "all_ok": all(r["status"] == "ok" for runs in references.values() for r in runs)}
        ref_path.write_text(json.dumps(payload, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
        for qid, runs in references.items():
            print(qid, [(r["status"], r.get("row_count"), r.get("truncated"), r.get("error")) for r in runs])
        return 0 if payload["all_ok"] else 2
    if stage != "generate":
        raise SystemExit("stage must be 'references' or 'generate'")
    stored = json.loads(ref_path.read_text(encoding="utf-8"))
    if stored["definitions_sha256"] != digest:
        raise SystemExit("Definitions changed after the reference run; refusing to generate.")
    from src.agent_generator_langchain import SQLQueryGeneratorAgent
    generator = SQLQueryGeneratorAgent("groq", MODEL)
    recorder = RecordingLLM(generator.llm)
    generator.llm = recorder
    pacer = Pacer()
    rows = []
    for item in items:
        row = evaluate_one(graph, item, stored["references"][item["id"]], generator, recorder, pacer)
        rows.append(row)
        print(json.dumps({k: row[k] for k in ("id", "generated", "validated", "executed", "execution_accuracy",
                                               "correct_automatic", "quota_wait_seconds", "generation_seconds")}), flush=True)
    report = {"model": MODEL, "provider": "groq", "definitions_sha256": digest, "single_generation": True,
              "questions": [{k: item[k] for k in ("id", "domain", "question", "intent", "unit", "expected", "mode",
                                                    "references", "checks")} for item in items],
              "rows": rows, "metrics": metrics(rows)}
    resolve_results_path("ideal_context_evaluation.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    print(json.dumps(report["metrics"], ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
