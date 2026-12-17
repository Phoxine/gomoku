"use strict";

const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const source = fs.readFileSync(
  path.join(__dirname, "../../src/app/static/game/game.js"), "utf8",
);
const id = "12345678-1234-4234-8234-123456789abc";

function state(stone = 0) {
  const board = Array.from({ length: 15 }, () => Array(15).fill(0));
  board[0][0] = stone;
  return { id, board, current_player: stone ? 2 : 1, status: "in_progress", winner: null };
}

function boardCells(board) {
  return board.children.flatMap((row) => row.children.map((cell) => cell.children[0]));
}

function unavailable(element) {
  return element.getAttribute("aria-disabled") === "true";
}

function page({ saved = null, responder, clipboard }) {
  class Element {
    constructor(name) {
      this.children = [];
      this.listeners = {};
      this.classList = { toggle() {} };
      this.dataset = {};
      this.value = { "game-mode": "two_player", "forbidden-consequence": "warn" }[name] ?? "";
      this.textContent = "";
      this._disabled = false;
      this.tabIndex = 0;
    }
    get disabled() { return this._disabled; }
    set disabled(value) {
      this._disabled = value;
      if (value && document.activeElement === this) document.activeElement = null;
    }
    focus() {
      if (!this.disabled) {
        document.activeElement = this;
        this.listeners.focus?.();
      }
    }
    keydown(key, modifiers = {}) {
      let prevented = false;
      this.listeners.keydown?.({ key, ...modifiers, preventDefault() { prevented = true; } });
      if (!prevented && (key === "Enter" || key === " ")) this.click();
      return prevented;
    }
    setAttribute(name, value) { this[name] = value; }
    getAttribute(name) { return this[name] ?? null; }
    removeAttribute(name) { delete this[name]; }
    submit() {
      let prevented = false;
      const result = this.listeners.submit({ preventDefault() { prevented = true; } });
      assert.equal(prevented, true);
      return result;
    }
    appendChild(child) { this.children.push(child); }
    addEventListener(type, fn) { this.listeners[type] = fn; }
    click() { if (!this.disabled) return this.listeners.click?.(); }
  }
  class Dialog extends Element {
    open = false;

    showModal() {
      this.open = true;
      document.getElementById("forbidden-dismiss").focus();
    }

    close() {
      this.open = false;
      this.listeners.close?.();
    }
  }
  const elements = new Map();
  const document = {
    cookie: "",
    activeElement: null,
    listeners: {},
    addEventListener(type, fn) { this.listeners[type] = fn; },
    getElementById(name) {
      if (!elements.has(name)) {
        elements.set(name, name === "forbidden-dialog" ? new Dialog() : new Element(name));
      }
      return elements.get(name);
    },
    createElement() { return new Element(); },
  };
  const values = new Map(saved ? [["gomoku.gameId", saved]] : []);
  const calls = [];
  const localStorage = {
    getItem(key) { return values.get(key) ?? null; },
    setItem(key, value) { values.set(key, value); },
  };
  async function fetch(url, options = {}) {
    calls.push({ url, options });
    if (url === "/api/v1/csrf/") {
      document.cookie = "csrftoken=test-token";
      return { ok: true, json: async () => ({}) };
    }
    return responder(url, options);
  }
  vm.runInNewContext(source, {
    document, localStorage, fetch, navigator: { clipboard }, console, setTimeout,
  });
  return { document, elements, values, calls };
}

function response(body, status = 200) {
  return { ok: status >= 200 && status < 300, status, json: async () => body };
}

function cpuState(revision) {
  const game = state();
  for (let index = 0; index < revision; index++) game.board[0][index] = index % 2 + 1;
  return { ...game, mode: "cpu", revision, current_player: revision % 2 ? 2 : 1 };
}

