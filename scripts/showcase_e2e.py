"""Exercise the showcase workflow against a running local BriefReady server."""

import os

from playwright.sync_api import expect, sync_playwright


def main():
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            executable_path=os.environ.get("BRIEFREADY_CHROMIUM")
        )
        page = browser.new_page(viewport={"width": 390, "height": 844})
        page.goto("http://localhost:3000/#workspace")
        page.get_by_role("button", name="Use the example").click()
        expect(page.get_by_text("Demo walkthrough", exact=True)).to_be_visible()
        page.get_by_role("button", name="Analyse request").click()
        try:
            readiness = page.get_by_role("region", name="Brief readiness")
            expect(readiness.get_by_text("Open decisions")).to_be_visible()
            clarification = page.get_by_role("region", name="Ask the client first")
            question = clarification.get_by_role("listitem").filter(
                has_text="Which pages do you need",
                has=page.get_by_role("textbox", name="Client’s answer"),
            )
            question.get_by_label("Client’s answer").fill("🌍 Home, About and Contact.")
            question.get_by_role("button", name="Accept answer").click()
            expect(question).to_have_count(0)
            pages = page.locator(".result-item").filter(
                has=page.get_by_role("heading", name="Pages", exact=True)
            )
            pages.get_by_role("button", name="View source context").click()
            expect(pages.locator("mark")).to_have_text("🌍 Home, About and Contact.")
            expect(pages.get_by_text("Verified client answer")).to_be_visible()

            page.get_by_role("button", name="Refresh brief").click()
            page.get_by_role("button", name="Approve", exact=True).click()
            page.get_by_role("button", name="Propose plan").click()
            plan = page.get_by_role("region", name="Execution plan")
            group = plan.locator(".plan-milestone").filter(has_text="🌍 Home")
            group.get_by_role("button", name="Approve", exact=True).first.click()
            group.get_by_role("button", name="Approve", exact=True).last.click()
            done = plan.get_by_role("region", name="Definition of done")
            expect(done.locator("li")).to_contain_text("🌍 Home, About and Contact.")

            page.reload()
            expect(page.get_by_label("What did the client ask for?")).to_have_value(
                "Build a modern website quickly."
            )
            expect(readiness.get_by_text("Approved", exact=True)).to_be_visible()
            expect(done.locator("li")).to_contain_text("🌍 Home, About and Contact.")
            expect(question).to_have_count(0)
            page.get_by_role("button", name="Show history").click()
            expect(page.get_by_text("Acceptance check approved")).to_be_visible()
            with page.expect_download() as pending:
                page.get_by_role("button", name="Download brief").click()
            download = pending.value
            assert download.suggested_filename == "briefready-handoff.md"
            content = download.path().read_text(encoding="utf-8")
            assert "\nAPPROVED\n" in content
            assert "## Definition of done" in content
            assert "🌍 Home, About and Contact." in content
            assert "To be confirmed" in content
            assert page.evaluate("document.documentElement.scrollWidth === innerWidth")

            page.get_by_role("button", name="Delete session").click()
            expect(readiness).to_have_count(0)
            page.reload()
            expect(page.get_by_label("What did the client ask for?")).to_have_value("")
        finally:
            delete = page.get_by_role("button", name="Delete session")
            if delete.is_visible() and delete.is_enabled():
                delete.click()
            browser.close()
    print("Showcase: source, approval, reload, history, and download passed")


if __name__ == "__main__":
    main()
