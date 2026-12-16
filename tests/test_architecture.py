"""Architecture / layer-boundary guard (slice C of the modularity hardening pass).

Lhassa must stay *elastic* and *highly modular*: clean layering that does NOT
erode over time. This test encodes the architecture's layering rules and FAILS
if a future change crosses a forbidden boundary. It has **no third-party
dependency** (no import-linter): it parses every ``lhassa/**/*.py`` with the
standard-library :mod:`ast` and inspects its ``import`` / ``from ... import``
statements.

The rules below were *measured from the current tree*, not assumed; every
forbidden edge is one that does not exist today, so this test passes now and
only trips when a NEW violation is introduced. See ``doc/architecture-layers.md``
for the prose description of the layers and the allowed-exceptions list.
"""

from __future__ import annotations

import ast
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator

# ── Layer model ──────────────────────────────────────────────────────────────
# Subpackages of ``lhassa`` grouped into layers (outer shells are the only ones
# allowed to depend "down" freely; nothing below a shell may depend "up" on it).
#
#   shells        : cli, api, voice, notify, org, dashboard  (user/world surfaces)
#   spine         : core                                      (the do-and-sleep loop)
#   interfaces    : memory, security, llm                     (mid layers / contracts)
#   adapters      : harness, tools, agents, remote, health,    (the rentable "hands")
#                   bench
#   cv seam       : cv                                         (leaf file-I/O; ships in the lhassa-cv pack)
#   calendar seam : calendar                                   (leaf .ics file-I/O used by notify)
#   leaf infra    : registry.py, plugins.py                   (keystone; depend on nothing)
#
# ``flows`` counts as a SHELL: its engine composes the org layer (topology,
# coordinator, executor), so no inner layer may depend on it. The two inner
# importers that exist today (security/approval.py's durable flow-gate bridge,
# personal/secretary.py's seed-shaped flow provisioning) are precisely keyed in
# ALLOWED_EXCEPTIONS below; any NEW inner->flows edge trips the guard.
#
# The forbidden directions encode "inner layers must not reach out to shells",
# the keystone-leaf rule, and the model-vs-harness swap-axis independence.

# ``tui`` (the lhassa-tui pack) is a shell end to end: every screen composes
# core/db, flows, skills and org reads plus the approval/delegate mutations, so
# it ships as one shell subpackage rather than an inner core plus ``surfaces/``.
# ``views`` holds the shell-level read-models (the overview aggregate ``lhassa
# status`` and ``/api/overview`` render): they compose the org chart and the flow
# store read-only, so they sit at the shell level and no inner layer may use them.
# ``chat`` is the transport-agnostic chat engine (the brain's conversational
# door): it composes notify (commands, hooks, capabilities), org (deliver) and
# actionpack, so it is a shell; a transport drives it. ``telegram`` (the
# lhassa-telegram pack) is that transport, a shell end to end like ``tui``.
SHELLS = {
    "cli", "api", "voice", "notify", "org", "dashboard", "actionpack", "flows", "views", "tui",
    "chat", "telegram",
}


@dataclass(frozen=True)
class Rule:
    """A forbidden-edge rule: any module in ``sources`` importing any module
    whose top-level subpackage is in ``forbidden`` is a violation."""

    name: str
    sources: frozenset[str]
    forbidden: frozenset[str]