test("CPU mode renders the human move before requesting white and guards the board", async () => {
  let completeCpu;
  const app = page({
    responder(url) {
      if (url.endsWith("/moves/")) return response(cpuState(1));
      if (url.endsWith("/cpu-move/")) {
        const cells = boardCells(app.elements.get("board"));
        assert.equal(cells[0].className, "cell black");
        assert.equal(app.elements.get("status-text").textContent, "CPU to play (white)");
        return new Promise((resolve) => { completeCpu = resolve; });
      }
      return response(cpuState(0), 201);
    },
  });
  app.elements.get("game-mode").value = "cpu";
  await app.elements.get("new-game").click();
  assert.deepEqual(JSON.parse(app.calls.at(-1).options.body),
    { mode: "cpu", forbidden_move_policy: "off" });
  const cells = boardCells(app.elements.get("board"));
  cells[0].focus();
  const turn = cells[0].click();
  await new Promise((resolve) => setImmediate(resolve));
  assert.equal(app.calls.find(({ url }) => url.endsWith("/moves/")).options.body,
    '{"x":0,"y":0,"expected_revision":0}');
  assert.equal(app.calls.at(-1).options.body, '{"expected_revision":1}');
  assert.equal(app.calls.at(-1).options.headers["X-CSRFToken"], "test-token");
  assert.ok(cells.every(unavailable));
  const callCount = app.calls.length;
  cells[1].listeners.click();
  assert.equal(cells[0].keydown("ArrowRight"), true);
  assert.equal(app.document.activeElement, cells[1]);
  assert.equal(app.calls.length, callCount);
  const retry = app.elements.get("retry-turn");
  assert.equal(retry.hidden, false);
  retry.focus();
  assert.equal(app.document.activeElement, retry);
  completeCpu(response(cpuState(2)));
  await turn;
  assert.equal(retry.hidden, true);
  assert.equal(cells[1].className, "cell white");
  assert.equal(app.elements.get("status-text").textContent, "Your turn (black)");
  assert.equal(app.document.activeElement, cells[1]);
  assert.equal(unavailable(cells[1]), true);
});

test("interrupted CPU advance keeps the saved board and retries from a fresh GET", async () => {
  let cpuPosts = 0;
  const app = page({
    saved: id,
    responder(url) {
      if (url.endsWith("/cpu-move/")) {
        cpuPosts++;
        return cpuPosts === 1 ? response({}, 500) : response(cpuState(2));
      }
      return response(cpuState(1));
    },
  });
  await new Promise((resolve) => setImmediate(resolve));
  const retry = app.elements.get("retry-turn");
  const cells = boardCells(app.elements.get("board"));
  assert.equal(cells[0].className, "cell black");
  assert.ok(cells.every(unavailable));
  assert.equal(retry.hidden, false);
  assert.match(app.elements.get("message").textContent, /interrupted/);
  retry.focus();
  await retry.click();
  assert.deepEqual(app.calls.slice(-2).map(({ url }) => url),
    [`/api/v1/games/${id}/`, `/api/v1/games/${id}/cpu-move/`]);
  assert.equal(cpuPosts, 2);
  assert.equal(retry.hidden, true);
  assert.equal(cells[1].className, "cell white");
  assert.ok(cells.includes(app.document.activeElement));
});

test("a warned forbidden move restores black's focus without advancing the CPU", async () => {
  const app = page({
    responder(url) {
      if (url.endsWith("/moves/")) {
        return response({ error: "forbidden_move", reason: "double_three" }, 409);
      }
      return response({ ...cpuState(0), forbidden_move_policy: "warn" }, 201);
    },
  });
  const { elements } = app;
  elements.get("game-mode").value = "cpu";
  const checkbox = elements.get("enable-forbidden-moves");
  checkbox.checked = true;
  checkbox.listeners.change();
  assert.equal(elements.get("forbidden-options").hidden, false);
  await elements.get("new-game").click();
  assert.deepEqual(JSON.parse(app.calls.at(-1).options.body),
    { mode: "cpu", forbidden_move_policy: "warn" });

  const cell = boardCells(elements.get("board"))[224];
  cell.focus();
  await cell.click();
  assert.deepEqual(JSON.parse(app.calls.at(-1).options.body),
    { x: 14, y: 14, expected_revision: 0 });
  const dialog = elements.get("forbidden-dialog");
  assert.equal(dialog.open, true);
  assert.equal(elements.get("forbidden-title").textContent, "Forbidden move");
  assert.match(elements.get("forbidden-explanation").textContent, /Double-three/);
  assert.equal(app.document.activeElement, elements.get("forbidden-dismiss"));
  assert.equal(elements.get("message").textContent, "");
  assert.equal(elements.get("status-text").textContent, "Your turn (black)");
  assert.equal(cell.className, "cell");
  assert.ok(app.calls.every(({ url }) => !url.endsWith("/cpu-move/")));

  dialog.close();
  assert.equal(unavailable(cell), false);
  assert.equal(app.document.activeElement, cell);
});

