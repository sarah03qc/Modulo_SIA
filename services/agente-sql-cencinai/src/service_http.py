"""Internal HTTP service of the SQL assistant (Paso 7.3.1): Node.js -> Python.

  POST /v1/consultas
    Authorization: SIA-Contexto <signed context>      (Ed25519, from apps/api, 60 s, one question)
    X-Solicitud-Id: <request id>                      (equals the context jti and the body)
    Content-Type: application/json
    {"pregunta": "...", "solicitud_id": "...", "memoria": "<JSON text>"}   (memoria optional, Paso 8.1)
  -> 200 {"contrato": "sia-agente-respuesta/1", "respuesta": ChatResponse.public_dict()}
  -> 401 same shape with status contexto_invalido (absent, altered, expired, replayed context)
  -> 400 / 413 / 415 {"error": code} for malformed requests; 500 {"error": "ERROR_INTERNO"}
  GET /v1/salud -> 200 {"estado": "ok", ...}  (no configuration details)

Paso 8.1: "memoria" is the conversation memory selected by Node (src/conversation_memory.py). It is
accepted only if the signed context carries conversacion.memoria_sha256 equal to its SHA-256; a
context that announces memory that did not arrive, or memory without that binding, is rejected
(AUTH_MEMORY_MISMATCH). Well-bound but malformed memory is discarded and the turn proceeds without it.

Listens only on the loopback interface: the browser never reaches this service; Node is the only
client. Standard library only (http.server); one question at a time (the pipeline lock).

Environment (besides the pipeline's own, see src/inference.py):
  SIA_AGENTE_HOST                   127.0.0.1 (default) or localhost; other hosts are refused
  SIA_AGENTE_PUERTO                 default 8765
  SIA_AGENTE_CLAVE_PUBLICA_ARCHIVO  Ed25519 public key (PEM) matching ASSISTANT_SIGNING_KEY_FILE of apps/api
  SIA_AUDITORIA_ARCHIVO / SIA_AUDITORIA_CLAVE   see src/authorization/audit.py

Usage: python -m src.service_http
"""
import json
import os
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from src.authorization.contract import AuthorizationContextError, ReplayCache, sha256_text, verify_token
from src.conversation_memory import MemoryRejected, parse as parse_memory
from src.chat_contract import ChatResponse

RESPONSE_CONTRACT = "sia-agente-respuesta/1"
MAX_BODY_BYTES = 32768
LOOPBACK = {"127.0.0.1", "localhost", "::1"}
CONTEXT_MESSAGE = ("No se pudo verificar la autorización de esta consulta. Vuelve a intentarlo desde SIA; "
                   "no se ejecutó ninguna consulta.")


