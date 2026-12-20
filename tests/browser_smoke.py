"""Optional Chromium end-to-end checks for the static portfolio and the dual-mode UI."""
import json
import shutil
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from playwright.sync_api import expect, sync_playwright


class StaticHost(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


def ask(page, text):
    page.locator("#question").fill(text)
    page.locator("#question").press("Enter")
    expect(page.locator("#thread")).to_have_attribute("aria-busy", "false")
    return page.locator("#thread .bubble").last


def fill_lead(page):
    page.locator("#application [name=name]").fill("Тест")
    page.locator("#application [name=phone]").fill("8 (000) 000-00-00")
    page.locator("#application [name=car_request]").fill("Honda Fit")
    page.locator("#application [name=budget]").fill("1 200 000")
    page.locator("#application [name=consent]").check()
    page.locator("#application .primary").click()
    expect(page.locator("#thread")).to_have_attribute("aria-busy", "false")


def check_static(page, url):
    page.goto(url)
    expect(page.locator("#mode")).to_contain_text("Демо")
    for w, h in [(320, 680), (390, 844), (768, 1024), (1024, 768), (1280, 720), (1440, 900)]:
        page.set_viewport_size(dict(width=w, height=h))
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), w
        assert page.locator("#xray").is_visible() == (w > 900)
        if h >= 720:
            expect(page.locator(".send")).to_be_in_viewport()
    page.locator(".quick button").nth(0).click()
    expect(page.locator("#tools code")).to_contain_text("860000")
    expect(page.locator("#sources")).to_contain_text("Honda Fit")
    expect(page.locator("#cost")).to_have_text("0 ₽")
    expect(page.locator("#thread")).to_have_attribute("aria-busy", "false")
    expect(ask(page, "А если 2022 год?")).to_contain_text("Honda Fit 2022")
    expect(ask(page, "Корея, 13 900 000 KRW, 1598 см³, 2022")).to_contain_text("Корея")
    expect(page.locator("#tools code")).to_contain_text("13900000")
    page.locator("#reset").click()
    page.locator(".quick button").nth(1).click()
    expect(page.locator("#thread .bubble").last).to_contain_text("договор")
    expect(page.locator("#sources article")).to_have_count(2)
    page.locator("#reset").click()
    page.locator(".quick button").nth(2).click()
    expect(page.locator("#thread .bubble").last).to_contain_text("Hyundai Kona")
    expect(page.locator("#tools article")).to_have_count(2)
    expect(ask(page, "Левый руль")).to_contain_text("Hyundai Kona")
    expect(page.locator("#tools article")).to_have_count(1)
    page.set_viewport_size(dict(width=390, height=844))
    page.get_by_text("Под капотом").click()
    expect(page.locator("#tools")).to_be_visible()
    page.locator("#sources summary").click()
    expect(page.locator("#sources .detail")).to_be_visible()
    page.locator(".tabs button").first.click()
    page.locator(".quick-label").click()
    page.locator(".quick button").last.click()
    expect(page.locator("#application [name=budget]")).to_have_value("2000000")
    fill_lead(page)
    expect(page.locator("#thread .bubble").last).to_contain_text("только в этом браузере")
    page.get_by_text("Под капотом").click()
    expect(page.locator("#lead .detail")).to_contain_text("Honda Fit")
    assert page.evaluate("JSON.parse(localStorage['apex.leads.v1'])[0].budget") == 1200000
    page.reload()
    page.locator("#mode").click()
    page.locator("#erase").click()
    assert page.evaluate("localStorage.getItem('apex.leads.v1')") is None
    page.keyboard.press("Escape")
    expect(ask(page, "<script>alert(1)</script>")).to_contain_text("нет подтверждённых")
    assert not page.locator("#thread script").count()


def check_dual(page, url):
    page.route("**/api/health", lambda route: route.fulfill(json={"mode": "live", "manager": False}))
    page.goto(url)
    expect(page.locator("#mode")).to_contain_text("Онлайн")
    events = [{"type": "sources", "sources": []},
              {"type": "done", "mode": "live", "answer": "Ответ провайдера", "elapsed_ms": 1500,
               "cost_rub": 0.02, "sources": [], "tools": []}]

    def stream(route):
        assert route.request.post_data_json["message"] == "Привет"
        route.fulfill(content_type="application/x-ndjson", body="".join(json.dumps(e) + "\n" for e in events))

    page.route("**/api/chat", stream, times=1)
    expect(ask(page, "Привет")).to_have_text("Ответ провайдера")
    expect(page.locator("#cost")).to_contain_text("0,02")
    page.route("**/api/chat", lambda route: route.abort())
    page.locator(".quick-label").click()
    page.locator(".quick button").last.click()
    fill_lead(page)
    expect(page.locator("#thread .bubble").last).to_contain_text("не подтвердил")
    assert page.evaluate("localStorage.getItem('apex.leads.v1')") is None
    expect(ask(page, "Расскажи о сроках")).to_contain_text("в демо-режиме")
    expect(page.locator("#mode")).to_contain_text("Демо")


def main():
    directory = Path(__file__).resolve().parents[1] / "web"
    with ThreadingHTTPServer(("127.0.0.1", 0), partial(StaticHost, directory=str(directory))) as host:
        threading.Thread(target=host.serve_forever, daemon=True).start()
        url = f"http://127.0.0.1:{host.server_port}/"
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=shutil.which("chromium"))
            page = browser.new_page(reduced_motion="reduce")
            errors = []
            page.on("pageerror", lambda exc: errors.append(str(exc)))
            check_static(page, url)
            check_dual(page, url)
            assert not errors, errors
            browser.close()
        host.shutdown()
    print("OK: six viewports, static demo, lead privacy, NDJSON and fallback")


if __name__ == "__main__":
    main()
