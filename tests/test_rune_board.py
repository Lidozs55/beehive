"""七区蜂巢符文板（L=3 / L=4）物理、拓扑、同步波前与 SSOT 联调不变量测试。"""
from pathlib import Path
import pytest
import yaml
from pydantic import ValidationError

from engine.graph import foreshadow_radar
from engine.lint import ID_REF_RE
from engine.rune_board import (
    DIRS,
    BoardSlot,
    CellSpec,
    HoneycombBoard,
    PlacedRune,
    classify_port_pattern,
    demo_triple_resonance_layout,
    opposite_dir,
    resolve_slots,
    simulate_board,
    simulate_slots,
)
from engine.schema import Foreshadowing, Rune, load_world

REPO_ROOT = Path(__file__).resolve().parents[1]


def test_honeycomb_board_l3_geometry():
    board = HoneycombBoard(side_len=3)
    assert len(board.center_cells) == 19
    assert board.total_cells == 133
    for ch, cells in board.sector_cells.items():
        assert len(cells) == 19
        assert len(board.border_cells(ch)) == 3


def test_benzene_port_classification():
    assert classify_port_pattern((0, 1)) == "邻"
    assert classify_port_pattern((0, 2)) == "间"
    assert classify_port_pattern((0, 3)) == "对"
    assert classify_port_pattern((0, 1, 2, 3)) == "邻"
    assert classify_port_pattern((0, 1, 2, 4)) == "间"
    assert classify_port_pattern((0, 1, 3, 4)) == "对"
    assert classify_port_pattern((0, 1, 2)) == "连"
    assert classify_port_pattern((0, 2, 4)) == "均"
    assert classify_port_pattern((0, 1, 3)) == "偏"


def test_triple_resonance_group_a_b_l3_and_l4_and_all_t3_patterns():
    for side_len in (3, 4):
        board = HoneycombBoard(side_len=side_len)
        for group, marker in (("A", "均位A"), ("B", "均位B")):
            for ports in ((0, 1, 2), (0, 2, 4), (0, 1, 3)):
                layout = demo_triple_resonance_layout(group=group, board=board, target_ports=ports)
                res = simulate_board(layout, board)
                assert res.valid and not res.errors, f"L={side_len} {group} {ports}: {res.errors}"
                assert len(res.unpowered) == 0
                assert any(marker in r for r in res.resonances)


def test_synchronous_wavefront_order_independence():
    board = HoneycombBoard(side_len=3)
    layout = demo_triple_resonance_layout("A", board=board)
    res_fwd = simulate_board(layout, board)
    res_rev = simulate_board(list(reversed(layout)), board)
    assert res_fwd.valid and res_rev.valid
    assert set(res_fwd.activated.keys()) == set(res_rev.activated.keys())
    assert res_fwd.flows == res_rev.flows
    assert res_fwd.resonances == res_rev.resonances


def test_border_forbids_t2_t3_and_duplicate_or_dual_center_ports():
    board = HoneycombBoard(side_len=3)
    # 1. 严禁跨扇区放置
    spirit_cell = next(iter(board.sector_cells["精神"]))
    res = simulate_board([PlacedRune("RN-043", "坚韧", "高等", spirit_cell, (0, 2, 4))], board)
    assert not res.valid and any("跨扇区" in e for e in res.errors)

    # 2. 紧邻中央区边界格严禁放中等或高等符文（必须放初等转化符文）
    border_cell = next(iter(board.border_cells("精神")))
    res2 = simulate_board([PlacedRune("RN-011", "精神", "高等", border_cell, (0, 2, 4))], board)
    assert not res2.valid and any("仅允许装配初等符文" in e for e in res2.errors)

    res2b = simulate_board([PlacedRune("RN-006", "精神", "中等", border_cell, (0, 1, 2, 3))], board)
    assert not res2b.valid and any("仅允许装配初等符文" in e for e in res2b.errors)

    # 3. 禁止重复端口绕过
    inner_cell = next(iter(board.sector_cells["精神"] - board.border_cells("精神")))
    res3 = simulate_board([PlacedRune("RN-001", "精神", "初等", inner_cell, (0, 0, 1))], board)
    assert not res3.valid

    # 4. 禁止边界初等符文双口面向中央区
    dual_border = next(
        c for c in board.border_cells("精神") if len(board.center_facing_dirs(c)) >= 2
    )
    cdirs = board.center_facing_dirs(dual_border)
    res4 = simulate_board([PlacedRune("RN-001", "精神", "初等", dual_border, (cdirs[0], cdirs[1]))], board)
    assert not res4.valid and any("不可双口同时面向中央区" in e for e in res4.errors)


