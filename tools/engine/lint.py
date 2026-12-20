"""Unified L1 (glossary/diegetic/anti-drift) & L2 (cross-doc ID integrity) Markdown/YAML linter."""

from __future__ import annotations

from pathlib import Path
import re

from tools.engine.loader import parse_frontmatter_text
from tools.engine.models import ENTITY_ID_RE, WorldData
from tools.engine.paths import CHAPTERS_REL, NARRATIVE_ANTI_DRIFT_PATHS, WRITING_CRAFT_REL, WORKFLOW_REL
from tools.engine.validators import Diagnostic


ID_REF_RE = ENTITY_ID_RE
DIALOGUE_RE = re.compile(r"“([^”]+)”|「([^」]+)」|『([^』]+)』")

# Anti-false-green gates on non-chapter narrative Markdown
BARE_CHAPTER_RE = re.compile(
    r"(?:第\s*\d+(?:\s*[-–~到至]\s*\d+)?\s*章|\bCh\.?\s*\d+(?:\s*[-–]\s*\d+)?\b|(?:上|中|下)卷\s*\d+\s*章)"
)
BARE_CH_WHITELIST_RE = re.compile(r"(?:前\s*(?:3|三|30|三十)\s*章|黄金\s*(?:3|三|30|三十)\s*章|第\s*1\s*章|单章|每章)")
PATCH_FOOTNOTE_RE = re.compile(r"(?:\bV[2-9]\.\d+[a-z]?\b|修订锚点|高潮去[^\n]{0,8}定稿)")
STRAY_MACRO_RE = re.compile(r"(?:<!--\s*(?:AUTO-GEN|ref:|/ref|layer:)|（\s*）|【\s*】)")


def _is_narrative_anti_drift_target(rel_posix: str) -> bool:
    for prefix in NARRATIVE_ANTI_DRIFT_PATHS:
        if rel_posix == prefix or rel_posix.startswith(f"{prefix}/"):
            return True
    return False


def scan_deprecated_terms(
    world: WorldData,
    paths: list[Path],
    root: Path,
    *,
    err_only: bool = False,
) -> list[Diagnostic]:
    """Scan Markdown/YAML files for glossary deprecated terms."""
    terms = [dep for dep in world.glossary.deprecated_terms if (not err_only or dep.severity == "err")]
    if not terms:
        return []
    diags: list[Diagnostic] = []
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
                    diags.append(
                        Diagnostic(
                            level="ERR" if dep.severity == "err" else "WARN",
                            code=f"L1-DEPRECATED({dep.adr_id or 'GLOSSARY'})",
                            message=f"疑似命中已废弃口径 `{dep.pattern}`：{dep.reason}（建议改为：{dep.replacement}）",
                            path=rel,
                            line=lineno,
                        )
                    )
    return diags


