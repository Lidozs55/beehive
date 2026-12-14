"""L1 (glossary/diegetic/deprecated advisory warnings) & L2 (cross-doc ID integrity) Markdown linter."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import re

from engine.schema import WorldData


ID_REF_RE = re.compile(
    r"(?<![A-Za-z0-9_-])(IT-\d{3}|SK-\d{3}|RN-CUSTOM-\d{2}|RN-\d{3}|TG-\d{2}|SP-\d{2}|BLD-[A-Z0-9-]+|TTI-\d{3}|ART-\d{2})(?![A-Za-z0-9_-])"
)
DIALOGUE_RE = re.compile(r"“([^”]+)”|「([^」]+)」")


@dataclass
class LintFinding:
    level: str  # ERR | WARN
    path: str
    line: int
    rule: str
    message: str


def lint_markdown_files(
    world: WorldData,
    paths: list[Path],
    root: Path,
    *,
    strict_id_existence: bool = False,
) -> list[LintFinding]:
    """Run advisory L1 style/deprecated checks (WARN) and optional L2 ID existence checks."""
    findings: list[LintFinding] = []
    known_ids = world.all_entity_ids()
    skill_names = [s.name for s in world.skills.values() if len(s.name) >= 3]
    deprecated_trial_names = [
        (t.id, t.name, dep_name)
        for t in world.trials.values()
        for dep_name in t.deprecated_names
        if dep_name
    ]
    forbidden_speech = [
        (c.name, pat)
        for c in world.characters.values()
        for pat in c.forbidden_speech_patterns
        if pat
    ]

    for md_path in paths:
        if not md_path.exists() or md_path.is_dir():
            continue
        rel = str(md_path.relative_to(root)) if md_path.is_relative_to(root) else str(md_path)
        lines = md_path.read_text(encoding="utf-8").splitlines()
        in_frontmatter = False

        for lineno, line in enumerate(lines, start=1):
            if lineno == 1 and line.strip() == "---":
                in_frontmatter = True
                continue
            if in_frontmatter:
                if line.strip() == "---":
                    in_frontmatter = False
                continue

            # L1-A: Deprecated terms / obsolete rules (advisory WARN)
            for dep in world.glossary.deprecated_terms:
                if re.search(dep.pattern, line):
                    findings.append(
                        LintFinding(
                            level="WARN",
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

            # L1-B: Dialogue check - advisory warning against direct code/skill-name/forbidden callouts
            for m in DIALOGUE_RE.finditer(line):
                speech = m.group(1) if m.group(1) is not None else m.group(2)
                code_m = ID_REF_RE.search(speech)
                if code_m:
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
                for cname, pat in forbidden_speech:
                    if pat in speech:
                        findings.append(
                            LintFinding(
                                level="WARN",
                                path=rel,
                                line=lineno,
                                rule="L1-FORBIDDEN-SPEECH",
                                message=f"对话疑似命中角色 {cname} 的禁语 `{pat}`",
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
