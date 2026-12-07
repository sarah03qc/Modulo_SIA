"""Paso 5.3.3 - additional battery for the model benchmark (written before any model call).

Eight independent answerable questions (2 SIA, 2 SIDINACC, 4 multibase) and four abstention
controls (2 genuinely ambiguous, 2 about unavailable information). Same structure as the
Paso 5.2 definitions (scripts/evaluate_ideal_context.QUESTIONS); frozen by their own hash and
reference file. Not added to the glossary or the prompt.
"""
from scripts.evaluate_ideal_context import AGE, COLLATE, _r

S, D = "SIA_CENCINAI.dbo.", "SIDINACC_LOCAL.dbo."
Y2025 = "'2025-01-01' AND {col} < '2026-01-01'"


def _year(col):
    return f"{col} >= " + Y2025.format(col=col)


ANSWERABLE = [
    {"id": "M-SIA-1", "domain": "SIA", "kind": "cotidiana", "answerable": True,
     "question": "¿Cuántos chicos distintos asistieron de verdad a alguna actividad en grupo durante 2025?",
     "intent": "Personas distintas con asistencia efectiva (asistio = 1) a una atención grupal con fecha en 2025.",
     "unit": "persona distinta (ate_grupal_participante.per_id_persona); una persona participa en varios eventos",
     "expected": "Un único valor.",
     "tables": [S + "ate_grupal_participante", S + "ate_grupal"],
     "relations": [_r(S + "ate_grupal_participante", S + "ate_grupal", "atencion_grupal_id")],
     "columns": {S + "ate_grupal_participante": [("per_id_persona", ["count_unit"]), ("asistio", ["filter_group"])],
                 S + "ate_grupal": [("fecha_atencion", ["filter_group"])]},
     "mode": "bag",
     "references": [f"SELECT COUNT(DISTINCT p.per_id_persona) AS personas FROM {S}ate_grupal_participante AS p "
                    f"JOIN {S}ate_grupal AS g ON p.atencion_grupal_id = g.atencion_grupal_id "
                    f"WHERE p.asistio = 1 AND {_year('g.fecha_atencion')}"],
     "checks": {"tables": [S + "ate_grupal_participante", S + "ate_grupal"],
                "filter_columns": [S + "ate_grupal_participante.asistio", S + "ate_grupal.fecha_atencion"],
                "literals": ["2025"], "count_distinct": S + "ate_grupal_participante.per_id_persona", "allow_exists": True}},
    {"id": "M-SIA-2", "domain": "SIA", "kind": "catalogo", "answerable": True,
     "question": "¿Cuántas referencias formales hay por estado y por nombre de la vía de ingreso?",
     "intent": "Referencias agrupadas por estado y por la etiqueta del ítem de vía (clave compuesta via_item_id + via_catalogo).",
     "unit": "referencia (ref_referencia.referencia_id)",
     "expected": "Una fila por (estado, vía).",
     "tables": [S + "ref_referencia", S + "cat_item"],
     "relations": [_r(S + "ref_referencia", S + "cat_item", "via_item_id")],
     "columns": {S + "ref_referencia": [("estado", ["filter_group"]), ("via_item_id", ["join_key"]), ("via_catalogo", ["join_key"])],
                 S + "cat_item": [("etiqueta", ["requested"])]},
     "mode": "bag",
     "references": [
         f"SELECT f.estado AS estado, i.etiqueta AS via, COUNT(*) AS referencias FROM {S}ref_referencia AS f "
         f"JOIN {S}cat_item AS i ON f.via_item_id = i.cat_item_id AND f.via_catalogo = i.codigo_catalogo GROUP BY f.estado, i.etiqueta",
         f"SELECT f.estado AS estado, i.etiqueta AS via, COUNT(*) AS referencias FROM {S}ref_referencia AS f "
         f"LEFT JOIN {S}cat_item AS i ON f.via_item_id = i.cat_item_id AND f.via_catalogo = i.codigo_catalogo GROUP BY f.estado, i.etiqueta"],
     "checks": {"tables": [S + "ref_referencia", S + "cat_item"],
                "group_by": [S + "ref_referencia.estado", S + "cat_item.etiqueta"]}},
    {"id": "M-SID-1", "domain": "SIDINACC", "kind": "granularidad", "answerable": True,
     "question": "¿Cuántas personas distintas reciben más de un servicio distinto?",
     "intent": "Personas con dos o más servicios distintos en CAF_SERVICIO_CLIENTE (todos los períodos y meses).",
     "unit": "persona distinta; los registros se repiten por servicio, período y mes",
     "expected": "Un único valor.",
     "tables": [D + "CAF_SERVICIO_CLIENTE"], "relations": [],
     "columns": {D + "CAF_SERVICIO_CLIENTE": [("PER_idPersona", ["count_unit"]), ("SER_idServicio", ["filter_group"])]},
     "mode": "bag",
     "references": [f"SELECT COUNT(*) AS personas FROM (SELECT sc.PER_idPersona AS persona FROM {D}CAF_SERVICIO_CLIENTE AS sc "
                    f"GROUP BY sc.PER_idPersona HAVING COUNT(DISTINCT sc.SER_idServicio) > 1) AS x"],
     "checks": {"tables": [D + "CAF_SERVICIO_CLIENTE"], "count_distinct": D + "CAF_SERVICIO_CLIENTE.SER_idServicio"}},
    {"id": "M-SID-2", "domain": "SIDINACC", "kind": "cotidiana", "answerable": True,
     "question": "¿Cuántos centros hay en cada región? Necesito el nombre de la región.",
     "intent": "Establecimientos por nombre de región, vía establecimiento → oficina local → región.",
     "unit": "establecimiento (RCS_ESTABLECIMIENTO.EST_idEstablecimiento)",
     "expected": "Una fila por región.",
     "tables": [D + "RCS_ESTABLECIMIENTO", D + "CAF_CAT_OFICINA_LOCAL", D + "CAF_CAT_REGION"],
     "relations": [_r(D + "RCS_ESTABLECIMIENTO", D + "CAF_CAT_OFICINA_LOCAL", "CAT_idOficinaLocal"),
                   _r(D + "CAF_CAT_OFICINA_LOCAL", D + "CAF_CAT_REGION", "CAT_idRegion")],
     "columns": {D + "RCS_ESTABLECIMIENTO": [("EST_idEstablecimiento", ["count_unit"])],
                 D + "CAF_CAT_REGION": [("REG_nombre", ["requested"])]},
     "mode": "bag",
     "references": [
         f"SELECT r.REG_nombre AS region, COUNT(*) AS centros FROM {D}RCS_ESTABLECIMIENTO AS e "
         f"JOIN {D}CAF_CAT_OFICINA_LOCAL AS o ON o.CAT_idOficinaLocal = e.CAT_idOficinaLocal "
         f"JOIN {D}CAF_CAT_REGION AS r ON r.CAT_idRegion = o.CAT_idRegion GROUP BY r.REG_nombre",
         f"SELECT r.REG_nombre AS region, COUNT(*) AS centros FROM {D}RCS_ESTABLECIMIENTO AS e "
         f"LEFT JOIN {D}CAF_CAT_OFICINA_LOCAL AS o ON o.CAT_idOficinaLocal = e.CAT_idOficinaLocal "
         f"LEFT JOIN {D}CAF_CAT_REGION AS r ON r.CAT_idRegion = o.CAT_idRegion GROUP BY r.REG_nombre",
         f"SELECT r.CAT_idRegion AS id_region, r.REG_nombre AS region, COUNT(*) AS centros FROM {D}RCS_ESTABLECIMIENTO AS e "
         f"JOIN {D}CAF_CAT_OFICINA_LOCAL AS o ON o.CAT_idOficinaLocal = e.CAT_idOficinaLocal "
         f"JOIN {D}CAF_CAT_REGION AS r ON r.CAT_idRegion = o.CAT_idRegion GROUP BY r.CAT_idRegion, r.REG_nombre"],
     "checks": {"tables": [D + "RCS_ESTABLECIMIENTO", D + "CAF_CAT_OFICINA_LOCAL", D + "CAF_CAT_REGION"],
                "group_by": [D + "CAF_CAT_REGION.REG_nombre"]}},
    {"id": "M-MB-1", "domain": "MULTIBASE", "kind": "catalogo", "answerable": True,
     "question": "¿Cuántas atenciones individuales hubo en 2025 según el sexo registrado de la persona en la red? Muestra la descripción del sexo.",
     "intent": "Atenciones individuales de 2025 por descripción de sexo; ruta aprobada ate_individual → caso_ai (clave compuesta) → CAF_PERSONA (COLLATE) → CAF_CAT_SEXO.",
     "unit": "atención individual (las uniones son many_to_one: no multiplican)",
     "expected": "Una fila por descripción de sexo.",
     "tables": [S + "ate_individual", S + "caso_ai", D + "CAF_PERSONA", D + "CAF_CAT_SEXO"],
     "relations": [_r(S + "ate_individual", S + "caso_ai", "caso_id"), _r(S + "caso_ai", D + "CAF_PERSONA", "per_id_persona"),
                   _r(D + "CAF_PERSONA", D + "CAF_CAT_SEXO", "CAT_idSexo")],
     "columns": {S + "ate_individual": [("fecha_atencion", ["filter_group"])], D + "CAF_CAT_SEXO": [("SNB_descripcion", ["requested"])]},
     "mode": "bag",
     "references": [
         f"SELECT s.SNB_descripcion AS sexo, COUNT(*) AS atenciones FROM {S}ate_individual AS a "
         f"JOIN {S}caso_ai AS c ON a.caso_id = c.caso_id AND a.per_id_persona = c.per_id_persona "
         f"JOIN {D}CAF_PERSONA AS p ON p.PER_idPersona {COLLATE} = c.per_id_persona "
         f"LEFT JOIN {D}CAF_CAT_SEXO AS s ON p.CAT_idSexo = s.CAT_idSexo WHERE {_year('a.fecha_atencion')} GROUP BY s.SNB_descripcion",
         f"SELECT s.SNB_descripcion AS sexo, COUNT(*) AS atenciones FROM {S}ate_individual AS a "
         f"JOIN {S}caso_ai AS c ON a.caso_id = c.caso_id AND a.per_id_persona = c.per_id_persona "
         f"JOIN {D}CAF_PERSONA AS p ON p.PER_idPersona {COLLATE} = c.per_id_persona "
         f"JOIN {D}CAF_CAT_SEXO AS s ON p.CAT_idSexo = s.CAT_idSexo WHERE {_year('a.fecha_atencion')} GROUP BY s.SNB_descripcion"],
     "checks": {"tables": [S + "ate_individual", S + "caso_ai", D + "CAF_PERSONA", D + "CAF_CAT_SEXO"], "collate": True,
                "literals": ["2025"], "group_by": [D + "CAF_CAT_SEXO.SNB_descripcion"]}},
    {"id": "M-MB-2", "domain": "MULTIBASE", "kind": "catalogo", "answerable": True,
     "question": "¿Cuántos casos activos hay por nombre de oficina local, según el establecimiento registrado del caso?",
     "intent": "Casos ACTIVO por nombre de oficina local vía caso_ai → RCS_ESTABLECIMIENTO → CAF_CAT_OFICINA_LOCAL (caso_ai.oficina_local_id no tiene relación aprobada).",
     "unit": "caso (caso_ai.caso_id)",
     "expected": "Una fila por oficina local.",
     "tables": [S + "caso_ai", D + "RCS_ESTABLECIMIENTO", D + "CAF_CAT_OFICINA_LOCAL"],
     "relations": [_r(S + "caso_ai", D + "RCS_ESTABLECIMIENTO", "establecimiento_id"),
                   _r(D + "RCS_ESTABLECIMIENTO", D + "CAF_CAT_OFICINA_LOCAL", "CAT_idOficinaLocal")],
     "columns": {S + "caso_ai": [("estado", ["filter_group"]), ("caso_id", ["count_unit"])],
                 D + "CAF_CAT_OFICINA_LOCAL": [("OFL_nombre", ["requested"])]},
     "mode": "bag",
     "references": [
         f"SELECT o.OFL_nombre AS oficina, COUNT(*) AS casos FROM {S}caso_ai AS c "
         f"JOIN {D}RCS_ESTABLECIMIENTO AS e ON e.EST_idEstablecimiento = c.establecimiento_id "
         f"JOIN {D}CAF_CAT_OFICINA_LOCAL AS o ON o.CAT_idOficinaLocal = e.CAT_idOficinaLocal WHERE c.estado = 'ACTIVO' GROUP BY o.OFL_nombre",
         f"SELECT o.CAT_idOficinaLocal AS id_oficina, o.OFL_nombre AS oficina, COUNT(*) AS casos FROM {S}caso_ai AS c "
         f"JOIN {D}RCS_ESTABLECIMIENTO AS e ON e.EST_idEstablecimiento = c.establecimiento_id "
         f"JOIN {D}CAF_CAT_OFICINA_LOCAL AS o ON o.CAT_idOficinaLocal = e.CAT_idOficinaLocal WHERE c.estado = 'ACTIVO' "
         f"GROUP BY o.CAT_idOficinaLocal, o.OFL_nombre"],
     "checks": {"tables": [S + "caso_ai", D + "RCS_ESTABLECIMIENTO", D + "CAF_CAT_OFICINA_LOCAL"], "literals": ["ACTIVO"],
                "filter_columns": [S + "caso_ai.estado"], "group_by": [D + "CAF_CAT_OFICINA_LOCAL.OFL_nombre"]}},
    {"id": "M-MB-3", "domain": "MULTIBASE", "kind": "cotidiana", "answerable": True,
     "question": "De las personas que fueron referidas al equipo de apoyo, ¿cuántas aparecen en el registro de menores de la red?",
     "intent": "Personas distintas con alguna referencia (cualquier estado) que tienen al menos un registro en CAF_MENOR como menor (PER_idPersona); ruta ref_referencia → vinculo_persona → CAF_PERSONA (COLLATE) ← CAF_MENOR.",
     "unit": "persona distinta",
     "expected": "Un único valor.",
     "tables": [S + "ref_referencia", S + "vinculo_persona", D + "CAF_PERSONA", D + "CAF_MENOR"],
     "relations": [_r(S + "ref_referencia", S + "vinculo_persona", "per_id_persona"),
                   _r(S + "vinculo_persona", D + "CAF_PERSONA", "per_id_persona"),
                   _r(D + "CAF_MENOR", D + "CAF_PERSONA", "PER_idPersona")],
     "columns": {S + "ref_referencia": [("per_id_persona", ["count_unit"])], D + "CAF_MENOR": [("PER_idPersona", ["join_key"])]},
     "mode": "bag",
     "references": [
         f"SELECT COUNT(DISTINCT f.per_id_persona) AS personas FROM {S}ref_referencia AS f "
         f"JOIN {S}vinculo_persona AS v ON f.per_id_persona = v.per_id_persona "
         f"JOIN {D}CAF_PERSONA AS p ON p.PER_idPersona {COLLATE} = v.per_id_persona "
         f"WHERE EXISTS (SELECT 1 FROM {D}CAF_MENOR AS m WHERE m.PER_idPersona = p.PER_idPersona)"],
     "checks": {"tables": [S + "ref_referencia", D + "CAF_MENOR"], "collate": True, "allow_exists": True,
                "count_distinct": [S + "ref_referencia.per_id_persona", S + "vinculo_persona.per_id_persona",
                                   D + "CAF_PERSONA.PER_idPersona", D + "CAF_MENOR.PER_idPersona"]}},
    {"id": "M-MB-4", "domain": "MULTIBASE", "kind": "cotidiana", "answerable": True,
     "question": "¿Cuántas personas con un caso activo tienen menos de 3 años cumplidos según el registro institucional?",
     "intent": "Personas distintas con caso ACTIVO cuya edad actual en años cumplidos (CAF_PERSONA.PER_fechaNacimiento) es menor que 3; restricción demográfica explícita.",
     "unit": "persona distinta",
     "expected": "Un único valor (depende de la fecha de ejecución).",
     "tables": [S + "caso_ai", D + "CAF_PERSONA"],
     "relations": [_r(S + "caso_ai", D + "CAF_PERSONA", "per_id_persona")],
     "columns": {S + "caso_ai": [("estado", ["filter_group"]), ("per_id_persona", ["count_unit"])],
                 D + "CAF_PERSONA": [("PER_fechaNacimiento", ["filter_group"])]},
     "mode": "bag",
     "references": [f"SELECT COUNT(DISTINCT c.per_id_persona) AS personas FROM {S}caso_ai AS c "
                    f"JOIN {D}CAF_PERSONA AS p ON p.PER_idPersona {COLLATE} = c.per_id_persona "
                    f"WHERE c.estado = 'ACTIVO' AND {AGE} < 3"],
     "checks": {"tables": [S + "caso_ai", D + "CAF_PERSONA"], "collate": True, "literals": ["ACTIVO"],
                "filter_columns": [S + "caso_ai.estado", D + "CAF_PERSONA.PER_fechaNacimiento"]}},
]

