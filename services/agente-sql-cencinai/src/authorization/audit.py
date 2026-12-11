"""Minimal request audit of the SQL assistant (Paso 7.3.1, RNF-003 partial).

One JSON line per request: who (pseudonymous reference from Node), when, which capability and
scope, authorization and execution outcome, duration and row count. Never the question text,
names or identifiers that were asked for, rows, SQL, the authorization context, keys or provider
error bodies. The question is kept only as a fingerprint: HMAC-SHA256 with SIA_AUDITORIA_CLAVE
when configured (recommended: a short question cannot then be guessed by hashing candidates),
otherwise a plain SHA-256 prefix (development).

Node writes the matching event with the real internal principal id (asistente.consulta); the
institutional audit store required by RNF-003 is not decided yet and is not created here.

Environment:
  SIA_AUDITORIA_ARCHIVO  JSON lines file (outside the repository); default: standard error
  SIA_AUDITORIA_CLAVE    secret for the question fingerprint
"""
import hashlib
import hmac
import json
import logging
import os
import threading
from datetime import datetime, timezone

FIELDS = ("event", "time", "request_id", "principal_ref", "identity_source", "origin", "capability", "level",
          "scope_sha256", "authorization", "status", "code", "entities", "matrix", "seconds", "row_count",
          "question_fingerprint", "conversation_ref", "memory_version", "interaction", "memory_tokens",
          "memory_pending", "memory_action")          # Paso 8.1: metadata only, never the memory content


class AuditLog:
    def __init__(self, path=None, key=None, stream=None):
        self.key = key.encode("utf-8") if key else None
        self._lock = threading.Lock()
        self.logger = logging.getLogger(f"sia.agente.auditoria.{id(self)}")
        self.logger.propagate = False
        self.logger.setLevel(logging.INFO)
        handler = logging.FileHandler(path, encoding="utf-8") if path else logging.StreamHandler(stream)
        handler.setFormatter(logging.Formatter("%(message)s"))
        self.logger.addHandler(handler)
        self.records = []                       # last events in memory (tests and diagnostics)

    @classmethod
    def from_env(cls, environ=None):
        env = os.environ if environ is None else environ
        return cls(path=env.get("SIA_AUDITORIA_ARCHIVO") or None, key=env.get("SIA_AUDITORIA_CLAVE") or None)

    def fingerprint(self, question):
        data = (question or "").encode("utf-8")
        if self.key:
            return "hmac-sha256:" + hmac.new(self.key, data, hashlib.sha256).hexdigest()[:32]
        return "sha256:" + hashlib.sha256(data).hexdigest()[:32]

    def record(self, **fields):
        event = {k: fields.get(k) for k in FIELDS}
        event["event"] = event["event"] or "asistente.consulta"
        event["time"] = datetime.now(timezone.utc).isoformat(timespec="milliseconds")
        with self._lock:
            self.records = (self.records + [event])[-200:]
            self.logger.info(json.dumps(event, ensure_ascii=False, separators=(",", ":")))
        return event


class NullAudit(AuditLog):
    """Audit that only keeps the in-memory events (tests)."""

    def __init__(self):
        self.key, self._lock, self.records = None, threading.Lock(), []
        self.logger = logging.getLogger("sia.agente.auditoria.null")
        self.logger.propagate = False
        self.logger.disabled = True
