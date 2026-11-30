"""Flask 应用：串珠挂饰返工规划。

会话状态存在 Flask session（签名 cookie）中，不依赖外部存储，
多 gunicorn worker 也能正常工作。
"""

from __future__ import annotations

import os

from flask import Flask, jsonify, render_template, request, session

from .solver import (
    MAX_BEADS,
    ValidationError,
    apply_renumber,
    build_puzzle,
    build_renumber_map,
    puzzle_to_dict,
)


def create_app() -> Flask:
    app = Flask(__name__)
    app.secret_key = os.environ.get("SECRET_KEY", "dev-only-secret-change-me")

    def _load_puzzle():
        data = session.get("puzzle")
        if not data:
            return None
        puzzle = build_puzzle(
            data["cord_inputs"], data["kept_raw"], data["target_raw"]
        )
        # 按已拆珠集合直接恢复当前进度，不重放校验
        return puzzle.restore(frozenset(data.get("removed", [])))

    def _state_view(puzzle):
        plan = None if puzzle.is_solved() else puzzle.plan()
        view = puzzle_to_dict(puzzle, plan)
        view["possible"] = puzzle.is_solved() or plan is not None
        # 珠号版本：每次改号 +1，前端据此发现页面过期
        data = session.get("puzzle") or {}
        view["version"] = int(data.get("version", 0))
        return view

    @app.get("/")
    def index():
        return render_template("index.html", max_beads=MAX_BEADS)

    @app.post("/api/init")
    def init_puzzle():
        payload = request.get_json(force=True, silent=True) or {}
        try:
            puzzle = build_puzzle(
                payload.get("cords", []),
                str(payload.get("kept", "")),
                str(payload.get("target", "")),
            )
        except ValidationError as exc:
            return jsonify({"ok": False, "error": str(exc)}), 400

        session["puzzle"] = {
            "cord_inputs": payload.get("cords", []),
            "kept_raw": str(payload.get("kept", "")),
            "target_raw": str(payload.get("target", "")),
            "removed": [],
            "version": 0,
        }
        view = _state_view(puzzle)
        return jsonify({"ok": True, "state": view})

    @app.post("/api/remove")
    def remove_bead():
        puzzle = _load_puzzle()
        if puzzle is None:
            return jsonify({"ok": False, "error": "尚未录入挂饰，请先初始化"}), 400

        payload = request.get_json(force=True, silent=True) or {}
        try:
            bead = int(payload.get("bead"))
        except (TypeError, ValueError):
            return jsonify({"ok": False, "error": "珠号必须是整数"}), 400

        # 拆珠请求必须带上页面当前珠号版本：改号先成功时，旧页面按旧号
        # 发来的拆珠请求在此被拒绝，并回最新状态让旧页刷新珠序。
        if "version" not in payload:
            return jsonify({"ok": False, "error": "拆珠请求缺少珠号版本号 version"}), 400
        try:
            version = int(payload.get("version"))
        except (TypeError, ValueError):
            return jsonify({"ok": False, "error": "珠号版本号必须是整数"}), 400
        current_version = int(session["puzzle"].get("version", 0))
        if version != current_version:
            return jsonify({
                "ok": False,
                "stale": True,
                "error": "工艺图已改号，本页还是旧珠号；已刷新为最新珠序，请核对后再拆",
                "state": _state_view(puzzle),
            }), 409

        if bead not in puzzle.present:
            return jsonify({
                "ok": False,
                "error": f"珠 {bead} 已不在挂饰上",
                "state": _state_view(puzzle),
            }), 400

        if not puzzle.is_removable(bead):
            # 误选不可拆的珠：保留原珠序，仅回提示与当前状态
            return jsonify({
                "ok": False,
                "error": f"珠 {bead} 当前不可拆：它没有在所穿的每根绳的未封端露出，珠序保持不变",
                "state": _state_view(puzzle),
            }), 409

        puzzle = puzzle.remove(bead)
        session["puzzle"]["removed"] = sorted(
            puzzle.all_beads - puzzle.present
        )
        session.modified = True
        view = _state_view(puzzle)
        if view["solved"]:
            view["message"] = f"错珠 {bead} 已取出，返工完成"
        return jsonify({"ok": True, "state": view})

    @app.post("/api/renumber")
    def renumber():
        data = session.get("puzzle")
        if not data:
            return jsonify({"ok": False, "error": "尚未录入挂饰，请先初始化"}), 400

        payload = request.get_json(force=True, silent=True) or {}
        raw_pairs = payload.get("pairs")
        if not isinstance(raw_pairs, list) or not raw_pairs:
            return jsonify({"ok": False, "error": "至少要提交一组「旧号 → 新号」"}), 400
        pairs: list[tuple[int, int]] = []
        for item in raw_pairs:
            if not isinstance(item, dict):
                return jsonify({"ok": False, "error": "每组改号须为 {\"old\": 旧号, \"new\": 新号}"}), 400
            try:
                old = int(item.get("old"))
                new = int(item.get("new"))
            except (TypeError, ValueError):
                return jsonify({"ok": False, "error": "旧号、新号都必须是整数"}), 400
            if old < 1 or new < 1:
                return jsonify({"ok": False, "error": "珠号必须为正整数"}), 400
            pairs.append((old, new))

        puzzle = _load_puzzle()
        try:
            # 同批旧号按改号前编号认珠；撞号（含已拆珠）则整批退回
            final = build_renumber_map(pairs, puzzle.all_beads)
        except ValidationError as exc:
            return jsonify({
                "ok": False,
                "error": str(exc),
                "state": _state_view(puzzle),
            }), 409

        cords, kept, target, removed = apply_renumber(
            data["cord_inputs"], data["kept_raw"], data["target_raw"],
            data.get("removed", []), final,
        )
        session["puzzle"] = {
            "cord_inputs": cords,
            "kept_raw": kept,
            "target_raw": target,
            "removed": removed,
            "version": int(data.get("version", 0)) + 1,
        }
        session.modified = True
        view = _state_view(_load_puzzle())
        pairs_txt = "、".join(f"{o}→{n}" for o, n in pairs)
        view["message"] = (
            f"改号已生效（{pairs_txt}）；保留珠、错珠、已拆清单同步换号"
        )
        return jsonify({"ok": True, "state": view})

    @app.post("/api/reset")
    def reset():
        data = session.get("puzzle")
        if not data:
            return jsonify({"ok": False, "error": "尚未录入挂饰"}), 400
        # 重新构造并清空已拆记录，恢复完整珠序
        fresh = build_puzzle(
            data["cord_inputs"], data["kept_raw"], data["target_raw"]
        )
        session["puzzle"]["removed"] = []
        session.modified = True
        return jsonify({"ok": True, "state": _state_view(fresh)})

    @app.get("/api/state")
    def state():
        puzzle = _load_puzzle()
        if puzzle is None:
            return jsonify({"ok": False, "error": "尚未录入挂饰"}), 404
        return jsonify({"ok": True, "state": _state_view(puzzle)})

    return app


def main() -> None:  # pragma: no cover
    app = create_app()
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", "8000")))