def lint_markdown_files(
    world: WorldData,
    paths: list[Path],
    root: Path,
    *,
    strict_id_existence: bool = False,
    strict_anti_drift: bool = False,
) -> list[Diagnostic]:
    """Run L1 style/deprecated/anti-drift checks and optional L2 ID existence checks."""
    diags: list[Diagnostic] = []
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

    anti_drift_level = "ERR" if strict_anti_drift else "WARN"

    for md_path in paths:
        if not md_path.exists() or md_path.is_dir():
            continue
        rel = md_path.relative_to(root).as_posix() if md_path.is_relative_to(root) else md_path.as_posix()
        is_writing_guide = rel in (WRITING_CRAFT_REL, WORKFLOW_REL)
        is_beat_sheet = rel.endswith('-beats.md') or '逐章细纲' in rel
        is_chapter = rel.startswith(f"{CHAPTERS_REL}/")
        is_anti_drift_doc = _is_narrative_anti_drift_target(rel)

        raw_text = md_path.read_text(encoding="utf-8")
        fm_meta, body_text, start_line = parse_frontmatter_text(raw_text)

        present_ids: set[str] = set()
        if isinstance(fm_meta.get("pov"), str) and fm_meta["pov"]:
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
            active_forbidden = [(cname, kw) for cname, kws in forbidden_by_char.values() for kw in kws]

        in_code_fence = False
        for offset, line in enumerate(body_text.splitlines()):
            lineno = start_line + offset
            if line.lstrip().startswith("```"):
                in_code_fence = not in_code_fence
                continue
            if in_code_fence:
                continue

            # L1-A: Deprecated terms (enforce on WRITING_CRAFT.md too; skip WORKFLOW.md CLI runbook)
            if rel != WORKFLOW_REL:
                for dep in world.glossary.deprecated_terms:
                    if re.search(dep.pattern, line):
                        diags.append(
                            Diagnostic(
                                level="ERR" if dep.severity == "err" else "WARN",
                                code=f"L1-DEPRECATED({dep.adr_id or 'GLOSSARY'})",
                                message=f"疑似命中已废弃口径 `{dep.pattern}`：{dep.reason}（建议改为：{dep.replacement}）",
                                path=rel,
                                line=lineno,
                            )
                        )

                # L1-A2: Deprecated trial names
                for tid, canonical_name, dep_name in deprecated_trial_names:
                    if dep_name in line:
                        diags.append(
                            Diagnostic(
                                level="WARN",
                                code=f"L1-DEPRECATED-TRIAL({tid})",
                                message=f"疑似使用已废弃试炼名 `{dep_name}`，正典名为 `{canonical_name}`",
                                path=rel,
                                line=lineno,
                            )
                        )

            # L1-A3: Real-realm chapter Chinese alias check (raw ID isolation handled by chapters.py)
            if is_chapter and fm_meta.get("realm") == "real":
                for iid, term in sim_item_terms:
                    if term in line:
                        diags.append(
                            Diagnostic(
                                level="WARN",
                                code="L1-REAL-REALM-SIM-ITEM",
                                message=f"真实世界章节疑似使用模拟道具 `{term}`（{iid}），模拟道具在真实世界失效",
                                path=rel,
                                line=lineno,
                            )
                        )

            # L1-B: Dialogue checks (skip writing guide meta-table examples)
            if not is_writing_guide:
                for m in DIALOGUE_RE.finditer(line):
                    speech = next(g for g in m.groups() if g is not None)
                    for code_m in ID_REF_RE.finditer(speech):
                        diags.append(
                            Diagnostic(
                                level="WARN",
                                code="L1-DIEGETIC-CODE-IN-DIALOGUE",
                                message=f"角色对话中出现编号 `{code_m.group(1)}`，建议改为具象俗名",
                                path=rel,
                                line=lineno,
                            )
                        )
                    for sname in skill_names:
                        if sname in speech:
                            diags.append(
                                Diagnostic(
                                    level="WARN",
                                    code="L1-SKILL-NAME-IN-DIALOGUE",
                                    message=f"角色对话疑似直呼技能全称 `{sname}`，建议改为动作化俗名表达",
                                    path=rel,
                                    line=lineno,
                                )
                            )
                    for cname, kw in active_forbidden:
                        if re.search(re.escape(kw), speech):
                            diags.append(
                                Diagnostic(
                                    level="WARN",
                                    code="L1-FORBIDDEN-SPEECH",
                                    message=f"对话疑似命中角色 {cname} 的禁词 `{kw}`",
                                    path=rel,
                                    line=lineno,
                                )
                            )

            # Anti-drift gates on outlines / trials / characters / writing guide
            if is_anti_drift_doc:
                # 1. Stray HTML macros or half-edited empty brackets
                for sm in STRAY_MACRO_RE.finditer(line):
                    diags.append(
                        Diagnostic(
                            level="ERR" if "<!--" in sm.group(0) else anti_drift_level,
                            code="ANTI-DRIFT-RESIDUE",
                            message=f"检测到残留宏或空括号 `{sm.group(0)}`",
                            path=rel,
                            line=lineno,
                        )
                    )
                # 2. Bare hardcoded chapter numbers (strip inline code spans first; exempt author guide)
                line_no_code = re.sub(r"`[^`]+`", "", line)
                for bm in ([] if (is_writing_guide or is_beat_sheet) else BARE_CHAPTER_RE.finditer(line_no_code)):
                    hit = bm.group(0)
                    if not BARE_CH_WHITELIST_RE.search(hit):
                        diags.append(
                            Diagnostic(
                                level=anti_drift_level,
                                code="ANTI-DRIFT-BARE-CH",
                                message=f"叙事源码含硬编码章号 `{hit}`，建议改用语义 ID 并在 dist/reader/ 自动展开",
                                path=rel,
                                line=lineno,
                            )
                        )
                # 3. Version patch footnotes (V4.x / 修订锚点)
                for pm in PATCH_FOOTNOTE_RE.finditer(line):
                    diags.append(
                        Diagnostic(
                            level=anti_drift_level,
                            code="ANTI-DRIFT-PATCH-NOTE",
                            message=f"检测到版本补丁尾注 `{pm.group(0)}`，请将修订原地融合至正文",
                            path=rel,
                            line=lineno,
                        )
                    )

            # L2: Entity ID existence check (skip writing guide meta-table)
            if strict_id_existence and not is_writing_guide:
                for m in ID_REF_RE.finditer(line):
                    ref_id = m.group(1)
                    if ref_id not in known_ids:
                        diags.append(
                            Diagnostic(
                                level="ERR",
                                code="L2-UNKNOWN-ENTITY-ID",
                                message=f"引用了未在 canon/ 注册的编号 `{ref_id}`",
                                path=rel,
                                line=lineno,
                            )
                        )

    return diags
