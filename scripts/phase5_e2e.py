"""Run against a local BriefReady instance configured with the mock providers."""

import os

from playwright.sync_api import expect, sync_playwright


def main() -> None:
    url = "http://localhost:3000"
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            executable_path=os.environ.get("BRIEFREADY_CHROMIUM")
        )
        context = browser.new_context(viewport={"width": 390, "height": 844})
        context.grant_permissions(["clipboard-read", "clipboard-write"], origin=url)
        page = context.new_page()
        try:
            page.goto(f"{url}/#workspace")
            page.get_by_label("What did the client ask for?").fill(
                "Build a modern website quickly."
            )
            page.get_by_role("button", name="Analyse request").click()

            page.get_by_role("button", name="Copy questions").click()
            expect(page.get_by_text("Questions copied.")).to_be_visible()
            assert "1. Which pages" in page.evaluate("navigator.clipboard.readText()")

            question = page.get_by_role("listitem").filter(
                has_text="Which pages do you need on day one?",
                has=page.get_by_role("textbox", name="Client’s answer"),
            )
            question.get_by_label("Client’s answer").fill("Home, About and Contact.")
            question.get_by_role("button", name="Accept answer").click()
            expect(question).to_have_count(0)

            page.get_by_role("button", name="Refresh brief").click()
            editor = page.get_by_role("region", name="Project brief")
            expect(editor.get_by_role("status")).to_have_text("DRAFT - not approved")
            expect(editor.get_by_label("Pages")).to_have_value(
                "Home, About and Contact."
            )
            expect(
                editor.get_by_text("To be confirmed", exact=True).first
            ).to_be_visible()
            editor.get_by_label("Pages").fill("Home, About and Contact")
            editor.get_by_role("button", name="Save changes").click()
            expect(editor.get_by_text("Changes saved.")).to_be_visible()

            editor.get_by_role("button", name="Copy brief").click()
            expect(editor.get_by_text("Brief copied.")).to_be_visible()
            copied = page.evaluate("navigator.clipboard.readText()")
            assert (
                "DRAFT - not approved" in copied
                and "Pages: Home, About and Contact" in copied
            )

            editor.get_by_role("button", name="Approve", exact=True).click()
            expect(editor.get_by_text("APPROVED", exact=True)).to_be_visible()
            editor.get_by_label("Pages").fill("Home, About and Contact.")
            editor.get_by_role("button", name="Save changes").click()
            expect(
                editor.get_by_text("DRAFT - not approved", exact=True)
            ).to_be_visible()
            assert page.evaluate("document.documentElement.scrollWidth === innerWidth")
        finally:
            delete = page.get_by_role("button", name="Delete session")
            if delete.is_visible() and delete.is_enabled():
                delete.click()
                expect(delete).to_have_count(0)
            browser.close()
    print("Phase 5 Chromium E2E passed")


if __name__ == "__main__":
    main()
