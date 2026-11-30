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

// 页面当前显示的珠号版本：每次渲染时以服务端状态为准；
// 拆珠请求带上它，改号先成功时旧页的拆珠会被后端拒绝并刷新。
let currentVersion = 0;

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
    body: JSON.stringify({ bead, version: currentVersion }),
  });
  const data = await resp.json();
  if (!data.ok) {
    // 误选不可拆珠或页面珠号已过期：后端未改状态，前端同样保留原珠序；
    // 若后端回了最新状态（如改号后的新珠序），直接按它刷新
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
  // 记录服务端珠号版本，后续拆珠请求带回
  currentVersion = state.version;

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
  document.getElementById("version-value").textContent = `v${state.version}`;

  if (!keepMessages) boardOk.hidden = true;
}

// ---------------- 工艺图改号 ----------------

const renumberRows = document.getElementById("renumber-rows");

function addRenumberRow(oldVal = "", newVal = "") {
  const row = document.createElement("div");
  row.className = "renumber-row";
  row.innerHTML = `
    <input type="number" min="1" step="1" class="rn-old" placeholder="旧号" value="${escapeHtml(oldVal)}">
    <span class="rn-arrow">→</span>
    <input type="number" min="1" step="1" class="rn-new" placeholder="新号" value="${escapeHtml(newVal)}">
    <button type="button" class="del">删除</button>
  `;
  row.querySelector(".del").addEventListener("click", () => row.remove());
  renumberRows.appendChild(row);
}

function resetRenumberRows() {
  renumberRows.innerHTML = "";
  addRenumberRow();
  addRenumberRow(); // 默认两行，方便直接填一组对调
}

document.getElementById("add-renumber").addEventListener("click", () => addRenumberRow());

document.getElementById("submit-renumber").addEventListener("click", async () => {
  const pairs = [];
  let formError = null;
  renumberRows.querySelectorAll(".renumber-row").forEach(row => {
    const oldRaw = row.querySelector(".rn-old").value.trim();
    const newRaw = row.querySelector(".rn-new").value.trim();
    if (!oldRaw && !newRaw) return; // 整行留空则忽略
    if (!oldRaw || !newRaw) {
      formError = "每组都要同时填旧号和新号，整行留空可忽略";
      return;
    }
    pairs.push({ old: oldRaw, new: newRaw });
  });
  if (formError) { showBoardError(formError); return; }
  if (!pairs.length) { showBoardError("至少填写一组「旧号 → 新号」"); return; }

  const resp = await fetch("/api/renumber", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ pairs }),
  });
  const data = await resp.json();
  if (!data.ok) {
    // 整批退回：珠序不变；若后端回了状态则按它刷新核对
    showBoardError(data.error);
    if (data.state) render(data.state, true);
    return;
  }
  resetRenumberRows();
  render(data.state);
  if (data.state.message) showBoardOk(data.state.message);
});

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
// 改号区默认两组空行
resetRenumberRows();
