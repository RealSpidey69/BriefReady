"""Run axe in Chromium against BriefReady's main screens."""

import os
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
AXE = ROOT / "frontend/node_modules/axe-core/axe.min.js"
URL = "http://localhost:3000"


def audit(page, screen):
    if not page.evaluate("Boolean(window.axe)"):
        page.add_script_tag(path=str(AXE))
    violations = page.evaluate(
        """async () => (await axe.run({
            runOnly: {type: 'tag', values: ['wcag2a','wcag2aa','wcag21a','wcag21aa']}
        })).violations.map(v => ({id: v.id, nodes: v.nodes.map(n => n.target)}))"""
    )
    assert not violations, f"{screen}: {violations}"
    print(f"{screen}: no axe WCAG A/AA violations")


def run_voice(page):
    page.get_by_text("Dictate a request", exact=True).click()
    start = page.get_by_role("button", name="Start recording")
    expect(start).to_be_disabled()
    page.get_by_role("checkbox", name="I agree to record", exact=False).check()
    page.route(
        "**/transcribe",
        lambda route: route.fulfill(
            json={"transcript": "Build a modern website quickly."}
        ),
    )
    start.click()
    page.get_by_role("button", name="Stop recording").click()
    use = page.get_by_role("button", name="Use reviewed transcript")
    expect(use).to_be_disabled()
    audit(page, "transcript review")
    page.get_by_role("checkbox", name="I reviewed the transcript", exact=False).check()
    use.click()
    expect(page.get_by_label("What did the client ask for?")).to_have_value(
        "Build a modern website quickly."
    )


def main():
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            executable_path=os.environ.get("BRIEFREADY_CHROMIUM"),
            args=[
                "--use-fake-device-for-media-stream",
                "--use-fake-ui-for-media-stream",
            ],
        )
        page = browser.new_page(viewport={"width": 390, "height": 844})
        page.goto(URL)
        try:
            expect(page.get_by_text("Backend and database are healthy")).to_be_visible()
            audit(page, "mobile landing and capture")
            page.set_viewport_size({"width": 1280, "height": 900})
            audit(page, "desktop landing and capture")
            page.set_viewport_size({"width": 390, "height": 844})
            voice = page.get_by_text("Dictate a request", exact=True)
            if (
                voice.count()
                and page.request.get(f"{URL}/health").headers.get("x-briefready-voice")
                == "enabled"
            ):
                run_voice(page)
            else:
                page.get_by_role("button", name="Use the example").click()
            page.get_by_text("Multilingual input").click()
            page.get_by_label("Translation for analysis").fill(
                "Build a modern website quickly."
            )
            expect(page.get_by_role("button", name="Analyse request")).to_be_disabled()
            page.get_by_role(
                "checkbox", name="I verified that the translation", exact=False
            ).check()
            page.get_by_role("button", name="Analyse request").focus()
            page.keyboard.press("Enter")
            page.get_by_role("button", name="Generate questions").click()
            expect(
                page.get_by_role("heading", name="Ask the client first")
            ).to_be_visible()
            audit(page, "analysis and clarification")
            page.get_by_role("button", name="Build brief").click()
            expect(page.get_by_text("DRAFT - not approved", exact=True)).to_be_visible()
            audit(page, "editable brief")
            page.get_by_role("button", name="Approve", exact=True).click()
            page.get_by_role("button", name="Propose plan").click()
            expect(
                page.get_by_role("region", name="Execution plan").get_by_role(
                    "heading", name="Definition of done", exact=True
                )
            ).to_be_visible()
            audit(page, "execution plan")
            assert page.evaluate("document.documentElement.scrollWidth === innerWidth")
        finally:
            delete = page.get_by_role("button", name="Delete session")
            if delete.is_visible() and delete.is_enabled():
                delete.click()
                expect(delete).to_have_count(0)
            browser.close()


if __name__ == "__main__":
    main()