RULES: tuple[Rule, ...] = (
    # The spine never reaches out to a shell; the loop is driven *by* the
    # shells (heartbeat/api/cli), it must not know them.
    Rule("spine-isolation", frozenset({"core"}), frozenset(SHELLS)),
    # The mid-layer contracts (memory/security/llm) are reusable by any shell;
    # they must not depend on a shell themselves.
    Rule(
        "interface-isolation",
        frozenset({"memory", "security", "llm"}),
        frozenset(SHELLS),
    ),
    # The personal secretary layer (check-ins, agenda) is an interface-like
    # read-model over config/core/memory; shells compose it (digest, the
    # /today /tomorrow /checkin commands); it must never reach back into one.
    Rule("personal-isolation", frozenset({"personal"}), frozenset(SHELLS)),
    # The "hands" (adapters) must not depend on the UI/messaging shells,
    # ``voice`` included (the desktop notifier the tools use lives in
    # ``tools/notifier.py``; the voice pack plugs its speaker into it).
    # ``bench`` (LhassaBench, Wave E) joins this set: it is an adapter over the
    # existing swap points (agents/verify for scoring, llm/provider for the
    # subjects under test); a fixture-driven eval harness, not a world-facing
    # surface; so it must never reach back into a shell either.
    Rule(
        "adapter-isolation",
        frozenset({"harness", "tools", "agents", "remote", "health", "bench"}),
        frozenset(SHELLS),
    ),
    # Swap-axis independence: the harness adapter (agentic body) must not import
    # the model-provider interface (think-directly axis). The two axes swap
    # independently. The reverse edge (llm/router.py choosing a harness) is the
    # intentional bridge seam and is therefore NOT forbidden.
    Rule("swap-axis-independence", frozenset({"harness"}), frozenset({"llm"})),
    # The CV file-I/O seam (the lhassa-cv pack) is leaf infrastructure: "build on a
    # base CV, export a tailored .tex". Like the other inner layers it must never
    # reach out to a shell; the pack's shell slice lives under cv/surfaces/.
    Rule("cv-infra-isolation", frozenset({"cv"}), frozenset(SHELLS)),
    # The calendar file-I/O seam (RFC5545 ``.ics`` generation) is leaf
    # infrastructure exactly like ``cv``: pure stdlib, used BY a shell
    # (``notify/commands.py``'s ``/remind`` and ``/event``) but never reaching
    # back into one itself.
    Rule("calendar-infra-isolation", frozenset({"calendar"}), frozenset(SHELLS)),
    # The research pack's inner modules (evidence custody, assessments, the
    # research gates, note drafting, product adoption) are adapters over core,
    # llm, memory, security and tools; everything that composes a shell (the
    # /idea intake, chat command, seed, API, CLI, integrity hooks) lives in
    # ``research/surfaces/``.
    Rule("research-isolation", frozenset({"research"}), frozenset(SHELLS)),
    # ``record`` is the history contract (append-only event log, never-keep
    # policy): leaf infrastructure that sources write through. It must never
    # know a shell, a harness or a model.
    Rule(
        "record-isolation",
        frozenset({"record"}),
        frozenset(SHELLS) | {"harness", "llm", "agents", "tools", "core"},
    ),
    # The observers (system, sway, shell, files) read the machine and write to the
    # history through ``record``; they never act. Only their ``observe/surfaces/``
    # slice (the ``lhassa observe`` CLI) may compose a shell.
    Rule("observe-isolation", frozenset({"observe"}), frozenset(SHELLS)),
    # The Council pack's inner modules (client, policy, history, reads, writes,
    # governance, circles, capture parsing) are adapters over core, security and
    # tools; everything that composes a shell (the `lhassa council` CLI, the
    # /council command, the Telegram capture hook, the reminder action) lives in
    # ``council/surfaces/``.
    Rule("council-isolation", frozenset({"council"}), frozenset(SHELLS)),
    # The review engine (deterministic pre-flight rules and the hook adapters) is a
    # stdlib-only tool that must start fast inside a git hook; the `lhassa review`
    # CLI sub-app lives in cli/review_cmds.py, so the engine never imports a shell.
    Rule("review-isolation", frozenset({"review"}), frozenset(SHELLS)),
)

# Keystone leaf-infrastructure files: pure generic infrastructure that must not
# import ANY ``lhassa.*`` feature module (they sit at the very bottom).
KEYSTONE_FILES = ("registry.py", "plugins.py", "extensions.py")

# ── Capability packs ─────────────────────────────────────────────────────────
# A pack is a separate distribution under ``packages/lhassa-<x>/src/lhassa/<sub>``
# (see ``packages/README.md``). Two rules bind every pack on top of the layer
# rules above (which still apply to a pack by its subpackage name):
#
#   * core-never-imports-a-pack : nothing in the core tree (``lhassa/``) imports
#     a pack subpackage. Core reaches a pack only through a registry.
#   * pack-isolation           : a pack imports another pack only if the edge is
#     declared in PACK_DEPENDENCIES (and in that pack's pyproject).
#
# A pack's ``surfaces/`` subpackage is its own shell slice (API router, CLI
# sub-app, chat commands, actions that compose shells), so the shell-isolation
# rules do not apply to files under it; the two pack rules still do.
PACK_SURFACE_DIR = "surfaces"
PACK_DEPENDENCIES: dict[str, frozenset[str]] = {}

