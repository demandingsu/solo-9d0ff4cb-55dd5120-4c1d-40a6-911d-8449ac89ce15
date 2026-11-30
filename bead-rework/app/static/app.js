/* 串珠返工前端：纯原生 JS，无外部依赖。 */

const setupPanel = document.getElementById("setup-panel");
const boardPanel = document.getElementById("board-panel");
const cordRows = document.getElementById("cord-rows");
const setupError = document.getElementById("setup-error");
const boardError = document.getElementById("board-error");
const boardOk = document.getElementById("board-ok");

// ---------------- 录入区 ----------------

function addCordRow(data = {}) {
  const row = document.createElement("div");
  row.className = "cord-row";
  row.innerHTML = `
    <input type="text" class="cord-name" placeholder="绳名" value="${escapeHtml(data.name || "")}">
    <input type="text" class="cord-beads" placeholder="珠序，逗号分隔，如 3,1,2" value="${escapeHtml(data.beads || "")}">
    <label class="check"><input type="checkbox" class="cord-left" ${data.left_sealed ? "checked" : ""}> 左端封口</label>
    <label class="check"><input type="checkbox" class="cord-right" ${data.right_sealed ? "checked" : ""}> 右端封口</label>
    <button type="button" class="del">删除</button>
  `;
  row.querySelector(".del").addEventListener("click", () => row.remove());
  cordRows.appendChild(row);
}

function escapeHtml(s) {
  return String(s).replace(/[&<>"']/g, c =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

function readSetup() {
  const cords = [];
  cordRows.querySelectorAll(".cord-row").forEach(row => {
    cords.push({
      name: row.querySelector(".cord-name").value,
      beads: row.querySelector(".cord-beads").value,
      left_sealed: row.querySelector(".cord-left").checked,
      right_sealed: row.querySelector(".cord-right").checked,
    });
  });
  return {
    cords,
    kept: document.getElementById("kept-input").value,
    target: document.getElementById("target-input").value,
  };
}

document.getElementById("add-cord").addEventListener("click", () => addCordRow());

// 演示数据：错珠 4；珠 3 是两绳共用珠；珠 5 保留。
const DEMO = {
  cords: [
    { name: "绳A", beads: "1,2,3,4", left_sealed: false, right_sealed: true },
    { name: "绳B", beads: "5,3,6", left_sealed: false, right_sealed: false },
  ],
  kept: "5",
  target: "4",
};

document.getElementById("load-demo").addEventListener("click", () => {
  cordRows.innerHTML = "";
  DEMO.cords.forEach(addCordRow);
  document.getElementById("kept-input").value = DEMO.kept;
  document.getElementById("target-input").value = DEMO.target;
});

document.getElementById("submit-setup").addEventListener("click", async () => {
  setupError.hidden = true;
  const resp = await fetch("/api/init", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(readSetup()),
  });
  const data = await resp.json();
  if (!data.ok) {
    setupError.textContent = data.error;
    setupError.hidden = false;
    return;
  }
  setupPanel.hidden = true;
  boardPanel.hidden = false;
  render(data.state);
});

// ---------------- 返工区 ----------------

function showBoardError(msg) {
  boardOk.hidden = true;
  boardError.textContent = msg;
  boardError.hidden = false;
}

function showBoardOk(msg) {
  boardError.hidden = true;
  boardOk.textContent = msg;
  boardOk.hidden = false;
}

async function removeBead(bead, el) {
  const resp = await fetch("/api/remove", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ bead }),
  });
  const data = await resp.json();
  if (!data.ok) {
    // 误选不可拆珠：后端未改状态，前端同样保留原珠序
    showBoardError(data.error);
    if (el) {
      el.classList.add("not-removable-click");
      setTimeout(() => el.classList.remove("not-removable-click"), 350);
    }
    if (data.state) render(data.state, true);
    return;
  }
  boardError.hidden = true;
  render(data.state);
  if (data.state.message) showBoardOk(data.state.message);
}

