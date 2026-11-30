"""改号接口测试：批量改号、对调、撞号整批退回、与拆珠交错、双标签页。"""

import json

import pytest

from app import create_app


DEMO_PAYLOAD = {
    "cords": [
        {"name": "绳A", "beads": "1,2,3,4", "left_sealed": False, "right_sealed": True},
        {"name": "绳B", "beads": "5,3,6", "left_sealed": False, "right_sealed": False},
    ],
    "kept": "5",
    "target": "4",
}


@pytest.fixture()
def client():
    app = create_app()
    app.config["TESTING"] = True
    return app.test_client()


def post(client, url, payload=None):
    return client.post(url, data=json.dumps(payload or {}),
                       content_type="application/json")


def init(client):
    r = post(client, "/api/init", DEMO_PAYLOAD)
    assert r.status_code == 200
    return r.get_json()["state"]


def remove(client, bead, version):
    return post(client, "/api/remove", {"bead": bead, "version": version})


def renumber(client, pairs):
    return post(client, "/api/renumber",
                {"pairs": [{"old": o, "new": n} for o, n in pairs]})


def cord(state, name):
    return next(c for c in state["cords"] if c["name"] == name)


# ---------- 批量改号与对调 ----------

def test_renumber_shared_bead_changes_on_every_cord(client):
    state = init(client)
    assert state["version"] == 0

    r = renumber(client, [(3, 30)])
    assert r.status_code == 200
    state = r.get_json()["state"]
    assert state["version"] == 1
    # 共用珠 3 在所穿的两根绳上一起换号
    assert cord(state, "绳A")["beads"] == [1, 2, 30, 4]
    assert cord(state, "绳B")["beads"] == [5, 30, 6]
    # 保留珠、错珠、已拆清单仍对应原来的珠子
    assert state["kept"] == [5]
    assert state["target"] == 4
    assert state["removed"] == []
    # 剩余拆法显示新号
    assert 30 in state["plan"] and 3 not in state["plan"]
    assert state["removable"] == [1, 6]


def test_renumber_swap_two_numbers(client):
    init(client)
    r = renumber(client, [(3, 6), (6, 3)])
    assert r.status_code == 200
    state = r.get_json()["state"]
    # 对调同时生效：A 上的 3 变 6；B 上 3→6、6→3
    assert cord(state, "绳A")["beads"] == [1, 2, 6, 4]
    assert cord(state, "绳B")["beads"] == [5, 6, 3]
    assert state["target"] == 4
    assert state["kept"] == [5]


def test_renumber_kept_and_target_follow(client):
    init(client)
    r = renumber(client, [(4, 44), (5, 55)])
    assert r.status_code == 200
    state = r.get_json()["state"]
    assert state["target"] == 44
    assert state["kept"] == [55]
    # 用新号继续返工直至取出错珠
    for bead in (1, 2, 6, 3):
        r = remove(client, bead, state["version"])
        assert r.status_code == 200
        state = r.get_json()["state"]
    r = remove(client, 44, state["version"])
    state = r.get_json()["state"]
    assert state["solved"] is True
    assert "44" in state["message"]


# ---------- 撞号整批退回 ----------

def test_collision_rolls_back_whole_batch(client):
    init(client)
    # 1→2 而 2 未登记改号：改完两颗珠同号
    r = renumber(client, [(1, 2)])
    assert r.status_code == 409
    body = r.get_json()
    assert "同号" in body["error"]
    # 整批退回：珠序、版本都不变
    state = body["state"]
    assert state["version"] == 0
    assert cord(state, "绳A")["beads"] == [1, 2, 3, 4]
    assert client.get("/api/state").get_json()["state"]["version"] == 0


def test_collision_with_removed_bead_rolls_back(client):
    init(client)
    r = remove(client, 6, 0)
    assert r.status_code == 200
    # 6 已拆下，仍参与同号判定：1→6 撞号
    r = renumber(client, [(1, 6)])
    assert r.status_code == 409
    assert "同号" in r.get_json()["error"]
    state = client.get("/api/state").get_json()["state"]
    assert state["removed"] == [6]
    assert state["version"] == 0
    assert cord(state, "绳A")["beads"] == [1, 2, 3, 4]


