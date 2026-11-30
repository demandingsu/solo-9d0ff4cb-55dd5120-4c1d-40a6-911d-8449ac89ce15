"""Flask 接口层测试：初始化、误选不可拆珠保持珠序、改顺序重算、完成态、无解提示。"""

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


def test_index_renders(client):
    resp = client.get("/")
    assert resp.status_code == 200
    assert "串珠挂饰返工规划".encode() in resp.data


def test_full_flow_with_shared_bead_and_reorder(client):
    r = post(client, "/api/init", DEMO_PAYLOAD)
    assert r.status_code == 200
    state = r.get_json()["state"]
    assert state["removable"] == [1, 6]
    assert state["plan"][-1] == 4
    assert state["plan"] == [1, 2, 3, 6, 4] or len(state["plan"]) == 5
    assert state["possible"] is True

    # 中途改拆顺序：先拆 6（非建议的第一步 1），后端重算
    r = post(client, "/api/remove", {"bead": 6})
    assert r.status_code == 200
    state = r.get_json()["state"]
    assert 6 in state["removed"]
    # 绳B 上 6 消失，绳A 珠序不变
    cord_b = next(c for c in state["cords"] if c["name"] == "绳B")
    assert cord_b["beads"] == [5, 3]
    cord_a = next(c for c in state["cords"] if c["name"] == "绳A")
    assert cord_a["beads"] == [1, 2, 3, 4]
    # 重算后的计划仍然最短且通向错珠
    assert state["plan"][-1] == 4
    assert len(state["plan"]) == 4  # 已拆 1 颗，剩 4 颗

    # 拆共用珠 3 之前，它在绳A 上还没露出 -> 不可拆
    r = post(client, "/api/remove", {"bead": 3})
    assert r.status_code == 409
    body = r.get_json()
    assert "不可拆" in body["error"]
    # 珠序保持不变
    assert body["state"]["removed"] == [6]

    # 按顺序拆 1、2，3 才在两根绳的敞端同时露出
    for bead in (1, 2):
        r = post(client, "/api/remove", {"bead": bead})
        assert r.status_code == 200
    state = r.get_json()["state"]
    assert 3 in state["removable"]

    # 拆共用珠 3：两根绳同时移除
    r = post(client, "/api/remove", {"bead": 3})
    state = r.get_json()["state"]
    assert 3 in state["removed"]
    cord_a = next(c for c in state["cords"] if c["name"] == "绳A")
    cord_b = next(c for c in state["cords"] if c["name"] == "绳B")
    assert cord_a["beads"] == [4]
    assert cord_b["beads"] == [5]

    # 取出错珠，标记完成
    r = post(client, "/api/remove", {"bead": 4})
    state = r.get_json()["state"]
    assert r.status_code == 200
    assert state["solved"] is True
    assert state["plan"] is None or state["plan"] == []


def test_illegal_click_keeps_order_and_allows_retry(client):
    post(client, "/api/init", DEMO_PAYLOAD)
    # 珠 2 在绳A 内部，不可拆
    r = post(client, "/api/remove", {"bead": 2})
    assert r.status_code == 409
    state = r.get_json()["state"]
    assert state["removed"] == []
    cord_a = next(c for c in state["cords"] if c["name"] == "绳A")
    assert cord_a["beads"] == [1, 2, 3, 4]
    # 再点合法珠 1，正常工作
    r = post(client, "/api/remove", {"bead": 1})
    assert r.status_code == 200
    assert r.get_json()["state"]["removed"] == [1]


def test_kept_bead_cannot_be_removed(client):
    post(client, "/api/init", DEMO_PAYLOAD)
    r = post(client, "/api/remove", {"bead": 5})
    assert r.status_code == 409
    assert "保留珠" in r.get_json()["error"] or "不可拆" in r.get_json()["error"]


def test_impossible_puzzle_reports_blocked(client):
    payload = {
        "cords": [
            {"name": "绳A", "beads": "1,2", "left_sealed": True, "right_sealed": True},
        ],
        "kept": "",
        "target": "2",
    }
    r = post(client, "/api/init", payload)
    assert r.status_code == 200
    state = r.get_json()["state"]
    assert state["plan"] is None
    assert state["possible"] is False
    assert state["solved"] is False


def test_validation_errors(client):
    r = post(client, "/api/init", {"cords": [], "kept": "", "target": "1"})
    assert r.status_code == 400
    assert "至少" in r.get_json()["error"]

    bad = dict(DEMO_PAYLOAD, target="99")
    r = post(client, "/api/init", bad)
    assert r.status_code == 400
    assert "不在任何绳上" in r.get_json()["error"]

    dup = {
        "cords": [{"name": "A", "beads": "1,1,2",
                   "left_sealed": False, "right_sealed": False}],
        "kept": "", "target": "2",
    }
    r = post(client, "/api/init", dup)
    assert r.status_code == 400
    assert "不能重复" in r.get_json()["error"]


def test_reset_restores_initial_order(client):
    post(client, "/api/init", DEMO_PAYLOAD)
    post(client, "/api/remove", {"bead": 1})
    post(client, "/api/remove", {"bead": 6})
    r = post(client, "/api/reset")
    state = r.get_json()["state"]
    assert state["removed"] == []
    assert state["removable"] == [1, 6]
    cord_a = next(c for c in state["cords"] if c["name"] == "绳A")
    assert cord_a["beads"] == [1, 2, 3, 4]


def test_state_requires_init(client):
    assert client.get("/api/state").status_code == 404
    assert post(client, "/api/remove", {"bead": 1}).status_code == 400