function render(state, keepMessages = false) {
  // 状态横幅
  const banner = document.getElementById("status-banner");
  banner.hidden = false;
  if (state.solved) {
    banner.className = "banner done";
    banner.textContent = `✅ 错珠 ${state.target} 已取出，返工完成`;
  } else if (!state.possible) {
    banner.className = "banner blocked";
    banner.textContent = "⚠️ 错珠取不出：在现有封口与保留珠条件下，没有可行的拆珠顺序";
  } else {
    banner.className = "banner working";
    banner.textContent = "返工进行中：点击绿色可拆珠进行确认，顺序可随时调整";
  }

  // 计划
  const planText = document.getElementById("plan-text");
  const planNote = document.getElementById("plan-note");
  planText.innerHTML = "";
  if (state.solved) {
    planText.textContent = "错珠已取出。";
    planNote.textContent = "";
  } else if (state.plan === null) {
    planText.textContent = "无可行方案。";
    planNote.textContent = "请检查封口或保留珠设置；也可恢复初始珠序后重新录入。";
  } else {
    state.plan.forEach((b, i) => {
      const pill = document.createElement("span");
      pill.className = "plan-step";
      if (i === 0) pill.classList.add("next");
      if (b === state.target) pill.classList.add("target");
      pill.textContent = `${i + 1}. 珠${b}`;
      planText.appendChild(pill);
    });
    planNote.textContent =
      `共需拆 ${state.plan.length} 颗（含错珠）。高亮为下一步建议；你可以改拆任意当前可拆的珠，系统会重新规划。`;
  }

  // 绳视图
  const cordsView = document.getElementById("cords-view");
  cordsView.innerHTML = "";
  const removable = new Set(state.removable);
  const kept = new Set(state.kept);

  state.cords.forEach(cord => {
    const box = document.createElement("div");
    box.className = "cord";

    const head = document.createElement("div");
    head.className = "cord-head";
    head.innerHTML = `<strong>${escapeHtml(cord.name)}</strong>`;
    box.appendChild(head);

    const line = document.createElement("div");
    line.className = "cord-line";

    const leftCap = document.createElement("span");
    leftCap.className = "end-cap" + (cord.left_sealed ? "" : " open");
    leftCap.textContent = cord.left_sealed ? "左端封" : "左端敞";
    line.appendChild(leftCap);

    if (cord.beads.length === 0) {
      const empty = document.createElement("span");
      empty.className = "hint";
      empty.textContent = "（绳上已无珠）";
      line.appendChild(empty);
    }
    cord.beads.forEach(b => {
      const bead = document.createElement("span");
      bead.className = "bead";
      bead.textContent = b;
      if (b === state.target) bead.classList.add("target");
      if (kept.has(b)) bead.classList.add("kept");
      if (removable.has(b)) {
        bead.classList.add("removable");
        bead.title = "当前可拆，点击确认";
        bead.addEventListener("click", () => removeBead(b, bead));
      } else {
        bead.title = kept.has(b) ? "保留珠，不可拆" : "未在所有相关绳的未封端露出，暂不可拆";
        bead.addEventListener("click", () => removeBead(b, bead));
      }
      line.appendChild(bead);
    });

    const rightCap = document.createElement("span");
    rightCap.className = "end-cap" + (cord.right_sealed ? "" : " open");
    rightCap.textContent = cord.right_sealed ? "右端封" : "右端敞";
    line.appendChild(rightCap);

    box.appendChild(line);
    cordsView.appendChild(box);
  });

  // 元信息
  document.getElementById("removable-list").textContent =
    state.removable.length ? state.removable.map(b => `珠${b}`).join("、") : "无";
  document.getElementById("kept-list").textContent =
    state.kept.length ? state.kept.map(b => `珠${b}`).join("、") : "无";
  document.getElementById("removed-list").textContent =
    state.removed.length ? state.removed.map(b => `珠${b}`).join("、") : "无";

  if (!keepMessages) boardOk.hidden = true;
}

document.getElementById("reset-btn").addEventListener("click", async () => {
  const resp = await fetch("/api/reset", { method: "POST" });
  const data = await resp.json();
  if (data.ok) {
    render(data.state);
    showBoardOk("已恢复初始珠序");
  } else {
    showBoardError(data.error);
  }
});

document.getElementById("reinit-btn").addEventListener("click", () => {
  boardPanel.hidden = true;
  setupPanel.hidden = false;
  setupError.hidden = true;
  boardError.hidden = true;
  boardOk.hidden = true;
});

// 初始化两根空白绳
addCordRow();
addCordRow();
