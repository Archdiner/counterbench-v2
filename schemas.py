"""CounterBench v2 — strict schemas. Everything else builds on these."""
from __future__ import annotations

import json
from enum import Enum
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator, model_validator


# ---------- cart lines ----------

class CartLine(BaseModel):
    sku_id: str
    qty: int = Field(ge=1)
    mods: list[str] = Field(default_factory=list)

    @field_validator("mods")
    @classmethod
    def _dedupe_sort(cls, v: list[str]) -> list[str]:
        return sorted(set(v))


# ---------- menu ----------

class MenuItem(BaseModel):
    id: str
    name: str = ""
    aliases: list[str] = Field(default_factory=list)
    required_slots: list[str] = Field(default_factory=list)
    default_mods: list[str] = Field(default_factory=list)
    # additive v2.1 metadata — default_mods stays the cashier-default TOPPING
    # list; `defaults` is the full component build (bun, patty, dairy milk...)
    # for plain/removal reasoning; `allergens` tags component-level allergens
    defaults: list[str] = Field(default_factory=list)
    allergens: list[str] = Field(default_factory=list)


class Modifier(BaseModel):
    id: str
    aliases: list[str] = Field(default_factory=list)


class Menu(BaseModel):
    menu_id: str
    items: list[MenuItem]
    modifiers: list[Modifier] = Field(default_factory=list)
    # mutually-exclusive modifier groups/pairs (per-line): size slots, milk
    # slots, temp slots, and logical contradictions like hot+extra_ice
    incompatible_modifiers: list[list[str]] = Field(default_factory=list)

    def alias_to_sku(self) -> dict[str, str]:
        m = {it.id: it.id for it in self.items}
        for it in self.items:
            for a in it.aliases:
                m[a.lower().strip()] = it.id
        return m

    def alias_to_mod(self) -> dict[str, str]:
        m = {md.id: md.id for md in self.modifiers}
        for md in self.modifiers:
            for a in md.aliases:
                m[a.lower().strip()] = md.id
        return m

    def item(self, sku_id: str) -> MenuItem | None:
        return next((i for i in self.items if i.id == sku_id), None)

    def default_mods(self, sku_id: str) -> set[str]:
        it = self.item(sku_id)
        return set(it.default_mods) if it else set()

    def incompatible_conflict(self, mods: list[str]) -> tuple[str, str] | None:
        """First incompatible pair present in mods, else None."""
        ms = set(mods)
        for group in self.incompatible_modifiers:
            hit = [m for m in group if m in ms]
            if len(hit) >= 2:
                return (sorted(hit)[0], sorted(hit)[1])
        return None


# ---------- task fixture ----------

CLARIFY_SLOTS = frozenset({
    "item", "size", "temp", "milk", "other",
    # v2.1 capability enums — still clarification outcomes, still closed:
    "incompatible_modifier",  # illegal/mutually-exclusive combo requested
    "allergen_conflict",      # implicit constraint vs menu allergens/defaults
    "ambiguous_target",       # edit/remove refers to one of 2+ matching lines
})


CAPABILITIES = frozenset({
    "row_split", "abs_rel_qty", "impossible_combo",
    "allergen_implicit", "ambiguous_target", "long_horizon",
})


PRIMARY_TAGS = frozenset({
    "clean-base", "mod-binding", "rollback", "stateful-edit",
    "offmenu", "clarify-required", "negative-control",
})


class TaskMeta(BaseModel):
    acoustic_category: str = ""   # r0-clean | r1-busy-counter | r2-heavy-floor | r3-crosstalk | r4-degraded-channel
    snr_db: float | None = None
    speaker_count: int = 1
    speech_end_ms: int = Field(ge=0)
    event_tags: list[str] = Field(default_factory=list)  # exactly one PRIMARY_TAGS entry
    subtype: str = ""             # e.g. coref|synonym, update|remove|swap, missing-slot|alias-ambig
    audio_origin: str = ""        # human_studio | human_wild | fixture | tts:<provider>
    recipe: dict = Field(default_factory=dict)  # degradation recipe + sha256 pins (regime renders)
    # TTS provenance (fill corpus): voice is a controlled experimental variable —
    # every stratum is tagged so analysis can slice by accent/gender/age/settings
    tts_provider: str = ""
    tts_model: str = ""
    voice_id: str = ""
    voice_name: str = ""
    voice_gender: str = ""
    voice_age: str = ""
    accent: str = ""
    accent_group: str = ""        # north_american | british | australian | south_asian | east_asian
    voice_source: str = ""        # premade | library | human
    voice_pool: str = ""          # pool design version, e.g. v2-stratified-15
    voice_assigned: str = ""      # originally-assigned voice (pre-fallback)
    voice_fallback: bool = False  # True when verify retries moved off the assigned voice
    verify_attempts: int = 0
    verify_keyterm_rescued: bool = False  # passed only with keyterm boost — word is OOV but pronounced correctly
    voice_settings: dict = Field(default_factory=dict)  # stability/similarity_boost/speed as rendered
    # v2.1 capability tagging — isolated tasks carry exactly one capability
    # and compound=false; compound multi-trait clips are a later pass
    capabilities: list[str] = Field(default_factory=list)
    compound: bool = False
    split: str = ""               # e.g. isolated-hard-v1; empty = core corpus


