"""Model providers for ``testweave generate``.

A provider turns a conversation into the text of a test file. Built in:

* ``anthropic``: Claude via the Anthropic API (``pip install 'testweave[ai]'``)
* ``command``: any program that reads the prompt on stdin and prints the reply
  (another model's CLI, a local model, a company gateway)

More providers plug in through the ``testweave.providers`` entry point group:
the entry point is a class taking ``(model: str | None, settings: dict)``
with the :class:`Provider` interface.
"""

from __future__ import annotations

import os
import shlex
import subprocess
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Optional

from ..plugins import load


class ProviderError(Exception):
    """The provider could not produce an answer (no credentials, refusal, ...)."""


@dataclass
class Turn:
    role: str  # "user" | "assistant"
    text: str
    raw: Any = None  # provider-specific content to send back unchanged


@dataclass
class Conversation:
    system: str
    turns: list[Turn] = field(default_factory=list)

    def ask(self, text: str) -> None:
        self.turns.append(Turn("user", text))


class Provider(ABC):
    name = ""

    def __init__(self, model: Optional[str] = None, settings: Optional[dict[str, Any]] = None) -> None:
        self.model = model
        self.settings = settings or {}

    @property
    def description(self) -> str:
        return f"{self.name} ({self.model})" if self.model else self.name

    @abstractmethod
    def reply(self, conversation: Conversation) -> Turn:
        """Answer the last user turn; returns the assistant turn (not yet appended)."""


class AnthropicProvider(Provider):
    """Claude through the Anthropic API.

    Credentials come from the environment the usual way: ``ANTHROPIC_API_KEY``,
    or a profile from ``ant auth login``.
    """

    name = "anthropic"
    default_model = "claude-opus-5-6"

    def __init__(self, model: Optional[str] = None, settings: Optional[dict[str, Any]] = None) -> None:
        super().__init__(model or (settings or {}).get("model") or self.default_model, settings)
        try:
            import anthropic
        except ImportError as exc:
            raise ProviderError("the Anthropic SDK is not installed: pip install 'testweave[ai]'") from exc
        self._anthropic = anthropic
        self._client = anthropic.Anthropic()

    def reply(self, conversation: Conversation) -> Turn:
        anthropic = self._anthropic
        messages = [
            {"role": turn.role, "content": turn.raw if turn.raw is not None else turn.text}
            for turn in conversation.turns
        ]
        request: dict[str, Any] = {
            "model": self.model,
            "max_tokens": int(self.settings.get("max_tokens", 64000)),
            "system": conversation.system,
            "messages": messages,
            "output_config": {"effort": self.settings.get("effort", "medium")},
        }
        if self.settings.get("fallbacks", True):
            # If the model declines, the API retries on a fallback model in the same call.
            request["betas"] = ["server-side-fallback-2026-07-01"]
            request["fallbacks"] = "default"
        try:
            with self._client.beta.messages.stream(**request) as stream:
                message = stream.get_final_message()
        except anthropic.AuthenticationError as exc:
            raise ProviderError(
                "Anthropic rejected the credentials. Run `ant auth login` or set ANTHROPIC_API_KEY."
            ) from exc
        except anthropic.PermissionDeniedError as exc:
            raise ProviderError(f"Anthropic denied the request: {exc.message}") from exc
        except anthropic.NotFoundError as exc:
            raise ProviderError(f"unknown model {self.model!r}") from exc
        except anthropic.RateLimitError as exc:
            raise ProviderError("rate limited by the Anthropic API; try again later") from exc
        except anthropic.APIStatusError as exc:
            raise ProviderError(f"Anthropic API error {exc.status_code}: {exc.message}") from exc
        except anthropic.APIConnectionError as exc:
            raise ProviderError("could not reach the Anthropic API (network error)") from exc
        except TypeError as exc:  # credentials missing entirely
            if "api_key" in str(exc) or "auth" in str(exc).lower():
                raise ProviderError(
                    "no Anthropic credentials: run `ant auth login` or set ANTHROPIC_API_KEY"
                ) from exc
            raise
        if message.stop_reason == "refusal":
            details = getattr(message, "stop_details", None)
            why = getattr(details, "explanation", None) or "the model declined this request"
            raise ProviderError(f"refused: {why}")
        if message.stop_reason == "max_tokens":
            raise ProviderError("the reply was cut off (max_tokens); try a smaller target")
        text = "".join(block.text for block in message.content if block.type == "text")
        # Send the full content back on the next turn (thinking blocks included).
        return Turn("assistant", text, raw=message.content)


class CommandProvider(Provider):
    """Runs ``settings["command"]`` (or ``$TESTWEAVE_GENERATE_COMMAND``).

    The program gets the whole conversation as plain text on stdin and prints
    its reply on stdout.
    """

    name = "command"

    def reply(self, conversation: Conversation) -> Turn:
        command = self.settings.get("command") or os.environ.get("TESTWEAVE_GENERATE_COMMAND")
        if not command:
            raise ProviderError(
                "the command provider needs `command` under [generate] in testweave.toml "
                "or TESTWEAVE_GENERATE_COMMAND"
            )
        if isinstance(command, str):
            args = shlex.split(command, posix=os.name != "nt")
            if os.name == "nt":  # non-POSIX splitting keeps the quotes
                args = [a[1:-1] if len(a) > 1 and a[0] == a[-1] == '"' else a for a in args]
        else:
            args = list(command)
        if self.model:
            args += ["--model", self.model]
        transcript = [f"### system\n{conversation.system}"]
        transcript += [f"### {turn.role}\n{turn.text}" for turn in conversation.turns]
        try:
            done = subprocess.run(
                args,
                input="\n\n".join(transcript),
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=float(self.settings.get("timeout", 600)),
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise ProviderError(f"generate command failed: {exc}") from exc
        if done.returncode != 0:
            raise ProviderError(
                f"generate command exited with {done.returncode}: {done.stderr.strip()[:500]}"
            )
        return Turn("assistant", done.stdout)


BUILTIN_PROVIDERS: dict[str, type[Provider]] = {
    "anthropic": AnthropicProvider,
    "command": CommandProvider,
}


def providers() -> dict[str, type[Provider]]:
    return {**BUILTIN_PROVIDERS, **load("testweave.providers")}


def get_provider(name: Optional[str], model: Optional[str], settings: dict[str, Any]) -> Provider:
    available = providers()
    chosen = name or settings.get("provider") or "anthropic"
    if chosen not in available:
        raise ProviderError(f"unknown provider {chosen!r}; available: {', '.join(sorted(available))}")
    return available[chosen](model or settings.get("model"), settings)