def test_tier2_requires_simultaneous_two_inputs():
    board = HoneycombBoard(side_len=3)
    b0 = sorted(board.border_cells("精神"))[0]
    in_d = board.center_facing_dirs(b0)[0]
    t2_cell = None
    out_d = None
    for d, (dq, dr) in enumerate(DIRS):
        if d in board.center_facing_dirs(b0):
            continue
        nb = (b0[0] + dq, b0[1] + dr)
        if nb in board.sector_cells["精神"] and nb not in board.border_cells("精神"):
            t2_cell = nb
            out_d = d
            break
    assert t2_cell is not None and out_d is not None
    nb_in = opposite_dir(out_d)
    t2_ports = tuple(sorted({nb_in, (nb_in + 1) % 6, (nb_in + 2) % 6, (nb_in + 3) % 6}))
    placements = [
        PlacedRune("RN-001", "精神", "初等", b0, (in_d, out_d)),
        PlacedRune("RN-006", "精神", "中等", t2_cell, t2_ports),
    ]
    res = simulate_board(placements, board)
    assert res.valid
    assert b0 in res.activated
    assert t2_cell in res.unpowered


def test_ssot_runes_and_chinese_lint_and_foreshadow_radar():
    world = load_world(REPO_ROOT)
    # 校验真实 runes.yaml 中均位 A/B 六枚核心高等符文均已合法注册为 均 构型
    for rid in ("RN-011", "RN-022", "RN-033", "RN-044", "RN-055", "RN-066"):
        assert world.runes[rid].grade == "高等"
        assert world.runes[rid].port_pattern == "均"
    # 中文无空格语境下必须命中实体 ID
    assert ID_REF_RE.findall("“把IT-001递给我”") == ["IT-001"]
    assert ID_REF_RE.findall("他拿出IT-999和BLD-LU-01看了一眼") == ["IT-999", "BLD-LU-01"]
    # 未写正文前 open 伏笔的 resolved_ch 为空，超目标回收章应正确报 OVERDUE，而 intentionally_open 永不误报
    overdue_ids = {a["id"] for a in foreshadow_radar(world, max(ev.chapter_end for ev in world.events)) if a["level"] == "OVERDUE"}
    assert "F-SYS-0" in overdue_ids and "F-7-16" not in overdue_ids


def test_cell_spec_first_class_geometry():
    board = HoneycombBoard(side_len=3)
    assert len(board.cells) == 133
    for c in board.center_cells:
        spec = board.cell_spec(c)
        assert isinstance(spec, CellSpec)
        assert spec.zone == "CENTER"
        assert spec.is_conversion_border is False
    for ch, cells in board.sector_cells.items():
        border_specs = [board.cells[c] for c in cells if board.cells[c].is_conversion_border]
        assert len(border_specs) == 3
        assert {s.coord for s in border_specs} == board.border_cells(ch)
    assert board.cell_spec((99, 99)) is None


def test_simulate_slots_group_a_with_real_world_runes():
    world = load_world(REPO_ROOT)
    board = HoneycombBoard(side_len=3)

    # 按 (channel, port_pattern) 索引真实 data/entities/runes.yaml 中的初等符文
    real_t1_by_key = {}
    for r in world.runes.values():
        if r.grade == "初等":
            real_t1_by_key.setdefault((r.channel, r.port_pattern), r.id)

    # 基于示范几何布局转为最小化 BoardSlot（全部引用真实 SSOT rune_id，不重复传 channel/grade）
    demo_layout = demo_triple_resonance_layout(group="A", board=board, target_ports=(0, 2, 4))
    slots = []
    for p in demo_layout:
        if p.grade == "高等":
            assert p.rune_id in ("RN-011", "RN-022", "RN-033")
            slots.append(BoardSlot(rune_id=p.rune_id, coord=p.coord, ports=p.ports))
        else:
            real_id = real_t1_by_key[(p.channel, p.pattern)]
            slots.append(BoardSlot(rune_id=real_id, coord=p.coord, ports=p.ports))

    resolved = resolve_slots(slots, world)
    assert len(resolved) == len(slots)
    assert {r.rune_id for r in resolved if r.grade == "高等"} == {"RN-011", "RN-022", "RN-033"}

    res = simulate_slots(slots, world, board=board)
    assert res.valid and not res.errors, f"simulate_slots errors: {res.errors}"
    assert len(res.unpowered) == 0
    assert any("均位A" in r for r in res.resonances)

    # 未知 rune_id 与端口构型不匹配均应被精准拦截
    bad_id_res = simulate_slots([BoardSlot("RN-999", slots[0].coord, (0, 1))], world, board=board)
    assert not bad_id_res.valid and any("未在" in e for e in bad_id_res.errors)

    # RN-011 为 均 构型，传 连 构型 (0, 1, 2) 应报错
    t3_coord = next(p.coord for p in resolved if p.rune_id == "RN-011")
    bad_pat_res = simulate_slots([BoardSlot("RN-011", t3_coord, (0, 1, 2))], world, board=board)
    assert not bad_pat_res.valid and any("端口构型不匹配" in e for e in bad_pat_res.errors)


