"""Shared evaluation battery for the multibase explorer (Pasos 4.3-4.4).

Expectations are defined from the catalog and graph before running any retriever.
Phases: "4.3" = questions of the 4.3 battery (development ones keep the wording of
scripts/evaluate_multibase_explorer.CASES); "4.4-everyday" = questions written in
everyday language that deliberately avoid catalog terms and table names.
"""
S, D = "SIA_CENCINAI.dbo.", "SIDINACC_LOCAL.dbo."


def _q(id, domain, question, *, entities=(), columns=(), relations=(), intermediates=(),
       alternatives=(), acceptable=(), complexity="simple", development=False, related=(), note="",
       phase="4.3"):
    """entities: indispensable, carry answer columns. intermediates: only connect them.
    alternatives: other complete entity sets that are semantically valid.
    acceptable: optional entities whose presence is not an error (e.g. label catalogs).
    relations: (a, b) or (a, b, from_column) when only one of several relations is right.
    related: ambiguous/unavailable questions only; informative, never scored."""
    return {"id": id, "domain": domain, "question": question, "development": development,
            "complexity": complexity, "entities": list(entities), "columns": list(columns),
            "relations": [list(r) for r in relations], "intermediates": list(intermediates),
            "alternatives": [list(a) for a in alternatives], "acceptable": list(acceptable),
            "databases": sorted({t.split(".")[0] for t in [*entities, *intermediates]}),
            "related": list(related), "note": note, "phase": phase}


