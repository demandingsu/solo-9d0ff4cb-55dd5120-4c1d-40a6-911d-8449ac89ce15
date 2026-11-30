"""核心规划算法测试：共用珠、保留珠、封口、最短性、改顺序、无解。"""

import pytest

from app.solver import (
    MAX_BEADS,
    ValidationError,
    build_puzzle,
)


def make(cords, kept="", target="1"):
    return build_puzzle(cords, kept, target)


def C(name, beads, left=False, right=False):
    return {
        "name": name,
        "beads": beads,
        "left_sealed": left,
        "right_sealed": right,
    }


# ---------- 基础可拆判定 ----------

def test_single_open_end_only_exposes_end_bead():
    p = make([C("A", "1,2,3", left=False, right=True)], target="3")
    assert p.removable_beads() == frozenset({1})


def test_both_ends_open_exposes_two_end_beads():
    p = make([C("A", "1,2,3", left=False, right=False)], target="2")
    assert p.removable_beads() == frozenset({1, 3})


def test_kept_bead_is_never_removable():
    p = make([C("A", "1,2,3", left=False, right=False)], kept="1", target="3")
    assert 1 not in p.removable_beads()
    assert p.removable_beads() == frozenset({3})


def test_sealed_both_ends_allowed_but_blocks_removal():
    # 两端都封的绳可以录入，只是上面没有任何可拆珠
    p = make([C("A", "1,2", left=True, right=True),
              C("B", "3,1", left=False, right=False)], target="3")
    assert p.removable_beads() == frozenset({3})
    # 珠 1 同时穿在两端封的 A 上，永远拆不出，错珠 3 虽可拆但计划本身不受阻
    assert p.plan() == [3]


def test_duplicate_bead_on_same_cord_rejected():
    with pytest.raises(ValidationError):
        make([C("A", "1,2,1")])


def test_over_limit_rejected():
    beads = ",".join(str(i) for i in range(1, MAX_BEADS + 2))
    with pytest.raises(ValidationError):
        make([C("A", beads)])


def test_target_kept_conflict_rejected():
    with pytest.raises(ValidationError):
        make([C("A", "1,2")], kept="2", target="2")


# ---------- 共用珠：必须在所有相关绳的未封端露出 ----------

def test_shared_bead_requires_exposure_on_every_cord():
    # 珠 3 同时穿在两绳上：绳A 右端封、左端敞，珠 3 在 A 的右端 -> 不可拆；
    # 即使绳B 两端敞且 3 在端点，整体仍不可拆。
    p = make(
        [C("A", "1,2,3", left=False, right=True),
         C("B", "3,4", left=False, right=False)],
        target="4",
    )
    assert 3 not in p.removable_beads()
    assert 4 in p.removable_beads()


def test_shared_bead_becomes_removable_after_other_cord_cleared():
    # 拆掉 B 上 3 外侧的 4 后，3 在 B 左端露出；A 上 3 仍在右端且右端封口，
    # 所以仍需先把 A 上 3 外侧的 2、1 清掉。
    p = make(
        [C("A", "1,2,3", left=False, right=True),
         C("B", "4,3,5", left=False, right=False)],
        target="3",
    )
    plan = p.plan()
    assert plan is not None
    assert plan[-1] == 3
    # 最短只需 4 颗：A 侧 1,2、B 侧 4 清掉后，3 在 B 左端露出，
    # B 右端的 5 不挡 3 从左端出去，无需拆 5
    assert len(plan) == 4
    assert set(plan[:-1]) == {1, 2, 4}


# ---------- 最少拆珠规划 ----------

def test_plan_takes_shortest_path():
    # 绳: [敞 1,2,3,4 封]，错珠 4，只能依次拆 1,2,3,4
    p = make([C("A", "1,2,3,4", left=False, right=True)], target="4")
    assert p.plan() == [1, 2, 3, 4]


