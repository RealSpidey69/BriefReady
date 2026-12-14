"""Check vague-answer help and changing answers against a local BriefReady.

Start the app with the built-in rules first (LLM_PROVIDER=mock), then run this
from the repository root. Set BRIEFREADY_CHROMIUM to use an existing Chrome.
"""

import os
import re

from playwright.sync_api import expect, sync_playwright

URL = "http://localhost:3000"


def settled(page):
    """Wait for the screen to finish; stop at once if it shows an error."""
    expect(page.locator(".studio-busy")).to_have_count(0)
    errors = page.locator(".studio-card [role=alert]")
    if errors.count():
        raise AssertionError(f"The app showed an error: {errors.first.inner_text()}")


def main() -> None:
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            executable_path=os.environ.get("BRIEFREADY_CHROMIUM")
        )
        page = browser.new_page(viewport={"width": 390, "height": 844})
        try:
            page.goto(f"{URL}/#app")
            page.get_by_label("Your request").fill("Build a modern website quickly.")
            page.get_by_role("button", name="Find what’s missing →").click()
            expect(
                page.get_by_role("heading", name=re.compile("need an answer"))
            ).to_be_visible()

            # Skip questions until the page list comes up.
            for _ in range(10):
                if "page" in page.locator("#question-text").inner_text().casefold():
                    break
                page.get_by_role("button", name="Skip for now").click()
                settled(page)
            else:
                raise AssertionError("No question about pages")

            # A vague answer gets help instead of being saved.
            page.get_by_label("Answer", exact=True).fill("a few")
            page.get_by_role("button", name="Save and next →").click()
            help_box = page.get_by_role("group", name="Make this answer specific")
            expect(help_box).to_contain_text("This is vague")
            suggestion = help_box.locator(".answer-help-option").first
            picked = suggestion.inner_text()
            suggestion.click()
            expect(page.get_by_label("Answer", exact=True)).to_have_value(picked)
            page.get_by_role("button", name="Save and next →").click()
            expect(page.get_by_text(re.compile(r"Answered \(1\)"))).to_be_visible()

            # Close the rest, then change the saved answer from the approve step.
            for _ in range(30):
                if not page.get_by_role("button", name="Not relevant").count():
                    break
                page.get_by_role("button", name="Not relevant").click()
                settled(page)
            page.get_by_role("button", name="Continue to approve →").click()
            expect(
                page.get_by_role("heading", name="Check and approve")
            ).to_be_visible()
            page.get_by_role("button", name="Change answer").click()
            box = page.locator(".studio-edit input")
            expect(box).to_have_value(picked)
            box.fill("Home, About and Contact pages.")
            page.get_by_role("button", name="Save", exact=True).click()
            expect(page.get_by_text("Home, About and Contact pages.")).to_be_visible()

            page.get_by_role("button", name="Approve brief and plan ✓").click()
            expect(page.get_by_role("heading", name="Ready to use")).to_be_visible()
            assert page.evaluate("document.documentElement.scrollWidth === innerWidth")
        finally:
            browser.close()
    print("Vague-answer help, suggestions and Change answer passed")


if __name__ == "__main__":
    main()