def test_rune_computed_fields_and_ssot_derivation():
    world = load_world(REPO_ROOT)
    assert len(world.runes) == 69

    # 原始 runes.yaml 中不应存在冗余存储的 tier / io_spec
    raw_runes = yaml.safe_load((REPO_ROOT / "data" / "entities" / "runes.yaml").read_text(encoding="utf-8"))
    assert len(raw_runes) == 69
    for entry in raw_runes:
        assert "tier" not in entry
        assert "io_spec" not in entry
        assert "grade" in entry

    expected_map = {
        "初等": ("R1", "1进1出"),
        "中等": ("R2", "2进2出"),
        "高等": ("R3", "3进0出"),
    }
    for r in world.runes.values():
        exp_tier, exp_io = expected_map[r.grade]
        assert r.tier == exp_tier
        assert r.io_spec == exp_io
        dumped = r.model_dump()
        assert dumped["tier"] == exp_tier
        assert dumped["io_spec"] == exp_io

    # 只读校验
    sample = world.runes["RN-011"]
    with pytest.raises(AttributeError):
        sample.tier = "R1"  # type: ignore[misc]

    # 仍应校验 port_pattern 与 grade 的合法性
    with pytest.raises(ValidationError):
        Rune(
            id="RN-BAD",
            name="非法构型",
            diegetic_alias="非法构型",
            grade="高等",
            channel="精神",
            port_pattern="邻",
            manufacturing_source="queen_fab",
        )


def test_foreshadowing_event_id_dynamic_resolution_and_integrity():
    world = load_world(REPO_ROOT)
    ev_map = world.events_by_id()

    # 核心伏笔已改为引用 Event ID 并动态解析为事件章区间端点
    f_714 = world.foreshadowing["F-7-14"]
    assert f_714.planted_event == "EV-V3-003A"
    assert f_714.payoff_event == "EV-V3-005"
    assert f_714.resolve_planted_ch(ev_map) == ev_map["EV-V3-003A"].chapter_start
    assert f_714.resolve_payoff_ch(ev_map) == ev_map["EV-V3-005"].chapter_end

    assert world.foreshadowing["F-7-13"].payoff_event == "EV-V3-003B"
    assert world.foreshadowing["F-SYS-0"].payoff_event == "EV-V2-003"
    assert world.foreshadowing["F-7-15"].payoff_event == "EV-V3-003A2"
    assert world.foreshadowing["F-LAB0-1"].payoff_event == "EV-V3-004"

    # 动态跳转测试：修改 Event 章区间后，伏笔解析章号自动同步变化
    shifted_ev_a = ev_map["EV-V3-003A"].model_copy(update={"chapter_start": 850, "chapter_end": 870})
    shifted_ev_b = ev_map["EV-V3-003B"].model_copy(update={"chapter_start": 900, "chapter_end": 940})
    shifted_map = {**ev_map, "EV-V3-003A": shifted_ev_a, "EV-V3-003B": shifted_ev_b}
    assert f_714.resolve_planted_ch(shifted_map) == 850
    assert world.foreshadowing["F-7-13"].resolve_payoff_ch(shifted_map) == 940

    # 精确章号回退测试：未绑定事件 ID 的伏笔仍返回精确章号
    f_702 = world.foreshadowing["F-7-2"]
    assert f_702.planted_event is None
    assert f_702.resolve_planted_ch(ev_map) == 68

    # 引用完整性测试：悬空 Event ID 必须被 validate_references() 捕获
    bad_fs = Foreshadowing(
        id="F-BAD-REF",
        title="悬空事件测试",
        evidence_tier="E1",
        planted_event="EV-DOES-NOT-EXIST",
        payoff_event="EV-ALSO-MISSING",
        truth_author_only="test",
    )
    bad_world = world.model_copy(update={"foreshadowing": {**world.foreshadowing, bad_fs.id: bad_fs}})
    errs = bad_world.validate_references()
    assert any("EV-DOES-NOT-EXIST" in e for e in errs)
    assert any("EV-ALSO-MISSING" in e for e in errs)