BATTERY = [
    # ---- SIA_CENCINAI only ----
    _q("SIA-1", "SIA", None, entities=[S + "caso_ai"], columns=[S + "caso_ai.estado"],
       alternatives=[[S + "caso_lista_establecimiento"]], development=True),
    _q("SIA-2", "SIA", None, entities=[S + "ate_grupal_participante"],
       columns=[S + "ate_grupal_participante.asistio"], development=True),
    _q("SIA-3", "SIA", "¿Cuántas referencias formales a Atención Interdisciplinaria llegaron en 2025 por cada vía de ingreso?",
       entities=[S + "ref_referencia"],
       columns=[S + "ref_referencia.fecha_referencia", S + "ref_referencia.via_item_id",
                S + "ref_referencia.via_catalogo"], acceptable=[S + "cat_item"]),
    _q("SIA-4", "SIA", "¿Qué disciplinas, por su nombre, registraron más atenciones individuales durante 2025?",
       entities=[S + "ate_individual", S + "cat_item"],
       columns=[S + "ate_individual.fecha_atencion", S + "ate_individual.disciplina_item_id",
                S + "ate_individual.disciplina_catalogo", S + "cat_item.etiqueta"],
       relations=[(S + "ate_individual", S + "cat_item", "disciplina_item_id")], complexity="medium",
       note="Composite key (item, catalog); the estrategia relation to cat_item is not the right one."),
    _q("SIA-5", "SIA", "¿Cuántos casos se cerraron por traslado en lo que va de 2025?",
       entities=[S + "caso_cierre"],
       columns=[S + "caso_cierre.motivo_codigo", S + "caso_cierre.fecha_cierre"],
       acceptable=[S + "cat_item", S + "caso_ai"]),
    _q("SIA-6", "SIA", "¿Qué estrategias de abordaje contemplan los planes vigentes de los casos activos?",
       entities=[S + "caso_ai", S + "caso_plan", S + "caso_plan_estrategia", S + "cat_item"],
       columns=[S + "caso_ai.estado", S + "caso_ai.plan_vigente_id", S + "caso_plan.es_vigente",
                S + "caso_plan_estrategia.estrategia_item_id", S + "cat_item.etiqueta"],
       relations=[(S + "caso_ai", S + "caso_plan"), (S + "caso_plan_estrategia", S + "caso_plan"),
                  (S + "caso_plan_estrategia", S + "cat_item")], complexity="complex"),
    # ---- SIDINACC_LOCAL only ----
    _q("SID-1", "SIDINACC", None, entities=[D + "CAF_PERSONA"],
       columns=[D + "CAF_PERSONA.PER_idPersona", D + "CAF_PERSONA.PER_fechaNacimiento"], development=True),
    _q("SID-2", "SIDINACC", None, entities=[D + "CAF_FAMILIA_DETALLE"],
       columns=[D + "CAF_FAMILIA_DETALLE.RCS_idPeriodo"], acceptable=[D + "RCS_PERIODO"], development=True),
    _q("SID-3", "SIDINACC", "¿Cuántos menores registrados hay según su sexo, mostrando la descripción del sexo?",
       entities=[D + "CAF_MENOR", D + "CAF_CAT_SEXO"], intermediates=[D + "CAF_PERSONA"],
       columns=[D + "CAF_MENOR.PER_idPersona", D + "CAF_PERSONA.CAT_idSexo", D + "CAF_CAT_SEXO.SNB_descripcion"],
       relations=[(D + "CAF_MENOR", D + "CAF_PERSONA", "PER_idPersona"), (D + "CAF_PERSONA", D + "CAF_CAT_SEXO")],
       complexity="complex",
       note="CAF_MENOR has four FKs to CAF_PERSONA (menor, madre, padre, encargado); only PER_idPersona is right."),
    _q("SID-4", "SIDINACC", "¿Cuántas evaluaciones nutricionales de menores se hicieron en cada período, con la descripción del período?",
       entities=[D + "CAF_EVALUACION_MENOR", D + "RCS_PERIODO"],
       columns=[D + "CAF_EVALUACION_MENOR.RCS_idPeriodo", D + "RCS_PERIODO.RCS_descripcion"],
       relations=[(D + "CAF_EVALUACION_MENOR", D + "RCS_PERIODO")], complexity="medium"),
    _q("SID-5", "SIDINACC", "¿Cuántas personas distintas recibieron cada servicio por mes?",
       entities=[D + "CAF_SERVICIO_CLIENTE", D + "CAF_SERVICIO"],
       columns=[D + "CAF_SERVICIO_CLIENTE.PER_idPersona", D + "CAF_SERVICIO_CLIENTE.SEC_mes",
                D + "CAF_SERVICIO.SER_descripcion"],
       relations=[(D + "CAF_SERVICIO_CLIENTE", D + "CAF_SERVICIO")], complexity="medium"),
    _q("SID-6", "SIDINACC", "¿Cuántos establecimientos tiene cada oficina local, mostrando el nombre de la oficina?",
       entities=[D + "RCS_ESTABLECIMIENTO", D + "CAF_CAT_OFICINA_LOCAL"],
       columns=[D + "RCS_ESTABLECIMIENTO.EST_idEstablecimiento", D + "RCS_ESTABLECIMIENTO.CAT_idOficinaLocal",
                D + "CAF_CAT_OFICINA_LOCAL.OFL_nombre"],
       relations=[(D + "RCS_ESTABLECIMIENTO", D + "CAF_CAT_OFICINA_LOCAL")], complexity="medium"),
    # ---- Both databases ----
    _q("MB-1", "MULTIBASE", None, entities=[S + "caso_ai", D + "CAF_PERSONA"],
       columns=[S + "caso_ai.per_id_persona", D + "CAF_PERSONA.CAT_idSexo"],
       relations=[(S + "caso_ai", D + "CAF_PERSONA")], acceptable=[S + "vinculo_persona"],
       complexity="medium", development=True,
       note="Valid alternative route caso_ai -> vinculo_persona -> CAF_PERSONA (both COLLATE)."),
    _q("MB-2", "MULTIBASE", None, entities=[S + "caso_ai", D + "CAF_CAT_REGION"],
       intermediates=[D + "RCS_ESTABLECIMIENTO", D + "CAF_CAT_OFICINA_LOCAL"],
       columns=[S + "caso_ai.establecimiento_id", D + "CAF_CAT_REGION.REG_nombre"],
       relations=[(S + "caso_ai", D + "RCS_ESTABLECIMIENTO"), (D + "RCS_ESTABLECIMIENTO", D + "CAF_CAT_OFICINA_LOCAL"),
                  (D + "CAF_CAT_OFICINA_LOCAL", D + "CAF_CAT_REGION")], complexity="complex", development=True),
    _q("MB-3", "MULTIBASE", None, entities=[S + "caso_ai", D + "RCS_ESTABLECIMIENTO"],
       columns=[S + "caso_ai.establecimiento_id", D + "RCS_ESTABLECIMIENTO.EST_descripcion"],
       relations=[(S + "caso_ai", D + "RCS_ESTABLECIMIENTO")], complexity="medium", development=True),
    _q("MB-4", "MULTIBASE", "¿Cómo se distribuyen por año de nacimiento, según SIDINACC, las personas que tienen un caso activo?",
       entities=[S + "caso_ai", D + "CAF_PERSONA"],
       columns=[S + "caso_ai.estado", S + "caso_ai.per_id_persona", D + "CAF_PERSONA.PER_fechaNacimiento"],
       relations=[(S + "caso_ai", D + "CAF_PERSONA")], acceptable=[S + "vinculo_persona"], complexity="medium",
       note="ref_contexto.fecha_nacimiento_informada is a snapshot, not the institutional value."),
    _q("MB-5", "MULTIBASE", "¿Qué servicios de CEN-CINAI reciben las personas que han sido referidas a Atención Interdisciplinaria?",
       entities=[S + "ref_referencia", D + "CAF_SERVICIO_CLIENTE", D + "CAF_SERVICIO"],
       intermediates=[S + "vinculo_persona", D + "CAF_PERSONA"],
       columns=[S + "ref_referencia.per_id_persona", D + "CAF_SERVICIO_CLIENTE.PER_idPersona",
                D + "CAF_SERVICIO.SER_descripcion"],
       relations=[(S + "ref_referencia", S + "vinculo_persona"), (S + "vinculo_persona", D + "CAF_PERSONA"),
                  (D + "CAF_SERVICIO_CLIENTE", D + "CAF_PERSONA"), (D + "CAF_SERVICIO_CLIENTE", D + "CAF_SERVICIO")],
       complexity="complex"),
    _q("MB-6", "MULTIBASE", "¿Cuántas personas con un caso activo tienen evaluaciones nutricionales registradas en SIDINACC?",
       entities=[S + "caso_ai", D + "CAF_EVALUACION_MENOR"], intermediates=[D + "CAF_PERSONA"],
       columns=[S + "caso_ai.estado", S + "caso_ai.per_id_persona", D + "CAF_EVALUACION_MENOR.PER_idPersona"],
       relations=[(S + "caso_ai", D + "CAF_PERSONA"), (D + "CAF_EVALUACION_MENOR", D + "CAF_PERSONA")],
       acceptable=[S + "vinculo_persona"], complexity="complex"),
    _q("MB-7", "MULTIBASE", "¿Cuántas atenciones individuales se registraron por oficina local del establecimiento del caso, mostrando el nombre de la oficina?",
       entities=[S + "ate_individual", D + "CAF_CAT_OFICINA_LOCAL"],
       intermediates=[S + "caso_ai", D + "RCS_ESTABLECIMIENTO"],
       columns=[S + "ate_individual.caso_id", S + "caso_ai.establecimiento_id", D + "CAF_CAT_OFICINA_LOCAL.OFL_nombre"],
       relations=[(S + "ate_individual", S + "caso_ai"), (S + "caso_ai", D + "RCS_ESTABLECIMIENTO"),
                  (D + "RCS_ESTABLECIMIENTO", D + "CAF_CAT_OFICINA_LOCAL")], complexity="complex",
       note="caso_ai.oficina_local_id has no graph relation to the SIDINACC catalog."),
    _q("MB-8", "MULTIBASE", "De los casos cerrados por traslado, ¿cuántos corresponden a cada sexo según el registro institucional, con la descripción del sexo?",
       entities=[S + "caso_cierre", D + "CAF_CAT_SEXO"], intermediates=[S + "caso_ai", D + "CAF_PERSONA"],
       columns=[S + "caso_cierre.motivo_codigo", S + "caso_ai.per_id_persona", D + "CAF_PERSONA.CAT_idSexo",
                D + "CAF_CAT_SEXO.SNB_descripcion"],
       relations=[(S + "caso_cierre", S + "caso_ai"), (S + "caso_ai", D + "CAF_PERSONA"),
                  (D + "CAF_PERSONA", D + "CAF_CAT_SEXO")], acceptable=[S + "vinculo_persona"], complexity="complex"),
    # ---- Ambiguous / unavailable (retrieval recorded, never scored as classification) ----
    _q("AMB", "AMBIGUOUS", None, development=True, related=[D + "CAF_PERSONA", S + "caso_ai"],
       note="'Activa' has no confirmed rule in either domain."),
    _q("AMB-2", "AMBIGUOUS", "¿Cuántos casos hay en la región este año?",
       related=[S + "caso_ai", D + "CAF_CAT_REGION"],
       note="Which region (case region_id or establishment region) and which date define 'este año'."),
    _q("NO", "UNAVAILABLE", None, development=True),
    _q("NO-2", "UNAVAILABLE", "¿Cuántos funcionarios tiene CEN-CINAI por puesto y cuál es su salario promedio?"),
]


