"""Centralized inference configuration (Paso 6).

One place decides which provider and models serve each role of the multibase chatbot:
  generator   T-SQL generation and its single controlled correction (approved: GPT-OSS-120B)
  synthesis   optional natural-language summary of executed results

Two environments, kept apart:
  desarrollo  (default) Groq Developer is allowed, ONLY with the synthetic databases on the
              local SQL Server instance and local use (the app binds to 127.0.0.1).
  produccion  prepared, not enabled: requires an OpenAI-compatible (vLLM, llama.cpp server,
              TGI...) or Ollama endpoint on a private/institutional address hosting open-weight
              models, never Groq or a public endpoint, plus an explicit authorization flag
              (territorial authorization and data controls). No model is hosted or downloaded here.

The pipeline only receives LangChain chat models built here, so replacing Groq with an
institutional server is a configuration change: same prompt, same forced tool call
(`entregar_sql`), same validator and executor. No Groq-exclusive feature is used.

Environment variables (all optional in development):
  SIA_ENTORNO                desarrollo | produccion
  SIA_PROVEEDOR_INFERENCIA   groq | openai_compatible | ollama
  SIA_INFERENCIA_URL         base URL of the local server (openai_compatible / ollama)
  SIA_INFERENCIA_API_KEY     key for the local server, if it requires one
  SIA_MODELO_GENERADOR       default openai/gpt-oss-120b (approved)
  SIA_MODELO_SINTESIS        default GROQ_EXECUTOR_MODEL or openai/gpt-oss-20b
  SIA_RESPUESTA_NATURAL      auto | determinista | llm   (default auto: since Paso 7.1 the
                             synthesis model writes every non-empty, non-truncated answer)
  SQL_AUTOCORRECTION         1 | 0 (default 1; one correction at most)
  SIA_RESOLVER_ETIQUETAS     1 | 0 (default 1; Paso 7.1 catalog descriptions for identifiers)
  SIA_PROMPT_GENERADOR       7.2 | 5.4.1 (default 7.2: declared interpretation, rankings, distributions)
  SIA_ACLARACION_GLOSARIO    1 | 0 (default 1; Paso 7.2 deterministic check of documented ambiguities)
  SIA_VALORES_CATALOGO       1 | 0 (default 1; Paso 7.2.1 verified catalog values in the 7.2 context)
  SIA_FORMA_CONSULTA         1 | 0 (default 1; Paso 7.2.1 ranking/distribution shape checks)
  SIA_PRODUCCION_AUTORIZADA  must be 1 to start the produccion profile
  SIA_MEMORIA                1 | 0 (default 1; Paso 8.1 conversational memory sent by Node, prompt 7.2 only;
                             0 answers every question independently, authorization unchanged)
  SIA_MEMORIA_TOKENS         memory budget added to the generation prompt (default 512, 64..1024)
  SIA_MEMORIA_SQL            1 | 0 (default 0; include the previous validated SQL as an editing reference)
"""
from dataclasses import dataclass, field, asdict
import ipaddress
import os
from urllib.parse import urlparse

ENVIRONMENTS = ("desarrollo", "produccion")
PROVIDERS = ("groq", "openai_compatible", "ollama")
SYNTHESIS_MODES = ("auto", "determinista", "llm")
APPROVED_GENERATOR = "openai/gpt-oss-120b"
GENERATOR_MAX_TOKENS = 8192        # same value used in the 5.3.3 / 5.4.2 evaluations
SYNTHESIS_MAX_TOKENS = 2048
TIMEOUT_SECONDS = 30
LOCAL_SQL_HOSTS = {"localhost", "127.0.0.1", "::1", ".", "(local)"}

# USD per million tokens (Groq model pages, checked 2026-12-07); local models have no per-token price.
GROQ_PRICES = {
    "openai/gpt-oss-120b": {"input_per_million": 0.33, "output_per_million": 0.71},
    "openai/gpt-oss-20b": {"input_per_million": 0.17, "output_per_million": 0.36},
}


