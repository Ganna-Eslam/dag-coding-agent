"""Models: several providers, tried in order so that they cover for each other."""
import os
import threading
import time
from pathlib import Path
from typing import Any

import openai
from langchain_core import exceptions as lc
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.rate_limiters import InMemoryRateLimiter

# name: (base URL, setting with the API key, requests per minute on the free plan)
PROVIDERS = {
    "openrouter": ("https://openrouter.ai/api/v1", "OPENROUTER_API_KEY", 18),
    "gemini": (None, "GEMINI_API_KEY", 5),  # Flash-Lite: 14, see per_minute()
    "groq": ("https://api.groq.com/openai/v1", "GROQ_API_KEY", 9),
    "openai": (None, "OPENAI_API_KEY", None),
    "ollama": ("http://localhost:11434/v1", None, None),  # runs on your computer, no key
}
LANGCHAIN_ERRORS = [  # what the Gemini library raises
    (lc.ModelRateLimitError, 429), (lc.ModelAuthenticationError, 401), (lc.ModelPermissionDeniedError, 403),
    (lc.ModelNotFoundError, 404), (lc.ModelInvalidRequestError, 400), (lc.ContextOverflowError, 413),
    ((lc.ModelAPIError, lc.ModelConnectionError, lc.ModelTimeoutError), 503),
]
# Seconds. A busy model rests 15, 30, 60, then 120. A used-up daily limit rests an hour.
FIRST_REST, MAX_REST, LONG_REST = 15, 120, 3600
MAX_WAIT = 900  # how long one request may wait for a busy model before the run pauses


def load_env(path: Path) -> None:
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip("\"'"))


class AllModelsStopped(RuntimeError):
    """No model in the list could answer: the run pauses and can be continued."""


def error_code(e: Exception) -> int | None:
    """The HTTP code of a provider error, or None if this is not a provider error."""
    if isinstance(e, openai.APIStatusError):
        return e.status_code
    if isinstance(e, openai.APIError):  # no connection, or a timeout
        return 503
    for kind, code in LANGCHAIN_ERRORS:
        if isinstance(e, kind):
            return code
    # The Gemini library uses httpx or httpx2; both call their connection errors TransportError.
    if any(c.__name__ == "TransportError" for c in type(e).__mro__):
        return 503
    # OpenRouter can also send an error inside a normal reply; LangChain raises it as ValueError.
    detail = e.args[0] if isinstance(e, ValueError) and e.args else None
    code = detail.get("code") if isinstance(detail, dict) else None
    return code if isinstance(code, int) else None


def plain_history(messages: list) -> list:
    """Gemini answers in blocks with private signatures; other providers expect plain text."""
    return [
        AIMessage(content=str(m.text), tool_calls=m.tool_calls, id=m.id)
        if isinstance(m, AIMessage) and isinstance(m.content, list) else m
        for m in messages
    ]