# Documented allowed exceptions; precise (source-file-suffix, imported-module)
# pairs that are intentionally permitted despite tripping a rule above.
#   plugins.py -> lhassa.config:
#     ``config`` is itself leaf infrastructure (pure configuration, not a feature
#     module), so the plugin loader reading ``Config`` does not break the keystone
#     rule. Whitelisted precisely so any *feature* import from a keystone still trips.
#   health/checks.py -> lhassa.notify.dispatch:
#     Etapa 2 unifies outbound alerts: ``health/checks.py``'s ``_notify`` fans a
#     check result out over EVERY configured notify channel (desktop is then just
#     one channel among Telegram/log/…) instead of hard-coding a desktop-only
#     ``notify-send`` call. ``health`` is an adapter and ``notify`` is a shell, so
#     this is a deliberate, precisely-keyed edge (the import is lazy, inside the
#     function body) rather than a general adapter -> shell coupling.
#   personal/secretary.py -> lhassa.org{,.management,.topology}:
#     The secretary module is SEED-SHAPED composition: it provisions the stable
#     ``personal`` department in the org chart and its canonical briefing flows;
#     exactly what the cv pack's ``cv/surfaces/seed.py`` does from its shell slice. The read-model
#     modules (``personal/agenda.py``, ``memory/checkins.py``) remain shell-free;
#     keying the exception on secretary.py alone keeps them that way.
#   security/approval.py -> lhassa.flows.{durable,projection}:
#     The durable flow-gate bridge: resolving a ``flow_gate`` approval must
#     commit the decision and the run cursor atomically and resume the approved
#     work, for every surface (API/CLI/chat) that resolves approvals. The import
#     is lazy (inside ``resolve()``), keyed to the exact two modules; any other
#     ``security`` -> ``flows`` edge still trips the guard.
#   personal/secretary.py -> lhassa.flows.{model,store}:
#     Same seed-shaped composition as its org edges above: provisioning the
#     canonical briefing flows needs the flow data model + store, not the engine.
ALLOWED_EXCEPTIONS: frozenset[tuple[str, str]] = frozenset(
    {
        ("plugins.py", "lhassa.config"),
        ("extensions.py", "lhassa.registry"),
        ("health/checks.py", "lhassa.notify.dispatch"),
        ("personal/secretary.py", "lhassa.org"),
        ("personal/secretary.py", "lhassa.org.management"),
        ("personal/secretary.py", "lhassa.org.topology"),
        ("security/approval.py", "lhassa.flows.durable"),
        ("security/approval.py", "lhassa.flows.projection"),
        ("personal/secretary.py", "lhassa.flows.model"),
        ("personal/secretary.py", "lhassa.flows.store"),
    }
)


# ── Import extraction (stdlib ast only) ──────────────────────────────────────
@dataclass
class ImportRecord:
    src_rel: str  # e.g. "core/step.py" (relative to the lhassa package root)
    src_sub: str  # top-level subpackage of the source ("core", or "(root)")
    module: str  # fully-resolved dotted module being imported
    tgt_sub: str  # top-level lhassa subpackage of the target, or "(non-lhassa)"
    src_pack: str = ""  # pack subpackage the source belongs to, "" for core


def _subpackage(parts: list[str]) -> str:
    """Top-level subpackage name for a dotted-path split as ``["lhassa", ...]``."""
    if not parts or parts[0] != "lhassa":
        return "(non-lhassa)"
    rest = parts[1:]
    return rest[0] if rest else "(root)"


def _package_parts(lhassa_root: Path, py_file: Path) -> list[str]:
    """Dotted parts of the *package* that contains ``py_file`` (the anchor used
    to resolve relative imports)."""
    rel = py_file.relative_to(lhassa_root)
    # The package is the directory containing the file.
    return ["lhassa", *rel.parent.parts]


def iter_import_records(lhassa_root: Path, py_file: Path) -> Iterator[ImportRecord]:
    src_rel = py_file.relative_to(lhassa_root).as_posix()
    src_sub = _subpackage(["lhassa", *py_file.relative_to(lhassa_root).parts])
    pkg_parts = _package_parts(lhassa_root, py_file)
    tree = ast.parse(py_file.read_text(encoding="utf-8"), str(py_file))
    for node in ast.walk(tree):
        modules: list[str] = []
        if isinstance(node, ast.Import):
            modules.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.level == 0:
                if node.module:
                    modules.append(node.module)
            else:
                # Relative import: strip (level-1) trailing parts from the package.
                anchor = pkg_parts[: len(pkg_parts) - (node.level - 1)]
                tail = node.module.split(".") if node.module else []
                modules.append(".".join(anchor + tail))
        for mod in modules:
            parts = mod.split(".")
            yield ImportRecord(
                src_rel=src_rel,
                src_sub=src_sub,
                module=mod,
                tgt_sub=_subpackage(parts),
            )


