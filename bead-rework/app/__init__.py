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
    build_puzzle,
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
