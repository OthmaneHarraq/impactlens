"""Automated UI check with Playwright: drives the real app (real Gemini calls) and saves screenshots.

Usage (from the repo root):
    .venv\\Scripts\\python scripts\\ui_check.py                  # full check (refinement v1-v3)
    .venv\\Scripts\\python scripts\\ui_check.py --scenario basic # profile, upload, one question

If the dev servers aren't running, the script starts them and stops them at the end.
Screenshots go to docs/screenshots/ at 1920x1080 (full page).
"""
import argparse
import json
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import Page, sync_playwright

ROOT = Path(__file__).resolve().parent.parent
SHOTS = ROOT / "docs" / "screenshots"
FRONTEND = "http://localhost:5173"
BACKEND = "http://127.0.0.1:8000"
UI_CHECK_TAG = "(UI check)"
ANSWER_TIMEOUT_MS = 6 * 60 * 1000  # agent runs with retries can take a few minutes

TUTORING_PROFILE = {
    "name": f"Bright Futures Tutoring {UI_CHECK_TAG}",
    "mission": "Help middle and high school students in North Philadelphia catch up in math through free small-group tutoring.",
    "programs": "After-school tutoring\nSummer bridge",
    "metrics": "Sessions attended\nPre/post math test scores\nStudents served per school",
    "audience": "Funders",
    "tone": "persuasive",
    "length": "medium",
}


# --- Dev servers --------------------------------------------------------------------
def _up(url: str) -> bool:
    try:
        urllib.request.urlopen(url, timeout=2)
        return True
    except Exception:  # noqa: BLE001
        return False


def start_servers() -> list[subprocess.Popen]:
    started = []
    logs = ROOT / "runtime"
    logs.mkdir(exist_ok=True)
    if not _up(f"{BACKEND}/api/health"):
        print("Starting backend...")
        started.append(subprocess.Popen(
            [str(ROOT / ".venv" / "Scripts" / "python.exe"), "-m", "uvicorn", "backend.main:app", "--port", "8000"],
            cwd=ROOT, stdout=open(logs / "ui_backend.log", "w"), stderr=subprocess.STDOUT))
    if not _up(FRONTEND):
        print("Starting frontend...")
        started.append(subprocess.Popen("npm --prefix frontend run dev", cwd=ROOT, shell=True,
                                        stdout=open(logs / "ui_frontend.log", "w"), stderr=subprocess.STDOUT))
    deadline = time.time() + 90
    while not (_up(f"{BACKEND}/api/health") and _up(FRONTEND)):
        if time.time() > deadline:
            stop_servers(started)
            sys.exit("Dev servers did not start within 90s; see runtime/ui_*.log")
        time.sleep(1)
    return started


def stop_servers(procs: list[subprocess.Popen]) -> None:
    for p in procs:
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True)


def api(method: str, path: str, body: dict | None = None):
    req = urllib.request.Request(f"{BACKEND}/api{path}", method=method,
                                 data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read() or "null")


def remove_old_check_profiles() -> None:
    for p in api("GET", "/profiles"):
        if UI_CHECK_TAG in p["name"]:
            api("DELETE", f"/profiles/{p['id']}")


# --- UI steps ---------------------------------------------------------------------
class Shooter:
    def __init__(self, page: Page, prefix: str):
        self.page, self.prefix, self.n, self.saved = page, prefix, 0, []

    def __call__(self, name: str, element=None) -> Path:
        """Full-page screenshot, or just `element` (a locator) when given."""
        self.n += 1
        path = SHOTS / f"{self.prefix}_{self.n:02d}_{name}.png"
        self.page.wait_for_timeout(400)  # let images and layout settle
        if element is not None:
            element.screenshot(path=str(path))
        else:
            self.page.screenshot(path=str(path), full_page=True)
        self.saved.append(path)
        print(f"  screenshot: {path.relative_to(ROOT)}")
        return path


