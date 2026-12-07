"""Approved semantic boundaries shared by agents and deterministic checks."""
import re
from sqlglot import exp
from src.services.security_check import validate_query, SecurityError

RULES = '''Las relaciones kind=inferred son enlaces semánticos aprobados, NO constraints FK físicos.
BIT_eliminado es un indicador asociado a eliminación lógica; no se ha confirmado qué valor significa eliminado o vigente.
FAD_inActiva es un indicador de estado/actividad del registro familiar, sin semántica confirmada de 0, 1 o NULL.
EST_inActivo se relaciona con actividad del establecimiento; no hay regla confirmada para combinarlo con BIT_eliminado.
NULL significa desconocido/no registrado: no convertirlo automáticamente en false, inactivo, eliminado o cero.
CAF_FAMILIA_DETALLE y CAF_PERSONA_DETALLE están historizadas por período. Contar registros no equivale a contar personas/familias distintas.
No hay regla de período vigente. No usar MAX(RCS_idPeriodo), 2026 ni la fecha del sistema como período actual implícito.
Si no se especifica período, responder sobre todos los períodos, usando COUNT(DISTINCT identificador) cuando se piden personas/familias.
No añadir filtros de estado o eliminación por defecto. Las cantidades generales incluyen todos los valores de esos indicadores.
Si se pregunta por activos, eliminados, vigentes o período actual, solicitar aclaración de la regla, sin adivinar.
Se pueden consultar distribuciones literales de indicadores, etiquetando valores 0, 1, NULL, sin interpretarlos.
'''


def clarification(question):
    text = question.casefold()
    if re.search(r'\b(activ[oa]s?|inactiv[oa]s?|eliminad[oa]s?|vigentes?)\b|per[ií]odo\s+actual|actualmente|este\s+año', text):
        return ('La regla de estado o de período vigente aún no está confirmada. '
                'Indica el campo y valor literal que deseas consultar y, si corresponde, el período concreto. '
                'Puedo mostrar la distribución de valores sin interpretarlos.')
    return None


def validate_semantics(sql, question, context):
    check_semantics(validate_query(sql, context), question)


def check_semantics(tree, question):
    """Business-rule checks on an already validated tree (historical and multibase)."""
    flags = {'bit_eliminado', 'fad_inactiva', 'est_inactivo'}
    for clause in tree.walk():
        if isinstance(clause, exp.Coalesce):
            if any(c.name.casefold() in flags for c in clause.find_all(exp.Column)):
                if not re.search(r'\b(coalesce|isnull)\b', question, re.I):
                    raise SecurityError('No se permite reemplazar NULL en indicadores sin una instrucción literal explícita.', 'NULL_REPLACEMENT')
        if isinstance(clause, (exp.Where, exp.Having, exp.Join, exp.Case, exp.If)):
            for column in clause.find_all(exp.Column):
                if column.name.casefold() in flags and column.name.casefold() not in question.casefold():
                    raise SecurityError('La consulta añadió un filtro de estado sin una regla explícita del usuario.', 'IMPLICIT_STATE_FILTER')
        if isinstance(clause, exp.Max):
            if any(c.name.casefold() == 'rcs_idperiodo' for c in clause.find_all(exp.Column)):
                if not re.search(r'm[aá]xim|mayor|\bmax\b', question, re.I):
                    raise SecurityError('No se permite deducir el período vigente mediante MAX.', 'MAX_PERIOD')