class AgentService:
    """Request handling without sockets (testable): verify the context, run the pipeline."""

    def __init__(self, pipeline, public_key, environment, replay=None, audit=None, clock=time.time):
        self.pipeline, self.public_key, self.environment = pipeline, public_key, environment
        self.replay = replay or ReplayCache(clock)
        self.audit = audit or getattr(pipeline, "audit", None)
        self.clock = clock

    def health(self):
        return 200, {"estado": "ok", "contrato": RESPONSE_CONTRACT}

    def _context_invalid(self, code, question, request_id):
        response = ChatResponse("contexto_invalido", CONTEXT_MESSAGE, technical={"code": code},
                                authorization={"estado": "contexto_invalido", "codigo": code})
        if self.audit is not None:
            self.audit.record(event="asistente.contexto", request_id=request_id, capability="assistant.query",
                              authorization="contexto_invalido", status=response.status, code=code,
                              question_fingerprint=self.audit.fingerprint(question))
        return 401, {"contrato": RESPONSE_CONTRACT, "respuesta": response.public_dict(self.environment)}

    def consult(self, headers, body):
        headers = {k.casefold(): v for k, v in headers.items()}
        if (headers.get("content-type") or "").split(";")[0].strip().casefold() != "application/json":
            return 415, {"error": "TIPO_NO_ADMITIDO"}
        if len(body) > MAX_BODY_BYTES:
            return 413, {"error": "SOLICITUD_DEMASIADO_GRANDE"}
        try:
            data = json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            return 400, {"error": "SOLICITUD_INVALIDA"}
        if (not isinstance(data, dict) or set(data) not in ({"pregunta", "solicitud_id"}, {"pregunta", "solicitud_id", "memoria"})
                or not isinstance(data["pregunta"], str) or not isinstance(data["solicitud_id"], str)
                or not isinstance(data.get("memoria", ""), str)):
            return 400, {"error": "SOLICITUD_INVALIDA"}
        question, request_id = data["pregunta"], data["solicitud_id"]
        if headers.get("x-solicitud-id") != request_id:
            return 400, {"error": "SOLICITUD_INVALIDA"}
        authorization = headers.get("authorization") or ""
        scheme, _, token = authorization.partition(" ")
        if scheme != "SIA-Contexto" or not token:
            return self._context_invalid("AUTH_CONTEXT_MISSING", question, request_id)
        try:
            context = verify_token(token.strip(), public_key=self.public_key, question=question, request_id=request_id,
                                   environment=self.environment, replay=self.replay, now=self.clock())
        except AuthorizationContextError as exc:
            return self._context_invalid(exc.code, question, request_id)
        memory_text = data.get("memoria")
        conversation = context.extra.get("conversacion")
        announced = conversation.get("memoria_sha256") if conversation else None
        if (memory_text is None) != (announced is None) or (
                memory_text is not None and sha256_text(memory_text) != announced):
            return self._context_invalid("AUTH_MEMORY_MISMATCH", question, request_id)
        memory, discarded = None, False
        if memory_text is not None:
            try:
                memory = parse_memory(memory_text)
            except MemoryRejected:
                discarded = True                   # bound but malformed: never used, the turn is independent
        response = self.pipeline.run(question, context) if memory is None else self.pipeline.run(question, context, memory)
        if discarded:
            response.technical.setdefault("memoria", {})["descartada"] = "MEMORY_INVALID"
            if response.memory is not None:
                response.memory["motivo_memoria"] = "MEMORY_INVALID"
        return 200, {"contrato": RESPONSE_CONTRACT, "respuesta": response.public_dict(self.environment)}


def make_handler(service):
    class Handler(BaseHTTPRequestHandler):
        server_version = "sia-agente"
        sys_version = ""

        def _send(self, status, payload):
            data = json.dumps(payload, ensure_ascii=False, default=str).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):  # noqa: N802
            if self.path == "/v1/salud":
                self._send(*service.health())
            else:
                self._send(404, {"error": "NO_ENCONTRADO"})

        def do_POST(self):  # noqa: N802
            if self.path != "/v1/consultas":
                self._send(404, {"error": "NO_ENCONTRADO"})
                return
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                length = -1
            if length < 0 or length > MAX_BODY_BYTES:
                self._send(413, {"error": "SOLICITUD_DEMASIADO_GRANDE"})
                return
            body = self.rfile.read(length)
            try:
                self._send(*service.consult(dict(self.headers.items()), body))
            except Exception:                      # never internals in the answer
                self._send(500, {"error": "ERROR_INTERNO"})

        def log_message(self, *args):              # no request lines (paths, ids) in the console
            return

    return Handler


def serve(environ=None):
    env = os.environ if environ is None else environ
    host = env.get("SIA_AGENTE_HOST", "127.0.0.1").strip()
    if host not in LOOPBACK:
        raise SystemExit("SIA_AGENTE_HOST debe ser 127.0.0.1 o localhost: el servicio solo atiende a Node en la misma máquina.")
    port = int(env.get("SIA_AGENTE_PUERTO", "8765"))
    key_path = env.get("SIA_AGENTE_CLAVE_PUBLICA_ARCHIVO", "").strip()
    if not key_path:
        raise SystemExit("Falta SIA_AGENTE_CLAVE_PUBLICA_ARCHIVO (clave pública Ed25519 del contexto de Node).")
    from src.authorization.contract import load_public_key
    from src.inference import InferenceConfig
    from src.multibase_pipeline import MultibasePipeline
    config = InferenceConfig.from_env(env).validate()
    pipeline = MultibasePipeline.from_config(config)
    service = AgentService(pipeline, load_public_key(key_path), config.environment)
    server = ThreadingHTTPServer((host, port), make_handler(service))
    print(f"Servicio del agente SQL en http://{host}:{port} (entorno {config.environment})", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    from dotenv import load_dotenv
    from src.project_paths import PROJECT_ROOT
    load_dotenv(PROJECT_ROOT / ".env", override=False)
    serve()