def test_cross_sector_port_shorting_rejected():
    """Active outflow port pointing into an adjacent cell of a different sector must be rejected."""
    from engine.rune_board import DIRS
    board = HoneycombBoard(side_len=3)
    pair = None
    for ch1 in board.sector_cells:
        for c1 in board.border_cells(ch1):
            center_d = next((d for d, (dq, dr) in enumerate(DIRS) if (c1[0] + dq, c1[1] + dr) in board.center_cells), None)
            if center_d is None:
                continue
            for d, (dq, dr) in enumerate(DIRS):
                nb = (c1[0] + dq, c1[1] + dr)
                if nb in board.cells and board.cells[nb].zone != "CENTER" and board.cells[nb].zone != ch1:
                    pair = (ch1, c1, center_d, d, board.cells[nb].zone, nb, (d + 3) % 6)
                    break
            if pair:
                break
        if pair:
            break
    assert pair is not None
    ch1, c1, center_d, out_d, ch2, c2, in_d = pair
    placements = [
        PlacedRune("R1", ch1, "初等", c1, (center_d, out_d)),
        PlacedRune("R2", ch2, "初等", c2, (in_d, (in_d + 1) % 6)),
    ]
    res = simulate_board(placements, board=board)
    assert not res.valid
    assert any("跨扇区对向端口短接" in e for e in res.errors)


def test_l4_board_default_intake_limit_scales_with_side_len():
    """For L>=4 boards, default max_central_intakes_per_sector should scale to side_len."""
    from engine.rune_board import DIRS
    board4 = HoneycombBoard(side_len=4)
    ch = "精神"
    borders = sorted(board4.border_cells(ch))
    assert len(borders) == 4
    placements = []
    for i, c in enumerate(borders):
        center_dir = next(d for d, (dq, dr) in enumerate(DIRS) if (c[0] + dq, c[1] + dr) in board4.center_cells)
        other_dir = (center_dir + 3) % 6
        placements.append(PlacedRune(f"B{i}", ch, "初等", c, (center_dir, other_dir)))
    res = simulate_board(placements, board=board4)
    assert res.valid, f"Unexpected L=4 intake errors: {res.errors}"
    assert not any("超过上限" in e for e in res.errors)


def test_medium_runes_coherent_relay_bonus_and_scoring():
    world = load_world(REPO_ROOT)
    medium_runes = [r for r in world.runes.values() if r.grade == "中等"]
    assert len(medium_runes) == 24
    for r in medium_runes:
        assert r.coherent_relay_bonus is not None, f"{r.id} missing coherent_relay_bonus"
        assert 1.20 <= r.coherent_relay_bonus.power_gain_ratio <= 1.30
    board = HoneycombBoard(side_len=3)
    # Use real SSOT medium rune RN-006 (精神/中等/对) fed by two border T1 runes (RN-001/RN-002)
    b_cells = sorted(board.border_cells("精神"))
    # Pick a non-border interior cell adjacent to two border cells in 精神 sector
    interior = sorted(board.sector_cells["精神"] - board.border_cells("精神"))
    from engine.rune_board import DIRS, opposite_dir
    chosen = None
    for ic in interior:
        adj_b = []
        for d, (dq, dr) in enumerate(DIRS):
            nb = (ic[0] + dq, ic[1] + dr)
            if nb in board.border_cells("精神"):
                adj_b.append((d, nb))
        if len(adj_b) >= 2:
            # Find pair matching RN-006 port_pattern (对 or 邻/间)
            pat = world.runes["RN-006"].port_pattern
            for i in range(len(adj_b)):
                for j in range(i + 1, len(adj_b)):
                    d1, nb1 = adj_b[i]
                    d2, nb2 = adj_b[j]
                    # Pick 2 other dirs for outputs so total 4 ports match pat
                    rem_dirs = [d for d in range(6) if d not in (d1, d2)]
                    for oi in range(len(rem_dirs)):
                        for oj in range(oi + 1, len(rem_dirs)):
                            ports = sorted([d1, d2, rem_dirs[oi], rem_dirs[oj]])
                            from engine.rune_board import classify_port_pattern
                            if classify_port_pattern(ports) == pat:
                                chosen = (ic, d1, nb1, d2, nb2, ports)
                                break
                        if chosen:
                            break
                    if chosen:
                        break
                if chosen:
                    break
        if chosen:
            break
    assert chosen is not None
    ic, d1, nb1, d2, nb2, m_ports = chosen
    # Border runes need a port into center and a port toward ic (opposite of d1/d2)
    def make_border_slot(rid, nb, out_d):
        c_dir = next(
            d for d, (dq, dr) in enumerate(DIRS) if (nb[0] + dq, nb[1] + dr) in board.center_cells
        )
        # Ensure pattern matches world.runes[rid].port_pattern by picking an appropriate T1 精神 rune
        diff = min((out_d - c_dir) % 6, (c_dir - out_d) % 6)
        want_pat = {1: "邻", 2: "间", 3: "对"}[diff]
        match_id = next(r.id for r in world.runes.values() if r.channel == "精神" and r.grade == "初等" and r.port_pattern == want_pat)
        return BoardSlot(rune_id=match_id, coord=nb, ports=(c_dir, out_d))

    slots = [
        make_border_slot("RN-001", nb1, opposite_dir(d1)),
        make_border_slot("RN-002", nb2, opposite_dir(d2)),
        BoardSlot(rune_id="RN-006", coord=ic, ports=tuple(m_ports)),
    ]
    res = simulate_slots(slots, world=world, board=board)
    assert res.valid, f"Board errors: {res.errors}"
    assert res.coherent_relay_score > 0.0
    assert len(res.medium_relay_details) == 1
    assert res.medium_relay_details[0]["rune_id"] == "RN-006"