def _int(value):
    try:
        return int(str(value).strip())
    except ValueError:
        return -1


class InferenceConfigError(RuntimeError):
    """Configuration not allowed; the message is safe to show (no keys, no URLs with credentials)."""


def _private_host(url):
    host = (urlparse(url).hostname or "").casefold()
    if not host:
        return False
    if host in ("localhost",) or host.endswith((".local", ".internal", ".lan", ".localhost")) or "." not in host:
        return True
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return False
    return address.is_private or address.is_loopback


@dataclass(frozen=True)
class InferenceConfig:
    environment: str = "desarrollo"
    provider: str = "groq"
    base_url: str = ""
    generator_model: str = APPROVED_GENERATOR
    synthesis_model: str = "openai/gpt-oss-20b"
    synthesis_mode: str = "auto"
    autocorrection: bool = True
    resolve_labels: bool = True
    prompt_version: str = "7.2"
    glossary_clarification: bool = True
    catalog_values: bool = True
    shape_checks: bool = True
    generator_max_tokens: int = GENERATOR_MAX_TOKENS
    synthesis_max_tokens: int = SYNTHESIS_MAX_TOKENS
    timeout: int = TIMEOUT_SECONDS
    production_authorized: bool = False
    sql_host: str = "localhost"
    memory: bool = True
    memory_tokens: int = 512
    memory_sql: bool = False
    api_key_env: str = field(default="", repr=False)

    @classmethod
    def from_env(cls, environ=None):
        env = os.environ if environ is None else environ
        flag = lambda name, default: env.get(name, default).strip().casefold() not in ("0", "false", "no", "off", "")
        return cls(
            environment=env.get("SIA_ENTORNO", "desarrollo").strip().casefold(),
            provider=env.get("SIA_PROVEEDOR_INFERENCIA", "groq").strip().casefold(),
            base_url=env.get("SIA_INFERENCIA_URL", "").strip(),
            generator_model=env.get("SIA_MODELO_GENERADOR", APPROVED_GENERATOR).strip(),
            synthesis_model=(env.get("SIA_MODELO_SINTESIS") or env.get("GROQ_EXECUTOR_MODEL") or "openai/gpt-oss-20b").strip(),
            synthesis_mode=env.get("SIA_RESPUESTA_NATURAL", "auto").strip().casefold(),
            autocorrection=flag("SQL_AUTOCORRECTION", "1"),
            resolve_labels=flag("SIA_RESOLVER_ETIQUETAS", "1"),
            prompt_version=env.get("SIA_PROMPT_GENERADOR", "7.2").strip(),
            glossary_clarification=flag("SIA_ACLARACION_GLOSARIO", "1"),
            catalog_values=flag("SIA_VALORES_CATALOGO", "1"),
            shape_checks=flag("SIA_FORMA_CONSULTA", "1"),
            production_authorized=env.get("SIA_PRODUCCION_AUTORIZADA", "0").strip() == "1",
            sql_host=env.get("SQLSERVER_HOST", "localhost").strip(),
            memory=flag("SIA_MEMORIA", "1"),
            memory_tokens=_int(env.get("SIA_MEMORIA_TOKENS", "512")),
            memory_sql=flag("SIA_MEMORIA_SQL", "0"),
            api_key_env="SIA_INFERENCIA_API_KEY" if env.get("SIA_INFERENCIA_API_KEY") else "",
        )

    # ---- policy ---------------------------------------------------------------------------
    def validate(self):
        """Fail closed before any model or database is touched. Returns self."""
        if self.environment not in ENVIRONMENTS:
            raise InferenceConfigError(f"SIA_ENTORNO debe ser uno de {ENVIRONMENTS}.")
        if self.provider not in PROVIDERS:
            raise InferenceConfigError(f"SIA_PROVEEDOR_INFERENCIA debe ser uno de {PROVIDERS}.")
        if self.prompt_version not in ("5.4.1", "7.2"):
            raise InferenceConfigError("SIA_PROMPT_GENERADOR debe ser 7.2 o 5.4.1.")
        if not 64 <= self.memory_tokens <= 1024:
            raise InferenceConfigError("SIA_MEMORIA_TOKENS debe estar entre 64 y 1024.")
        if self.synthesis_mode not in SYNTHESIS_MODES:
            raise InferenceConfigError(f"SIA_RESPUESTA_NATURAL debe ser uno de {SYNTHESIS_MODES}.")
        if self.provider != "groq" and not self.base_url:
            raise InferenceConfigError("El proveedor local requiere SIA_INFERENCIA_URL.")
        if self.provider != "groq" and not _private_host(self.base_url):
            raise InferenceConfigError("El servidor de inferencia local debe tener una dirección privada o institucional.")
        if self.environment == "desarrollo":
            if self.sql_host.casefold() not in LOCAL_SQL_HOSTS:
                raise InferenceConfigError("El entorno de desarrollo solo admite la instancia SQL Server local con bases sintéticas.")
        else:
            if self.provider == "groq":
                raise InferenceConfigError("El perfil de producción no admite Groq: utiliza un servidor institucional de modelos de pesos abiertos.")
            if not self.production_authorized:
                raise InferenceConfigError("El perfil de producción no está habilitado: requiere autorización territorial y controles de datos.")
        return self

    @property
    def external_provider(self):
        """True when results would leave the institution (only allowed with synthetic data)."""
        return self.provider == "groq"

    def price(self, model):
        return GROQ_PRICES.get(model) if self.provider == "groq" else None

    def cost(self, model, input_tokens, output_tokens):
        prices = self.price(model)
        if not prices:
            return None
        return round(input_tokens / 1e6 * prices["input_per_million"] + output_tokens / 1e6 * prices["output_per_million"], 6)

    def public_summary(self):
        """What the UI and the technical section may show: no keys, no URL."""
        data = asdict(self)
        data.pop("api_key_env")
        data.pop("base_url")
        data["base_url_configured"] = bool(self.base_url)
        return data

    # ---- model factory --------------------------------------------------------------------
    def build_chat_model(self, role):
        """LangChain chat model for `generator` or `synthesis` (temperature 0)."""
        model = self.generator_model if role == "generator" else self.synthesis_model
        max_tokens = self.generator_max_tokens if role == "generator" else self.synthesis_max_tokens
        if self.provider == "groq":
            from src.services.agent_services import build_llm
            llm = build_llm("groq", model)               # temperature 0, timeout 30, retries 1
            llm.max_tokens = max_tokens
            return llm
        if self.provider == "openai_compatible":
            try:
                from langchain_openai import ChatOpenAI
            except ImportError:
                raise InferenceConfigError("El proveedor openai_compatible requiere instalar langchain-openai.") from None
            return ChatOpenAI(model=model, base_url=self.base_url, temperature=0, timeout=self.timeout, max_retries=1,
                              max_tokens=max_tokens, api_key=os.getenv(self.api_key_env) if self.api_key_env else "no-key")
        try:
            from langchain_ollama import ChatOllama
        except ImportError:
            raise InferenceConfigError("El proveedor ollama requiere instalar langchain-ollama.") from None
        return ChatOllama(model=model, base_url=self.base_url, temperature=0, num_predict=max_tokens)

    def build_generator(self):
        """The existing SQLQueryGeneratorAgent (prompt 5.4.1, forced entregar_sql tool) on the
        configured chat model; equivalent to SQLQueryGeneratorAgent(provider, model) without
        tying the class to one provider."""
        from src.agent_generator_langchain import SQLQueryGeneratorAgent, delivery_tool
        generator = SQLQueryGeneratorAgent.__new__(SQLQueryGeneratorAgent)
        generator.provider, generator.model_name = self.provider, self.generator_model
        generator.prompt_version = self.prompt_version
        generator.catalog_values = self.catalog_values
        generator.llm = self.build_chat_model("generator").bind_tools([delivery_tool(self.prompt_version)],
                                                                      tool_choice="entregar_sql")
        return generator