def _lhassa_root() -> Path:
    root = Path(__file__).resolve().parent.parent / "lhassa"
    assert root.is_dir(), f"could not locate lhassa package at {root}"
    return root


def _pack_lhassa_roots() -> list[Path]:
    """Every ``packages/*/src/lhassa`` directory (one per pack distribution)."""
    packages = Path(__file__).resolve().parent.parent / "packages"
    return sorted(p for p in packages.glob("*/src/lhassa") if p.is_dir())


def pack_subpackages() -> dict[str, Path]:
    """Pack subpackage name -> its directory, across all pack distributions."""
    out: dict[str, Path] = {}
    for root in _pack_lhassa_roots():
        for sub in root.iterdir():
            if sub.is_dir() and sub.name != "__pycache__":
                if sub.name in out:
                    raise AssertionError(f"two packs ship lhassa.{sub.name}")
                out[sub.name] = sub
    return out


def _py_files(root: Path) -> Iterator[Path]:
    for py_file in sorted(root.rglob("*.py")):
        if "__pycache__" not in py_file.parts:
            yield py_file


def all_import_records() -> list[ImportRecord]:
    records: list[ImportRecord] = []
    root = _lhassa_root()
    for py_file in _py_files(root):
        records.extend(iter_import_records(root, py_file))
    for pack_root in _pack_lhassa_roots():
        for py_file in _py_files(pack_root):
            for rec in iter_import_records(pack_root, py_file):
                rec.src_pack = rec.src_sub
                records.append(rec)
    return records


# ── The checker (pure, unit-testable in isolation below) ─────────────────────
@dataclass
class Violation:
    src_rel: str
    module: str
    rule: str

    def __str__(self) -> str:  # clear, actionable failure line
        return (
            f"lhassa/{self.src_rel}  imports  {self.module}  "
            f"→ violates rule '{self.rule}'"
        )


def find_violations(
    records: list[ImportRecord],
    rules: tuple[Rule, ...] = RULES,
    exceptions: frozenset[tuple[str, str]] = ALLOWED_EXCEPTIONS,
    keystone_files: tuple[str, ...] = KEYSTONE_FILES,
    packs: frozenset[str] | None = None,
    pack_deps: dict[str, frozenset[str]] | None = None,
) -> list[Violation]:
    """Return every forbidden edge, minus the documented allowed exceptions."""
    if packs is None:
        packs = frozenset(pack_subpackages())
    if pack_deps is None:
        pack_deps = PACK_DEPENDENCIES
    out: list[Violation] = []
    for rec in records:
        if (rec.src_rel, rec.module) in exceptions:
            continue
        # Keystone leaf rule: registry.py / plugins.py import no lhassa feature.
        if not rec.src_pack and rec.src_rel in keystone_files and rec.tgt_sub != "(non-lhassa)":
            out.append(Violation(rec.src_rel, rec.module, "keystone-leaf"))
            continue
        if rec.tgt_sub in packs and rec.tgt_sub != rec.src_pack:
            if not rec.src_pack:
                out.append(Violation(rec.src_rel, rec.module, "core-never-imports-a-pack"))
                continue
            if rec.tgt_sub not in pack_deps.get(rec.src_pack, frozenset()):
                out.append(Violation(rec.src_rel, rec.module, "pack-isolation"))
                continue
        in_surface = bool(rec.src_pack) and rec.src_rel.split("/")[1:2] == [PACK_SURFACE_DIR]
        if in_surface:
            continue
        for rule in rules:
            if rec.src_sub in rule.sources and rec.tgt_sub in rule.forbidden:
                out.append(Violation(rec.src_rel, rec.module, rule.name))
    return out


# ── The guard test ───────────────────────────────────────────────────────────
def test_no_forbidden_layer_crossings() -> None:
    """The whole point: the current tree obeys the layering, and any NEW
    forbidden edge fails this test with a message naming file → import → rule."""
    violations = find_violations(all_import_records())
    assert not violations, "Layer-boundary violations found:\n" + "\n".join(
        f"  - {v}" for v in violations
    )