def test_rune_board_additive_power_multiplicative_cooldown_and_stock_check():
    """Verify positive power gains stack additively, negative cooldown reductions stack multiplicatively, sector scoping, DAG cycle detection, and char_state stock check."""
    from pathlib import Path
    from engine.rune_board import (
        BoardSlot,
        DIRS,
        HoneycombBoard,
        PlacedRune,
        classify_port_pattern,
        has_directed_cycle,
        opposite_dir,
        simulate_board,
        simulate_slots,
    )
    from engine.schema import load_world
    from engine.timeline import CharacterState, RuneInstanceState

    world = load_world(Path(__file__).resolve().parents[1])
    board = HoneycombBoard(side_len=3)

    # 1. Stock rejection via simulate_slots
    m_runes = [r for r in world.runes.values() if r.channel == "精神" and r.grade == "中等" and r.coherent_relay_bonus]
    assert len(m_runes) >= 2
    r1 = m_runes[0]
    empty_char = CharacterState(character_id="CHR-TEST", name="Test")
    res_no_stock = simulate_slots(
        [BoardSlot(rune_id=r1.id, coord=(0, -2), ports=(0, 1, 2, 3))],
        world,
        board=board,
        char_state=empty_char,
    )
    assert not res_no_stock.valid
    assert any("库存不足" in e for e in res_no_stock.errors)

    # 2. Multi-medium additive power & multiplicative cooldown across two sectors (精神 + 坚韧)
    def build_one_medium_sector(channel: str):
        borders = board.border_cells(channel)
        inner = board.sector_cells[channel] - borders
        med = next(r for r in world.runes.values() if r.channel == channel and r.grade == "中等" and r.coherent_relay_bonus)
        for ic in sorted(inner):
            adj_b = [
                (d, (ic[0] + dq, ic[1] + dr))
                for d, (dq, dr) in enumerate(DIRS)
                if (ic[0] + dq, ic[1] + dr) in borders
            ]
            if len(adj_b) < 2:
                continue
            for i in range(len(adj_b)):
                for j in range(i + 1, len(adj_b)):
                    d1, nb1 = adj_b[i]
                    d2, nb2 = adj_b[j]
                    rem = [d for d in range(6) if d not in (d1, d2)]
                    for oi in range(len(rem)):
                        for oj in range(oi + 1, len(rem)):
                            ports = tuple(sorted([d1, d2, rem[oi], rem[oj]]))
                            if classify_port_pattern(ports) != med.port_pattern:
                                continue
                            # Ensure border runes don't point into center on out_dir
                            b_slots = []
                            ok = True
                            for nb, in_d_at_med in ((nb1, d1), (nb2, d2)):
                                c_dirs = board.center_facing_dirs(nb)
                                out_d = opposite_dir(in_d_at_med)
                                if not c_dirs or out_d in c_dirs:
                                    ok = False
                                    break
                                c_dir = c_dirs[0]
                                diff = min((out_d - c_dir) % 6, (c_dir - out_d) % 6)
                                want_pat = {1: "邻", 2: "间", 3: "对"}[diff]
                                t1 = next(
                                    r for r in world.runes.values()
                                    if r.channel == channel and r.grade == "初等" and r.port_pattern == want_pat
                                )
                                b_slots.append(PlacedRune(t1.id, channel, "初等", nb, (c_dir, out_d)))
                            if ok:
                                b_slots.append(PlacedRune(med.id, channel, "中等", ic, ports))
                                return med, b_slots
        raise AssertionError(f"Could not construct medium layout for {channel}")

    med_a, tiles_a = build_one_medium_sector("精神")
    med_b, tiles_b = build_one_medium_sector("坚韧")
    res = simulate_board(tiles_a + tiles_b, board=board, world=world)
    assert res.valid, f"Multi-medium board failed: {res.errors}"
    exp_power = round(
        1.0 + (med_a.coherent_relay_bonus.power_gain_ratio - 1.0) + (med_b.coherent_relay_bonus.power_gain_ratio - 1.0),
        4,
    )
    exp_cd = round(
        (1.0 - med_a.coherent_relay_bonus.cooldown_reduction_ratio)
        * (1.0 - med_b.coherent_relay_bonus.cooldown_reduction_ratio),
        4,
    )
    assert res.total_power_multiplier == exp_power
    assert res.total_cooldown_multiplier == exp_cd
    assert res.sector_multipliers["精神"]["power_multiplier"] == round(med_a.coherent_relay_bonus.power_gain_ratio, 4)
    assert res.sector_multipliers["坚韧"]["cooldown_multiplier"] == round(1.0 - med_b.coherent_relay_bonus.cooldown_reduction_ratio, 4)

    # 3. Direct DAG cycle detector verification
    assert has_directed_cycle({((0, 0), 0, (1, 0)), ((1, 0), 3, (0, 0))}) is True
    assert has_directed_cycle({((0, 0), 0, (1, 0)), ((1, 0), 0, (2, 0))}) is False

    # 4. Active rune stock helper sanity
    empty_char.runes[r1.id] = [RuneInstanceState(rune_id=r1.id, instance_no=1, status="active")]
    assert len(empty_char.active_rune_instances(r1.id)) == 1