def create_profile(page: Page, profile: dict) -> None:
    page.get_by_test_id("profile-new").click()
    page.get_by_test_id("profile-name").fill(profile["name"])
    page.get_by_test_id("profile-mission").fill(profile["mission"])
    page.get_by_test_id("profile-programs").fill(profile["programs"])
    page.get_by_test_id("profile-metrics").fill(profile["metrics"])
    page.get_by_test_id("profile-audience").fill(profile["audience"])
    page.get_by_test_id("profile-tone").select_option(profile["tone"])
    page.get_by_test_id("profile-length").select_option(profile["length"])
    page.get_by_test_id("profile-save").click()
    page.get_by_test_id("profile-message").filter(has_text="Saved").wait_for()


def upload(page: Page, csv_name: str) -> None:
    page.get_by_test_id("file-input").set_input_files(str(ROOT / "sample_data" / csv_name))
    page.get_by_test_id("data-preview").wait_for()


def ask(page: Page, question: str, shoot: Shooter | None = None, running_shot: str | None = None) -> None:
    """Submit a question, wait while the status banner is shown, then fail if an error appeared."""
    page.get_by_test_id("question").fill(question)
    page.get_by_test_id("submit").click()
    banner = page.locator(".status-banner")
    banner.wait_for(state="visible", timeout=15000)
    if shoot and running_shot:
        page.wait_for_timeout(2500)  # let the status move past "Starting..."
        shoot(running_shot)
    banner.wait_for(state="hidden", timeout=ANSWER_TIMEOUT_MS)
    error = page.get_by_test_id("error")
    if error.count():
        raise RuntimeError(f"App showed an error: {error.inner_text()}")
    page.get_by_test_id("report").wait_for()
    page.wait_for_load_state("networkidle")


def run(scenario: str, headed: bool) -> list[Path]:
    SHOTS.mkdir(parents=True, exist_ok=True)
    prefix = scenario
    for old in SHOTS.glob(f"{prefix}_*.png"):
        old.unlink()
    for old in SHOTS.glob("FAILED_*.png"):
        old.unlink()

    remove_old_check_profiles()
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=not headed)
        page = browser.new_page(viewport={"width": 1920, "height": 1080})
        page.set_default_timeout(30000)
        shoot = Shooter(page, prefix)
        try:
            page.goto(FRONTEND)
            page.get_by_role("heading", name="ImpactLens").wait_for()

            if scenario == "demo":
                run_demo(page, shoot)
                return shoot.saved

            print("Step: create profile")
            create_profile(page, TUTORING_PROFILE)
            shoot("profile_saved")

            print("Step: upload youth_tutoring.csv")
            upload(page, "youth_tutoring.csv")
            shoot("dataset_preview_pii_stripped")

            if scenario == "basic":
                print("Step: ask one question")
                ask(page, "How many students are in the dataset, and what was the average change "
                          "from pre-test to post-test score?", shoot, "running_status")
                shoot("answer")
            else:
                run_refinement(page, shoot)
        except Exception:
            failed = SHOTS / f"FAILED_{prefix}_after_{shoot.n:02d}.png"
            page.screenshot(path=str(failed), full_page=True)
            print(f"FAILED - screenshot saved to {failed.relative_to(ROOT)}")
            raise
        finally:
            browser.close()
    return shoot.saved


DEMO_PROFILE = {**TUTORING_PROFILE, "name": "Bright Futures Tutoring"}
DEMO_QUESTIONS = ["Write an impact report for our funder.",
                  "Focus only on students who attended at least 10 sessions.",
                  "Make it shorter and add a chart comparing the four schools."]


