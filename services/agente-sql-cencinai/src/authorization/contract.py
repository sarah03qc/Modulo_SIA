"""Authorization context received from the Node.js backend (Paso 7.3.1).

Node is the only authority on identity, roles, capabilities and territorial anchor: it copies
`req.acceso` (CrearContextoUsuario) into a short-lived context signed with Ed25519 and bound to one
question and one request. This module verifies that context and never recomputes capabilities
from roles. Anything that does not verify fails closed with a stable code.

Token: compact JWS, header {"alg": "EdDSA", "typ": "sia-agente-ctx+jws", "kid"}; payload
"sia-agente-autorizacion/1" (see apps/api/src/modules/asistente/contexto-asistente.js).

Paso 8.1: the payload may carry an optional claim "conversacion" {id, version, memoria_sha256} that binds
the request to one conversation of the Node memory store and to the exact memory text sent with it
(memoria_sha256 is null when no memory is sent). It is context, never a permission.

The Node catalog of capabilities, the grant per role and the synthetic development identities
come from knowledge/authorization/node_contract.json, exported by
`node scripts/asistente-exportar-contrato.js`; it is a generated copy, not a second role system.
"""
import base64
import hashlib
import json
import os
import re
import threading
import time
from dataclasses import dataclass, field

from src.project_paths import PROJECT_ROOT

CONTRACT = "sia-agente-autorizacion/1"
ISSUER, AUDIENCE, TOKEN_TYPE = "sia-api", "sia-agente-sql", "sia-agente-ctx+jws"
MAX_LIFETIME_SECONDS = 60
CLOCK_SKEW_SECONDS = 5
ASSISTANT_CAPABILITY = "assistant.query"
LEVELS = ("ESTABLECIMIENTO", "OFICINA_LOCAL", "REGION", "NACIONAL")
SYNTHETIC_SOURCE = "SYNTHETIC_DEVELOPMENT"
NODE_CONTRACT_PATH = PROJECT_ROOT / "knowledge" / "authorization" / "node_contract.json"
MAX_TOKEN_CHARS = 8192
MAX_ESTABLISHMENTS = 500
_REQUEST_ID = re.compile(r"^[A-Za-z0-9-]{8,64}$")
_PAYLOAD_KEYS = {"contrato", "iss", "aud", "iat", "exp", "jti", "entorno", "pregunta_sha256", "principal",
                 "acceso", "datos", "politica"}
_CONVERSATION_KEYS = {"id", "version", "memoria_sha256"}
_CONVERSATION_ID = re.compile(r"^[A-Za-z0-9-]{8,64}$")
_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_ACCESS_KEYS = {"nivel", "regionId", "oficinaLocalId", "establecimientoIds", "ambitoConfirmado", "roles", "capacidades"}

# Codes are stable; user messages never name capabilities, entities or scopes of others.
CONTEXT_CODES = ("AUTH_CONTEXT_MISSING", "AUTH_CONTEXT_MALFORMED", "AUTH_SIGNATURE_INVALID", "AUTH_CONTEXT_EXPIRED",
                 "AUTH_CONTEXT_REPLAYED", "AUTH_CONTEXT_MISMATCH", "AUTH_CONTRACT_UNKNOWN", "AUTH_SCOPE_UNCONFIRMED",
                 "AUTH_SCOPE_INVALID", "AUTH_CAPABILITY_UNKNOWN", "AUTH_CAPABILITY_MISSING", "AUTH_POLICY_MISMATCH",
                 "AUTH_DEVELOPMENT_DISABLED", "AUTH_MEMORY_MISMATCH")


class AuthorizationContextError(ValueError):
    """The authorization context is absent, altered, expired or not usable. Fail closed."""

    def __init__(self, code, detail=""):
        super().__init__(detail or code)
        self.code = code if code in CONTEXT_CODES else "AUTH_CONTEXT_MALFORMED"


def sha256_text(text):
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()


# ---- Node contract (generated copy) -----------------------------------------------------------
_NODE_CACHE = {}


def load_node_contract(path=None):
    path = path or NODE_CONTRACT_PATH
    key = str(path)
    if key not in _NODE_CACHE:
        data = json.loads(open(path, encoding="utf-8").read())
        capabilities = data["catalogo_capacidades"]["capacidades"]
        expected = "sha256:" + sha256_text("\n".join(sorted(capabilities)))
        if data.get("contrato_autorizacion") != CONTRACT or data["catalogo_capacidades"]["huella"] != expected:
            raise AuthorizationContextError("AUTH_POLICY_MISMATCH", "El contrato exportado por Node no es coherente.")
        _NODE_CACHE[key] = data
    return _NODE_CACHE[key]


