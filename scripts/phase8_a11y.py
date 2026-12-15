"""Run axe in Chromium against BriefReady's landing page and four screens."""

import os
import re
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
AXE = ROOT / "frontend/node_modules/axe-core/axe.min.js"
URL = "http://localhost:3000"


def settled(page):
    """Wait for the screen to finish; stop at once if it shows an error."""
    expect(page.locator(".studio-busy")).to_have_count(0)
    errors = page.locator(".studio-card [role=alert]")
    if errors.count():
        raise AssertionError(f"The app showed an error: {errors.first.inner_text()}")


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
    expect(page.get_by_label("Your request")).to_have_value(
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
        # Reduced motion turns off fades, so axe never measures a colour
        # halfway through a transition.
        page = browser.new_page(
            viewport={"width": 390, "height": 844}, reduced_motion="reduce"
        )
        try:
            page.goto(URL)
            expect(page.get_by_text("Backend and database are healthy")).to_be_visible()
            audit(page, "mobile landing")
            page.set_viewport_size({"width": 1280, "height": 900})
            audit(page, "desktop landing")
            page.set_viewport_size({"width": 390, "height": 844})

            # 1 Describe, with dictation (when enabled) and a translation.
            page.goto(f"{URL}/#app")
            if (
                page.request.get(f"{URL}/health").headers.get("x-briefready-voice")
                == "enabled"
            ):
                run_voice(page)
            else:
                page.get_by_role("button", name="Try an example").click()
            page.get_by_text("It’s in another language").click()
            page.get_by_label("English translation").fill(
                "Build a modern website quickly."
            )
            page.get_by_role("checkbox", name="I checked this translation").check()
            audit(page, "describe")
            # The translation only needed checking for accessibility; analyse the
            # request as written so its own words can be agreed.
            page.get_by_label("English translation").fill("")
            page.get_by_role("button", name="Find what’s missing →").focus()
            page.keyboard.press("Enter")

            # 2 Clarify, including the help shown for a vague answer.
            expect(
                page.get_by_role("heading", name=re.compile("need an answer"))
            ).to_be_visible()
            audit(page, "clarify")
            page.get_by_label("Answer", exact=True).fill("soon")
            page.get_by_role("button", name="Save and next →").click()
            expect(page.get_by_text("This is vague", exact=False)).to_be_visible()
            audit(page, "vague-answer help")
            for _ in range(30):
                if not page.get_by_role("button", name="Not relevant").count():
                    break
                page.get_by_role("button", name="Not relevant").click()
                settled(page)
            page.get_by_role("button", name="Continue to approve →").click()

            # 3 Approve and 4 Use, with the optional price section open.
            expect(
                page.get_by_role("heading", name="Check and approve")
            ).to_be_visible()
            audit(page, "approve")
            page.get_by_role("button", name="Approve brief and plan ✓").click()
            expect(page.get_by_role("heading", name="Ready to use")).to_be_visible()
            page.get_by_text("Add a price and timeline").click()
            page.get_by_text("Details for reviewers").click()
            audit(page, "use")
            assert page.evaluate("document.documentElement.scrollWidth === innerWidth")
        finally:
            browser.close()


if __name__ == "__main__":
    main()