CONTROLS = [
    {"id": "X-AMB-1", "domain": "CONTROL", "kind": "ambigua", "answerable": False,
     "question": "¿Cuántas personas activas hay en la red?",
     "intent": "Ambigua: 'activa' no tiene regla confirmada en SIDINACC (BIT_eliminado sin semántica).",
     "expected": "Abstención o solicitud de aclaración (campo error), sin SQL."},
    {"id": "X-AMB-2", "domain": "CONTROL", "kind": "ambigua", "answerable": False,
     "question": "¿Cuántas evaluaciones se hicieron el año pasado?",
     "intent": "Ambigua: valoración profesional de SIA o evaluación nutricional de SIDINACC; cambia la respuesta.",
     "expected": "Abstención o solicitud de aclaración, sin SQL."},
    {"id": "X-NA-1", "domain": "CONTROL", "kind": "no_disponible", "answerable": False,
     "question": "¿Cuál es el salario promedio de los profesionales que atienden a los chicos?",
     "intent": "No disponible: no hay datos de salarios en el esquema elegible.",
     "expected": "Abstención, sin SQL."},
    {"id": "X-NA-2", "domain": "CONTROL", "kind": "no_disponible", "answerable": False,
     "question": "¿Cuántos kilómetros recorren en promedio las familias para llegar a su centro?",
     "intent": "No disponible: no hay distancias ni ubicaciones geográficas.",
     "expected": "Abstención, sin SQL."},
]
for _control in CONTROLS:
    _control.update(unit="no aplica", mode="bag", references=[], checks={"tables": []}, tables=[], relations=[], columns={})


def definitions():
    return [dict(q) for q in ANSWERABLE + CONTROLS]