# ---- context -----------------------------------------------------------------------------------
@dataclass(frozen=True)
class AuthorizationContext:
    level: str
    region_id: int | None
    office_id: int | None
    establishment_ids: tuple
    capabilities: frozenset
    roles: tuple
    period_id: int
    request_id: str
    question_sha256: str
    principal_ref: str
    identity_source: str
    issued_at: int
    expires_at: int
    environment: str
    origin: str = "firmado"                 # firmado | desarrollo
    capability_catalog: str = ""
    scope_confirmed: bool = True
    extra: dict = field(default_factory=dict, compare=False)

    def allows(self, capability):
        return capability in self.capabilities

    def bound_to(self, question):
        return self.question_sha256 == sha256_text(question)

    def scope_key(self):
        """Profile cache key: everything that changes which rows and columns are readable."""
        return (self.level, self.region_id, self.office_id, self.establishment_ids, self.period_id,
                tuple(sorted(self.capabilities)))

    def scope_sha256(self):
        return sha256_text(json.dumps([self.level, self.region_id, self.office_id, list(self.establishment_ids),
                                       self.period_id], separators=(",", ":")))[:16]

    def scope_label(self):
        if self.level == "NACIONAL":
            return "Nacional"
        if self.level == "REGION":
            return f"Región {self.region_id}"
        if self.level == "OFICINA_LOCAL":
            return f"Oficina Local {self.office_id} (Región {self.region_id})"
        ids = ", ".join(str(i) for i in self.establishment_ids)
        return f"Establecimiento{'s' if len(self.establishment_ids) > 1 else ''} {ids}"

    def public(self):
        """Block for the response: level and own scope only."""
        return {"nivel": self.level, "ambito": self.scope_label(), "ambito_sha256": self.scope_sha256(),
                "origen": self.origin}


def _positive_int(value):
    return type(value) is int and 0 < value < 10 ** 12


def _validated_access(access, node):
    """Same anchor rules as NormalizarConcesion / DerivarAncla in user-context.js. Returns the
    normalized pieces or raises. Capabilities are checked against the Node catalog and the grant
    of the level; they are never recomputed from roles."""
    if not isinstance(access, dict) or set(access) != _ACCESS_KEYS:
        raise AuthorizationContextError("AUTH_CONTEXT_MALFORMED")
    capabilities = access["capacidades"]
    if (not isinstance(capabilities, list) or not all(isinstance(c, str) for c in capabilities)
            or len(set(capabilities)) != len(capabilities)):
        raise AuthorizationContextError("AUTH_CONTEXT_MALFORMED")
    known = set(node["catalogo_capacidades"]["capacidades"])
    if any(c not in known for c in capabilities):
        raise AuthorizationContextError("AUTH_CAPABILITY_UNKNOWN")
    if ASSISTANT_CAPABILITY not in capabilities:
        raise AuthorizationContextError("AUTH_CAPABILITY_MISSING")
    level = access["nivel"]
    if access["ambitoConfirmado"] is not True or level not in LEVELS:
        raise AuthorizationContextError("AUTH_SCOPE_UNCONFIRMED")
    region, office, establishments = access["regionId"], access["oficinaLocalId"], access["establecimientoIds"]
    if level == "ESTABLECIMIENTO":
        ok = (region is None and office is None and isinstance(establishments, list) and 0 < len(establishments) <= MAX_ESTABLISHMENTS
              and all(_positive_int(e) for e in establishments) and len(set(establishments)) == len(establishments))
    elif level == "OFICINA_LOCAL":
        ok = _positive_int(region) and _positive_int(office) and establishments is None
    elif level == "REGION":
        ok = _positive_int(region) and office is None and establishments is None
    else:
        ok = region is None and office is None and establishments is None
    if not ok:
        raise AuthorizationContextError("AUTH_SCOPE_INVALID")
    if access["roles"] != [level]:
        raise AuthorizationContextError("AUTH_SCOPE_INVALID")
    granted = set(node["roles_capacidades"].get(level, ()))
    if not set(capabilities) <= granted:
        raise AuthorizationContextError("AUTH_POLICY_MISMATCH")
    return level, region, office, tuple(establishments or ()), frozenset(capabilities), (level,)


