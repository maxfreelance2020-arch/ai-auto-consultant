"""Relevance, feature filtering and cross-runtime catalog checks."""
import json
import shutil
import subprocess
import unittest

from bot.knowledge import BM25, DOCUMENTS, ROOT, retrieve

CARS = [d for d in DOCUMENTS.values() if "car" in d]


class RetrievalTests(unittest.TestCase):
    def test_bm25_term_frequency_document_frequency_and_length(self):
        index = BM25([["rare", "common"], ["common", "common"], ["common", "other", "other"]])
        self.assertGreater(index.score(0, "rare"), index.score(0, "common"))
        self.assertGreater(index.score(1, "common"), index.score(0, "common"))
        self.assertGreater(index.score(0, "common"), index.score(2, "common"))
        self.assertEqual(index.score(2, "rare"), 0)
        self.assertEqual(retrieve("инвойсу")[0]["id"], "payment")

    def test_catalog_and_exact_names(self):
        self.assertEqual(len(CARS), 12)
        for car in CARS:
            model = car["title"].split(" · ")[0]
            with self.subTest(model=model):
                for field in ("wheel", "body", "fuel", "drive"):
                    self.assertIn(car[field], car["text"])
                self.assertTrue(0 < float(car["grade"]) <= 5)
                hit = retrieve(f"Сколько стоит {model}?")[0]
                self.assertEqual(hit["id"], car["id"])
                self.assertNotIn("keys", hit)
                self.assertNotIn("score", car)

    def test_weighted_scoring_and_terms(self):
        broad = retrieve("гибрид")
        focused = retrieve("Гибридный кроссовер с полным приводом")
        self.assertGreater(focused[0]["score"], broad[0]["score"])
        self.assertEqual({d["id"] for d in focused}, {"vezel", "rav4"})
        for d in focused:
            self.assertCountEqual(d["matched_terms"], ["гибридный", "кроссовер", "полным приводом"])
        for question in ("Сколько выйдет Honda Fit?", "Гарантии и договор", "4wd", "левый руль"):
            with self.subTest(question=question):
                results = retrieve(question)
                self.assertTrue(results)
                scores = [d["score"] for d in results]
                self.assertEqual(scores, sorted(scores, reverse=True))
                for d in results:
                    self.assertTrue(0 < d["score"] <= 100)
                    self.assertTrue(d["matched_terms"])
                    self.assertEqual(len(set(d["matched_terms"])), len(d["matched_terms"]))

    def test_equivalent_phrasings_and_attribute_intersection(self):
        def ids(query):
            return [d["id"] for d in retrieve(query) if "car" in d]
        self.assertEqual(ids("4WD"), ids("полный привод"))
        self.assertEqual(ids("4x4"), ids("AWD"))
        self.assertEqual(ids("Полноприводный кроссовер с левым рулём"), ["tucson", "seltos"])
        self.assertEqual(ids("Праворульные хетчбеки"), ["fit", "note"])
        self.assertEqual(ids("универсалы из Японии"), ["fielder"])
        self.assertEqual(ids("седаны из Кореи"), ["k5"])
        self.assertEqual(ids("универсал с левым рулем"), [])
        self.assertEqual(ids("условия доставки из Кореи"), [])
        self.assertEqual(ids("fitness notes"), [])

    @unittest.skipUnless(shutil.which("node"), "Node.js required to execute web/demo.js")
    def test_js_ranking_and_dynamic_faq(self):
        questions = [d["title"] for d in CARS] + [
            "4WD", "гибридные хэтчбеки", "универсал", "левый руль", "правый руль",
            "доставка из Японии", "передний привод", "гарантии и договор",
            "японские авто с полным приводом", "Сколько выйдет Honda Fit 2021?",
            "инвойсу", "гибридный кроссовер с полным приводом", "хэтчбек с правым рулем",
            "4x4", "пошлины и комиссии", "Kia K5 или Mazda CX-5",
        ]
        script = """
        global.window = global;
        require('./web/knowledge.js');
        require('./web/demo.js');
        const questions = JSON.parse(require('node:fs').readFileSync(0, 'utf8'));
        const hits = questions.map(q => ApexDemo.retrieve(q));
        APEX_KB.documents.push({id:'extra',custom:true,title:'Офис',keys:['офис'],text:'У моря'});
        ApexDemo.chat('Где офис?', [], null, () => {}).then(r =>
          console.log(JSON.stringify({hits, answer:r.answer, top:r.sources[0]})));
        """
        raw = subprocess.check_output(["node", "-e", script], cwd=ROOT, input=json.dumps(questions), text=True)
        result = json.loads(raw)
        self.assertEqual(result["hits"], [retrieve(q) for q in questions])
        self.assertEqual(result["answer"], "У моря")
        self.assertEqual(result["top"]["matched_terms"], ["офис"])