class ModelChain(BaseChatModel):
    """Looks like one model. When one stops answering, the next takes over."""

    names: list[str]
    models: list[Any]
    on_event: Any = None
    resting: dict = {}  # name -> when it may be tried again; shared by every chain
    failures: dict = {}  # name -> failures in a row; shared too
    lock: Any = None

    @property
    def _llm_type(self) -> str:
        return "model-chain"

    def bind_tools(self, tools, **kwargs):
        # model_construct keeps the same shared dicts instead of copying them.
        return ModelChain.model_construct(
            names=self.names, models=[m.bind_tools(tools, **kwargs) for m in self.models],
            on_event=self.on_event, resting=self.resting, failures=self.failures, lock=self.lock,
        )

    def _failed(self, name: str, code: int, text: str) -> None:
        """Decide how long this model rests."""
        text = text.lower()
        daily = code in (401, 402, 403, 404) or "api key" in text or (code == 429 and "day" in text)
        with self.lock:
            count = self.failures[name] = self.failures.get(name, 0) + 1
            rest = LONG_REST if daily else min(FIRST_REST * 2 ** (count - 1), MAX_REST)
            self.resting[name] = time.time() + rest
        if self.on_event:
            self.on_event("model_switch", model=name, code=code)

    def _generate(self, messages, stop=None, run_manager=None, **kwargs) -> ChatResult:
        give_up = time.time() + MAX_WAIT
        errors: dict[str, str] = {}
        refused: set[str] = set()  # models that cannot take this request, for example because of its size
        while True:
            for name, model in zip(self.names, self.models):
                if name in refused or time.time() < self.resting.get(name, 0):
                    errors.setdefault(name, "resting after an earlier limit")
                    continue
                try:
                    history = messages if name.startswith("gemini:") else plain_history(messages)
                    reply = model.invoke(history, stop=stop, **kwargs)
                    self.failures[name] = 0
                    return ChatResult(generations=[ChatGeneration(message=reply)])
                except Exception as e:
                    code = error_code(e)
                    if code is None:
                        raise  # a bug, not a provider problem
                    errors[name] = f"{code} {str(e)[:200]}"
                    if code in (400, 413, 422) and "api key" not in str(e).lower():
                        refused.add(name)
                    else:
                        self._failed(name, code, str(e))
            # Nobody answered. Wait for a model that is only busy; do not wait for a daily limit.
            wake = min((self.resting.get(n, 0) for n in self.names if n not in refused), default=float("inf"))
            if wake > min(time.time() + MAX_REST, give_up):
                raise AllModelsStopped("\n".join(f"{n}: {e}" for n, e in errors.items()))
            if self.on_event:
                self.on_event("waiting", reason="all models are busy", seconds=max(0, round(wake - time.time())))
            time.sleep(max(0, wake - time.time()) + 0.1)


def per_minute(provider: str, model_id: str) -> int | None:
    return 14 if provider == "gemini" and "lite" in model_id else PROVIDERS[provider][2]


def load_models(on_event=None) -> dict:
    """Read FAST_MODELS and SMART_MODELS. Providers without an API key are skipped."""
    from langchain_openai import ChatOpenAI

    limiters: dict = {}
    shared = {"resting": {}, "failures": {}, "lock": threading.Lock(), "on_event": on_event}

    def chain(setting: str) -> ModelChain:
        names, models = [], []
        for name in filter(None, (n.strip() for n in os.getenv(setting, "").split(","))):
            provider, _, model_id = name.partition(":")
            if provider not in PROVIDERS or not model_id:
                raise SystemExit(f"{setting}: write {name!r} as provider:model. Providers: {', '.join(PROVIDERS)}")
            url, key_setting, _ = PROVIDERS[provider]
            key = os.getenv(key_setting, "") if key_setting else "local"
            if not key:
                continue
            # Gemini counts per model, the others per account.
            account, rpm = name if provider == "gemini" else provider, per_minute(provider, model_id)
            if rpm and account not in limiters:
                limiters[account] = InMemoryRateLimiter(requests_per_second=rpm / 60, max_bucket_size=1)
            names.append(name)
            # The chain handles failures itself: failed retries also use up a free plan.
            if provider == "gemini":
                from langchain_google_genai import ChatGoogleGenerativeAI

                models.append(ChatGoogleGenerativeAI(model=model_id, google_api_key=key, max_retries=1,
                                                     timeout=300, rate_limiter=limiters.get(account)))
            else:
                models.append(ChatOpenAI(model=model_id, api_key=key, base_url=url, max_retries=0,
                                         timeout=300, rate_limiter=limiters.get(account)))
        if not models:
            raise SystemExit(
                f"No usable model in {setting}. Copy .env.example to .env and add at least one "
                "API key, or try the offline demo with --demo."
            )
        return ModelChain.model_construct(names=names, models=models, **shared)

    return {"fast-model": chain("FAST_MODELS"), "smart-model": chain("SMART_MODELS")}