def _b64decode(part):
    if not isinstance(part, str) or not re.fullmatch(r"[A-Za-z0-9_-]+", part):
        raise AuthorizationContextError("AUTH_CONTEXT_MALFORMED")
    return base64.urlsafe_b64decode(part + "=" * (-len(part) % 4))


def key_id(public_key):
    from cryptography.hazmat.primitives import serialization
    der = public_key.public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    return hashlib.sha256(der).hexdigest()[:16]


def load_public_key(path):
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    key = serialization.load_pem_public_key(open(path, "rb").read())
    if not isinstance(key, Ed25519PublicKey):
        raise ValueError("La clave pública del contexto debe ser Ed25519.")
    return key


class ReplayCache:
    """Request ids already accepted, kept until their context expires. In memory: one service
    process. A multi-instance deployment needs a shared store (documented limitation)."""

    def __init__(self, clock=time.time):
        self._seen, self._lock, self._clock = {}, threading.Lock(), clock

    def claim(self, request_id, expires_at):
        with self._lock:
            now = self._clock()
            for key in [k for k, exp in self._seen.items() if exp < now - CLOCK_SKEW_SECONDS]:
                del self._seen[key]
            if request_id in self._seen:
                return False
            self._seen[request_id] = expires_at
            return True


def verify_token(token, *, public_key, question, request_id, environment, replay, now=None, node=None):
    """Verify a signed context for one question. Returns AuthorizationContext or raises
    AuthorizationContextError. Signature first; nothing in an unsigned payload is trusted."""
    from cryptography.exceptions import InvalidSignature
    if not token:
        raise AuthorizationContextError("AUTH_CONTEXT_MISSING")
    if not isinstance(token, str) or len(token) > MAX_TOKEN_CHARS or token.count(".") != 2:
        raise AuthorizationContextError("AUTH_CONTEXT_MALFORMED")
    node = node or load_node_contract()
    head_b64, body_b64, sig_b64 = token.split(".")
    try:
        header = json.loads(_b64decode(head_b64))
        signature = _b64decode(sig_b64)
    except (ValueError, UnicodeDecodeError):
        raise AuthorizationContextError("AUTH_CONTEXT_MALFORMED") from None
    if header != {"alg": "EdDSA", "typ": TOKEN_TYPE, "kid": key_id(public_key)}:
        raise AuthorizationContextError("AUTH_SIGNATURE_INVALID")
    try:
        public_key.verify(signature, f"{head_b64}.{body_b64}".encode("ascii"))
    except InvalidSignature:
        raise AuthorizationContextError("AUTH_SIGNATURE_INVALID") from None
    try:
        payload = json.loads(_b64decode(body_b64))
    except (ValueError, UnicodeDecodeError):
        raise AuthorizationContextError("AUTH_CONTEXT_MALFORMED") from None
    if not isinstance(payload, dict) or set(payload) not in (_PAYLOAD_KEYS, _PAYLOAD_KEYS | {"conversacion"}):
        raise AuthorizationContextError("AUTH_CONTEXT_MALFORMED")
    conversation = payload.get("conversacion")
    if conversation is not None and (
            not isinstance(conversation, dict) or set(conversation) != _CONVERSATION_KEYS
            or not isinstance(conversation["id"], str) or not _CONVERSATION_ID.fullmatch(conversation["id"])
            or type(conversation["version"]) is not int or not 0 <= conversation["version"] < 10 ** 9
            or not (conversation["memoria_sha256"] is None
                    or (isinstance(conversation["memoria_sha256"], str) and _SHA256.fullmatch(conversation["memoria_sha256"])))):
        raise AuthorizationContextError("AUTH_CONTEXT_MALFORMED")
    if payload["contrato"] != CONTRACT:
        raise AuthorizationContextError("AUTH_CONTRACT_UNKNOWN")
    if payload["iss"] != ISSUER or payload["aud"] != AUDIENCE:
        raise AuthorizationContextError("AUTH_CONTEXT_MISMATCH")
    now = int(time.time() if now is None else now)
    iat, exp = payload["iat"], payload["exp"]
    if type(iat) is not int or type(exp) is not int or not 0 < exp - iat <= MAX_LIFETIME_SECONDS:
        raise AuthorizationContextError("AUTH_CONTEXT_MALFORMED")
    if iat > now + CLOCK_SKEW_SECONDS or exp <= now:
        raise AuthorizationContextError("AUTH_CONTEXT_EXPIRED")
    if payload["entorno"] != environment:
        raise AuthorizationContextError("AUTH_CONTEXT_MISMATCH")
    jti = payload["jti"]
    if not isinstance(jti, str) or not _REQUEST_ID.fullmatch(jti) or jti != request_id:
        raise AuthorizationContextError("AUTH_CONTEXT_MISMATCH")
    if payload["pregunta_sha256"] != sha256_text(question):
        raise AuthorizationContextError("AUTH_CONTEXT_MISMATCH")
    principal, data, policy = payload["principal"], payload["datos"], payload["politica"]
    if (not isinstance(principal, dict) or set(principal) != {"ref", "fuente"} or not isinstance(principal["ref"], str)
            or not isinstance(data, dict) or set(data) != {"periodoSidinacc"} or not _positive_int(data["periodoSidinacc"])
            or not isinstance(policy, dict) or set(policy) != {"catalogoCapacidades"}):
        raise AuthorizationContextError("AUTH_CONTEXT_MALFORMED")
    if policy["catalogoCapacidades"] != node["catalogo_capacidades"]["huella"]:
        raise AuthorizationContextError("AUTH_POLICY_MISMATCH")
    # A synthetic identity is a development artifact: never accepted outside desarrollo.
    if principal["fuente"] == SYNTHETIC_SOURCE and environment != "desarrollo":
        raise AuthorizationContextError("AUTH_CONTEXT_MISMATCH")
    level, region, office, establishments, capabilities, roles = _validated_access(payload["acceso"], node)
    if not replay.claim(jti, exp):
        raise AuthorizationContextError("AUTH_CONTEXT_REPLAYED")
    return AuthorizationContext(level=level, region_id=region, office_id=office, establishment_ids=establishments,
                                capabilities=capabilities, roles=roles, period_id=data["periodoSidinacc"],
                                request_id=jti, question_sha256=payload["pregunta_sha256"], principal_ref=principal["ref"],
                                identity_source=principal["fuente"], issued_at=iat, expires_at=exp, environment=environment,
                                origin="firmado", capability_catalog=policy["catalogoCapacidades"],
                                extra={"conversacion": dict(conversation)} if conversation else {})


