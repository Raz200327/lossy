"""Optional Chromium smoke test. Requires a disposable running instance."""

import os
import secrets

import lossy_tracker as lossy
from playwright.sync_api import expect, sync_playwright


def test_ui():
    assert os.environ.get("LOSSY_TEST_DB") == "1", "Use a disposable test server"
    url = os.environ["PUBLIC_URL"]
    assert url.startswith("http://127.0.0.1:")
    email = secrets.token_hex(5) + "@example.com"
    password = secrets.token_urlsafe(16)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.environ.get("CHROMIUM_BIN"))
        page = browser.new_page(viewport={"width": 1320, "height": 920})
        errors = []
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        page.set_default_timeout(7500)
        at = page.locator

        def action(a, parent=""):
            at(parent + f' [data-a="{a}"]').first.click()

        def fill(name, text):
            at(f'input[name="{name}"]').fill(text)

        def submit():
            at("form button:not([type=button])").click()

        page.goto(url)
        at('[data-id="register"]').click()
        fill("email", email)
        fill("password", password)
        fill("invite", os.environ["SIGNUP_CODE"])
        submit()
        code = at("#modal pre").inner_text()
        action("close", ".dialog-actions")
        action("keys", "aside")
        fill("name", "Test machine")
        submit()
        key = at("#modal pre").inner_text()
        assert key.startswith("lt_")
        action("close", "#modal")
        action("create-project", "header")
        fill("name", "Dashboard test")
        at("#notify").check()
        at("textarea").fill('{"depth":6}')
        submit()
        expect(at("h1")).to_have_text("Dashboard test")
        action("new-run")
        fill("name", "New experiment")
        submit()
        expect(at("#modal h2")).to_have_text("Connect this run")
        action("close", "#modal")
        with lossy.Client(url=url, key=key) as sdk:
            pid = sdk.project("Dashboard test")["id"]
            rid = sdk._request("GET", f"projects/{pid}/runs")[0]["id"]
            with sdk.init("Dashboard test", resume=rid) as run:
                for i in range(20):
                    run.log({"loss": 1 / (1 + i), "accuracy": i / 21})
                    run.test({"loss": 2 / (i + 1), "accuracy": i / 22})
        action("refresh")
        expect(at(".chart canvas")).to_have_count(4)
        expect(at(".chart .reading")).to_have_count(4)
        expect(at(".chart .reading").first).to_have_text("0.05")
        action("expand")
        expect(at("#modal tbody tr")).to_have_count(1)
        action("close", "#modal")
        at("#smoothing").select_option("0.6")
        expect(at(".chart .reading").first).to_have_text("0.05")
        action("compare")
        action("apply", "#popup")
        action("edit-project", "header")
        fill("name", "Renamed")
        submit()
        expect(at("h1")).to_have_text("Renamed")
        at('[data-id="config"]').click()
        expect(at("#config-body")).to_contain_text("depth")
        at('[data-id="runs"]').click()
        action("details")
        expect(at("#modal")).to_contain_text("New experiment")
        action("close", "#modal")
        at('[data-id="weights"]').click()
        action("upload")
        payload = b"test checkpoint bytes" * 300000
        at('input[type="file"]').set_input_files(
            {"name": "checkpoint.pt", "mimeType": "application/octet-stream", "buffer": payload}
        )
        submit()
        expect(at(".status.ready")).to_be_visible(timeout=18000)
        with page.expect_download() as download:
            at("a[download]").click()
        assert download.value.path().read_bytes() == payload
        action("delete-weight")
        submit()
        expect(at("#view")).to_contain_text("No model weights")
        action("alerts", "aside")
        expect(at(".item.unread").first).to_contain_text("New high")
        action("mark-read")
        expect(at(".item.unread")).to_have_count(0)
        action("switcher", "aside")
        action("project", "#popup")
        action("edit-project", "header")
        action("delete-project", "#modal")
        submit()
        expect(at("h1")).to_have_text("Projects")
        action("import")
        expect(at(".chart")).to_have_count(4)
        page.set_viewport_size({"width": 390, "height": 844})
        page.wait_for_function("document.documentElement.scrollWidth<=window.innerWidth")
        expect(at('[data-a="refresh"]')).to_be_visible()
        edit = at('header [data-a="edit-project"]')
        expect(edit).to_have_accessible_name("Edit project")
        assert edit.evaluate("el => el.scrollWidth <= el.clientWidth")
        action("edit-project", "header")
        expect(at("#modal h2")).to_have_text("Edit project")
        action("close", "#modal")
        action("sidebar", "main")
        expect(at("aside")).to_be_visible()
        page.keyboard.press("Escape")
        expect(at('main [data-a="sidebar"]')).to_be_focused()
        action("sidebar", "main")
        action("settings", "aside")
        action("logout", "#modal")
        at('[data-id="recover"]').click()
        fill("email", email)
        fill("code", code)
        new_password = secrets.token_urlsafe(16)
        fill("password", new_password)
        submit()
        expect(at("#modal pre")).to_be_visible()
        assert at("#modal pre").inner_text() != code
        action("close", "#modal")
        action("sidebar", "main")
        action("settings", "aside")
        action("delete-account", "#modal")
        fill("password", new_password)
        submit()
        expect(at("#auth h1")).to_have_text("Welcome back")
        assert not errors, errors
        browser.close()


if __name__ == "__main__":
    test_ui()
    print("Browser smoke test passed")
