"""七区蜂巢符文板（L=3 / L=4）物理、拓扑、同步波前与 SSOT 联调不变量测试。"""
from pathlib import Path

from engine.graph import foreshadow_radar
from engine.lint import ID_REF_RE
from engine.rune_board import (
    DIRS,
    HoneycombBoard,
    PlacedRune,
    classify_port_pattern,
    demo_triple_resonance_layout,
    opposite_dir,
    simulate_board,
)
from engine.schema import load_world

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
    # 末章伏笔雷达不应再因静态 status 误报 OVERDUE
    overdue_end = [a for a in foreshadow_radar(world, 1024) if a["level"] == "OVERDUE"]
    assert overdue_end == []
