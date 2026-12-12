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
  no_autorizado      (7.3) the query is valid but the user context does not authorize it (entity,
                     column, detail level or a territorial unit outside the scope); not executed
  contexto_invalido  (7.3) the authorization context is absent, altered, expired or unusable;
                     nothing was generated or executed
Only `exito` carries a table, sources and SQL.

7.3 (Paso 7.3.1): `authorization` describes the verified context and the applied policy
(estado, nivel, ambito, matriz, entidades, modo, datos_personales, datos_sensibles,
vacio_en_ambito, codigo). `sql` stays the validated model query; what ran is that query with
every table replaced by its protected source (technical.authorization).

6.1 (Paso 7.1): the table carries presentation aids (catalog descriptions for identifiers and
readable labels for codes) next to the unaltered rows; src/result_presentation.display_table
turns them into display rows for any interface. Component `presentacion` times the lookups.
"""
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
import uuid

CONTRACT_VERSION = "7.3"


def _plain(text):
    import re
    return re.sub(r"[\W_]+", " ", (text or "").casefold()).strip()
STATUSES = ("exito", "aclaracion", "abstencion", "error_controlado", "bloqueo_seguridad", "no_autorizado",
            "contexto_invalido")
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
    # 7.3 (Paso 7.3.1): verified authorization context and applied policy (never other scopes)
    authorization: dict | None = None
    # 8.1 (Paso 8.1): contextual resolution and the memory proposal for Node (never sent to the browser)
    resolved_question: str | None = None
    interaction: str | None = None
    memory: dict | None = None
    # 8.2 (Paso 8.2): deterministic visualization spec referencing table.display (src/visualization.py)
    visualization: dict | None = None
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

    def public_dict(self, environment="desarrollo"):
        """Payload for the Node.js backend (Paso 7.3.1). Technical details and the SQL only in
        desarrollo; elsewhere technical keeps the stable code. Usage, provider calls and prompt
        versions are never sent."""
        table = None
        if self.table is not None:
            # Presentation resolved here (Paso 7.3.1, for React): readable headers, catalog descriptions and
            # code labels already applied by result_presentation.display_table; raw rows stay alongside.
            from src.result_presentation import display_table, is_single_value, rows_caption
            table = dict(asdict(self.table), display=display_table(self.table), single_value=is_single_value(self.table),
                         caption=rows_caption(self.table))
        data = {"contract_version": self.contract_version, "request_id": self.request_id, "created_at": self.created_at,
                "status": self.status, "message": self.message,
                "table": table, "notes": list(self.notes),
                "sources": list(self.sources), "databases": list(self.databases),
                "autocorrection": ({"attempted": self.autocorrection.attempted, "recovered": self.autocorrection.recovered}
                                   if self.autocorrection else None),
                "answer_mode": self.answer_mode, "authorization": self.authorization, "total_seconds": self.total_seconds}
        # Paso 8.1: the interpreted question is shown only when the memory was used and the resolved question
        # differs from what the user wrote (the declared interaction type is not reliable enough to decide it)
        if ((self.technical.get("memoria") or {}).get("usada") and self.resolved_question
                and _plain(self.resolved_question) != _plain(self.question)):
            data["consulta_interpretada"] = self.resolved_question
        if self.memory is not None:
            data["memoria"] = self.memory          # Node keeps it; it is not a public field
        if self.visualization is not None and table is not None:
            data["visualization"] = self.visualization
        if environment == "desarrollo":
            data["sql"] = self.sql
            data["technical"] = {k: self.technical.get(k) for k in ("code", "final_status", "first_code", "shape",
                                                                     "authorization", "memoria", "visualizacion")
                                 if k in self.technical}
        else:
            data["technical"] = {"code": self.technical.get("code")}
        return data

    def to_dict(self):
        data = asdict(self)
        data["totals"] = self.totals()
        return data