test("a forbidden loss stops play and reopens the saved white win details", async () => {
  const won = {
    ...cpuState(1), current_player: 1, status: "won", winner: 2,
    forbidden_move_policy: "loss", result_reason: "overline",
  };
  const app = page({
    responder(url, options) {
      if (url === "/api/v1/games/" && options.method === "POST") {
        return response({ ...cpuState(0), forbidden_move_policy: "loss" }, 201);
      }
      return response({ ...won });
    },
  });
  const { elements } = app;
  elements.get("game-mode").value = "cpu";
  elements.get("enable-forbidden-moves").checked = true;
  elements.get("forbidden-consequence").value = "loss";
  await elements.get("new-game").click();
  assert.deepEqual(JSON.parse(app.calls.at(-1).options.body),
    { mode: "cpu", forbidden_move_policy: "loss" });

  const board = elements.get("board");
  await boardCells(board)[0].click();
  const dialog = elements.get("forbidden-dialog");
  const details = elements.get("result-details");
  assert.equal(dialog.open, true);
  assert.equal(elements.get("forbidden-title").textContent, "White wins by forbidden move");
  assert.match(elements.get("forbidden-explanation").textContent, /Overline/);
  assert.equal(boardCells(board)[0].className, "cell black");
  assert.equal(board.dataset.currentPlayer, "");
  assert.ok(boardCells(board).every(unavailable));
  assert.equal(details.hidden, false);
  dialog.close();
  assert.equal(app.document.activeElement, details);
  details.click();
  assert.equal(dialog.open, true);

  dialog.close();
  assert.equal(app.document.activeElement, details);
  await elements.get("refresh-game").click();
  assert.equal(app.calls.at(-1).url, `/api/v1/games/${id}/`);
  assert.equal(dialog.open, true);
  assert.match(elements.get("forbidden-explanation").textContent, /Overline/);
  assert.ok(app.calls.every(({ url }) => !url.endsWith("/cpu-move/")));
  dialog.close();
  assert.equal(app.document.activeElement, details);
});

test("retry after a committed CPU response was lost observes the new board without another POST", async () => {
  let stored = cpuState(1);
  const app = page({
    saved: id,
    responder(url) {
      if (url.endsWith("/cpu-move/")) {
        stored = cpuState(2);
        throw new Error("response lost");
      }
      return response(stored);
    },
  });
  await new Promise((resolve) => setImmediate(resolve));
  await app.elements.get("retry-turn").click();
  assert.equal(app.calls.filter(({ url }) => url.endsWith("/cpu-move/")).length, 1);
  assert.equal(boardCells(app.elements.get("board"))[1].className, "cell white");
  assert.equal(app.elements.get("status-text").textContent, "Your turn (black)");
});

test("stale CPU response advances the newly observed pending revision", async () => {
  const revisions = [];
  const app = page({
    saved: id,
    responder(url, options) {
      if (url.endsWith("/cpu-move/")) {
        const { expected_revision } = JSON.parse(options.body);
        revisions.push(expected_revision);
        return response(cpuState(expected_revision === 1 ? 3 : 4));
      }
      return response(cpuState(1));
    },
  });
  await new Promise((resolve) => setImmediate(resolve));
  assert.deepEqual(revisions, [1, 3]);
  assert.equal(app.elements.get("status-text").textContent, "Your turn (black)");
  assert.equal(boardCells(app.elements.get("board"))[3].className, "cell white");
});

test("lost human move response blocks placement until the saved game can be confirmed", async () => {
  let readable = false;
  const app = page({
    responder(url, options) {
      if (url === "/api/v1/games/") return response(cpuState(0), 201);
      if (url.endsWith("/moves/")) throw new Error("response lost");
      if (url.endsWith("/cpu-move/")) {
        assert.equal(options.body, '{"expected_revision":1}');
        return response(cpuState(2));
      }
      return readable ? response(cpuState(1)) : response({}, 500);
    },
  });
  app.elements.get("game-mode").value = "cpu";
  await app.elements.get("new-game").click();
  const cells = boardCells(app.elements.get("board"));
  await cells[0].click();
  assert.ok(cells.every(unavailable));
  assert.equal(app.elements.get("retry-turn").textContent, "Reload saved game");
  readable = true;
  await app.elements.get("retry-turn").click();
  assert.equal(cells[0].className, "cell black");
  assert.equal(cells[1].className, "cell white");
  assert.equal(unavailable(cells[2]), false);
});

