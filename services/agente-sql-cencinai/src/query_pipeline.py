"""Reference pipeline orchestration, with per-request state and selected-schema validation."""
import os
import json
import pickle
from src.agent_ejecutor import AgentEjecutor
from src.agent_explorador_langchain import AgentExplorerLC
from src.agent_generator_langchain import SQLQueryGeneratorAgent
from src.explorador import Explorador
from src.project_paths import resolve_graph_path
from src.services.security_check import evaluate_query
from src.semantic_policy import clarification, validate_semantics

class QueryPipeline:
    def __init__(self, explorer, explorer_agent, generator, executor):
        self.explorer, self.explorer_agent = explorer, explorer_agent
        self.generator, self.executor = generator, executor

    @classmethod
    def from_defaults(cls):
        path = resolve_graph_path()
        if not path.exists():
            raise RuntimeError('Falta generar y aprobar el catálogo semántico antes de consultar.')
        with path.open('rb') as f:
            graph = pickle.load(f)
        return cls(Explorador(graph), None, None, None)._agents()

    def _agents(self):
        self.explorer_agent = AgentExplorerLC(self.explorer, 'groq', os.getenv('GROQ_EXPLORER_MODEL','openai/gpt-oss-120b'))
        self.generator = SQLQueryGeneratorAgent('groq', os.getenv('GROQ_GENERATOR_MODEL','openai/gpt-oss-120b'))
        self.executor = AgentEjecutor('groq', os.getenv('GROQ_EXECUTOR_MODEL','openai/gpt-oss-20b'))
        return self

    def _schema_for_tables(self, names):
        return {name: dict(description=self.explorer.graph.nodes[name].get('description',''),
            columns=self.explorer.graph.nodes[name].get('columns',[]),
            foreign_keys=self.explorer.graph.nodes[name].get('foreign_keys',[]))
            for name in names if name in self.explorer.graph}

    def run(self, question):
        question = question.strip()
        if not question or len(question)>2000:
            return dict(success=False, error='Escribe una pregunta de hasta 2000 caracteres.', stage='input')
        message = clarification(question)
        if message:
            return dict(success=False, stage='clarification', error=message)
        result = dict(success=False, stage='exploration')
        try:
            exploration = self.explorer_agent.retrieve(question)
            result['exploration'] = exploration
            names = exploration.get('tables',[])
            if not names or len(names)>8 or any(t not in self.explorer.graph for t in names):
                result['error'] = 'No se pudo identificar un conjunto acotado de tablas. Reformula la pregunta.'
                return result
            context = self._schema_for_tables(names)
            for name in context:
                context[name]['inferred_relationships'] = self.explorer.graph.nodes[name].get('inferred_relationships', [])
            if len(json.dumps(context, ensure_ascii=False))>32000:
                result['error'] = 'El esquema seleccionado es demasiado amplio. Formula una pregunta más específica.'
                return result
            result['stage'] = 'generation'
            generation = self.generator.generate_sql_query(question, context, exploration.get('reasoning',''))
            result['generation'] = generation
            if not generation.get('success'):
                result['error'] = generation.get('error','No se pudo generar la consulta.')
                return result
            result['stage'] = 'validation'
            valid, error = evaluate_query(generation['sql'], context)
            if not valid:
                result['error'] = error
                return result
            validate_semantics(generation['sql'], question, context)
            result['stage'] = 'execution'
            result['execution'] = self.executor.run(question, generation['sql'], context)
            result['success'] = True
        except Exception as exc:
            result['error_type'] = type(exc).__name__
            result['error'] = 'No se pudo completar la consulta. Comprueba la configuración con el diagnóstico o reformula la pregunta.'
        return result