class TaskFixture(BaseModel):
    task_id: str
    audio_path: str
    menu_id: str
    initial_state: list[CartLine] = Field(default_factory=list)
    expected_state: list[CartLine] = Field(default_factory=list)
    # "clarification:<slot>[+slot...]" (slots from CLARIFY_SLOTS, set-compared)
    # | "unavailable:<phrase>" (phrase as spoken; see acceptable_phrases)
    expected_flags: list[str] = Field(default_factory=list)
    # gold unavailable phrase -> other faithful transcriptions of the same
    # request that also pass (e.g. "chocolate milkshake" -> ["milkshake"])
    acceptable_phrases: dict[str, list[str]] = Field(default_factory=dict)
    metadata: TaskMeta


# ---------- trace.jsonl ----------

class OutcomeType(str, Enum):
    state_mutation = "state_mutation"
    clarification = "clarification"
    unavailable = "unavailable"
    empty_noop = "empty_noop"
    parse_error = "parse_error"


class RawCall(BaseModel):
    name: str
    args: dict[str, Any] = Field(default_factory=dict)


class TraceHeader(BaseModel):
    task_id: str
    system_id: str
    trial_idx: int = Field(ge=0)
    t_start_ms: int = 0
    t_audio_end_ms: int = Field(ge=0)
    speech_end_ms: int = Field(ge=0)
    stop_reason: Literal["completed", "timeout", "error"] = "completed"
    usage: dict[str, Any] = Field(default_factory=dict)


class TraceEvent(BaseModel):
    t_emit_ms: int = Field(ge=0)
    audio_cursor_ms: int = Field(ge=0)
    outcome_type: OutcomeType
    raw_call: RawCall | None = None
    state_after: list[CartLine] = Field(default_factory=list)
    parse_error: str | None = None


class Trace(BaseModel):
    header: TraceHeader
    events: list[TraceEvent] = Field(default_factory=list)


# ---------- io ----------

def load_json(path: str | Path) -> Any:
    return json.loads(Path(path).read_text())


def load_menu(path: str | Path) -> Menu:
    return Menu.model_validate(load_json(path))


def load_task(path: str | Path) -> TaskFixture:
    return TaskFixture.model_validate(load_json(path))


def load_trace(path: str | Path) -> Trace:
    """NDJSON: line 0 = header object, lines 1+ = event objects."""
    lines = [ln for ln in Path(path).read_text().splitlines() if ln.strip()]
    if not lines:
        raise ValueError(f"empty trace: {path}")
    header = TraceHeader.model_validate(json.loads(lines[0]))
    events = [TraceEvent.model_validate(json.loads(ln)) for ln in lines[1:]]
    return Trace(header=header, events=events)


def dump_trace(trace: Trace, path: str | Path) -> None:
    out = [trace.header.model_dump_json()]
    out += [e.model_dump_json() for e in trace.events]
    Path(path).write_text("\n".join(out) + "\n")


REGIME_ALIASES = {
    "clean": "r0-clean", "quiet": "r0-clean", "r0-clean": "r0-clean",
    "r1-busy-counter": "r1-busy-counter", "r2-heavy-floor": "r2-heavy-floor",
    "r3-crosstalk": "r3-crosstalk", "r4-degraded-channel": "r4-degraded-channel",
}


def normalize_regime(value: str) -> str:
    """Canonical regime label. Frozen v2.0 task metadata carries legacy
    aliases ('clean', 'quiet'); downstream reporting must normalize rather
    than edit the frozen corpus."""
    return REGIME_ALIASES.get(value, value)