for (const [mover, winner] of [["human", 1], ["CPU", 2], ["human", null]]) {
  test(`terminal ${mover} move renders ${winner ? "a win" : "a draw"} and ends placement`, async () => {
    const terminal = cpuState(mover === "CPU" ? 2 : 1);
    terminal.current_player = mover === "CPU" ? 2 : 1;
    terminal.status = winner ? "won" : "draw";
    terminal.winner = winner;
    const app = page({
      responder(url) {
        if (url.endsWith("/moves/")) return response(mover === "CPU" ? cpuState(1) : terminal);
        if (url.endsWith("/cpu-move/")) return response(terminal);
        return response(cpuState(0), 201);
      },
    });
    app.elements.get("game-mode").value = "cpu";
    await app.elements.get("new-game").click();
    const cells = boardCells(app.elements.get("board"));
    await cells[0].click();
    assert.ok(cells.every(unavailable));
    assert.equal(app.elements.get("status-text").textContent,
      winner === 2 ? "CPU wins!" : winner === 1 ? "You win!" : "It's a draw");
    assert.equal(app.calls.filter(({ url }) => url.endsWith("/cpu-move/")).length,
      mover === "CPU" ? 1 : 0);
  });
}

test("Copy ID points to the active game when clipboard writes are denied", async () => {
  const app = page({
    responder: () => response(state(), 201),
    clipboard: { async writeText() { throw new DOMException("Write denied.", "NotAllowedError"); } },
  });
  await app.elements.get("new-game").click();
  const pendingId = "87654321-4321-4321-8321-cba987654321";
  app.elements.get("game-id").value = pendingId;
  await app.elements.get("copy-id").click();

  assert.equal(app.elements.get("message").textContent, "Copy the game ID shown below the board.");
  assert.equal(app.elements.get("current-id").textContent, id);
  assert.equal(app.elements.get("game-id").value, pendingId);
});

test("Copy ID writes the current ID and confirms success", async () => {
  const writes = [];
  const app = page({
    responder: () => response(state(), 201),
    clipboard: { async writeText(value) { writes.push(value); } },
  });
  await app.elements.get("new-game").click();
  await app.elements.get("copy-id").click();

  assert.deepEqual(writes, [id]);
  assert.equal(app.elements.get("message").textContent, "Game ID copied.");
});

test("creates a game, stores it, and posts a move with CSRF", async () => {
  const app = page({
    responder(url) {
      if (url.endsWith("/moves/")) return response(state(1));
      return response(state(), 201);
    },
  });
  const board = app.elements.get("board");
  assert.equal(boardCells(board).length, 225);
  assert.equal(unavailable(boardCells(board)[0]), true);
  assert.equal(board.dataset.currentPlayer, "");

  await app.elements.get("new-game").click();
  assert.deepEqual(JSON.parse(app.calls.at(-1).options.body),
    { mode: "two_player", forbidden_move_policy: "off" });
  assert.equal(app.values.get("gomoku.gameId"), id);
  assert.equal(app.elements.get("game-id").value, id);
  assert.equal(app.elements.get("status-text").textContent, "Black to play");
  assert.equal(board.dataset.currentPlayer, "1");
  assert.equal(unavailable(boardCells(board)[0]), false);

  boardCells(board)[0].click();
  await new Promise((resolve) => setImmediate(resolve));
  const move = app.calls.find((call) => call.url.endsWith("/moves/"));
  assert.equal(move.url, `/api/v1/games/${id}/moves/`);
  assert.equal(move.options.headers["X-CSRFToken"], "test-token");
  assert.equal(move.options.headers["Content-Type"], "application/json");
  assert.equal(move.options.body, '{"x":0,"y":0}');
  assert.equal(boardCells(board)[0].className, "cell black");
  assert.equal(unavailable(boardCells(board)[0]), true);
  assert.equal(app.elements.get("status-text").textContent, "White to play");
  assert.equal(board.dataset.currentPlayer, "2");
});