def test_renumber_validation_errors(client):
    # 未初始化
    assert renumber(client, [(1, 2)]).status_code == 400
    init(client)
    # 空批
    assert post(client, "/api/renumber", {"pairs": []}).status_code == 400
    # 非整数
    assert post(client, "/api/renumber",
                {"pairs": [{"old": "x", "new": 2}]}).status_code == 400
    # 旧号不在挂饰上
    r = renumber(client, [(99, 100)])
    assert r.status_code == 409
    assert "不在挂饰上" in r.get_json()["error"]
    # 同批旧号重复
    r = renumber(client, [(1, 10), (1, 11)])
    assert r.status_code == 409
    assert "重复登记" in r.get_json()["error"]
    # 都不生效
    assert client.get("/api/state").get_json()["state"]["version"] == 0


# ---------- 改号与拆珠交错 ----------

def test_remove_first_then_renumber_preserves_removal(client):
    """拆珠先确认：随后的改号保留这次拆珠，已拆清单同步换号。"""
    init(client)
    r = remove(client, 6, 0)
    assert r.status_code == 200
    assert r.get_json()["state"]["removed"] == [6]

    r = renumber(client, [(6, 60), (3, 30)])
    assert r.status_code == 200
    state = r.get_json()["state"]
    assert state["version"] == 1
    # 这次拆珠被保留：6 以新号 60 留在已拆清单里
    assert state["removed"] == [60]
    assert cord(state, "绳B")["beads"] == [5, 30]
    assert cord(state, "绳A")["beads"] == [1, 2, 30, 4]
    # 剩余拆法显示新号
    assert 30 in state["plan"] and 3 not in state["plan"]


def test_renumber_first_then_stale_remove_rejected(client):
    """改号先成功：按旧号发来的拆珠请求被拒，响应带最新珠序。"""
    init(client)
    r = renumber(client, [(1, 10)])
    assert r.status_code == 200
    assert r.get_json()["state"]["version"] == 1

    # 旧页面仍按 v0 的珠号发拆珠请求
    r = remove(client, 1, 0)
    assert r.status_code == 409
    body = r.get_json()
    assert body["stale"] is True
    assert "改号" in body["error"]
    # 响应带最新状态，旧页据此显示最新珠序
    state = body["state"]
    assert state["version"] == 1
    assert cord(state, "绳A")["beads"] == [10, 2, 3, 4]
    assert state["removed"] == []

    # 旧号 1 已不存在；用新号 10 + 新版本才能拆
    assert remove(client, 1, 1).status_code == 400
    r = remove(client, 10, 1)
    assert r.status_code == 200
    assert r.get_json()["state"]["removed"] == [10]


def test_remove_requires_version(client):
    init(client)
    r = post(client, "/api/remove", {"bead": 1})
    assert r.status_code == 400
    assert "version" in r.get_json()["error"]
    r = post(client, "/api/remove", {"bead": 1, "version": "x"})
    assert r.status_code == 400


def test_reset_keeps_new_numbers(client):
    """恢复初始珠序时沿用新号。"""
    init(client)
    renumber(client, [(3, 30)])
    r = remove(client, 1, 1)
    assert r.status_code == 200

    r = post(client, "/api/reset")
    assert r.status_code == 200
    state = r.get_json()["state"]
    assert state["removed"] == []
    assert cord(state, "绳A")["beads"] == [1, 2, 30, 4]
    assert cord(state, "绳B")["beads"] == [5, 30, 6]
    # 重置不改珠号，版本不变
    assert state["version"] == 1


def test_two_tabs_interleaved(client):
    """同一挂饰在两个标签页打开（同一浏览器共享会话），交错操作。"""
    init(client)
    tab_a_version = 0  # 标签页 A 显示的珠号版本
    tab_b_version = 0  # 标签页 B 显示的珠号版本

    # A 先确认拆珠 6（拆珠不改版本）
    r = remove(client, 6, tab_a_version)
    assert r.status_code == 200
    tab_a_version = r.get_json()["state"]["version"]

    # B 随后改号：A 的这次拆珠被保留，已拆清单换号
    r = renumber(client, [(6, 60), (1, 10)])
    assert r.status_code == 200
    state = r.get_json()["state"]
    assert state["removed"] == [60]
    tab_b_version = state["version"]

    # A 还停在旧版本，按旧珠序点珠：被拒并拿到最新珠序
    r = remove(client, 1, tab_a_version)
    assert r.status_code == 409
    state = r.get_json()["state"]
    assert cord(state, "绳A")["beads"] == [10, 2, 3, 4]
    tab_a_version = state["version"]

    # A 按最新珠序改用新号 10 拆珠：成功
    r = remove(client, 10, tab_a_version)
    assert r.status_code == 200
    assert r.get_json()["state"]["removed"] == [10, 60]

    # B 用最新版本也能正常拆（B 页面在改号时已刷新）
    r = remove(client, 2, tab_b_version)
    assert r.status_code == 200
