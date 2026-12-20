import json
import shutil
import subprocess
import unittest
from datetime import datetime, timezone

from pydantic import ValidationError

from bot.knowledge import DOCUMENTS, ROOT, retrieve
from bot.tools import Lead, calculate_car_cost
from scripts.export_demo import bundle

YEAR = datetime.now(timezone.utc).year


class CoreTests(unittest.TestCase):
    def test_public_bundle_up_to_date(self):
        self.assertEqual((ROOT / "web/knowledge.js").read_text(encoding="utf-8"), bundle(),
                         "Run python scripts/export_demo.py")

    def test_retrieval(self):
        ids = lambda s: {doc["id"] for doc in retrieve(s)}
        self.assertTrue({"contract", "warranty"} <= ids("Какие гарантии и договор?"))
        self.assertTrue({"raize", "kona"} <= ids("Подобрать кроссовер до 2 млн"))
        self.assertTrue({"fit", "cost"} <= ids("Сколько выйдет Honda Fit 2021?"))
        self.assertIn("terms", ids("Сроки доставки"))
        self.assertEqual(retrieve("Как сварить какао?"), [])
        self.assertIn("fit", [d["id"] for d in retrieve("А если 2022?", "Хонда Фит")])

    def test_price_bands(self):
        self.assertEqual(calculate_car_cost(860000, 1317, YEAR - 5, "Япония")["total"], 915490)
        self.assertEqual(calculate_car_cost(860000, 1317, YEAR - 6, "JP")["duty"], 421440)
        self.assertEqual(calculate_car_cost(13900000, 1598, YEAR - 3, "Korea")["total"], 1498000)
        self.assertEqual(calculate_car_cost(1000000, 1000, YEAR - 2, "Japan")["duty"], 302400)
        self.assertEqual(calculate_car_cost(1000000, 1600, YEAR - 1, "Japan")["duty"], 400000)

    def test_validation(self):
        for args in [(0, 1500, YEAR, "Japan"), (100, 0, YEAR, "Korea"),
                     (100, 1500, YEAR + 1, "Japan"), (100, 1500, YEAR, "USA")]:
            with self.assertRaises(ValidationError):
                calculate_car_cost(*args)
        with self.assertRaises(ValidationError):
            Lead(name="Юлия", phone="123", car_request="Fit", budget=10)

    @unittest.skipUnless(shutil.which("node"), "Install Node.js for JS/Python parity checks")
    def test_cross_runtime_parity(self):
        cases = [d["car"] for d in DOCUMENTS.values() if "car" in d]
        cases += [dict(price_jpy_or_krw=price, engine_cc=cc, country=market, year=YEAR-age)
                  for market in ("Korea", "Japan") for age in (2, 3, 5, 6)
                  for price in (100100, 850000, 2600000, 60000000, 890000000)
                  for cc in (1000, 1001, 1500, 1800, 2300, 3000, 3001)]
        script = """
        global.window = global;
        require('./web/knowledge.js');
        require('./web/demo.js');
        const cases = JSON.parse(require('node:fs').readFileSync(0,'utf8'));
        console.log(JSON.stringify(cases.map(ApexDemo.calculate_car_cost)));
        """
        raw = subprocess.check_output(["node", "-e", script], cwd=ROOT, input=json.dumps(cases), text=True)
        self.assertEqual(json.loads(raw), [calculate_car_cost(**case) for case in cases])