def test_v43a_all_runes_have_capabilities_and_signature_skills_loaded():
    """Verify V4.3a six-sector capability fields, Element Archmage runes, and SK-SIG-01..06."""
    world = load_world(REPO_ROOT)
    assert len(world.runes) == 69
    for r in world.runes.values():
        assert r.granted_capability.strip(), f"{r.id} missing granted_capability"
        assert r.eci_weight > 0.0, f"{r.id} must have positive eci_weight"

    assert world.runes["RN-056"].name == "火元素基础符文"
    assert world.runes["RN-056"].diegetic_alias == "爆燃火球符"
    assert world.runes["RN-056"].heat_load == "high"
    assert world.runes["RN-057"].name == "风元素基础符文"
    assert world.runes["RN-058"].name == "水元素基础符文"
    assert world.runes["RN-059"].name == "急冷导热符文"
    assert world.runes["RN-059"].diegetic_alias == "散热鳞片"
    assert world.runes["RN-059"].is_cooling is True
    assert world.runes["RN-CUSTOM-02"].is_cooling is True
    assert world.runes["RN-060"].name == "光暗基础符文"
    assert world.runes["RN-061"].name == "烈焰进阶符文"
    assert world.runes["RN-061"].heat_load == "high"
    assert world.runes["RN-062"].name == "风暴进阶符文"
    assert world.runes["RN-063"].name == "寒潮进阶符文"
    assert world.runes["RN-064"].name == "雷电进阶符文"
    assert world.runes["RN-065"].name == "天穹雷暴符文"
    assert world.runes["RN-066"].name == "传闻·“潮汐井”"

    for i in range(1, 7):
        sid = f"SK-SIG-0{i}"
        assert sid in world.skills, f"Missing signature skill {sid}"
        assert world.skills[sid].price_hive_coin == 0


def test_v43a_granted_capabilities_and_eci():
    """Verify granted_capabilities deduplication and ECI scaling on active rune boards."""
    world = load_world(REPO_ROOT)
    board = HoneycombBoard(side_len=3)
    from engine.rune_board import DIRS

    b_cells = sorted(board.border_cells("精神"))
    c0, c1 = b_cells[0], b_cells[1]

    def make_t1_slot(rid: str, coord):
        c_dir = board.center_facing_dirs(coord)[0]
        pat = world.runes[rid].port_pattern
        step = {"邻": 1, "间": 2, "对": 3}[pat]
        for cand in ((c_dir + step) % 6, (c_dir - step) % 6):
            if cand not in board.center_facing_dirs(coord):
                return BoardSlot(rune_id=rid, coord=coord, ports=(c_dir, cand))
        raise AssertionError("No valid port found")

    # Single RN-002
    res1 = simulate_slots([make_t1_slot("RN-002", c0)], world=world, board=board)
    assert res1.valid, res1.errors
    assert res1.granted_capabilities == [world.runes["RN-002"].granted_capability]
    assert res1.eci > 0.0

    # Two identical RN-002 runes -> deduplicated capability, higher ECI
    res2 = simulate_slots(
        [make_t1_slot("RN-002", c0), make_t1_slot("RN-002", c1)],
        world=world,
        board=board,
    )
    assert res2.valid, res2.errors
    assert res2.granted_capabilities == [world.runes["RN-002"].granted_capability]
    assert res2.eci > res1.eci


