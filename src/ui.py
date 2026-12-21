"""Terminal UI helpers (ANSI styling, banners, callout boxes, prompts)."""

from __future__ import annotations

import os
import shutil
import sys
import textwrap
from typing import Dict, List, Optional, Sequence, Tuple


class TerminalUI:
    """Zero-dependency ANSI terminal UI with graceful NO_COLOR/non-TTY fallback."""

    def __init__(self, use_color: Optional[bool] = None) -> None:
        if use_color is None:
            use_color = sys.stdout.isatty() and os.environ.get("NO_COLOR") is None
        self.color = use_color

    def _c(self, code: str, text: str) -> str:
        if not self.color:
            return text
        return f"\033[{code}m{text}\033[0m"

    def bold(self, text: str) -> str:
        return self._c("1", text)

    def dim(self, text: str) -> str:
        return self._c("2", text)

    def orange(self, text: str) -> str:
        return self._c("1;38;5;208", text)

    def blue(self, text: str) -> str:
        return self._c("1;36", text)

    def green(self, text: str) -> str:
        return self._c("1;32", text)

    def yellow(self, text: str) -> str:
        return self._c("1;33", text)

    def red(self, text: str) -> str:
        return self._c("1;31", text)

    @property
    def width(self) -> int:
        cols = shutil.get_terminal_size((84, 24)).columns
        return max(64, min(cols, 96))

    def clear(self) -> None:
        if sys.stdout.isatty():
            sys.stdout.write("\033[2J\033[H")
            sys.stdout.flush()

    def rule(self, char: str = "─") -> None:
        print(self.dim(char * self.width))

    def header(
        self,
        step_index: int,
        title: str,
        step_names: Sequence[str],
        statuses: Dict[int, str],
        badge: Optional[Tuple[str, str]] = None,
    ) -> None:
        w = self.width
        print(self.orange("═" * w))
        print(self.orange("  Xiaomi 17 Unlock & Flash Tool") + self.dim("  [Linux Terminal Edition]"))
        print(self.orange("═" * w))

        # Compact step tracker bar
        chips: List[str] = []
        for idx, short_name in enumerate(step_names):
            st = statuses.get(idx, "pending")
            if idx == step_index:
                chips.append(self.orange(f"[● {idx}:{short_name}]"))
            elif st == "done":
                chips.append(self.green(f"✓{idx}"))
            elif st == "skipped":
                chips.append(self.dim(f"–{idx}"))
            else:
                chips.append(self.dim(f"○{idx}"))
        print("  " + " ".join(chips))
        self.rule()

        badge_str = ""
        if badge:
            label, kind = badge
            if kind == "danger":
                badge_str = "  " + self.red(f"[{label}]")
            elif kind == "warn":
                badge_str = "  " + self.yellow(f"[{label}]")
            else:
                badge_str = "  " + self.blue(f"[{label}]")
        print(f"\n  {self.bold(title)}{badge_str}\n")

    def box(self, title: str, lines: Sequence[str], kind: str = "info") -> None:
        inner_w = self.width - 6
        if kind == "danger":
            color_fn = self.red
            prefix = "CRITICAL"
        elif kind == "warn":
            color_fn = self.yellow
            prefix = "WARNING"
        elif kind == "ok":
            color_fn = self.green
            prefix = "OK"
        else:
            color_fn = self.blue
            prefix = "INFO"

        top = f"┌─ [{prefix}] {title} "
        top += "─" * max(0, self.width - len(top) - 3) + "┐"
        print("  " + color_fn(top))

        for raw in lines:
            if not raw:
                print("  " + color_fn("│") + " " * (self.width - 4) + color_fn("│"))
                continue
            wrapped = textwrap.wrap(raw, width=inner_w) or [""]
            for seg in wrapped:
                pad = " " * max(0, inner_w - len(seg))
                print("  " + color_fn("│") + f" {seg}{pad} " + color_fn("│"))

        bot = "└" + "─" * (self.width - 4) + "┘"
        print("  " + color_fn(bot))
        print()

    def bullets(self, heading: str, items: Sequence[str]) -> None:
        if heading:
            print(f"  {self.bold(heading)}")
        inner_w = self.width - 8
        for idx, item in enumerate(items, 1):
            wrapped = textwrap.wrap(item, width=inner_w) or [""]
            print(f"    {self.orange(f'{idx}.')} {wrapped[0]}")
            for cont in wrapped[1:]:
                print(f"       {cont}")
        print()

    def kv(self, label: str, value: str, status: str = "plain") -> None:
        if status == "ok":
            val_fmt = self.green(value)
        elif status == "warn":
            val_fmt = self.yellow(value)
        elif status == "danger":
            val_fmt = self.red(value)
        elif status == "info":
            val_fmt = self.blue(value)
        else:
            val_fmt = value
        print(f"  {self.bold(label + ':')} {val_fmt}")

    def menu(self, options: Sequence[Tuple[str, str]], footer_hint: str = "") -> str:
        self.rule()
        for key, desc in options:
            print(f"  {self.orange(f'[{key}]')} {desc}")
        if footer_hint:
            print(f"\n  {self.dim(footer_hint)}")
        print()
        valid_keys = {k.lower() for k, _ in options}
        while True:
            try:
                raw = input(self.bold("  Select option > ")).strip().lower()
            except EOFError:
                return "q"
            except KeyboardInterrupt:
                print()
                return "q"
            if raw in valid_keys:
                return raw
            print(self.yellow(f"  Invalid choice '{raw}'. Choose one of: {', '.join(k for k, _ in options)}"))

    def confirm_yes(self, prompt: str, strict: bool = False) -> bool:
        suffix = " (type 'yes' to confirm, anything else to cancel): " if strict else " [y/N]: "
        try:
            ans = input(self.yellow(f"  {prompt}{suffix}")).strip().lower()
        except (EOFError, KeyboardInterrupt):
            print()
            return False
        if strict:
            return ans == "yes"
        return ans in {"y", "yes"}

    def prompt_text(self, prompt: str) -> str:
        try:
            return input(self.bold(f"  {prompt}: ")).strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return ""

    def pause(self, message: str = "Press Enter to continue...") -> None:
        try:
            input(self.dim(f"\n  {message}"))
        except (EOFError, KeyboardInterrupt):
            print()
