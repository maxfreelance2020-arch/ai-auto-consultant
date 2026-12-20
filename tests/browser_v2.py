"""Browser integration tests. Run with python tests/browser_v2.py and Playwright."""
import csv
import json
import shutil
import threading
import unittest
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

from browser_smoke import StaticHost, ask, fill_lead

ROOT = Path(__file__).resolve().parents[1]
PREFIX = "/demo/auto/"


class PortfolioHost(StaticHost):
    """Serve the web tree exclusively below a prefix, as a portfolio proxy would."""
    def do_GET(self):
        path = urlsplit(self.path).path
        if path == "/offline.html":
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write((ROOT / "dist/apex-auto-ai.html").read_bytes())
        elif path.startswith(PREFIX):
            self.path = "/" + self.path[len(PREFIX):]
            super().do_GET()
        else:
            self.send_error(404)


class BrowserTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        handler = partial(PortfolioHost, directory=str(ROOT / "web"))
        host = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=host.serve_forever, daemon=True).start()
        cls.addClassCleanup(host.server_close)
        cls.addClassCleanup(host.shutdown)
        cls.origin = f"http://127.0.0.1:{host.server_port}"
        cls.url = cls.origin + PREFIX
        pw = sync_playwright().start()
        cls.addClassCleanup(pw.stop)
        cls.browser = pw.chromium.launch(executable_path=shutil.which("chromium"))
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        self.page = self.browser.new_page(reduced_motion="reduce")
        self.addCleanup(self.page.close)
        self.errors = []
        self.requests = []
        self.page.on("pageerror", lambda exc: self.errors.append(str(exc)))
        self.page.on("request", lambda r: self.requests.append(urlsplit(r.url).path))

    def tearDown(self):
        self.assertEqual(self.errors, [])

    def assert_local(self):
        self.assertEqual([x for x in self.requests if "/api/" in x], [])

    def test_subfolder_live_and_final_replacement(self):
        p = self.page
        p.route(self.url + "api/health", lambda r: r.fulfill(json={"mode": "live"}))
        events = [
            {"type": "sources", "sources": []},
            {"type": "delta", "text": "Первая "}, {"type": "delta", "text": "версия"},
            {"type": "done", "mode": "live", "answer": "Итог проверен", "elapsed_ms": 320,
             "sources": [], "tools": [], "usage": None, "cost_rub": None}
        ]
        payload = "".join(json.dumps(e) + "\n" for e in events)
        p.route(self.url + "api/chat", lambda r: r.fulfill(content_type="application/x-ndjson", body=payload))
        p.goto(self.url + "?embed=1")
        expect(p.locator("#mode")).to_contain_text("Онлайн")
        p.evaluate("""() => {
            window.chunks = [];
            new MutationObserver(records => records.forEach(r => r.addedNodes.forEach(n => {
              if (n.nodeType === Node.TEXT_NODE) window.chunks.push(n.textContent);
            }))).observe(document.querySelector("#thread"), {subtree:true, childList:true});
        }""")
        expect(ask(p, "Привет")).to_have_text("Итог проверен")
        self.assertIn("Первая ", p.evaluate("chunks"))
        self.assertIn("версия", p.evaluate("chunks"))
        self.assertIn(PREFIX + "api/chat", self.requests)
        p.locator("#sandbox-open").click()
        expect(p.locator("#sandbox-note")).to_contain_text("без изменения базы на сервере")
        p.locator("#sandbox-faq [name=title]").fill("Скидка")
        p.locator("#sandbox-faq [name=text]").fill("Пять процентов")
        p.locator("#sandbox-faq .primary").click()
        expect(p.locator("#mode")).to_contain_text("Демо")
        self.requests.clear()
        p.reload()
        expect(ask(p, "Скидка")).to_contain_text("Пять процентов")
        self.assert_local()

    def test_embedded_demo_and_standalone(self):
        p = self.page
        p.goto(self.url + "?mode=demo&embed=1")
        expect(p.locator(".top")).to_be_hidden()
        expect(p.locator("footer")).to_be_hidden()
        expect(p.locator("#chat")).to_be_visible()
        expect(p.locator("#xray")).to_be_visible()
        for width in (320, 390, 768, 1024):
            p.set_viewport_size(dict(width=width, height=690))
            self.assertTrue(p.evaluate("document.documentElement.scrollWidth <= innerWidth"))
            expect(p.locator("#composer")).to_be_in_viewport()
        expect(ask(p, "Сколько выйдет Honda Fit?")).to_contain_text("Honda Fit")
        expect(p.locator("#tools .cost-bar span")).to_have_count(5)
        p.locator("#sources summary").click()
        expect(p.locator("#sources .score").first).to_contain_text("%")
        expect(p.locator("#sources .matched-terms").first).to_contain_text("honda fit")
        self.assert_local()

        self.requests.clear()
        p.goto(self.origin + "/offline.html")
        expect(ask(p, "Сколько выйдет Kia K5?")).to_contain_text("Kia K5")
        expect(p.locator("#tools .cost-rows > div")).to_have_count(5)
        p.locator("#sandbox-open").click()
        expect(p.locator("#sandbox")).to_be_visible()
        self.assertEqual(self.requests, ["/offline.html"])

    def test_local_knowledge_and_copy(self):
        p = self.page
        p.goto(self.url + "?mode=demo")
        p.locator("#sandbox-open").click()
        p.locator("#sandbox-faq [name=title]").fill("Адрес офиса")
        p.locator("#sandbox-faq [name=text]").fill("Светланская, 15 <b>тест</b>")
        p.locator("#sandbox-faq [name=keys]").fill("парковка")
        p.locator("#sandbox-faq .primary").click()
        expect(ask(p, "Где парковка?")).to_have_text("Светланская, 15 <b>тест</b>")
        expect(p.locator("#thread .bubble b")).to_have_count(0)
        expect(p.locator("#sources .matched-terms")).to_have_text("парковка")
        p.locator("#sandbox-open").click()
        p.locator('[data-panel="car"]').click()
        p.locator("#sandbox-car [name=model]").fill("Honda Civic")
        p.locator("#sandbox-car [name=price_jpy_or_krw]").fill("1000000")
        p.locator("#sandbox-car [name=engine_cc]").fill("1500")
        p.locator("#sandbox-car .primary").click()
        expect(ask(p, "Honda Civic")).to_contain_text("Civic")
        p.locator("#sandbox-open").click()
        p.locator('[data-panel="rates"]').click()
        p.locator("#sandbox-rates [name=commission]").fill("55555")
        p.locator("#sandbox-rates [name=jpy]").fill("0.5")
        p.locator("#sandbox-rates .primary").click()
        p.reload()
        ask(p, "Honda Civic")
        expect(p.locator("#tools .part-price").last).to_contain_text("500 000")
        expect(p.locator("#tools .part-commission").last).to_contain_text("55 555")
        p.evaluate("""() => Object.defineProperty(navigator, "clipboard",
            {value:{writeText: async t => {window.copied = t}}})""")
        p.locator(".copy-estimate").click()
        self.assertIn("Итого", p.evaluate("window.copied"))
        # Replacing a model must invalidate the index even when its size stays unchanged.
        p.locator("#sandbox-open").click()
        p.locator('[data-panel="car"]').click()
        p.locator("#sandbox-car [name=model]").fill("Honda Civic")
        p.locator("#sandbox-car [name=price_jpy_or_krw]").fill("1100000")
        p.locator("#sandbox-car [name=engine_cc]").fill("1498")
        p.locator("#sandbox-car [name=drive]").select_option("4WD")
        p.locator("#sandbox-car .primary").click()
        expect(ask(p, "Седан 4WD")).to_contain_text("Honda Civic")
        p.locator("#sandbox-open").click()
        p.locator("#sandbox-reset").click()
        self.assertIsNone(p.evaluate("localStorage.getItem('apex.sandbox.v1')"))
        self.assertEqual(p.evaluate("APEX_KB.rates.commission"), 70000)
        expect(ask(p, "Где парковка?")).not_to_contain_text("Светланская")
        self.assert_local()

    def test_frame_mobile_canvas_pause_and_resume(self):
        p = self.page
        p.emulate_media(reduced_motion="no-preference")
        p.add_init_script("""(() => {
            window.stats = {frames: 0, gradients: 0, curves: 0, last: 0};
            const proto = CanvasRenderingContext2D.prototype;
            for (const method of ["clearRect", "stroke", "createLinearGradient"]) {
                const original = proto[method];
                proto[method] = function(...args) {
                    if (this.canvas.id === "wave") {
                        if (method === "createLinearGradient") stats.gradients++;
                        if (method === "stroke") stats.curves++;
                        if (method === "clearRect") {
                            stats.last = stats.curves;
                            stats.curves = 0;
                            stats.frames++;
                        }
                    }
                    return original.apply(this, args);
                };
            }
        })()""")
        p.route(self.origin + "/portfolio", lambda r: r.fulfill(
            content_type="text/html",
            body=f'<iframe width="390" height="650" src="{self.url}?embed=1&amp;mode=demo"></iframe>'
        ))
        p.goto(self.origin + "/portfolio")
        frame = p.frames[1]
        expect(frame.locator(".top")).to_be_hidden()
        frame.locator(".tabs button").last.click()
        frame.wait_for_function("stats.frames >= 3")
        stats = frame.evaluate("stats")
        self.assertIn(stats["last"], range(16, 19))
        self.assertLess(stats["gradients"], stats["frames"])
        frame.locator("#sandbox-open").click()
        expect(frame.locator("body.modal-open")).to_have_count(1)
        paused = frame.evaluate("stats.frames")
        frame.evaluate("() => new Promise(resolve => setTimeout(resolve, 180))")
        self.assertEqual(frame.evaluate("stats.frames"), paused)
        frame.locator("#sandbox .icon").click()
        frame.wait_for_function(f"stats.frames > {paused}")
        self.assert_local()

    def test_lead_history_and_exports(self):
        p = self.page
        p.goto(self.url + "?mode=demo")
        p.locator(".quick button").last.click()
        fill_lead(p)
        p.evaluate("""() => {
            const saved = JSON.parse(localStorage['apex.leads.v1']);
            saved.push({...saved[0], id:'D-2', name:'Анна', car_request:'=SUM(1,2)'});
            localStorage['apex.leads.v1'] = JSON.stringify(saved);
        }""")
        p.reload()
        expect(p.locator("#lead .count")).to_have_text("2")
        p.locator("#lead summary").click()
        expect(p.locator("#lead article")).to_have_count(2)
        expect(p.locator("#lead .detail")).not_to_contain_text("+70000000000")
        for fmt in ("json", "csv"):
            with p.expect_download() as downloaded:
                p.locator(f'[data-export="{fmt}"]').click()
            data = downloaded.value.path().read_text(encoding="utf-8-sig")
            if fmt == "json":
                self.assertEqual(json.loads(data)[1]["name"], "Анна")
            else:
                records = list(csv.DictReader(data.splitlines()))
                self.assertEqual(len(records), 2)
                self.assertEqual(records[1]["car_request"], "'=SUM(1,2)")
        p.locator("#mode").click()
        p.locator("#erase").click()
        expect(p.locator("#lead article")).to_have_count(0)
        self.assert_local()


if __name__ == "__main__":
    unittest.main()
