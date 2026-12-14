"""L1 (glossary/diegetic/deprecated advisory warnings) & L2 (cross-doc ID integrity) Markdown linter."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import re

from engine.schema import WorldData


ID_REF_RE = re.compile(r"\b(IT-\d{3}|SK-\d{3}|RN-\d{3}|TG-\d{2}|SP-\d{2}|BLD-\d{2})\b")
DIALOGUE_RE = re.compile(r"“([^”]+)”")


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

    for md_path in paths:
        if not md_path.exists() or md_path.is_dir():
            continue
        rel = str(md_path.relative_to(root)) if md_path.is_relative_to(root) else str(md_path)
        lines = md_path.read_text(encoding="utf-8").splitlines()

        for lineno, line in enumerate(lines, start=1):
            # L1-A: Deprecated terms / obsolete trial names / obsolete rules (advisory WARN)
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

            # L1-B: Dialogue check - advisory warning against direct code/skill-name callouts
            for m in DIALOGUE_RE.finditer(line):
                speech = m.group(1)
                if re.search(r"\b(IT|SK|RN|TG|SP|BLD)-\d+\b", speech):
                    findings.append(
                        LintFinding(
                            level="WARN",
                            path=rel,
                            line=lineno,
                            rule="L1-DIEGETIC-CODE-IN-DIALOGUE",
                            message=f"角色对话中出现编号 `{m.group(0)}`，建议改为具象俗名",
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

            # L2: Entity ID existence check (enabled when --strict is explicitly requested)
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