def run_demo(page: Page, shoot: Shooter) -> None:
    """Rehearse the recorded demo: load (or create once) the real demo profile, run the three rounds,
    time each one, and save the session so it can be reopened as a backup. No rollback."""
    existing = [p for p in api("GET", "/profiles") if p["name"] == DEMO_PROFILE["name"]]
    if existing:
        print(f"Step: load profile '{DEMO_PROFILE['name']}'")
        page.get_by_test_id("profile-select").select_option(label=DEMO_PROFILE["name"])
    else:
        print(f"Step: create profile '{DEMO_PROFILE['name']}' (first rehearsal)")
        create_profile(page, DEMO_PROFILE)
    page.wait_for_function(
        f"document.querySelector('[data-testid=profile-name]')?.value === {json.dumps(DEMO_PROFILE['name'])}")
    shoot("profile_loaded")

    print("Step: upload youth_tutoring.csv with name/contact stripping")
    if not page.get_by_test_id("strip-pii").is_checked():
        raise AssertionError("'Strip names and contact columns' should be checked by default")
    upload(page, "youth_tutoring.csv")
    notice = page.get_by_text("Removed before analysis")
    notice.wait_for()
    if "student_name" not in notice.inner_text() or "parent_email" not in notice.inner_text():
        raise AssertionError(f"unexpected stripping notice: {notice.inner_text()}")
    shoot("dataset_pii_stripped")

    timings = []
    for i, question in enumerate(DEMO_QUESTIONS, start=1):
        print(f"Step: v{i}: {question}")
        started = time.time()
        ask(page, question)
        timings.append(time.time() - started)
        if page.get_by_test_id("version-tab").count() != i:
            raise AssertionError(f"expected {i} version tabs")
        flagged = page.get_by_test_id("flagged-numbers")
        note = f", flagged numbers: {flagged.inner_text()[:120]}" if flagged.count() else ""
        print(f"  v{i} done in {timings[-1]:.0f}s{note}")
        shoot(f"v{i}_report")

    print("Step: save the session as a backup")
    page.get_by_test_id("save-session").click()
    page.get_by_test_id("saved-pill").wait_for()
    shoot("session_saved")
    print("\nTime per round: " + ", ".join(f"v{i} {t:.0f}s" for i, t in enumerate(timings, 1))
          + f" (total {sum(timings):.0f}s)")


def run_refinement(page: Page, shoot: Shooter) -> None:
    """3-round refinement on youth_tutoring.csv, with screenshots of every version and panel."""
    def expect_versions(n: int) -> None:
        count = page.get_by_test_id("version-tab").count()
        if count != n:
            raise AssertionError(f"expected {n} version tabs, found {count}")

    print("Step: v1")
    ask(page, "Write an impact report for our funder.", shoot, "v1_running_status")
    expect_versions(1)
    shoot("v1_report")
    for panel in ("code", "guidance", "trace"):
        locator = page.get_by_test_id(f"panel-{panel}")
        locator.locator("summary").click()
        locator.scroll_into_view_if_needed()
        shoot(f"v1_{panel}_panel", element=locator)
        locator.locator("summary").click()

    print("Step: v2")
    ask(page, "Focus only on students who attended at least 10 sessions.")
    expect_versions(2)
    shoot("v2_report")

    print("Step: v3")
    ask(page, "Make it shorter and add a chart comparing the four schools.")
    expect_versions(3)
    shoot("v3_report")
    for panel in ("code", "trace"):
        locator = page.get_by_test_id(f"panel-{panel}")
        locator.locator("summary").click()
        locator.scroll_into_view_if_needed()
        shoot(f"v3_{panel}_panel", element=locator)
        locator.locator("summary").click()

    print("Step: view v1 again via its tab")
    page.get_by_test_id("version-tab").first.click()
    page.get_by_test_id("rollback").wait_for()
    shoot("v1_reopened_from_tab")

    print("Step: roll back to v1")
    page.once("dialog", lambda dialog: dialog.accept())
    page.get_by_test_id("rollback").click()
    page.wait_for_function("document.querySelectorAll('[data-testid=version-tab]').length === 1")
    expect_versions(1)
    shoot("after_rollback_to_v1")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--scenario", choices=["basic", "refinement", "demo"], default="refinement",
                        help="demo: the recorded demo flow on the real 'Bright Futures Tutoring' profile; "
                             "saves the session as a backup")
    parser.add_argument("--headed", action="store_true", help="show the browser window")
    args = parser.parse_args()

    started = start_servers()
    try:
        shots = run(args.scenario, args.headed)
        print(f"\nUI check passed: {len(shots)} screenshots in docs/screenshots/")
    finally:
        stop_servers(started)


if __name__ == "__main__":
    main()