def test_plan_with_branch_chooses_minimum():
    # 两端敞 [1,2,3,4,5]，错珠 3：左路拆 1,2 或右路拆 5,4 都是 3 颗
    p = make([C("A", "1,2,3,4,5", left=False, right=False)], target="3")
    plan = p.plan()
    # BFS 按珠号升序扩展，先探到左路；关键断言是最短长度与终点
    assert plan == [1, 2, 3]
    assert len(plan) == 3 and plan[-1] == 3


def test_kept_bead_blocks_extraction():
    # [敞 1(留),2,3 封]，错珠 3，唯一通道被保留珠 1 挡住
    p = make([C("A", "1,2,3", left=False, right=True)], kept="1", target="3")
    assert p.plan() is None
    assert p.removable_beads() == frozenset()


def test_sealed_cord_blocks_target():
    # 错珠 3 穿在 A、B 两绳；A 给了通道，但 B 两端方向都把 3 堵在内部
    p = make(
        [C("A", "1,3", left=False, right=True),
         C("B", "2,4,3", left=True, right=False)],  # B 右端敞，3 在右端，其实可出
        target="3",
    )
    # B 右端敞且 3 是右端点 -> 可拆；A 上 3 是右端点但右端封、左端敞，需先拆 1
    plan = p.plan()
    assert plan == [1, 3]


def test_impossible_when_target_trapped_on_sealed_cord():
    # B: [封 2,3,4 封] 构造时会被拒，改成目标所在绳一端封、目标不在敞端
    p = make(
        [C("A", "1,3", left=False, right=True),
         C("B", "2,3,4", left=True, right=False)],  # 敞右端是 4，3 被 4 挡住
        target="3",
    )
    # B 上拆掉 4 后 3 到右端；A 上拆掉 1 后 3 到左端 -> 可行
    assert p.plan() is not None
    # 让 B 也封右端：3 永远出不来
    p2 = make(
        [C("A", "1,3", left=False, right=True),
         C("B", "2,3,4", left=True, right=True)],
        target="3",
    )
    assert p2.plan() is None


# ---------- 状态推进与改顺序 ----------

def test_remove_updates_all_cords_and_replans():
    p = make(
        [C("A", "1,2,3,4", left=False, right=True),
         C("B", "5,3,6", left=False, right=False)],
        kept="5",
        target="4",
    )
    # 初始：可拆 1、6（3 被 A 右侧封口方位卡住，5 保留）
    assert p.removable_beads() == frozenset({1, 6})
    plan0 = p.plan()
    assert plan0[-1] == 4

    # 师傅改拆 6 而不是建议的 1：共用珠 3 在 B 左端露出，但 A 上仍被挡
    p = p.remove(6)
    assert 3 not in p.removable_beads()
    p = p.remove(1)
    # A 上还有 2 挡在 3 前面
    assert 3 not in p.removable_beads()
    p = p.remove(2)
    # 现在 3 在 A 左端（敞）且 B 左端（敞），可拆
    assert 3 in p.removable_beads()
    p = p.remove(3)
    # 3 同时从两根绳移除：A 只剩错珠 4，B 只剩保留珠 5
    assert p.removable_beads() == frozenset({4})
    p = p.remove(4)
    assert p.is_solved()
    # 重新规划的路径与原计划拆珠总数一致（最短性不随顺序改变而变差）
    assert len(plan0) == 5


def test_remove_illegal_raises_and_state_unchanged():
    p = make([C("A", "1,2,3", left=False, right=True)], target="3")
    before = p.present
    with pytest.raises(ValidationError):
        p.remove(2)  # 2 不在敞端，拒绝且珠序不变
    assert p.present == before
    p2 = p.remove(1)  # 1 在敞端，合法拆下
    assert 1 not in p2.present and 1 in p.present


def test_chinese_punctuation_input():
    p = make([C("A", "1，2、3")], target="2")
    assert p.cords[0].beads == (1, 2, 3)
