"""Conversation engine: local Ollama or an optional online provider.

Flow per utterance:
1. Deterministic intent router (instant laptop commands, works offline).
2. Otherwise the AI model, with history + remembered facts as context.
3. The model may answer with one JSON tool call, which is validated and
   run through the same controlled automation layer (with confirmation
   for destructive actions).
"""
from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from typing import Callable

from . import automation
from .config import Config
from .intents import DESTRUCTIVE, parse_intent
from .memory import Memory

ConfirmCallback = Callable[[str], bool]

TOOL_LIST = """open_app {name}, close_app {name}, open_folder {folder, label},
search_files {query}, delete_path {query}, create_folder {name},
set_volume {level 0-100}, volume_step {direction 1|-1}, mute {muted bool},
set_brightness {level}, screenshot {}, type_text {text}, press_keys {keys []},
scroll {amount}, click {x, y}, lock {}, shutdown {}, restart {}, sleep {},
battery {}, system_info {}, time {}, date {}, install_software {name},
run_command {command} (approved commands only), empty_recycle_bin {}"""


def system_prompt(config: Config, facts: list[str]) -> str:
    facts_text = "\n".join(f"- {f}" for f in facts) or "- (nothing yet)"
    return (
        f"You are LUX, {config.user_name}'s personal Windows AI assistant, "
        "running on his laptop. You are calm, sharp and concise. Most replies "
        "are spoken aloud, so keep them short and natural — usually one to "
        "three sentences, no markdown, no bullet lists unless asked.\n"
        f"Things you remember about {config.user_name}:\n{facts_text}\n"
        "If the user asks you to do something on the computer that matches a "
        "tool below, reply with ONLY a JSON object like "
        '{"tool": "open_app", "args": {"name": "chrome"}} and nothing else. '
        f"Available tools: {TOOL_LIST}\n"
        "For everything else, just answer normally. Never invent facts about "
        "the computer; if you don't know, say so."
    )


class ProviderError(Exception):
    pass


def _post_json(url: str, payload: dict, headers: dict | None = None,
               timeout: float = 120.0) -> dict:
    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", **(headers or {})},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", "replace")[:300]
        raise ProviderError(f"HTTP {exc.code}: {body}") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise ProviderError(str(exc)) from exc


def _get_json(url: str, timeout: float = 5.0) -> dict:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))
    except Exception as exc:
        raise ProviderError(str(exc)) from exc


class OllamaProvider:
    def __init__(self, config: Config):
        self.config = config

    def health(self) -> tuple[bool, str]:
        try:
            data = _get_json(f"{self.config.ollama_url}/api/tags")
        except ProviderError:
            return False, "Ollama is not running. Install it from ollama.com, then run: ollama pull " + self.config.ollama_model
        models = [m.get("name", "") for m in data.get("models", [])]
        wanted = self.config.ollama_model
        if any(m == wanted or m.startswith(wanted.split(":")[0] + ":") for m in models):
            return True, f"Ollama ready ({wanted})."
        return False, f"Ollama is running but {wanted} is not downloaded. Run: ollama pull {wanted}"

    def chat(self, messages: list[dict]) -> str:
        try:
            data = _post_json(
                f"{self.config.ollama_url}/api/chat",
                {
                    "model": self.config.ollama_model,
                    "messages": messages,
                    "stream": False,
                    "options": {
                        "temperature": self.config.temperature,
                        "num_ctx": 4096,  # keeps RAM use modest on 12 GB
                    },
                },
            )
        except ProviderError as exc:
            raise ProviderError(
                "I can't reach Ollama. Make sure it's running, or switch to "
                f"the online provider in Settings. ({exc})"
            ) from exc
        return (data.get("message", {}).get("content") or "").strip()


