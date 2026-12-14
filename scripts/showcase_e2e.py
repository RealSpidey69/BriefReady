"""Walk the four-screen workspace end to end against a local BriefReady.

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


def settle_questions(page):
    """Answer content, pages and deadline; mark anything else not relevant."""
    for _ in range(30):
        save = page.get_by_role("button", name="Save and next →")
        if not save.count():
            return
        question = page.locator("#question-text").inner_text().casefold()
        if "content" in question or "text" in question:
            page.get_by_label("Answer", exact=True).fill(
                "I will send the photos and text; you write the page copy."
            )
            save.click()
        elif "page" in question:
            page.get_by_label("Answer", exact=True).fill(
                "Home, Menu and Contact pages."
            )
            save.click()
        elif "date" in question or "live" in question:
            page.get_by_label("Answer", exact=True).fill("Live by 20 October 2099.")
            save.click()
        else:
            page.get_by_role("button", name="Not relevant").click()
        settled(page)
    raise AssertionError("Questions did not run out after 30 answers")


def main():
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            executable_path=os.environ.get("BRIEFREADY_CHROMIUM")
        )
        context = browser.new_context(viewport={"width": 390, "height": 844})
        context.grant_permissions(["clipboard-read", "clipboard-write"], origin=URL)
        page = context.new_page()
        try:
            # 1 Describe: the example opens on its own screen.
            page.goto(f"{URL}/#app/example")
            request = page.get_by_label("Your request")
            expect(request).to_have_value(re.compile("bakery in Pune"))
            page.get_by_role("button", name="Find what’s missing →").click()

            # 2 Clarify: one question at a time.
            expect(
                page.get_by_role("heading", name=re.compile("need an answer"))
            ).to_be_visible()
            expect(
                page.get_by_role("radio", name=re.compile("I’ll answer"))
            ).to_be_checked()
            settle_questions(page)
            page.get_by_role("button", name="Continue to approve →").click()

            # 3 Approve: one button approves brief and plan.
            expect(
                page.get_by_role("heading", name="Check and approve")
            ).to_be_visible()
            page.get_by_role("button", name="Approve brief and plan ✓").click()

            # 4 Use: copy the AI-ready prompt.
            expect(page.get_by_role("heading", name="Ready to use")).to_be_visible()
            page.get_by_role("button", name="Copy AI-ready prompt").click()
            expect(page.get_by_text("AI-ready prompt copied.")).to_be_visible()
            prompt = page.evaluate("navigator.clipboard.readText()")
            assert prompt.startswith("Build "), prompt[:80]
            assert "Agreed requirements:" in prompt

            # Optional price and timeline, totalled from the freelancer's numbers.
            page.get_by_text("Add a price and timeline").click()
            page.get_by_label("Day rate").fill("4000")
            page.get_by_label(re.compile("^Days for ")).first.fill("2")
            expect(page.locator(".price-total")).to_contain_text("₹8,000")

            # A reload keeps the request and returns to the Use screen.
            page.reload()
            expect(page.get_by_role("heading", name="Ready to use")).to_be_visible()
            page.get_by_text("Details for reviewers").click()
            page.get_by_role("button", name="Show history").click()
            expect(page.get_by_text("Brief approved").first).to_be_visible()
            assert page.evaluate("document.documentElement.scrollWidth === innerWidth")

            # New request starts again with an empty box.
            page.get_by_role("button", name="New request", exact=True).click()
            expect(page.get_by_label("Your request")).to_have_value("")
        finally:
            browser.close()
    print("Showcase: describe, clarify, approve, prompt, price, reload passed")


if __name__ == "__main__":
    main()