def test_v43a_thermal_warnings_for_uncooled_and_cooled_element_runes():
    """Verify high-heat Element runes warn without adjacent cooling and clear when adjacent to RN-059."""
    world = load_world(REPO_ROOT)
    board = HoneycombBoard(side_len=3)
    from engine.rune_board import DIRS

    elem_borders = sorted(board.border_cells("元素"))
    # Find two adjacent border cells in the 元素 sector
    pair = None
    for a in elem_borders:
        for dq, dr in DIRS:
            b = (a[0] + dq, a[1] + dr)
            if b in elem_borders:
                pair = (a, b)
                break
        if pair:
            break
    assert pair is not None, "Expected adjacent border cells in 元素 sector"
    cell_hot, cell_cool = pair

    def make_elem_border_slot(rid: str, coord, avoid_nb=None):
        c_dir = board.center_facing_dirs(coord)[0]
        pat = world.runes[rid].port_pattern
        step = {"邻": 1, "间": 2, "对": 3}[pat]
        for cand in ((c_dir + step) % 6, (c_dir - step) % 6):
            if cand in board.center_facing_dirs(coord):
                continue
            nb = (coord[0] + DIRS[cand][0], coord[1] + DIRS[cand][1])
            if avoid_nb is not None and nb == avoid_nb:
                continue
            if nb in board.sector_cells["元素"]:
                return BoardSlot(rune_id=rid, coord=coord, ports=(c_dir, cand))
        raise AssertionError(f"No valid port for {rid} at {coord}")

    # 1. Uncooled RN-056 (爆燃火球符, heat_load=high) -> emits thermal warning
    hot_slot = make_elem_border_slot("RN-056", cell_hot, avoid_nb=cell_cool)
    res_uncooled = simulate_slots([hot_slot], world=world, board=board)
    assert res_uncooled.valid, res_uncooled.errors
    assert len(res_uncooled.thermal_warnings) == 1
    assert "RN-056" in res_uncooled.thermal_warnings[0]

    # 2. Add adjacent activated RN-059 (热流急冷鳞片, is_cooling=True) -> thermal warning cleared!
    cool_slot = make_elem_border_slot("RN-059", cell_cool, avoid_nb=cell_hot)
    res_cooled = simulate_slots([hot_slot, cool_slot], world=world, board=board)
    assert res_cooled.valid, res_cooled.errors
    assert res_cooled.thermal_warnings == []
    assert world.runes["RN-056"].granted_capability in res_cooled.granted_capabilities
    assert world.runes["RN-059"].granted_capability in res_cooled.granted_capabilities