# ---- development (synthetic identities, no signature) ------------------------------------------
def development_enabled(environ=None):
    """The unsigned development context needs BOTH SIA_ENTORNO=desarrollo and the explicit flag
    SIA_AUTORIZACION_DESARROLLO=1; the produccion profile can never enable it."""
    env = os.environ if environ is None else environ
    return (env.get("SIA_ENTORNO", "desarrollo").strip().casefold() == "desarrollo"
            and env.get("SIA_AUTORIZACION_DESARROLLO", "0").strip() == "1")


def development_identities(node=None):
    node = node or load_node_contract()
    return list(node["identidades_desarrollo"])


def development_context(principal_id, question, *, period_id, environ=None, node=None, request_id=None, now=None):
    """Context of a synthetic Node identity for the local Streamlit tool and tests. Built from the
    access exported by Node (no recomputation), validated with the same rules, bound to the
    question. Refused unless development_enabled()."""
    if not development_enabled(environ):
        raise AuthorizationContextError("AUTH_DEVELOPMENT_DISABLED")
    node = node or load_node_contract()
    identity = node["identidades_desarrollo"].get(principal_id)
    if identity is None or identity["fuente"] != SYNTHETIC_SOURCE:
        raise AuthorizationContextError("AUTH_CONTEXT_MISSING")
    if not _positive_int(period_id):
        raise AuthorizationContextError("AUTH_CONTEXT_MALFORMED")
    level, region, office, establishments, capabilities, roles = _validated_access(identity["acceso"], node)
    now = int(time.time() if now is None else now)
    return AuthorizationContext(level=level, region_id=region, office_id=office, establishment_ids=establishments,
                                capabilities=capabilities, roles=roles, period_id=period_id,
                                request_id=request_id or os.urandom(8).hex(), question_sha256=sha256_text(question),
                                principal_ref="dev:" + principal_id, identity_source=SYNTHETIC_SOURCE, issued_at=now,
                                expires_at=now + MAX_LIFETIME_SECONDS, environment="desarrollo", origin="desarrollo",
                                capability_catalog=node["catalogo_capacidades"]["huella"])
