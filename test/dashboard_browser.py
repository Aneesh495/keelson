"""Run the shipped dashboard in Chromium using a controlled replay clock."""
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread


WEB = Path(__file__).resolve().parents[1] / "web"
APP = '<script src="app.js"></script>'
CLOCK = """<script>
const replayCallbacks = new Map();
let nextReplayId = 0;
window.setInterval = f => { replayCallbacks.set(++nextReplayId, f); return nextReplayId; };
window.clearInterval = id => replayCallbacks.delete(id);
function tickReplay() { for (const f of [...replayCallbacks.values()]) f(); }
</script>"""
CHECK = """<script>
document.addEventListener("DOMContentLoaded", () => {
    const get = id => document.getElementById(id);
    const play = get("btn-replay-run");
    const state = () => JSON.parse(get("replay-state-json").innerText);
    play.click();
    play.click();
    tickReplay();
    const restarted = state().current_step === 2 && replayCallbacks.size === 1;
    get("workflow-list").children[1].click();
    tickReplay();
    const switched = state().workflow_id === "wf-ord-992014" &&
        state().current_step === 9 && replayCallbacks.size === 0;
    play.click();
    const slider = get("replay-slider");
    slider.value = "3";
    slider.dispatchEvent(new Event("input", { bubbles: true }));
    tickReplay();
    const scrubbed = state().current_step === 3 && replayCallbacks.size === 0;
    const cards = get("workflow-list").children;
    const candidate = cards[0];
    candidate.focus();
    const focusable = candidate.tagName === "BUTTON" && candidate.tabIndex === 0 &&
        document.activeElement === candidate && candidate.getAttribute("aria-pressed") === "false";
    candidate.click();
    const replacement = get("workflow-list").children[0];
    const selected = state().workflow_id === "wf-ord-883921" &&
        replacement.getAttribute("aria-pressed") === "true" &&
        document.activeElement === replacement;
    const result = document.createElement("p");
    result.id = "replay-browser-result";
    result.textContent = restarted && switched && scrubbed && focusable && selected ? "Replay browser PASS" :
        "Replay browser FAIL: " + [restarted, switched, scrubbed, focusable, selected].join(",");
    document.body.prepend(result);
});
</script>"""


def main(browser):
    with TemporaryDirectory(prefix="keelson-browser-") as temporary:
        root = Path(temporary)
        shutil.copytree(WEB, root / "site")
        index = root / "site" / "index.html"
        page = index.read_text(encoding="utf-8")
        # Fonts do not affect this test and must not stall an offline run.
        page = "\n".join(line for line in page.splitlines()
                         if "https://fonts.googleapis.com" not in line
                         and "https://fonts.gstatic.com" not in line) + "\n"
        if page.count(APP) != 1:
            raise SystemExit("Cannot identify the dashboard script")
        index.write_text(page.replace(APP, CLOCK + APP + CHECK), encoding="utf-8")
        handler = partial(SimpleHTTPRequestHandler, directory=root / "site")
        with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
            worker = Thread(target=server.serve_forever, daemon=True)
            worker.start()
            try:
                result = subprocess.run(
                    [browser, "--headless", "--no-sandbox", "--disable-gpu",
                     "--disable-background-networking", "--no-first-run",
                     f"--user-data-dir={root / 'profile'}", "--dump-dom",
                     f"http://127.0.0.1:{server.server_port}/"],
                    check=True, capture_output=True, text=True, timeout=30,
                )
            finally:
                server.shutdown()
                worker.join()
        if '<p id="replay-browser-result">Replay browser PASS</p>' not in result.stdout:
            marker = next((line.strip() for line in result.stdout.splitlines()
                           if '<p id="replay-browser-result">' in line), "No browser replay result")
            raise SystemExit(marker)
        print("Chromium replay: restart, switch, scrub, and keyboard-focus retention verified")


if __name__ == "__main__":
    main(sys.argv[1])
