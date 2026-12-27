"""七区蜂巢符文板（L=3 密铺，133 格）拓扑模拟器与校验器。

物理与几何铁律（ADR-012）：
1. 整块符文板由 7 个边长 L=3（单区直径 5 格、每区 19 格）的正六边形无缝密铺而成，总计 133 格：
   - 中央区（CENTER）：通用能量晶体供能区（19 格）。
   - 外围 6 区：按顺时针 60° 交替排布六系扇区（对位 = 同相性对子，均位 120° = 两组三符共鸣）：
     0° 精神（识）— 60° 坚韧（体）— 120° 繁育（变）— 180° 心灵（识）— 240° 力量（体）— 300° 元素（变）
2. 所有符文占 1 个六边形格，不可跨扇区放置、不可跨扇区引流、基座不具整体旋转对称性。
3. 苯环式端口分类：
   - 初等（1进1出，2 端口）：邻 / 间 / 对
   - 中等（2进2出，4 端口，不区分进出口）：按 2 条空边分为 邻 / 间 / 对；需 2 路同时输入（AND 门）方激活输出 2 路
   - 高等（3进0出，3 端口）：连 / 均 / 偏；需 3 路同源能流同时汇入方激活，先天无出口恒处末端强化
4. 紧邻中央供能区的边界格（L=3 下每区恰有 3 格）严禁装配中等或高等符文，必须装配初等符文以承担
   “通用晶能 → 该系神明专用能”的转化职责；单格初等符文仅允许 1 个端口面向中央区，严禁向中央区倒灌。
5. 传播采用同步波前算法（100% 确定性，与 placements 列表顺序无关），显式检测输入过载与对向短接冲突。
6. 均位三符共鸣（无需任何额外底座）：
   - 均位 A（精神 + 繁育 + 力量）：生命三元 · 性转自主镜像分裂（陆沉/陆照、蜂后/迟客）
   - 均位 B（坚韧 + 心灵 + 元素）：同调三元 · 零延迟群智同调场（谢澄）
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

Coord = Tuple[int, int]

# 顺时针 6 方向（标准轴向坐标 q, r）
DIRS: Tuple[Coord, ...] = (
    (1, 0),    # 0: 0°
    (1, -1),   # 1: 60°
    (0, -1),   # 2: 120°
    (-1, 0),   # 3: 180°
    (-1, 1),   # 4: 240°
    (0, 1),    # 5: 300°
)

SECTOR_CHANNELS: Tuple[str, ...] = (
    "精神",  # sector 0 (0°)  - 识 - 均位 A
    "坚韧",  # sector 1 (60°) - 体 - 均位 B
    "繁育",  # sector 2 (120°)- 变 - 均位 A
    "心灵",  # sector 3 (180°)- 识 - 均位 B
    "力量",  # sector 4 (240°)- 体 - 均位 A
    "元素",  # sector 5 (300°)- 变 - 均位 B
)

RESONANCE_GROUP_A: Set[str] = {"精神", "繁育", "力量"}
RESONANCE_GROUP_B: Set[str] = {"坚韧", "心灵", "元素"}

GRADE_PORT_COUNT: Dict[str, int] = {
    "初等": 2,
    "中等": 4,
    "高等": 3,
}

GRADE_MAX_INPUTS: Dict[str, int] = {
    "初等": 1,
    "中等": 2,
    "高等": 3,
}

GRADE_DEFAULT_ECI: Dict[str, float] = {
    "初等": 1.0,
    "中等": 3.0,
    "高等": 8.0,
}

HIGH_HEAT_ELEMENT_RUNES: Set[str] = {
    "RN-056",
    "RN-061",
    "RN-063",
    "RN-064",
    "RN-065",
    "RN-066",
}

COOLING_RUNES: Set[str] = {
    "RN-059",
    "RN-CUSTOM-02",
}


def opposite_dir(d: int) -> int:
    return (d + 3) % 6


def hex_dist(a: Coord, b: Coord = (0, 0)) -> int:
    dq, dr = a[0] - b[0], a[1] - b[1]
    return (abs(dq) + abs(dr) + abs(dq + dr)) // 2


def hex_disk(center: Coord, side_len: int) -> Set[Coord]:
    cq, cr = center
    r = side_len - 1
    return {
        (cq + dq, cr + dr)
        for dq in range(-r, r + 1)
        for dr in range(-r, r + 1)
        if hex_dist((dq, dr)) <= r
    }


def classify_port_pattern(ports: Sequence[int]) -> str:
    """按苯环同分异构规则分类端口构型：2/4 端口 -> 邻/间/对；3 端口 -> 连/均/偏。"""
    ps = sorted(set(ports))
    if any(p < 0 or p > 5 for p in ps) or len(ps) != len(ports):
        raise ValueError(f"非法端口集合: {ports}")
    n = len(ps)
    if n == 2:
        diff = min((ps[1] - ps[0]) % 6, (ps[0] - ps[1]) % 6)
        return {1: "邻", 2: "间", 3: "对"}[diff]
    if n == 4:
        empty = sorted(set(range(6)) - set(ps))
        diff = min((empty[1] - empty[0]) % 6, (empty[0] - empty[1]) % 6)
        return {1: "邻", 2: "间", 3: "对"}[diff]
    if n == 3:
        gaps = sorted([
            (ps[1] - ps[0]) % 6,
            (ps[2] - ps[1]) % 6,
            (ps[0] - ps[2]) % 6,
        ])
        if gaps == [1, 1, 4]:
            return "连"
        if gaps == [2, 2, 2]:
            return "均"
        if gaps == [1, 2, 3]:
            return "偏"
    raise ValueError(f"不支持的端口数 {n}: {ports}")


@dataclass(frozen=True)
class CellSpec:
    """蜂巢符文板单格几何元数据：所属区域与是否为中央区边界转化格。"""

    coord: Coord
    zone: str  # "CENTER" 或六系扇区名
    is_conversion_border: bool = False


class HoneycombBoard:
    """七区蜂巢符文板几何定义（默认 L=3，每区 19 格，总计 133 格）。"""

    def __init__(self, side_len: int = 3, max_central_intakes_per_sector: int | None = None) -> None:
        if side_len < 2:
            raise ValueError("side_len 必须 >= 2")
        self.side_len = side_len
        self.max_central_intakes_per_sector = (
            side_len if max_central_intakes_per_sector is None else max_central_intakes_per_sector
        )
        self.center_cells: Set[Coord] = hex_disk((0, 0), side_len)

        # Eisenstein 手性无缝密铺基向量：u = (2L-1, -(L-1))
        u: Coord = (2 * side_len - 1, -(side_len - 1))
        self.sector_centers: Dict[str, Coord] = {}
        self.sector_cells: Dict[str, Set[Coord]] = {}
        self.cell_to_zone: Dict[Coord, str] = {c: "CENTER" for c in self.center_cells}
        self.cells: Dict[Coord, CellSpec] = {
            c: CellSpec(coord=c, zone="CENTER", is_conversion_border=False)
            for c in self.center_cells
        }

        cur = u
        for ch in SECTOR_CHANNELS:
            self.sector_centers[ch] = cur
            cells = hex_disk(cur, side_len)
            self.sector_cells[ch] = cells
            for c in cells:
                if c in self.cell_to_zone:
                    raise RuntimeError(f"密铺发生非法重叠: {c}")
                self.cell_to_zone[c] = ch
                is_border = any(
                    (c[0] + dq, c[1] + dr) in self.center_cells for dq, dr in DIRS
                )
                self.cells[c] = CellSpec(
                    coord=c, zone=ch, is_conversion_border=is_border
                )
            cur = (-cur[1], cur[0] + cur[1])

    @property
    def total_cells(self) -> int:
        return len(self.cells)

    def cell_spec(self, coord: Coord) -> Optional[CellSpec]:
        """返回某坐标的格位元数据（超出板面返回 None）。"""
        return self.cells.get(coord)

    def border_cells(self, channel: str) -> Set[Coord]:
        """返回某扇区与中央供能区相邻的所有边界转化格。"""
        return {
            c for c in self.sector_cells[channel] if self.cells[c].is_conversion_border
        }

    def center_facing_dirs(self, coord: Coord) -> List[int]:
        """返回某格面向中央供能区的边方向列表。"""
        return [
            d
            for d, (dq, dr) in enumerate(DIRS)
            if (coord[0] + dq, coord[1] + dr) in self.center_cells
        ]


@dataclass(frozen=True)
class BoardSlot:
    """引用驱动摆盘槽位：仅声明 rune_id、坐标与朝向端口，属性直接从 world.runes 派生。"""

    rune_id: str
    coord: Coord
    ports: Tuple[int, ...]  # 固定朝向的 0..5 边索引


@dataclass(frozen=True)
class PlacedRune:
    rune_id: str
    channel: str
    grade: str  # "初等" | "中等" | "高等"
    coord: Coord
    ports: Tuple[int, ...]  # 固定朝向的 0..5 边索引

    @property
    def pattern(self) -> str:
        return classify_port_pattern(self.ports)


def resolve_slots(slots: Sequence[BoardSlot], world: Any) -> List[PlacedRune]:
    """从 world.runes[rune_id] 直接派生 PlacedRune，消除重复传参再断言一致的冗余。"""
    placements: List[PlacedRune] = []
    for slot in slots:
        rune = world.runes.get(slot.rune_id)
        if rune is None:
            raise KeyError(f"{slot.rune_id}: 未在 canon/entities/runes.yaml 中注册")
        expected_ports = GRADE_PORT_COUNT[rune.grade]
        if (
            len(slot.ports) != expected_ports
            or len(set(slot.ports)) != expected_ports
            or any(d < 0 or d > 5 for d in slot.ports)
        ):
            raise ValueError(
                f"{slot.rune_id}: {rune.grade}符文须有 {expected_ports} 个互异合法端口，当前为 {slot.ports}"
            )
        pat = classify_port_pattern(slot.ports)
        if rune.port_pattern is not None and rune.port_pattern != pat:
            raise ValueError(
                f"{slot.rune_id}: 端口构型不匹配（SSOT={rune.port_pattern}, 摆盘={pat} {slot.ports}）"
            )
        placements.append(
            PlacedRune(
                rune_id=slot.rune_id,
                channel=rune.channel,
                grade=rune.grade,
                coord=slot.coord,
                ports=tuple(slot.ports),
            )
        )
    return placements


@dataclass
class SimulationResult:
    valid: bool
    errors: List[str] = field(default_factory=list)
    activated: Dict[Coord, PlacedRune] = field(default_factory=dict)
    unpowered: Dict[Coord, PlacedRune] = field(default_factory=dict)
    terminal_boosted: List[PlacedRune] = field(default_factory=list)
    central_intakes_used: Dict[str, int] = field(default_factory=dict)
    resonances: List[str] = field(default_factory=list)
    flows: Set[Tuple[Coord, int, Coord]] = field(default_factory=set)  # (src, dir, dst)
    coherent_relay_score: float = 0.0
    total_power_multiplier: float = 1.0
    total_cooldown_multiplier: float = 1.0
    sector_multipliers: Dict[str, Dict[str, float]] = field(default_factory=dict)
    medium_relay_details: List[Dict[str, Any]] = field(default_factory=list)
    granted_capabilities: List[str] = field(default_factory=list)
    eci: float = 0.0
    thermal_warnings: List[str] = field(default_factory=list)
    active_sector_counts: Dict[str, int] = field(default_factory=dict)
    multi_sector_notes: List[str] = field(default_factory=list)


def validate_placements_against_world(
    placements: Sequence[PlacedRune],
    world: Any,
) -> List[str]:
    """校验摆盘中的每枚符文实体是否与 SSOT canon/entities/runes.yaml 严格一致。"""
    errors: List[str] = []
    for p in placements:
        rune = world.runes.get(p.rune_id)
        if rune is None:
            errors.append(f"{p.rune_id}: 未在 canon/entities/runes.yaml 中注册")
            continue
        if rune.channel != p.channel:
            errors.append(f"{p.rune_id}: channel 不一致（SSOT={rune.channel}, 摆盘={p.channel}）")
        if rune.grade != p.grade:
            errors.append(f"{p.rune_id}: grade 不一致（SSOT={rune.grade}, 摆盘={p.grade}）")
        try:
            pat = p.pattern
        except ValueError as exc:
            errors.append(f"{p.rune_id}: 非法端口集合 {p.ports}: {exc}")
            continue
        if rune.port_pattern is not None and rune.port_pattern != pat:
            errors.append(
                f"{p.rune_id}: 端口构型不匹配（SSOT={rune.port_pattern}, 摆盘={pat} {p.ports}）"
            )
    return errors


def has_directed_cycle(flows: Set[Tuple[Coord, int, Coord]]) -> bool:
    """Return True if the directed energy flow graph contains any cycle (Kahn topological sort)."""
    if not flows:
        return False
    adj: Dict[Coord, Set[Coord]] = {}
    indeg: Dict[Coord, int] = {}
    for src_c, _d, dst_c in flows:
        adj.setdefault(src_c, set()).add(dst_c)
        indeg.setdefault(src_c, 0)
        indeg[dst_c] = indeg.get(dst_c, 0) + 1
    queue = [node for node, deg in indeg.items() if deg == 0]
    visited = 0
    while queue:
        cur = queue.pop()
        visited += 1
        for nxt in adj.get(cur, ()):
            indeg[nxt] -= 1
            if indeg[nxt] == 0:
                queue.append(nxt)
    return visited < len(indeg)


def simulate_board(
    placements: Sequence[PlacedRune],
    board: Optional[HoneycombBoard] = None,
    world: Optional[Any] = None,
) -> SimulationResult:
    """校验并同步模拟蜂巢符文板的能量流动、激活状态、末端强化与均位三符共鸣。"""
    board = board or HoneycombBoard(side_len=3)
    res = SimulationResult(valid=True)
    by_coord: Dict[Coord, PlacedRune] = {}

    if world is not None:
        res.errors.extend(validate_placements_against_world(placements, world))

    # 1. 静态放置校验（严格禁止跨扇区、重复端口、中央区倒灌、边界格放非初等符文）
    for p in placements:
        if p.channel not in board.sector_cells:
            res.errors.append(f"{p.rune_id}: 未知六系扇区 '{p.channel}'")
            continue
        if p.grade not in GRADE_PORT_COUNT:
            res.errors.append(f"{p.rune_id}: 未知品阶 '{p.grade}'")
            continue
        expected_ports = GRADE_PORT_COUNT[p.grade]
        if (
            len(p.ports) != expected_ports
            or len(set(p.ports)) != expected_ports
            or any(d < 0 or d > 5 for d in p.ports)
        ):
            res.errors.append(
                f"{p.rune_id}: {p.grade}符文须有 {expected_ports} 个互异合法端口，当前为 {p.ports}"
            )
            continue
        spec = board.cell_spec(p.coord)
        if spec is None:
            res.errors.append(f"{p.rune_id}: 坐标 {p.coord} 超出蜂巢符文板范围")
            continue
        if spec.zone == "CENTER":
            res.errors.append(f"{p.rune_id}: 不可放置在中央供能区 {p.coord}")
            continue
        if spec.zone != p.channel:
            res.errors.append(
                f"{p.rune_id}: 严禁跨扇区装配（符文属 '{p.channel}'，坐标 {p.coord} 位于 '{spec.zone}' 区）"
            )
            continue
        if p.coord in by_coord:
            res.errors.append(
                f"{p.rune_id}: 坐标 {p.coord} 已被 {by_coord[p.coord].rune_id} 占用"
            )
            continue

        # 紧邻中央供能区的边界转化格硬约束（ADR-012）：由 CellSpec.is_conversion_border 显式约束
        if spec.is_conversion_border:
            if p.grade != "初等":
                res.errors.append(
                    f"{p.rune_id}: 紧邻中央供能区的交界格 {p.coord} 仅允许装配初等符文以转化通用晶能，禁止装配{p.grade}符文"
                )
                continue
            c_dirs = board.center_facing_dirs(p.coord)
            ports_facing_center = [d for d in p.ports if d in c_dirs]
            if len(ports_facing_center) > 1:
                res.errors.append(
                    f"{p.rune_id}: 边界初等符文 {p.coord} 不可双口同时面向中央区（会导致选边歧义与向中央区倒灌）"
                )
                continue

        by_coord[p.coord] = p

    if res.errors:
        res.valid = False
        return res

    # 2. 按扇区独立同步波前模拟（100% 确定性，与 placements 顺序无关）
    for ch in SECTOR_CHANNELS:
        sector_runes = {c: p for c, p in by_coord.items() if p.channel == ch}
        if not sector_runes:
            res.central_intakes_used[ch] = 0
            continue

        incoming_dirs: Dict[Coord, Set[int]] = {c: set() for c in sector_runes}
        outgoing_dirs: Dict[Coord, Set[int]] = {c: set() for c in sector_runes}
        activated_coords: Set[Coord] = set()

        intakes = 0
        for c, p in sector_runes.items():
            center_dirs = [d for d in p.ports if d in board.center_facing_dirs(c)]
            if center_dirs:
                incoming_dirs[c].add(center_dirs[0])
                intakes += 1
        res.central_intakes_used[ch] = intakes
        if intakes > board.max_central_intakes_per_sector:
            res.errors.append(
                f"{ch}区中央供能接入数 {intakes} 超过上限 {board.max_central_intakes_per_sector}"
            )
            res.valid = False
            continue

        # 同步波前迭代：每轮仅读取本轮开始时的快照 incoming_dirs，产出待注入流后统一合并
        while True:
            newly_activated: List[Tuple[Coord, List[int]]] = []
            for c, p in sector_runes.items():
                if c in activated_coords:
                    continue
                in_set = incoming_dirs[c]
                req = GRADE_MAX_INPUTS[p.grade]
                if len(in_set) > req:
                    res.errors.append(
                        f"{p.rune_id}@{c}: {p.grade}符文拓扑过载（收到 {len(in_set)} 路输入，上限 {req}）"
                    )
                    res.valid = False
                    continue
                if len(in_set) == req:
                    out_ports = [] if p.grade == "高等" else [d for d in p.ports if d not in in_set]
                    newly_activated.append((c, out_ports))

            if not newly_activated or not res.valid:
                break

            # 检测本轮与既有输出是否存在对向短接冲突
            proposed_edges: List[Tuple[Coord, int, Coord]] = []
            for c, out_ports in newly_activated:
                activated_coords.add(c)
                for out_d in out_ports:
                    outgoing_dirs[c].add(out_d)
                    nb = (c[0] + DIRS[out_d][0], c[1] + DIRS[out_d][1])
                    if nb in board.center_cells:
                        res.errors.append(f"{sector_runes[c].rune_id}@{c}: 输出端口 {out_d} 禁止向中央区倒灌")
                        res.valid = False
                        continue
                    if nb in sector_runes:
                        nb_in = opposite_dir(out_d)
                        if nb_in in sector_runes[nb].ports:
                            proposed_edges.append((c, out_d, nb))
                    elif nb in by_coord and by_coord[nb].channel != ch:
                        nb_in = opposite_dir(out_d)
                        if nb_in in by_coord[nb].ports:
                            res.errors.append(
                                f"跨扇区对向端口短接/引流冲突: {sector_runes[c].rune_id}@{c}({ch}) "
                                f"与 {by_coord[nb].rune_id}@{nb}({by_coord[nb].channel}) 禁止跨扇区对口引流"
                            )
                            res.valid = False
                            continue

            for src, out_d, dst in proposed_edges:
                nb_in = opposite_dir(out_d)
                if nb_in in outgoing_dirs[dst]:
                    res.errors.append(
                        f"对向短接冲突: {sector_runes[src].rune_id}@{src} 与 {sector_runes[dst].rune_id}@{dst} 在共享边对撞输出"
                    )
                    res.valid = False
                    continue
                incoming_dirs[dst].add(nb_in)
                res.flows.add((src, out_d, dst))
                # 若 dst 已激活，收到额外输入视为拓扑过载
                dst_rune = sector_runes[dst]
                if len(incoming_dirs[dst]) > GRADE_MAX_INPUTS[dst_rune.grade]:
                    res.errors.append(
                        f"{dst_rune.rune_id}@{dst}: {dst_rune.grade}符文拓扑过载（收到 {len(incoming_dirs[dst])} 路输入，上限 {GRADE_MAX_INPUTS[dst_rune.grade]}）"
                    )
                    res.valid = False

            if not res.valid:
                break

        for c, p in sector_runes.items():
            if c in activated_coords:
                res.activated[c] = p
                if p.grade == "高等":
                    res.terminal_boosted.append(p)
                else:
                    for out_d in outgoing_dirs[c]:
                        nb = (c[0] + DIRS[out_d][0], c[1] + DIRS[out_d][1])
                        if nb not in activated_coords or opposite_dir(out_d) not in incoming_dirs.get(nb, set()):
                            res.terminal_boosted.append(p)
                            break
            else:
                res.unpowered[c] = p

    # 2.5 DAG 无环校验：同一扇区内的能流必须构成有向无环图（Kahn 拓扑排序）
    if has_directed_cycle(res.flows):
        res.errors.append("能流拓扑存在有向环路（违反 DAG 无环铁律，将触发自激短路）")

    if res.errors:
        res.valid = False
        return res

    # 3. 检测均位三符共鸣
    active_t3_channels = {
        p.channel for p in res.activated.values() if p.grade == "高等"
    }
    if RESONANCE_GROUP_A.issubset(active_t3_channels):
        res.resonances.append("均位A·生命三元（精神+繁育+力量 → 性转自主镜像分裂）")
    if RESONANCE_GROUP_B.issubset(active_t3_channels):
        res.resonances.append("均位B·同调三元（坚韧+心灵+元素 → 零延迟群智同调场）")

    # 4. 计算中等符文相干中继总增益分（当传入 world 时基于 runes.yaml 的 coherent_relay_bonus 精确汇总）
    if world is not None:
        outgoing_map: Dict[Coord, Set[Coord]] = {}
        for src_c, _d, dst_c in res.flows:
            outgoing_map.setdefault(src_c, set()).add(dst_c)
        total_score = 0.0
        # 增益叠加规则：正向增益（功率提升）线性加算；负向缩减（冷却缩减）递减乘算（永不归零）
        power_bonus_sum = 0.0
        cooldown_mult = 1.0
        sec_power: Dict[str, float] = {}
        sec_cd: Dict[str, float] = {}
        for c, p in res.activated.items():
            if p.grade != "中等":
                continue
            r_def = world.runes.get(p.rune_id)
            bonus = getattr(r_def, "coherent_relay_bonus", None) if r_def is not None else None
            if bonus is None:
                continue
            downstream_count = sum(1 for dst_c in outgoing_map.get(c, set()) if dst_c in res.activated)
            power_bonus_sum += bonus.power_gain_ratio - 1.0
            cooldown_mult *= (1.0 - bonus.cooldown_reduction_ratio)
            sec_power[p.channel] = sec_power.get(p.channel, 0.0) + (bonus.power_gain_ratio - 1.0)
            sec_cd[p.channel] = sec_cd.get(p.channel, 1.0) * (1.0 - bonus.cooldown_reduction_ratio)
            # 单枚贡献 = (功率净增益 + 冷却缩减 + 0.5*相位抗扰) * (1 + 0.25 * 下游直连激活数)
            relay_val = round(
                ((bonus.power_gain_ratio - 1.0) + bonus.cooldown_reduction_ratio + 0.5 * bonus.phase_jitter_suppression)
                * (1.0 + 0.25 * downstream_count),
                4,
            )
            total_score += relay_val
            res.medium_relay_details.append(
                {
                    "rune_id": p.rune_id,
                    "channel": p.channel,
                    "power_gain_ratio": bonus.power_gain_ratio,
                    "cooldown_reduction_ratio": bonus.cooldown_reduction_ratio,
                    "phase_jitter_suppression": bonus.phase_jitter_suppression,
                    "downstream_activated": downstream_count,
                    "relay_score": relay_val,
                }
            )
        res.coherent_relay_score = round(total_score, 4)
        res.total_power_multiplier = round(1.0 + power_bonus_sum, 4)
        res.total_cooldown_multiplier = round(cooldown_mult, 4)
        res.sector_multipliers = {
            ch: {
                "power_multiplier": round(1.0 + sec_power[ch], 4),
                "cooldown_multiplier": round(sec_cd[ch], 4),
            }
            for ch in sec_power
        }

    # 5. 汇总已激活符文授予的能力列表（granted_capabilities，去重且按坐标序确定性排列）
    terminal_coords = {p.coord for p in res.terminal_boosted}
    seen_caps: Set[str] = set()
    eci_raw = 0.0

    for c, p in sorted(res.activated.items()):
        r_def = world.runes.get(p.rune_id) if world is not None else None
        if r_def is not None:
            cap = getattr(r_def, "granted_capability", "") or r_def.name
            if cap and cap not in seen_caps:
                seen_caps.add(cap)
                res.granted_capabilities.append(cap)
            base_weight = float(getattr(r_def, "eci_weight", GRADE_DEFAULT_ECI.get(p.grade, 1.0)))
        else:
            base_weight = GRADE_DEFAULT_ECI.get(p.grade, 1.0)
        eci_raw += base_weight * (1.25 if c in terminal_coords else 1.0)

    # 6. 等效战力指数 ECI（综合激活符文权重、末端强化、中等相干中继与均位三符共鸣）
    eci_raw += res.coherent_relay_score * 2.0 + len(res.resonances) * 10.0
    res.eci = round(eci_raw, 2)

    # 7. 热负荷与邻接散热检查：高热元素符文须紧邻至少 1 枚已激活散热符文（如 RN-059）
    for c, p in sorted(res.activated.items()):
        if p.channel != "元素":
            continue
        r_def = world.runes.get(p.rune_id) if world is not None else None
        is_high_heat = (
            getattr(r_def, "heat_load", "low") == "high"
            if r_def is not None
            else p.rune_id in HIGH_HEAT_ELEMENT_RUNES
        )
        if not is_high_heat:
            continue
        has_adj_cooling = False
        for dq, dr in DIRS:
            nb = (c[0] + dq, c[1] + dr)
            nb_rune = res.activated.get(nb)
            if nb_rune is None:
                continue
            nb_def = world.runes.get(nb_rune.rune_id) if world is not None else None
            if (
                bool(getattr(nb_def, "is_cooling", False))
                if nb_def is not None
                else nb_rune.rune_id in COOLING_RUNES
            ):
                has_adj_cooling = True
                break
        if not has_adj_cooling:
            cooler_def = world.runes.get("RN-059") if world is not None else None
            cooler_label = f"RN-059 {cooler_def.name}" if cooler_def is not None else "RN-059 汲寒符"
            res.thermal_warnings.append(
                f"{p.rune_id}@{c}: 高热元素符文缺少相邻已激活散热符文（如 {cooler_label}），连续施法将触发热力学第二定律背板废热过载"
            )

    # 8. 多扇区按需拼装工程提示（零人为位型数值增益，仅据实报告供能分流与单线程切频约束）
    sector_counts: Dict[str, int] = {}
    for ch in SECTOR_CHANNELS:
        cnt = sum(1 for p in res.activated.values() if p.channel == ch)
        if cnt > 0:
            sector_counts[ch] = cnt
    res.active_sector_counts = sector_counts

    if len(sector_counts) >= 2:
        total_intakes = sum(res.central_intakes_used.values())
        sectors_desc = "、".join(f"{ch}({cnt})" for ch, cnt in sector_counts.items())
        res.multi_sector_notes.append(
            f"多系按需拼装（{len(sector_counts)} 区：{sectors_desc}），共占用 {total_intakes} 处中央供能入口："
            f"多区并发将分流中央 19 格晶体峰值带宽，实战建议错峰切频调用。"
        )
        activated_ids = {p.rune_id for p in res.activated.values()}
        has_group_b_sync = any("均位B" in r for r in res.resonances)
        if "RN-006" not in activated_ids and not has_group_b_sync:
            dual_def = world.runes.get("RN-006") if world is not None else None
            dual_label = f"RN-006 {dual_def.name}" if dual_def is not None else "RN-006 分念符"
            res.multi_sector_notes.append(
                f"多区操作未挂载 {dual_label}（且未触发均位B同调）：跨扇区切换存在单线程切频空窗，需依赖固定肌肉记忆节拍或双板分兵化解。"
            )

    return res


def simulate_slots(
    slots: Sequence[BoardSlot],
    world: Any,
    board: Optional[HoneycombBoard] = None,
    char_state: Optional[Any] = None,
) -> SimulationResult:
    """引用驱动摆盘模拟：通过 world.runes[rune_id] 派生实体属性并执行同步波前模拟。"""
    placements: List[PlacedRune] = []
    errors: List[str] = []
    for slot in slots:
        try:
            placements.extend(resolve_slots([slot], world))
        except (KeyError, ValueError) as exc:
            errors.append(str(exc))
    if char_state is not None:
        counts: Dict[str, int] = {}
        for p in placements:
            counts[p.rune_id] = counts.get(p.rune_id, 0) + 1
        for rid, need in counts.items():
            owned = len(char_state.active_rune_instances(rid))
            if need > owned:
                errors.append(
                    f"库存不足: {char_state.character_id} 仅持有 {owned} 枚可用 {rid}，无法摆盘 {need} 枚"
                )
    if errors:
        return SimulationResult(valid=False, errors=errors)
    return simulate_board(placements, board=board, world=world)


def find_vertex_disjoint_paths_maxflow(
    sector: Set[Coord],
    borders: Set[Coord],
    targets: Sequence[Coord],
    blocked: Set[Coord],
) -> Optional[List[List[Coord]]]:
    """用节点分裂最大流（Edmonds-Karp）求 3 条从边界格到目标邻格的严格点不相交路径。"""
    nodes = sorted(sector - blocked)
    if any(t not in sector or t in blocked for t in targets) or len(set(targets)) != len(targets):
        return None

    SRC = ("SRC", 0)
    SNK = ("SNK", 0)
    adj: Dict[Any, Dict[Any, int]] = {SRC: {}, SNK: {}}

    def add_edge(u: Any, v: Any, cap: int) -> None:
        adj.setdefault(u, {})
        adj.setdefault(v, {})
        adj[u][v] = adj[u].get(v, 0) + cap
        adj[v].setdefault(u, 0)

    for c in nodes:
        add_edge(("in", c), ("out", c), 1)
        if c in borders:
            add_edge(SRC, ("in", c), 1)
        if c in targets:
            add_edge(("out", c), SNK, 1)
        for dq, dr in DIRS:
            nb = (c[0] + dq, c[1] + dr)
            if nb in sector and nb not in blocked:
                add_edge(("out", c), ("in", nb), 1)

    # Edmonds-Karp
    flow = 0
    while flow < len(targets):
        parent: Dict[Any, Any] = {SRC: None}
        q = deque([SRC])
        while q and SNK not in parent:
            u = q.popleft()
            for v, cap in adj[u].items():
                if cap > 0 and v not in parent:
                    parent[v] = u
                    q.append(v)
        if SNK not in parent:
            return None
        v = SNK
        while v != SRC:
            u = parent[v]
            adj[u][v] -= 1
            adj[v][u] += 1
            v = u
        flow += 1

    # 提取 3 条路径（从 SRC 出发沿满流边追踪到 SNK）
    paths: List[List[Coord]] = []
    for start_node, cap in adj[SRC].items():
        # 原容量 1，残量 0 表示已走流
        if cap == 0 and start_node[0] == "in":
            path: List[Coord] = []
            cur_c = start_node[1]
            while True:
                path.append(cur_c)
                if adj[("out", cur_c)].get(SNK, 1) == 0 and cur_c in targets:
                    break
                nxt_c = None
                for v, rcap in adj[("out", cur_c)].items():
                    if isinstance(v, tuple) and v[0] == "in" and rcap == 0 and v[1] != cur_c:
                        nxt_c = v[1]
                        break
                if nxt_c is None:
                    return None
                cur_c = nxt_c
            paths.append(path)
    return paths if len(paths) == len(targets) else None


def demo_triple_resonance_layout(
    group: str = "A",
    board: Optional[HoneycombBoard] = None,
    target_ports: Tuple[int, int, int] = (0, 2, 4),
    t3_ids: Optional[Dict[str, str]] = None,
) -> List[PlacedRune]:
    """用最大流生成可在任意 L>=3 蜂巢符文板上触发均位 A/B 三符共鸣（支持连/均/偏）的示范摆盘。"""
    board = board or HoneycombBoard(side_len=3)
    target_channels = ("精神", "繁育", "力量") if group.upper() == "A" else ("坚韧", "心灵", "元素")
    default_t3 = {
        "精神": "RN-011",
        "繁育": "RN-022",
        "力量": "RN-033",
        "坚韧": "RN-044",
        "心灵": "RN-055",
        "元素": "RN-066",
    }
    if t3_ids:
        default_t3.update(t3_ids)

    placements: List[PlacedRune] = []
    for ch in target_channels:
        sector = board.sector_cells[ch]
        borders = board.border_cells(ch)
        placed_for_ch: Optional[List[PlacedRune]] = None

        # 高等符文禁止放边界格（ADR-012）
        for t in sorted(sector - borders):
            nbs = [(t[0] + DIRS[d][0], t[1] + DIRS[d][1]) for d in target_ports]
            if not all(nb in sector for nb in nbs):
                continue
            paths = find_vertex_disjoint_paths_maxflow(sector, borders, nbs, {t})
            if paths is None:
                continue

            local_tiles: List[PlacedRune] = []
            valid_layout = True
            for p_idx, path in enumerate(paths):
                for step_idx, cell in enumerate(path):
                    c_dirs = board.center_facing_dirs(cell)
                    if step_idx == 0:
                        in_dir = c_dirs[0]
                    else:
                        prev = path[step_idx - 1]
                        in_dir = DIRS.index((prev[0] - cell[0], prev[1] - cell[1]))
                    if step_idx == len(path) - 1:
                        out_dir = DIRS.index((t[0] - cell[0], t[1] - cell[1]))
                    else:
                        nxt = path[step_idx + 1]
                        out_dir = DIRS.index((nxt[0] - cell[0], nxt[1] - cell[1]))
                    if out_dir in c_dirs:
                        valid_layout = False
                        break
                    local_tiles.append(
                        PlacedRune(
                            rune_id=f"T1-{ch}-{p_idx+1}-{step_idx+1}",
                            channel=ch,
                            grade="初等",
                            coord=cell,
                            ports=(in_dir, out_dir),
                        )
                    )
                if not valid_layout:
                    break
            if not valid_layout:
                continue

            local_tiles.append(
                PlacedRune(
                    rune_id=default_t3[ch],
                    channel=ch,
                    grade="高等",
                    coord=t,
                    ports=target_ports,
                )
            )
            placed_for_ch = local_tiles
            break

        if placed_for_ch is None:
            raise RuntimeError(f"{ch}区在 L={board.side_len} 下未找到端口 {target_ports} 的三路汇流排布")
        placements.extend(placed_for_ch)
    return placements
