"""Response contract of the multibase chatbot (Paso 6), independent of the user interface.

A ChatResponse has two parts:
  * user-visible: status, message, table (when there is one), sources, authorized SQL and a
    short autocorrection notice;
  * technical (`technical`): stable diagnostic codes, latency and token usage per component,
    model and prompt versions. Never server messages, credentials, model reasoning or
    rejected SQL.

Statuses:
  exito              the authorized SQL ran; the answer is grounded in its result
  aclaracion         the question needs to be made precise before querying
  abstencion         the question cannot be answered with the authorized data
  error_controlado   something failed (provider, database, unbuildable query); nothing is
                     presented as a result
  bloqueo_seguridad  the generated query violated a security policy and was not executed
Only `exito` carries a table, sources and SQL.

6.1 (Paso 7.1): the table carries presentation aids (catalog descriptions for identifiers and
readable labels for codes) next to the unaltered rows; src/result_presentation.display_table
turns them into display rows for any interface. Component `presentacion` times the lookups.
"""
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
import uuid

CONTRACT_VERSION = "6.3"
STATUSES = ("exito", "aclaracion", "abstencion", "error_controlado", "bloqueo_seguridad")
COMPONENTS = ("validacion_pregunta", "contexto", "generacion", "correccion", "ejecucion", "presentacion", "respuesta")


@dataclass
class TableResult:
    columns: list
    rows: list
    row_count: int
    truncated: bool
    max_rows: int
    # Paso 7.1, presentation only (rows above stay exactly as executed):
    labels: dict = field(default_factory=dict)        # column -> {header, catalog, values{key: description}, keep_identifier}
    value_labels: dict = field(default_factory=dict)  # column -> {code: readable label}


@dataclass
class Autocorrection:
    enabled: bool
    attempted: bool = False
    recovered: bool = False
    first_code: str | None = None          # code of the rejected first attempt (technical)
    final_status: str = ""


@dataclass
class ComponentUsage:
    seconds: float = 0.0
    llm_calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    model: str | None = None
    cost_usd: float | None = None


@dataclass
class ChatResponse:
    status: str
    message: str
    question: str = ""
    table: TableResult | None = None
    sources: list = field(default_factory=list)       # qualified tables read by the authorized SQL
    databases: list = field(default_factory=list)
    sql: str | None = None                            # final authorized and executed SQL only
    autocorrection: Autocorrection | None = None
    answer_mode: str | None = None                    # determinista | llm | llm_descartado
    # 6.2 (Paso 7.2): interpretation declared by the generator and its deterministic checks
    # ({declared, checks, contradicted, usable, verified}); a claim of the model, not a fact.
    interpretation: dict | None = None
    # 6.3 (Paso 7.2.1): visible notes kept apart from the verified result:
    # [{"kind": "interpretacion" | "supuesto" | "advertencia", "text"}]
    notes: list = field(default_factory=list)
    technical: dict = field(default_factory=dict)
    usage: dict = field(default_factory=dict)         # component -> ComponentUsage
    total_seconds: float = 0.0
    request_id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat(timespec="seconds"))
    contract_version: str = CONTRACT_VERSION

    def __post_init__(self):
        if self.status not in STATUSES:
            raise ValueError(f"unknown status {self.status}")
        if self.status != "exito" and (self.table is not None or self.sql or self.sources or self.interpretation):
            raise ValueError("only a successful response carries a table, sources or SQL")

    @property
    def ok(self):
        return self.status == "exito"

    def totals(self):
        calls = sum(u.llm_calls for u in self.usage.values())
        tokens_in = sum(u.input_tokens for u in self.usage.values())
        tokens_out = sum(u.output_tokens for u in self.usage.values())
        costs = [u.cost_usd for u in self.usage.values() if u.cost_usd is not None]
        return {"llm_calls": calls, "input_tokens": tokens_in, "output_tokens": tokens_out,
                "cost_usd": round(sum(costs), 6) if costs else None}

    def user_view(self):
        """Only what a user sees."""
        view = {"status": self.status, "message": self.message}
        if self.table is not None:
            view["table"] = asdict(self.table)
        return view

    def to_dict(self):
        data = asdict(self)
        data["totals"] = self.totals()
        return data
