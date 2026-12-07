"""Configurable provider quota profiles (Paso 5.3.2).

Used by the benchmark evaluator (request ceiling and pacing) and, through its existing
environment variable, by the explorer's local TPM pacing. The explorer code is unchanged.

Profiles (Groq, openai/gpt-oss-120b; checked 2026-12-07):
  free       RPM 30, RPD 1 000, TPM 8 000, TPD 200 000 (console.groq.com/docs/rate-limits)
  developer  TPM 250 000, RPM 1 000 (published Developer base limits); TPD/RPD not published
             for this model -> no local daily cap unless given explicitly. The organization's
             exact limits are on the console Limits page; they can be overridden.
The developer profile is only usable with an explicit confirmation that it is enabled.
Prices (USD per million tokens, Groq model page, 2026-12-07): input 0.33, output 0.71.
"""
from collections import deque
from dataclasses import dataclass, replace
import time

CONTEXT_WINDOW = 131072
PRICES = {"input_per_million": 0.33, "output_per_million": 0.71, "source": "console.groq.com/docs/model/openai/gpt-oss-120b",
          "checked": "2026-12-07"}


@dataclass(frozen=True)
class QuotaProfile:
    name: str
    tpm: int
    rpm: int
    tpd: int | None
    rpd: int | None
    margin: float = 0.9               # pace below the published limits
    request_share: float = 0.95       # largest single request relative to TPM

    @property
    def request_limit(self):
        """Largest estimated single request sent; never above the model context window."""
        return min(int(self.tpm * self.request_share), CONTEXT_WINDOW)

    def as_dict(self):
        return {"name": self.name, "tpm": self.tpm, "rpm": self.rpm, "tpd": self.tpd, "rpd": self.rpd,
                "margin": self.margin, "request_limit": self.request_limit}


PROFILES = {
    "free": QuotaProfile("free", tpm=8000, rpm=30, tpd=200000, rpd=1000),
    "developer": QuotaProfile("developer", tpm=250000, rpm=1000, tpd=None, rpd=None),
}


class QuotaError(RuntimeError):
    pass


def resolve(name, *, confirm_developer=False, tpm=None, rpm=None, tpd=None, rpd=None):
    """Profile with optional explicit overrides. Developer requires confirmation."""
    if name not in PROFILES:
        raise QuotaError(f"Unknown quota profile {name}; use one of {sorted(PROFILES)}")
    if name == "developer" and not confirm_developer:
        raise QuotaError("The developer profile requires confirming that it is enabled on the Groq account.")
    profile = PROFILES[name]
    changes = {k: v for k, v in (("tpm", tpm), ("rpm", rpm), ("tpd", tpd), ("rpd", rpd)) if v is not None}
    return replace(profile, **changes) if changes else profile


def apply_to_explorer_environment(profile, environ):
    """The explorer reads GROQ_EXPLORER_TPM_LIMIT at construction; its context budget and
    selection logic are not touched."""
    environ["GROQ_EXPLORER_TPM_LIMIT"] = str(profile.tpm)


class DailyQuotaExhausted(QuotaError):
    """The next request would exceed the local daily token or request budget."""


class QuotaPacer:
    """Rolling windows: 60 s for TPM/RPM (waits, recorded as quota wait) and 24 h for TPD/RPD
    (stops the run so it can be resumed later). Tokens spent by the explorer and the
    generator share the same windows. history restores the 24 h window on resume."""

    def __init__(self, profile, clock=time.time, sleep=time.sleep, history=()):
        self.profile, self.clock, self.sleep = profile, clock, sleep
        self.minute = deque()
        self.day = deque((t, n) for t, n in history)

    def _trim(self, now):
        while self.minute and now - self.minute[0][0] >= 60:
            self.minute.popleft()
        while self.day and now - self.day[0][0] >= 86400:
            self.day.popleft()

    def check_daily(self, estimated):
        now = self.clock()
        self._trim(now)
        p = self.profile
        if p.tpd is not None and sum(n for _, n in self.day) + estimated > p.tpd * p.margin:
            raise DailyQuotaExhausted("Presupuesto diario de tokens agotado; reanuda la ejecución más tarde.")
        if p.rpd is not None and len(self.day) + 1 > p.rpd * p.margin:
            raise DailyQuotaExhausted("Presupuesto diario de solicitudes agotado; reanuda la ejecución más tarde.")

    def wait(self, estimated):
        """Wait (seconds returned) until the request fits the TPM and RPM windows."""
        self.check_daily(estimated)
        waited, p = 0.0, self.profile
        while True:
            now = self.clock()
            self._trim(now)
            tokens = sum(n for _, n in self.minute)
            if not self.minute or (tokens + estimated <= p.tpm * p.margin and len(self.minute) + 1 <= p.rpm * p.margin):
                return round(waited, 3)
            delay = 60 - (now - self.minute[0][0]) + 0.5
            self.sleep(delay)
            waited += delay

    def spend(self, tokens):
        now = self.clock()
        self.minute.append((now, tokens))
        self.day.append((now, tokens))

    def history(self):
        return list(self.day)


def cost(input_tokens, output_tokens, prices=PRICES):
    return round(input_tokens / 1e6 * prices["input_per_million"] + output_tokens / 1e6 * prices["output_per_million"], 6)