test("restores a saved game and preserves it when a move fails", async () => {
  const app = page({
    saved: id,
    responder(url) {
      if (url.endsWith("/moves/")) return response({ error: "occupied" }, 409);
      return response(state(1));
    },
  });
  // Initial restoration starts asynchronously as the script loads.
  await new Promise((resolve) => setImmediate(resolve));
  const board = app.elements.get("board");
  assert.equal(app.calls[0].url, `/api/v1/games/${id}/`);
  assert.equal(boardCells(board)[0].className, "cell black");
  assert.equal(app.elements.get("status-text").textContent, "White to play");

  boardCells(board)[1].click();
  await new Promise((resolve) => setImmediate(resolve));
  assert.equal(app.elements.get("message").textContent,
    "That intersection is already occupied. Refresh the game and try another.");
  assert.equal(boardCells(board)[0].className, "cell black");
  assert.equal(boardCells(board)[1].className, "cell");
  assert.equal(app.elements.get("status-text").textContent, "White to play");
  assert.equal(app.values.get("gomoku.gameId"), id);
});


test("arrow navigation inspects occupied cells, preserves row boundaries, and keeps one tab stop", async () => {
  const initial = state();
  initial.board[0][1] = 2;
  const app = page({ responder: () => response(initial, 201) });
  await app.elements.get("new-game").click();
  const cells = boardCells(app.elements.get("board"));
  cells[0].focus();
  assert.equal(cells[0].keydown("ArrowRight"), true);
  assert.equal(app.document.activeElement, cells[1]);
  assert.equal(cells[1].getAttribute("aria-label"), "Row 1, column 2, white stone");
  assert.deepEqual(cells.filter((cell) => cell.tabIndex === 0), [cells[1]]);
  assert.equal(unavailable(cells[1]), true);
  const requestCount = app.calls.length;
  cells[1].keydown("Enter");
  cells[1].keydown(" ");
  assert.equal(app.calls.length, requestCount);

  assert.equal(cells[1].keydown("ArrowDown", { ctrlKey: true }), false);
  assert.equal(app.document.activeElement, cells[1]);
  assert.equal(cells[1].keydown("ArrowDown"), true);
  assert.equal(app.document.activeElement, cells[16]);

  for (const [index, key] of [[0, "ArrowUp"], [14, "ArrowRight"], [15, "ArrowLeft"], [224, "ArrowDown"]]) {
    cells[index].focus();
    assert.equal(cells[index].keydown(key), false);
    assert.equal(app.document.activeElement, cells[index]);
  }
});

test("keyboard move keeps focus while pending, on success, and on failure", async () => {
  let resolveMove;
  let mode = "pending";
  const app = page({
    responder(url) {
      if (!url.endsWith("/moves/")) return response(state(), 201);
      if (mode === "pending") return new Promise((resolve) => { resolveMove = resolve; });
      return response({ error: "occupied" }, 409);
    },
  });
  await app.elements.get("new-game").click();
  const cells = boardCells(app.elements.get("board"));
  cells[0].focus();
  cells[0].click();
  // The CSRF fetch completes before the move request is issued.
  await new Promise((resolve) => setImmediate(resolve));
  assert.equal(unavailable(cells[0]), true);
  assert.equal(unavailable(cells[1]), true);
  assert.equal(app.document.activeElement, cells[0]);
  const requestCount = app.calls.length;
  cells[0].keydown("Enter");
  cells[1].keydown(" ");
  assert.equal(app.calls.length, requestCount);
  resolveMove(response(state(1)));
  await new Promise((resolve) => setImmediate(resolve));
  assert.equal(unavailable(cells[0]), true);
  assert.equal(app.document.activeElement, cells[0]);

  mode = "failure";
  cells[0].keydown("ArrowRight");
  const selected = cells[1];
  assert.equal(app.document.activeElement, selected);
  selected.click();
  await new Promise((resolve) => setImmediate(resolve));
  assert.equal(app.document.activeElement, selected);
  assert.equal(unavailable(selected), false);
});

test("a terminal move leaves the finished board inspectable", async () => {
  const won = state(1);
  won.status = "won";
  won.winner = 1;
  const app = page({
    responder(url) { return url.endsWith("/moves/") ? response(won) : response(state(), 201); },
  });
  await app.elements.get("new-game").click();
  const first = boardCells(app.elements.get("board"))[0];
  first.focus();
  first.click();
  await new Promise((resolve) => setImmediate(resolve));
  assert.equal(app.elements.get("status-text").textContent, "Black wins!");
  assert.equal(app.document.activeElement, first);
  const next = boardCells(app.elements.get("board"))[1];
  assert.equal(first.keydown("ArrowRight"), true);
  assert.equal(app.document.activeElement, next);
  assert.equal(unavailable(next), true);
  const requestCount = app.calls.length;
  next.keydown("Enter");
  next.keydown(" ");
  assert.equal(app.calls.length, requestCount);
});


