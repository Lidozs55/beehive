"""L1 (glossary/diegetic/deprecated advisory warnings) & L2 (cross-doc ID integrity) Markdown linter."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import re

import yaml

from engine.paths import CHAPTERS_REL
from engine.schema import ENTITY_ID_RE, WorldData


ID_REF_RE = ENTITY_ID_RE
DIALOGUE_RE = re.compile(r"“([^”]+)”|「([^」]+)」|『([^』]+)』")


@dataclass
class LintFinding:
    level: str  # ERR | WARN
    path: str
    line: int
    rule: str
    message: str


def scan_deprecated_terms(
    world: WorldData,
    paths: list[Path],
    root: Path,
    *,
    err_only: bool = False,
) -> list[LintFinding]:
    """Scan Markdown/YAML files for glossary deprecated terms (shared by lint and audit-sync)."""
    terms = [
        dep for dep in world.glossary.deprecated_terms if (not err_only or dep.severity == "err")
    ]
    if not terms:
        return []
    findings: list[LintFinding] = []
    for fpath in paths:
        if not fpath.exists() or fpath.is_dir():
            continue
        rel = fpath.relative_to(root).as_posix() if fpath.is_relative_to(root) else fpath.as_posix()
        is_yaml = fpath.suffix in (".yaml", ".yml")
        for lineno, line in enumerate(fpath.read_text(encoding="utf-8").splitlines(), start=1):
            if is_yaml and line.lstrip().startswith("#"):
                continue
            for dep in terms:
                if re.search(dep.pattern, line):
                    findings.append(
                        LintFinding(
                            level="ERR" if dep.severity == "err" else "WARN",
                            path=rel,
                            line=lineno,
                            rule=f"L1-DEPRECATED({dep.adr_id or 'GLOSSARY'})",
                            message=f"疑似命中已废弃口径 `{dep.pattern}`：{dep.reason}（建议改为：{dep.replacement}）",
                        )
                    )
    return findings


def lint_markdown_files(
    world: WorldData,
    paths: list[Path],
    root: Path,
    *,
    strict_id_existence: bool = False,
) -> list[LintFinding]:
    """Run advisory L1 style/deprecated checks (WARN/ERR) and optional L2 ID existence checks."""
    findings: list[LintFinding] = []
    known_ids = world.all_known_ids()
    skill_names = [s.name for s in world.skills.values() if len(s.name) >= 2]
    real_gear_names = {
        nm for g in world.gear.values() for nm in (g.name, g.diegetic_alias) if nm
    }
    sim_item_terms = [
        (it.id, term)
        for it in world.items.values()
        for term in dict.fromkeys(t for t in (it.name, it.diegetic_alias) if t and len(t) >= 3)
        if term not in real_gear_names
    ]
    deprecated_trial_names = [
        (t.id, t.name, dep_name)
        for t in world.trials.values()
        for dep_name in t.deprecated_names
        if dep_name
    ]
    forbidden_by_char = {
        cid: (c.name, [kw for kw in c.forbidden_keywords if kw])
        for cid, c in world.characters.items()
        if any(c.forbidden_keywords)
    }

    for md_path in paths:
        if not md_path.exists() or md_path.is_dir():
            continue
        rel = md_path.relative_to(root).as_posix() if md_path.is_relative_to(root) else md_path.as_posix()
        lines = md_path.read_text(encoding="utf-8").splitlines()
        in_frontmatter = False
        fm_lines: list[str] = []
        fm_meta: dict[str, object] = {}

        # Scope forbidden_keywords to scene characters when frontmatter lists them
        active_forbidden: list[tuple[str, str]] = [
            (cname, kw) for cname, kws in forbidden_by_char.values() for kw in kws
        ]

        for lineno, line in enumerate(lines, start=1):
            if lineno == 1 and line.strip() == "---":
                in_frontmatter = True
                continue
            if in_frontmatter:
                if line.strip() == "---":
                    in_frontmatter = False
                    try:
                        fm_meta = yaml.safe_load("\n".join(fm_lines)) or {}
                    except yaml.YAMLError:
                        fm_meta = {}
                    present_ids = set()
                    if isinstance(fm_meta.get("pov"), str):
                        present_ids.add(fm_meta["pov"])
                    if isinstance(fm_meta.get("characters_present"), list):
                        present_ids.update(c for c in fm_meta["characters_present"] if isinstance(c, str))
                    if present_ids:
                        active_forbidden = [
                            (cname, kw)
                            for cid, (cname, kws) in forbidden_by_char.items()
                            if cid in present_ids
                            for kw in kws
                        ]
                else:
                    fm_lines.append(line)
                continue

            # L1-A: Deprecated terms / obsolete rules
            for dep in world.glossary.deprecated_terms:
                if re.search(dep.pattern, line):
                    findings.append(
                        LintFinding(
                            level="ERR" if dep.severity == "err" else "WARN",
                            path=rel,
                            line=lineno,
                            rule=f"L1-DEPRECATED({dep.adr_id or 'GLOSSARY'})",
                            message=f"疑似命中已废弃口径 `{dep.pattern}`：{dep.reason}（建议改为：{dep.replacement}）",
                        )
                    )

            # L1-A2: Deprecated trial names from data/trials/*.md
            for tid, canonical_name, dep_name in deprecated_trial_names:
                if dep_name in line:
                    findings.append(
                        LintFinding(
                            level="WARN",
                            path=rel,
                            line=lineno,
                            rule=f"L1-DEPRECATED-TRIAL({tid})",
                            message=f"疑似使用已废弃试炼名 `{dep_name}`，正典名为 `{canonical_name}`",
                        )
                    )

            # L1-A3: Real-realm chapter check (simulated items IT-* and their Chinese aliases do not function in real world)
            if fm_meta.get("realm") == "real" and rel.startswith(f"{CHAPTERS_REL}/"):
                for sim_it in re.finditer(r"(?<![A-Za-z0-9_-])((?:IT|TTI|SK)-\d{3,}|SK-SIG-\d{2,})(?![A-Za-z0-9_-])", line):
                    findings.append(
                        LintFinding(
                            level="WARN",
                            path=rel,
                            line=lineno,
                            rule="L1-REAL-REALM-SIM-ITEM",
                            message=f"真实世界章节出现模拟道具编号 `{sim_it.group(1)}`，模拟道具在真实世界失效，请改用对应 TG-* 实体装具",
                        )
                    )
                for iid, term in sim_item_terms:
                    if term in line:
                        findings.append(
                            LintFinding(
                                level="WARN",
                                path=rel,
                                line=lineno,
                                rule="L1-REAL-REALM-SIM-ITEM",
                                message=f"真实世界章节疑似使用模拟道具 `{term}`（{iid}），模拟道具在真实世界失效",
                            )
                        )
            if fm_meta.get("realm") in ("sim", "trial") and rel.startswith(f"{CHAPTERS_REL}/"):
                for real_tg in re.finditer(r"(?<![A-Za-z0-9_-])(TG-\d{2,})(?![A-Za-z0-9_-])", line):
                    findings.append(
                        LintFinding(
                            level="WARN",
                            path=rel,
                            line=lineno,
                            rule="L1-SIM-REALM-REAL-GEAR",
                            message=f"模拟/试炼章节出现真实界装具编号 `{real_tg.group(1)}`，请核对是否为跨界对照语境",
                        )
                    )

            # L1-B: Dialogue check - advisory warning against direct code/skill-name/forbidden callouts
            for m in DIALOGUE_RE.finditer(line):
                speech = next(g for g in m.groups() if g is not None)
                for code_m in ID_REF_RE.finditer(speech):
                    findings.append(
                        LintFinding(
                            level="WARN",
                            path=rel,
                            line=lineno,
                            rule="L1-DIEGETIC-CODE-IN-DIALOGUE",
                            message=f"角色对话中出现编号 `{code_m.group(1)}`，建议改为具象俗名",
                        )
                    )
                for sname in skill_names:
                    if sname in speech:
                        findings.append(
                            LintFinding(
                                level="WARN",
                                path=rel,
                                line=lineno,
                                rule="L1-SKILL-NAME-IN-DIALOGUE",
                                message=f"角色对话疑似直呼技能全称 `{sname}`，建议改为动作化俗名表达",
                            )
                        )
                for cname, kw in active_forbidden:
                    if re.search(re.escape(kw), speech):
                        findings.append(
                            LintFinding(
                                level="WARN",
                                path=rel,
                                line=lineno,
                                rule="L1-FORBIDDEN-SPEECH",
                                message=f"对话疑似命中角色 {cname} 的禁词 `{kw}`",
                            )
                        )

            # L2: Entity ID existence check (enabled when --strict-ids is explicitly requested)
            if strict_id_existence:
                for m in ID_REF_RE.finditer(line):
                    ref_id = m.group(1)
                    if ref_id not in known_ids:
                        findings.append(
                            LintFinding(
                                level="ERR",
                                path=rel,
                                line=lineno,
                                rule="L2-UNKNOWN-ENTITY-ID",
                                message=f"引用了未在 data/entities/ 注册的编号 `{ref_id}`",
                            )
                        )

    return findings