def test_v44_unbalanced_multi_sector_reporting_and_zero_positional_buff():
    """Verify unbalanced 3-sector assembly reports factual engineering notes with zero artificial positional buffs."""
    world = load_world(REPO_ROOT)
    board = HoneycombBoard(side_len=3)
    from engine.rune_board import DIRS

    def pick_border_slot(channel: str, rid: str, idx: int = 0, avoid_nb=None):
        borders = sorted(board.border_cells(channel))
        coord = borders[idx]
        c_dir = board.center_facing_dirs(coord)[0]
        pat = world.runes[rid].port_pattern
        step = {"邻": 1, "间": 2, "对": 3}[pat]
        for cand in ((c_dir + step) % 6, (c_dir - step) % 6):
            if cand in board.center_facing_dirs(coord):
                continue
            nb = (coord[0] + DIRS[cand][0], coord[1] + DIRS[cand][1])
            if avoid_nb is not None and nb == avoid_nb:
                continue
            if nb in board.sector_cells[channel]:
                return BoardSlot(rune_id=rid, coord=coord, ports=(c_dir, cand))
        raise AssertionError(f"No valid port for {rid} in {channel} at {coord}")

    # Single-sector baseline: 力量 1 枚初等
    s_str = pick_border_slot("力量", "RN-023", idx=0)
    res_single = simulate_slots([s_str], world=world, board=board)
    assert res_single.valid, res_single.errors
    assert res_single.active_sector_counts == {"力量": 1}
    assert res_single.multi_sector_notes == []

    # Unbalanced 3-sector loadout: 力量(1) + 元素(2: RN-056 + RN-059) + 精神(1: RN-002)
    elem_borders = sorted(board.border_cells("元素"))
    pair = None
    for a in elem_borders:
        for dq, dr in DIRS:
            b = (a[0] + dq, a[1] + dr)
            if b in elem_borders:
                pair = (a, b)
                break
        if pair:
            break
    assert pair is not None
    cell_hot, cell_cool = pair

    def make_slot_at(channel: str, rid: str, coord, avoid_nb=None):
        c_dir = board.center_facing_dirs(coord)[0]
        pat = world.runes[rid].port_pattern
        step = {"邻": 1, "间": 2, "对": 3}[pat]
        for cand in ((c_dir + step) % 6, (c_dir - step) % 6):
            if cand in board.center_facing_dirs(coord):
                continue
            nb = (coord[0] + DIRS[cand][0], coord[1] + DIRS[cand][1])
            if avoid_nb is not None and nb == avoid_nb:
                continue
            if nb in board.sector_cells[channel]:
                return BoardSlot(rune_id=rid, coord=coord, ports=(c_dir, cand))
        raise AssertionError(f"No valid port for {rid} at {coord}")

    s_hot = make_slot_at("元素", "RN-056", cell_hot, avoid_nb=cell_cool)
    s_cool = make_slot_at("元素", "RN-059", cell_cool, avoid_nb=cell_hot)
    s_spi = pick_border_slot("精神", "RN-002", idx=0)

    res_elem = simulate_slots([s_hot, s_cool], world=world, board=board)
    res_spi = simulate_slots([s_spi], world=world, board=board)
    res_multi = simulate_slots([s_str, s_hot, s_cool, s_spi], world=world, board=board)

    assert res_multi.valid, res_multi.errors
    assert res_multi.thermal_warnings == []
    assert res_multi.active_sector_counts == {"精神": 1, "力量": 1, "元素": 2}
    # Zero artificial positional buff: combined ECI equals exact sum of independent sectors
    assert abs(res_multi.eci - (res_single.eci + res_elem.eci + res_spi.eci)) <= 0.02
    assert len(res_multi.multi_sector_notes) == 2
    assert "3 区" in res_multi.multi_sector_notes[0]
    assert "RN-006" in res_multi.multi_sector_notes[1]

    # When RN-006 (双轨并行板) is active in 精神, single-thread switching advisory clears
    spi_borders = sorted(board.border_cells("精神"))
    spi_inner = None
    in_pair = None
    for c in sorted(board.sector_cells["精神"] - set(spi_borders)):
        adj_b = [b for b in spi_borders if (c[0] - b[0], c[1] - b[1]) in DIRS]
        if len(adj_b) >= 2:
            spi_inner = c
            in_pair = adj_b[:2]
            break
    assert spi_inner is not None and in_pair is not None

    # Build 2 border intakes feeding RN-006 (中等, 邻: 2 empty adjacent edges -> 4 ports)
    b1, b2 = in_pair
    d1_to_inner = DIRS.index((spi_inner[0] - b1[0], spi_inner[1] - b1[1]))
    d2_to_inner = DIRS.index((spi_inner[0] - b2[0], spi_inner[1] - b2[1]))
    c1 = board.center_facing_dirs(b1)[0]
    c2 = board.center_facing_dirs(b2)[0]
    in_d1 = (d1_to_inner + 3) % 6
    in_d2 = (d2_to_inner + 3) % 6
    # Choose 4 ports for RN-006 containing in_d1 and in_d2 with two adjacent empty edges (邻)
    rn006_ports = None
    for e1 in range(6):
        e2 = (e1 + 1) % 6
        cand_ports = tuple(d for d in range(6) if d not in (e1, e2))
        if in_d1 in cand_ports and in_d2 in cand_ports:
            rn006_ports = cand_ports
            break
    assert rn006_ports is not None

    rn006_placements = [
        PlacedRune("RN-001", "精神", "初等", b1, (c1, d1_to_inner)),
        PlacedRune("RN-002", "精神", "初等", b2, (c2, d2_to_inner)),
        PlacedRune("RN-006", "精神", "中等", spi_inner, rn006_ports),
        PlacedRune("RN-023", "力量", "初等", s_str.coord, s_str.ports),
    ]
    res_dual = simulate_board(rn006_placements, board=board)
    assert res_dual.valid, res_dual.errors
    assert res_dual.active_sector_counts == {"精神": 3, "力量": 1}
    assert len(res_dual.multi_sector_notes) == 1
    assert "2 区" in res_dual.multi_sector_notes[0]