test("a pending move does not steal focus after the player moves elsewhere", async () => {
  let resolveMove;
  const app = page({
    responder(url) {
      if (url.endsWith("/moves/")) return new Promise((resolve) => { resolveMove = resolve; });
      return response(state(), 201);
    },
  });
  await app.elements.get("new-game").click();
  const first = boardCells(app.elements.get("board"))[0];
  first.focus();
  first.click();
  await new Promise((resolve) => setImmediate(resolve));
  const input = app.elements.get("game-id");
  input.focus();
  resolveMove(response(state(1)));
  await new Promise((resolve) => setImmediate(resolve));
  assert.equal(app.document.activeElement, input);
});

test("the board exposes 15 rows of 15 grid cells with one initial tab stop", () => {
  const app = page({ responder: () => assert.fail("Unexpected request") });
  const board = app.elements.get("board");
  assert.equal(board.children.length, 15);
  for (const row of board.children) {
    assert.equal(row.getAttribute("role"), "row");
    assert.equal(row.children.length, 15);
    for (const cell of row.children) {
      assert.equal(cell.getAttribute("role"), "gridcell");
      assert.equal(cell.children.length, 1);
      assert.equal(cell.children[0].type, "button");
    }
  }
  const cells = boardCells(board);
  assert.deepEqual(cells.filter((cell) => cell.tabIndex === 0), [cells[0]]);
  assert.equal(cells[224].getAttribute("aria-label"), "Row 15, column 15, empty");
});

test("game-dependent controls are unavailable before a game is loaded", async () => {
  const app = page({ responder: () => assert.fail("Unexpected request") });
  for (const id of ["copy-id", "refresh-game"]) {
    const button = app.elements.get(id);
    assert.equal(unavailable(button), true);
    assert.equal(button.disabled, false);
    await button.click();
  }
  assert.equal(app.calls.length, 0);
  assert.equal(app.elements.get("message").textContent, "");
});

test("Game ID suppresses its focus outline for a left mouse click until blur", () => {
  const app = page({ responder: () => assert.fail("Unexpected request") });
  const input = app.elements.get("game-id");

  input.listeners.pointerdown({ pointerType: "touch", button: 0 });
  input.listeners.pointerdown({ pointerType: "mouse", button: 2 });
  input.listeners.pointerdown({ pointerType: "mouse", button: 0, ctrlKey: true });
  assert.equal(input.getAttribute("data-mouse-focus"), null);

  input.listeners.pointerdown({ pointerType: "mouse", button: 0 });
  input.focus();
  input.listeners.input();
  assert.equal(input.getAttribute("data-mouse-focus"), "");

  input.listeners.blur();
  assert.equal(input.getAttribute("data-mouse-focus"), null);
});

test("a mouse-pressed Game ID label works when focus follows a click without pointer type", async () => {
  const app = page({ responder: () => assert.fail("Unexpected request") });
  const input = app.elements.get("game-id");
  const form = app.elements.get("restore-game");
  const label = { control: input };

  app.document.listeners.pointerdown({ target: label, pointerType: "mouse", button: 0 });
  form.listeners.click({ target: label, detail: 1 });
  assert.equal(input.getAttribute("data-mouse-focus"), null);
  form.listeners.click({ target: input });
  input.focus();
  await new Promise((resolve) => setTimeout(resolve, 0));
  assert.equal(input.getAttribute("data-mouse-focus"), "");

  app.document.listeners.pointerdown({ target: label, pointerType: "mouse", button: 0 });
  input.listeners.blur();
  app.document.activeElement = null;
  form.listeners.click({ target: label, detail: 1 });
  input.focus();
  form.listeners.click({ target: input });
  await new Promise((resolve) => setTimeout(resolve, 0));
  assert.equal(input.getAttribute("data-mouse-focus"), "");

  input.listeners.blur();
  app.document.listeners.pointerdown({ target: label, pointerType: "touch", button: 0 });
  form.listeners.click({ target: label, detail: 1, pointerType: "mouse" });
  input.focus();
  form.listeners.click({ target: input });
  await new Promise((resolve) => setTimeout(resolve, 0));
  assert.equal(input.getAttribute("data-mouse-focus"), null);
});

