"""串珠返工核心算法。

业务规则
--------
* 一件挂饰由若干根绳组成，每根绳有一个珠序（左端 -> 右端），两端各有
  "封口 / 未封口" 状态。只有未封的一端可以进出珠子。
* 一颗珠可以同时穿在多根绳上；同一根绳上同一珠号只能出现一次。
* 一颗珠要能拆下，必须在它所穿的 *每一根* 绳上都位于该绳的未封端端点；
  若某根绳两端都未封，任意一端的端点都满足；若两端都封，珠永远无法从
  该绳取出。
* 标记为 "保留" 的珠不允许拆。
* 拆下一颗珠时，它从所有相关绳的珠序中同时移除。
* 目标是用最少的拆珠数（包含错珠本身）把错珠取出来。

整件挂饰最多 16 颗珠，状态可以用 16 位掩码表示，直接 BFS 即可保证
拆珠数最少，且天然支持中途改拆顺序后的重新规划。
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field

MAX_BEADS = 16


class ValidationError(ValueError):
    """录入数据不合法。"""


@dataclass(frozen=True)
class Cord:
    """一根绳的静态结构。

    beads 按从左到右的顺序记录珠号（1 起始的整数）。
    left_sealed / right_sealed 为 True 表示该端已封口。
    """

    name: str
    beads: tuple[int, ...]
    left_sealed: bool
    right_sealed: bool


@dataclass
class Puzzle:
    """整件挂饰的状态。

    present 是当前仍在挂饰上的珠号集合；拆珠即从集合和各绳序列中移除。
    """

    cords: list[Cord]
    kept: frozenset[int]
    target: int
    all_beads: frozenset[int]
    # 每颗珠出现在哪些绳上
    _bead_cords: dict[int, list[int]] = field(init=False, repr=False)
    present: frozenset[int] = field(init=False)

    def __post_init__(self) -> None:
        bead_cords: dict[int, list[int]] = {b: [] for b in self.all_beads}
        for idx, cord in enumerate(self.cords):
            for bead in cord.beads:
                bead_cords.setdefault(bead, []).append(idx)
        self._bead_cords = bead_cords
        self.present = frozenset(self.all_beads)

    # ---- 状态推进 -------------------------------------------------------

    def clone_with(self, present: frozenset[int]) -> "Puzzle":
        """生成一个 present 不同、结构相同的副本（BFS 用）。"""
        other = Puzzle(self.cords, self.kept, self.target, self.all_beads)
        other.present = frozenset(present)
        return other

    def restore(self, removed: frozenset[int]) -> "Puzzle":
        """按已拆珠集合直接恢复状态，不重新做可拆校验。

        用于会话回放：历史拆下顺序是师傅确认过的合法操作，只需要还原
        当前还在挂饰上的珠集合即可。
        """
        unknown = set(removed) - set(self.all_beads)
        if unknown:
            raise ValidationError(f"会话中存在未知珠号：{sorted(unknown)}")
        return self.clone_with(self.all_beads - frozenset(removed))

    def cord_beads(self, cord: Cord) -> tuple[int, ...]:
        return tuple(b for b in cord.beads if b in self.present)

    def removable_beads(self) -> frozenset[int]:
        """当前状态下所有可拆的珠。

        规则：未标记保留，且在所穿的每根仍含该珠的绳上，都位于该绳
        当前珠序的未封端端点（端点随拆珠动态变化）。
        """
        candidates = set(self.present) - set(self.kept)
        removable: set[int] = set()
        for bead in candidates:
            ok = True
            for cord_idx in self._bead_cords.get(bead, ()):
                cord = self.cords[cord_idx]
                seq = self.cord_beads(cord)
                if bead not in seq:
                    continue
                if not cord.left_sealed and seq[0] == bead:
                    continue
                if not cord.right_sealed and seq[-1] == bead:
                    continue
                # 该绳两端都封，或珠在两个未封端之间（内部）-> 取不出
                ok = False
                break
            if ok:
                removable.add(bead)
        return frozenset(removable)

    def is_removable(self, bead: int) -> bool:
        return bead in self.removable_beads()

    def remove(self, bead: int) -> "Puzzle":
        if bead not in self.present:
            raise ValidationError(f"珠 {bead} 已不在挂饰上")
        if bead in self.kept:
            raise ValidationError(f"珠 {bead} 是保留珠，不能拆")
        if not self.is_removable(bead):
            raise ValidationError(f"珠 {bead} 当前不可拆：未在所有相关绳的未封端露出")
        return self.clone_with(self.present - {bead})

    # ---- 最少拆珠规划 ---------------------------------------------------

    def plan(self) -> list[int] | None:
        """BFS 求取出错珠的最少拆珠顺序（含错珠本身）。

        返回珠号列表；若错珠无法取出返回 None。
        BFS 按拆珠数逐层扩展，第一次取到 target 的路径即最短路径。
        """
        if self.target not in self.present:
            return []

        start = frozenset(self.present)
        # parent[state] = (上一状态, 本步拆下的珠)
        parent: dict[frozenset[int], tuple[frozenset[int], int]] = {}
        queue: deque[frozenset[int]] = deque([start])
        seen = {start}
        goal: frozenset[int] | None = None

        while queue:
            state = queue.popleft()
            if self.target not in state:
                goal = state
                break
            node = self.clone_with(state)
            for bead in sorted(node.removable_beads()):
                nxt = state - {bead}
                if nxt in seen:
                    continue
                seen.add(nxt)
                parent[nxt] = (state, bead)
                queue.append(nxt)

        if goal is None:
            return None

        # 回溯路径
        path: list[int] = []
        state = goal
        while state != start:
            prev, bead = parent[state]
            path.append(bead)
            state = prev
        path.reverse()
        return path

    def is_solved(self) -> bool:
        return self.target not in self.present


# --------------------------------------------------------------------------
# 录入校验与构造
# --------------------------------------------------------------------------


def _parse_int_list(raw: str, what: str) -> list[int]:
    raw = (raw or "").strip()
    if not raw:
        return []
    parts = [p.strip() for p in raw.replace("，", ",").replace("、", ",").split(",")]
    out: list[int] = []
    for p in parts:
        if not p:
            continue
        try:
            value = int(p)
        except ValueError as exc:
            raise ValidationError(f"{what} 中存在非整数珠号：{p!r}") from exc
        if value < 1:
            raise ValidationError(f"{what} 中珠号必须为正整数：{value}")
        out.append(value)
    return out


def build_puzzle(
    cord_inputs: list[dict],
    kept_raw: str,
    target_raw: str,
) -> Puzzle:
    """根据网页表单录入构造并校验 Puzzle。

    cord_inputs: [{"name": str, "beads": "3,1,2",
                   "left_sealed": bool, "right_sealed": bool}, ...]
    """
    cords: list[Cord] = []
    all_beads: set[int] = set()
    used_names: set[str] = set()

    active = [c for c in cord_inputs if (c.get("beads") or "").strip()]
    if not active:
        raise ValidationError("至少要录入一根穿了珠的绳")

    for i, item in enumerate(active, start=1):
        name = (item.get("name") or f"绳{i}").strip() or f"绳{i}"
        if name in used_names:
            raise ValidationError(f"绳名重复：{name}")
        used_names.add(name)

        beads = tuple(_parse_int_list(item.get("beads", ""), f"【{name}】珠序"))
        if len(beads) != len(set(beads)):
            raise ValidationError(f"【{name}】上珠号不能重复：{beads}")

        left_sealed = bool(item.get("left_sealed"))
        right_sealed = bool(item.get("right_sealed"))
        # 两端都封的绳允许录入：它上面的珠永远无法从该绳取出，
        # 规划器会据此判定错珠取不出，而不是在录入阶段一刀切拒绝。

        cords.append(Cord(name, beads, left_sealed, right_sealed))
        all_beads.update(beads)

    if not all_beads:
        raise ValidationError("没有录入任何珠")
    if len(all_beads) > MAX_BEADS:
        raise ValidationError(f"整件最多 {MAX_BEADS} 颗珠，当前有 {len(all_beads)} 颗")

    kept = set(_parse_int_list(kept_raw, "保留珠"))
    unknown_kept = kept - all_beads
    if unknown_kept:
        raise ValidationError(f"保留珠不在任何绳上：{sorted(unknown_kept)}")

    target_list = _parse_int_list(target_raw, "错珠")
    if len(target_list) != 1:
        raise ValidationError("必须且只能指定一颗错珠")
    target = target_list[0]
    if target not in all_beads:
        raise ValidationError(f"错珠 {target} 不在任何绳上")
    if target in kept:
        raise ValidationError(f"错珠 {target} 同时被标记为保留珠，自相矛盾")

    return Puzzle(cords=cords, kept=frozenset(kept), target=target,
                  all_beads=frozenset(all_beads))


# --------------------------------------------------------------------------
# 工艺图改号
# --------------------------------------------------------------------------


def build_renumber_map(
    pairs: list[tuple[int, int]],
    universe: set[int] | frozenset[int],
) -> dict[int, int]:
    """同批改号映射：所有旧号按改号前的编号同时认珠。

    pairs 为 (旧号, 新号) 列表；universe 为挂饰全部珠号（含已拆下的珠）。
    返回覆盖 universe 的完整映射（未登记改号的珠映射到自身），因此两个
    珠号对调（如 3→9 与 9→3 同批）是同时交换，不会链式传导。

    以下情况抛 ValidationError，调用方应整批退回、保持原状态：
    * 旧号不在挂饰上（含已拆下的珠）；
    * 同一旧号在一批里重复登记；
    * 改完后有两颗珠同号——已拆下的珠也算在内。
    """
    if not pairs:
        raise ValidationError("至少填写一组「旧号 → 新号」")
    mapping: dict[int, int] = {}
    for old, new in pairs:
        if old not in universe:
            raise ValidationError(
                f"旧号 {old} 不在挂饰上（含已拆下的珠），整批未生效"
            )
        if old in mapping:
            raise ValidationError(f"旧号 {old} 在同一批里重复登记，整批未生效")
        mapping[old] = new
    # 同时生效：先按改号前编号算出每颗珠的最终号，再统一校验
    final = {b: mapping.get(b, b) for b in universe}
    owner: dict[int, int] = {}
    for b in sorted(universe):
        n = final[b]
        if n in owner:
            raise ValidationError(
                f"改号后珠 {owner[n]} 与珠 {b} 会同号（都是 {n}），整批已退回"
            )
        owner[n] = b
    return final


def apply_renumber(
    cord_inputs: list[dict],
    kept_raw: str,
    target_raw: str,
    removed: list[int],
    final: dict[int, int],
) -> tuple[list[dict], str, str, list[int]]:
    """把改号映射落到录入数据与已拆清单上。

    共用珠出现在多根绳的珠序里，逐绳改写即在所穿的每根绳上一起换号；
    保留珠、错珠、已拆清单同步换号，仍对应原来的珠子。返回新的
    (cord_inputs, kept_raw, target_raw, removed)，不修改入参。
    """
    new_cords: list[dict] = []
    for item in cord_inputs:
        beads = _parse_int_list(item.get("beads", ""), "珠序")
        new_cords.append({**item, "beads": ",".join(str(final[b]) for b in beads)})
    new_kept = ",".join(str(final[b]) for b in _parse_int_list(kept_raw, "保留珠"))
    new_target = ",".join(str(final[b]) for b in _parse_int_list(target_raw, "错珠"))
    new_removed = sorted(final[int(b)] for b in removed)
    return new_cords, new_kept, new_target, new_removed


def puzzle_to_dict(puzzle: Puzzle, plan: list[int] | None) -> dict:
    """生成给前端的视图数据。"""
    removable = sorted(puzzle.removable_beads())
    cords_view = []
    for cord in puzzle.cords:
        seq = puzzle.cord_beads(cord)
        cords_view.append({
            "name": cord.name,
            "beads": list(seq),
            "left_sealed": cord.left_sealed,
            "right_sealed": cord.right_sealed,
        })
    return {
        "cords": cords_view,
        "kept": sorted(puzzle.kept & puzzle.present),
        "removed": sorted(puzzle.all_beads - puzzle.present),
        "target": puzzle.target,
        "present": sorted(puzzle.present),
        "removable": removable,
        "plan": plan,
        "solved": puzzle.is_solved(),
    }