# ---- Paso 4.4: everyday language, no catalog vocabulary (expectations fixed before any run) ----
EVERYDAY = [
    _q("EV-1", "SIA", "¿Cuántos expedientes abiertos tiene hoy el equipo de apoyo?",
       entities=[S + "caso_ai"], columns=[S + "caso_ai.estado"],
       alternatives=[[S + "caso_lista_establecimiento"]], phase="4.4-everyday"),
    _q("EV-2", "SIA", "¿Cuántas charlas o talleres se dieron el año pasado?",
       entities=[S + "ate_grupal"], columns=[S + "ate_grupal.fecha_atencion"],
       acceptable=[S + "cat_item"], phase="4.4-everyday"),
    _q("EV-3", "SIDINACC", "¿A cuántos niños se les tomó peso y talla en cada periodo?",
       entities=[D + "CAF_EVALUACION_MENOR"],
       columns=[D + "CAF_EVALUACION_MENOR.PER_idPersona", D + "CAF_EVALUACION_MENOR.RCS_idPeriodo"],
       acceptable=[D + "RCS_PERIODO"], phase="4.4-everyday",
       note="Nutritional evaluation expressed as weight and height measurement."),
    _q("EV-4", "SIDINACC", "¿Cuántas familias tienen apuntado al menos un número de teléfono?",
       entities=[D + "CAF_FAMILIA_DETALLE"],
       columns=[D + "CAF_FAMILIA_DETALLE.FAM_idFamilia", D + "CAF_FAMILIA_DETALLE.FAD_telefonoUno"],
       acceptable=[D + "CAF_FAMILIA"], phase="4.4-everyday"),
    _q("EV-5", "MULTIBASE", "De los chicos que acompaña ahora el equipo de apoyo, ¿cuántos son hombres y cuántas mujeres según el registro de la red de cuido?",
       entities=[S + "caso_ai", D + "CAF_CAT_SEXO"], intermediates=[D + "CAF_PERSONA"],
       columns=[S + "caso_ai.estado", D + "CAF_PERSONA.CAT_idSexo", D + "CAF_CAT_SEXO.SNB_descripcion"],
       relations=[(S + "caso_ai", D + "CAF_PERSONA"), (D + "CAF_PERSONA", D + "CAF_CAT_SEXO")],
       acceptable=[S + "vinculo_persona"], complexity="complex", phase="4.4-everyday",
       note="'Hombres y mujeres' asks for the sex description, hence the catalog."),
    _q("EV-6", "MULTIBASE", "¿En qué centros están los expedientes que siguen abiertos? Necesito el nombre de cada centro.",
       entities=[S + "caso_ai", D + "RCS_ESTABLECIMIENTO"],
       columns=[S + "caso_ai.estado", S + "caso_ai.establecimiento_id", D + "RCS_ESTABLECIMIENTO.EST_descripcion"],
       relations=[(S + "caso_ai", D + "RCS_ESTABLECIMIENTO")], complexity="medium", phase="4.4-everyday"),
    _q("EV-7", "MULTIBASE", "¿Qué edad tienen, según el registro de la red, los chicos que recibieron seguimiento uno a uno este año?",
       entities=[S + "ate_individual", D + "CAF_PERSONA"], intermediates=[S + "caso_ai"],
       columns=[S + "ate_individual.fecha_atencion", S + "ate_individual.per_id_persona",
                D + "CAF_PERSONA.PER_fechaNacimiento"],
       relations=[(S + "ate_individual", S + "caso_ai"), (S + "caso_ai", D + "CAF_PERSONA")],
       acceptable=[S + "vinculo_persona"], complexity="complex", phase="4.4-everyday",
       note="ate_individual reaches SIDINACC only through caso_ai (composite key)."),
    _q("EV-8", "MULTIBASE", "¿Qué ayudas o beneficios de los centros reciben los chicos que fueron enviados al equipo de apoyo?",
       entities=[S + "ref_referencia", D + "CAF_SERVICIO_CLIENTE", D + "CAF_SERVICIO"],
       intermediates=[S + "vinculo_persona", D + "CAF_PERSONA"],
       columns=[S + "ref_referencia.per_id_persona", D + "CAF_SERVICIO_CLIENTE.PER_idPersona",
                D + "CAF_SERVICIO.SER_descripcion"],
       relations=[(S + "ref_referencia", S + "vinculo_persona"), (S + "vinculo_persona", D + "CAF_PERSONA"),
                  (D + "CAF_SERVICIO_CLIENTE", D + "CAF_PERSONA"), (D + "CAF_SERVICIO_CLIENTE", D + "CAF_SERVICIO")],
       complexity="complex", phase="4.4-everyday"),
]
BATTERY = BATTERY + EVERYDAY

# Paso 4.4 real Groq battery: the nine original questions plus five new, mostly multibase.
GROQ_BATTERY_IDS = ("SIA-1", "SIA-2", "SID-1", "SID-2", "MB-1", "MB-2", "MB-3", "AMB", "NO",
                    "EV-5", "EV-6", "EV-7", "EV-8", "MB-8")


def load_battery():
    """Development questions keep the exact wording of the multibase evaluation script."""
    from scripts.evaluate_multibase_explorer import CASES
    wording = {case[0]: case[1] for case in CASES}
    battery = []
    for item in BATTERY:
        item = dict(item)
        if item["question"] is None:
            item["question"] = wording[item["id"]]
        battery.append(item)
    return battery


def relevant_entities(item):
    """Entities whose retrieval is not an error (precision numerator)."""
    return set(item["entities"]) | set(item["intermediates"]) | set(item["acceptable"]) | {
        t for alternative in item["alternatives"] for t in alternative}


def entity_sets(item):
    return [set(item["entities"])] + [set(a) for a in item["alternatives"]]