def test_rules_reference_real_subpackages() -> None:
    """Guard against typos: every subpackage named in a rule must exist on disk
    (so a rule can never silently become a no-op)."""
    root = _lhassa_root()
    existing = {p.name for p in root.iterdir() if p.is_dir() and p.name != "__pycache__"}
    existing.add("dashboard")  # JS shell, lives outside the python package
    existing |= set(pack_subpackages())  # a layer may move into a pack
    named = {sub for rule in RULES for sub in (rule.sources | rule.forbidden)}
    missing = named - existing
    assert not missing, f"rule references non-existent subpackage(s): {sorted(missing)}"


# ── Self-test: prove the checker WOULD catch a violation ─────────────────────
def test_checker_flags_a_synthetic_forbidden_edge() -> None:
    """Feed the checker a synthetic forbidden edge (core → cli) and confirm it is
    flagged. This proves the guard has teeth and is not vacuously passing."""
    synthetic = [
        ImportRecord(
            src_rel="core/step.py",
            src_sub="core",
            module="lhassa.cli.app",
            tgt_sub="cli",
        )
    ]
    violations = find_violations(synthetic)
    assert len(violations) == 1
    assert violations[0].rule == "spine-isolation"
    assert "lhassa.cli.app" in str(violations[0])


def test_checker_honours_allowed_exceptions() -> None:
    """A whitelisted edge is NOT flagged, but the same source importing a
    DIFFERENT module in the forbidden package still is."""
    allowed = ImportRecord(
        src_rel="health/checks.py",
        src_sub="health",
        module="lhassa.notify.dispatch",
        tgt_sub="notify",
    )
    not_allowed = ImportRecord(
        src_rel="health/checks.py",
        src_sub="health",
        module="lhassa.notify.channels",
        tgt_sub="notify",
    )
    assert find_violations([allowed]) == []
    flagged = find_violations([not_allowed])
    assert len(flagged) == 1
    assert flagged[0].rule == "adapter-isolation"


def test_keystone_files_import_no_feature_module() -> None:
    """registry.py / plugins.py are leaf infrastructure: a synthetic feature
    import from either is flagged as 'keystone-leaf'."""
    synthetic = [
        ImportRecord(
            src_rel="registry.py",
            src_sub="(root)",
            module="lhassa.memory.facts",
            tgt_sub="memory",
        )
    ]
    flagged = find_violations(synthetic)
    assert len(flagged) == 1 and flagged[0].rule == "keystone-leaf"


# ── Pack rules: prove they have teeth ────────────────────────────────────────
def test_core_importing_a_pack_is_flagged() -> None:
    rec = ImportRecord(
        src_rel="core/step.py", src_sub="core", module="lhassa.demo.thing", tgt_sub="demo"
    )
    flagged = find_violations([rec], packs=frozenset({"demo"}), pack_deps={})
    assert [v.rule for v in flagged] == ["core-never-imports-a-pack"]


def test_undeclared_pack_to_pack_edge_is_flagged_declared_is_not() -> None:
    rec = ImportRecord(
        src_rel="alpha/x.py", src_sub="alpha", module="lhassa.beta.y", tgt_sub="beta",
        src_pack="alpha",
    )
    packs = frozenset({"alpha", "beta"})
    assert [v.rule for v in find_violations([rec], packs=packs, pack_deps={})] == [
        "pack-isolation"
    ]
    assert find_violations(
        [rec], packs=packs, pack_deps={"alpha": frozenset({"beta"})}
    ) == []


def test_pack_surface_may_compose_shells_but_pack_core_may_not() -> None:
    surface = ImportRecord(
        src_rel="cv/surfaces/api.py", src_sub="cv", module="lhassa.notify.dispatch",
        tgt_sub="notify", src_pack="cv",
    )
    inner = ImportRecord(
        src_rel="cv/tex.py", src_sub="cv", module="lhassa.notify.dispatch",
        tgt_sub="notify", src_pack="cv",
    )
    packs = frozenset({"cv"})
    assert find_violations([surface], packs=packs, pack_deps={}) == []
    assert [v.rule for v in find_violations([inner], packs=packs, pack_deps={})] == [
        "cv-infra-isolation"
    ]
