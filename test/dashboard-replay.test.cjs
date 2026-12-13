const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const test = require("node:test");

function dashboard() {
    const nodes = new Map();
    const timers = new Map();
    let nextTimer = 0;
    class Element {
        constructor() {
            this.handlers = new Map();
            this.children = [];
            this.value = "";
            this.classList = { add() {}, remove() {} };
        }
        set innerHTML(value) { this.children = []; }
        setAttribute() {}
        addEventListener(name, fn) { this.handlers.set(name, fn); }
        appendChild(node) { this.children.push(node); }
        fire(name) { this.handlers.get(name)({ target: this }); }
    }
    const document = {
        createElement: () => new Element(),
        getElementById(id) {
            if (!nodes.has(id)) nodes.set(id, new Element());
            return nodes.get(id);
        },
        querySelectorAll: () => [],
        addEventListener(name, fn) { if (name === "DOMContentLoaded") fn(); },
    };
    const code = fs.readFileSync(path.join(__dirname, "../web/app.js"), "utf8");
    vm.runInNewContext(code, {
        document, setInterval(fn) { const id = ++nextTimer; timers.set(id, fn); return id; },
        clearInterval(id) { timers.delete(id); },
    });
    return {
        get: id => document.getElementById(id), timers,
        replay: () => JSON.parse(document.getElementById("replay-state-json").innerText),
        tick() { for (const fn of [...timers.values()]) fn(); },
    };
}

test("choosing another workflow cancels the previous replay", () => {
    const ui = dashboard();
    ui.get("btn-replay-run").fire("click");
    ui.tick();
    ui.get("workflow-list").children[1].fire("click");
    const selected = ui.replay();
    assert.equal(selected.workflow_id, "wf-ord-992014");
    assert.equal(selected.current_step, 9);
    ui.tick();
    assert.deepEqual(ui.replay(), selected);
    assert.equal(ui.timers.size, 0);
});

test("restarting and then scrubbing leaves no orphan interval", () => {
    const ui = dashboard();
    ui.get("btn-replay-run").fire("click");
    ui.get("btn-replay-run").fire("click");
    assert.equal(ui.timers.size, 1);
    ui.tick();
    assert.equal(ui.replay().current_step, 2);
    const seek = ui.get("replay-slider");
    seek.value = 5;
    seek.fire("input");
    ui.tick();
    assert.equal(ui.replay().current_step, 5);
    assert.equal(ui.timers.size, 0);
});

test("a replay that reaches its last event releases its timer immediately", () => {
    const ui = dashboard();
    ui.get("btn-replay-run").fire("click");
    for (let step = 1; step < 10; step++) ui.tick();
    assert.equal(ui.replay().current_step, 10);
    assert.equal(ui.timers.size, 0);
});