test("a label click without focus leaves the next keyboard focus visible", async () => {
  const app = page({ responder: () => assert.fail("Unexpected request") });
  const input = app.elements.get("game-id");
  const form = app.elements.get("restore-game");
  const label = { control: input };

  app.document.listeners.pointerdown({ target: label, pointerType: "mouse", button: 0 });
  form.listeners.click({ target: label, detail: 1, pointerType: "mouse", button: 0 });
  app.document.listeners.keydown({ key: "Tab" });
  input.focus();
  assert.equal(input.getAttribute("data-mouse-focus"), null);
  form.listeners.click({ target: input });
  await new Promise((resolve) => setTimeout(resolve, 0));
  assert.equal(input.getAttribute("data-mouse-focus"), null);
});

test("a label click without activation cannot mark a later input click as mouse focus", async () => {
  const app = page({ responder: () => assert.fail("Unexpected request") });
  const input = app.elements.get("game-id");
  const form = app.elements.get("restore-game");
  const label = { control: input };

  app.document.listeners.pointerdown({ target: label, pointerType: "mouse", button: 0 });
  form.listeners.click({ target: label, detail: 1 });
  await new Promise((resolve) => setTimeout(resolve, 0));

  input.focus();
  form.listeners.click({ target: input, detail: 0 });
  await new Promise((resolve) => setTimeout(resolve, 0));
  assert.equal(input.getAttribute("data-mouse-focus"), null);
});

test("the restore form associates malformed and unknown IDs with the input", async () => {
  const unknown = "87654321-4321-4321-8321-cba987654321";
  const app = page({
    responder(url) {
      if (url.includes(unknown)) return response({ error: "game_not_found" }, 404);
      assert.equal(url, `/api/v1/games/${id}/`);
      return response(state(1));
    },
  });
  const input = app.elements.get("game-id");
  const form = app.elements.get("restore-game");
  const error = app.elements.get("game-id-error");
  const load = app.elements.get("load-game");
  load.focus();
  input.value = "invalid";
  await form.submit();
  assert.equal(app.calls.length, 0);
  assert.equal(input.getAttribute("aria-invalid"), "true");
  assert.equal(error.textContent, "Enter a valid game ID.");
  assert.equal(app.document.activeElement, input);

  input.value = unknown;
  input.listeners.input();
  assert.equal(input.getAttribute("aria-invalid"), null);
  assert.equal(error.textContent, "");
  load.focus();
  await form.submit();
  assert.equal(input.getAttribute("aria-invalid"), "true");
  assert.match(error.textContent, /Game not found/);
  assert.equal(app.document.activeElement, input);

  input.value = id;
  input.listeners.input();
  await form.submit();
  assert.equal(input.getAttribute("aria-invalid"), null);
  assert.equal(error.textContent, "");
  assert.equal(app.elements.get("status-text").textContent, "White to play");
});

test("a delayed unknown ID error preserves focus after the player moves away", async () => {
  let finishLoad;
  const app = page({
    responder: () => new Promise((resolve) => { finishLoad = resolve; }),
  });
  const input = app.elements.get("game-id");
  const load = app.elements.get("load-game");
  const newGame = app.elements.get("new-game");
  input.value = id;
  load.focus();
  const pending = app.elements.get("restore-game").submit();
  newGame.focus();
  finishLoad(response({ error: "game_not_found" }, 404));
  await pending;
  assert.equal(input.getAttribute("aria-invalid"), "true");
  assert.equal(app.document.activeElement, newGame);
});

test("loading a game keeps the load button focused and blocks duplicate submissions", async () => {
  let finishLoad;
  const app = page({
    responder: () => new Promise((resolve) => { finishLoad = resolve; }),
  });
  const form = app.elements.get("restore-game");
  const load = app.elements.get("load-game");
  app.elements.get("game-id").value = id;
  load.focus();
  const pending = form.submit();
  assert.equal(app.document.activeElement, load);
  assert.equal(unavailable(load), true);
  await form.submit();
  assert.equal(app.calls.length, 1);
  finishLoad(response(state(1)));
  await pending;
  assert.equal(app.document.activeElement, load);
  assert.equal(unavailable(load), false);
});