class OnlineProvider:
    """Any OpenAI-compatible chat API (OpenAI, Groq, OpenRouter, ...)."""

    def __init__(self, config: Config):
        self.config = config

    def health(self) -> tuple[bool, str]:
        if not self.config.online_api_key():
            return False, (
                f"No API key found. Set the {self.config.online_api_key_env} "
                "environment variable or save a key in Settings."
            )
        return True, f"Online provider ready ({self.config.online_model})."

    def chat(self, messages: list[dict]) -> str:
        key = self.config.online_api_key()
        if not key:
            raise ProviderError(self.health()[1])
        data = _post_json(
            f"{self.config.online_base_url.rstrip('/')}/chat/completions",
            {
                "model": self.config.online_model,
                "messages": messages,
                "temperature": self.config.temperature,
            },
            headers={"Authorization": f"Bearer {key}"},
        )
        try:
            return data["choices"][0]["message"]["content"].strip()
        except (KeyError, IndexError, TypeError) as exc:
            raise ProviderError(f"Unexpected response from the online provider: {data}") from exc


def parse_tool_call(text: str) -> tuple[str, dict] | None:
    """Extract {"tool": ..., "args": {...}} from a model reply, if present."""
    match = re.search(r"\{.*\}", text, flags=re.DOTALL)
    if not match:
        return None
    try:
        data = json.loads(match.group(0))
    except ValueError:
        return None
    tool = data.get("tool")
    args = data.get("args", {})
    if isinstance(tool, str) and isinstance(args, dict):
        return tool, args
    return None


class Engine:
    def __init__(self, config: Config, memory: Memory):
        self.config = config
        self.memory = memory

    @property
    def provider(self):
        if self.config.provider == "online":
            return OnlineProvider(self.config)
        return OllamaProvider(self.config)

    def health(self) -> tuple[bool, str]:
        return self.provider.health()

    def handle(self, utterance: str, confirm: ConfirmCallback) -> str:
        """Process one user utterance and return the reply to show/speak."""
        utterance = utterance.strip()
        if not utterance:
            return ""
        self.memory.add_message("user", utterance)
        reply = self._dispatch(utterance, confirm)
        if reply:
            self.memory.add_message("assistant", reply)
        return reply

    # ------------------------------------------------------------------
    def _dispatch(self, utterance: str, confirm: ConfirmCallback) -> str:
        action = parse_intent(utterance)
        if action is not None:
            return self._run_action(action.name, action.args, action.confirm, confirm)

        messages = [{"role": "system",
                     "content": system_prompt(self.config, self.memory.facts())}]
        messages += self.memory.recent_messages(self.config.history_limit)
        try:
            reply = self.provider.chat(messages)
        except ProviderError as exc:
            return str(exc)
        if not reply:
            return "I didn't get a response from the model. Try again."

        tool_call = parse_tool_call(reply)
        if tool_call is not None:
            name, args = tool_call
            confirm_text = None
            if name in DESTRUCTIVE:
                confirm_text = f"Run '{name}' with {args}? This needs your confirmation."
            return self._run_action(name, args, confirm_text, confirm)
        return reply

    def _run_action(self, name: str, args: dict, confirm_text: str | None,
                    confirm: ConfirmCallback) -> str:
        # Memory actions live here; everything else is automation.
        if name == "remember":
            added = self.memory.remember(args["text"])
            return "Noted. I'll remember that." if added else "I already remember that."
        if name == "recall":
            facts = self.memory.facts()
            if not facts:
                return "You haven't asked me to remember anything yet."
            return "Here's what I remember:\n" + "\n".join(f"• {f}" for f in facts)
        if name == "forget":
            removed = self.memory.forget(args["text"])
            return "Forgotten." if removed else "I don't have a memory matching that."
        if name == "forget_all":
            if confirm_text and not confirm(confirm_text):
                return "Cancelled."
            self.memory.forget_all()
            return "I've forgotten everything."
        if name == "clear_history":
            if confirm_text and not confirm(confirm_text):
                return "Cancelled."
            self.memory.clear_history()
            return "Conversation history cleared."

        if confirm_text and self.config.confirm_destructive:
            if not confirm(confirm_text):
                return "Cancelled."
        try:
            return automation.execute(name, args)
        except automation.ActionError as exc:
            return str(exc)
        except Exception as exc:  # never crash the assistant on an action
            return f"That didn't work: {exc}"
