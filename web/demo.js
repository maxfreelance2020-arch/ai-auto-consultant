/* Local inference for static hosting and file://. No network or provider credentials. */
(() => {
  "use strict";
  const storageKey = "apex.leads.v1";
  const money = n => n.toLocaleString("ru-RU") + " ₽";
  const yearNow = () => new Date().getUTCFullYear();
  const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
  const tokenize = s => s.toLowerCase().replaceAll("ё", "е").match(/[a-zа-я0-9³¥₩]+/gu) || [];
  const compact = s => s.toLowerCase().replaceAll("ё", "е").replace(/(\d)[ \u00a0\u202f](?=\d{3}(?!\d))/g, "$1");
  const source = id => window.APEX_KB.documents.find(d => d.id === id);
  const isLead = s => s.trim() === "Оставить заявку" ||
    (/заявк|перезвон|связаться|позвоните|оставить (номер|контакт)|хочу заказ/.test(s.toLowerCase())
      && !retrieve(s)[0]?.custom);

  // Match entire model aliases; use prefixes for Russian FAQ and attribute inflections.
  function phrase(words, key, exact = false) {
    const parts = tokenize(key);
    if (!parts.length) return "";
    for (let i = 0; i <= words.length - parts.length; i++) {
      if (parts.every((part, j) => exact ? words[i+j] === part : words[i+j].startsWith(part))) {
        return words.slice(i, i + parts.length).join(" ");
      }
    }
    return "";
  }

  // Okapi BM25, using the same normalized fields and parameters as bot/knowledge.py.
  function buildIndex(documents, facets) {
    const df = new Map(), length = [];
    const tf = documents.map(doc => {
      let tokens;
      if (doc.car) {
        const attrs = { ...doc, country: doc.car.country, make: doc.title.split(" ")[0] };
        tokens = ["model:" + doc.id, ...Object.keys(facets).map(field => field + ":" + attrs[field])];
      } else {
        const words = tokenize(doc.title + " " + doc.text);
        tokens = [...doc.keys, ...words.map(word => doc.keys.find(k => word.startsWith(k)) || word)];
      }
      length.push(tokens.length);
      const counts = new Map();
      for (const token of tokens) counts.set(token, (counts.get(token) || 0) + 1);
      for (const token of counts.keys()) df.set(token, (df.get(token) || 0) + 1);
      return counts;
    });
    const average = length.reduce((a,b) => a + b, 0) / length.length;
    function bm25(i, term) {
      const k1 = 1.2, b = 0.75, frequency = tf[i].get(term);
      if (!frequency) return 0;
      const count = df.get(term);
      const idf = Math.log1p((tf.length - count + 0.5) / (count + 0.5));
      const norm = 1 - b + b * length[i] / average;
      return idf * frequency * (k1 + 1) / (frequency + k1 * norm);
    }
    return { documents, tf, bm25 };
  }

  let index;
  function rank(text) {
    // Sandbox edits replace the documents array, invalidating the index.
    const { documents, facets } = window.APEX_KB;
    if (index?.documents !== documents || index.tf.length !== documents.length) {
      index = buildIndex(documents, facets);
    }
    const {tf, bm25} = index;
    const words = tokenize(text);
    const filters = new Map();
    for (const [field, variants] of Object.entries(facets)) {
      const values = new Map();
      for (const [value, aliases] of Object.entries(variants)) {
        const match = aliases.map(key => phrase(words, key)).find(Boolean);
        if (match) values.set(value, match);
      }
      if (values.size) filters.set(field, values);
    }
    const matches = documents.map(doc => new Map(doc.keys
      .map(k => [k, phrase(words, k, !!doc.car)]).filter(([,term]) => term)));
    const named = documents.some((d, i) => d.car && matches[i].size);
    const filtered = [...filters.keys()].some(field => field !== "country");
    const fallback = !filters.size && !matches.some(terms => terms.size);
    const hits = [];
    documents.forEach(({keys, ...doc}, i) => {
      const matchedKeys = matches[i];
      let terms, weight;
      if (doc.car) {
        const matched = new Map();
        for (const [field, values] of filters) {
          for (const [value, term] of values) {
            const tag = field + ":" + value;
            if (tf[i].has(tag)) matched.set(tag, term);
          }
        }
        if (named ? !matchedKeys.size : !filtered || matched.size !== filters.size) return;
        const name = [...matchedKeys.values()].sort((a,b) => b.length - a.length)[0] || "";
        weight = name ? 3 * bm25(i, "model:" + doc.id) : 0;
        weight += 2.5 * [...matched.keys()].reduce((sum, tag) => sum + bm25(i, tag), 0);
        terms = [name, ...[...matched.values()].filter(t => !name.includes(t))].filter(Boolean);
      } else {
        if (fallback) {
          for (const w of words) if (w.length >= 5 && tf[i].has(w)) matchedKeys.set(w, w);
        }
        if (!matchedKeys.size) return;
        terms = [...matchedKeys.values()];
        weight = [...matchedKeys.keys()].reduce((sum, k) => sum + bm25(i, k) * k.split(" ").length, 0);
      }
      if (doc.custom) weight += 24;
      const score = Math.floor(100 * weight / (weight + 2));
      hits.push({ ...doc, score, matched_terms: [...new Set(terms)] });
    });
    hits.sort((a,b) => b.score - a.score);
    return {hits, named, filtered, filters};
  }

  const retrieve = text => rank(text).hits.slice(0, 4);

  function calculate_car_cost({ price_jpy_or_krw, engine_cc, year, country }) {
    const { rates } = window.APEX_KB;
    const market = rates.markets[country];
    if (!market || !Number.isInteger(year) || year < 1980 || year > yearNow() ||
        !Number.isInteger(engine_cc) || engine_cc < 300 || engine_cc > 10000 ||
        !Number.isInteger(price_jpy_or_krw) || price_jpy_or_krw <= 0 || price_jpy_or_krw > 1e9) {
      throw new RangeError("Проверьте цену, страну, год выпуска и объём двигателя.");
    }
    const age = yearNow() - year;
    // Integer scaling matches Decimal half-up rounding in bot/tools.py.
    const price = Math.round(price_jpy_or_krw * Math.round(market.rub_per_unit * 1000000) / 1000000);
    const eur = rates.eur_rub;
    let duty;
    if (age < 3) {
      const row = rates.duty_under_3.find(r => price <= r.max_eur * eur);
      duty = Math.round(Math.max(price * row.percent / 100, row.min_per_cc * engine_cc * eur));
    } else {
      const row = rates.duty_eur_per_cc.find(r => engine_cc <= r.max_cc);
      duty = Math.round((age > 5 ? row.older : row.regular) * engine_cc * eur);
    }
    const parts = { price, duty, freight: market.freight, broker: rates.broker, commission: rates.commission };
    return { ...parts, total: Object.values(parts).reduce((a, b) => a + b), currency: "RUB", estimate: true };
  }

  function loadLeads() {
    try {
      const saved = JSON.parse(localStorage.getItem(storageKey) || "[]");
      if (!Array.isArray(saved)) return [];
      return saved.filter(item => item && [item.id, item.name, item.phone, item.car_request, item.created_at]
        .every(value => typeof value === "string" && value.trim()) && Number.isFinite(Date.parse(item.created_at))
        && Number.isSafeInteger(item.budget) && item.budget > 0);
    } catch { return []; }
  }

  function create_lead(lead) {
    const saved = loadLeads();
    const now = new Date().toISOString();
    const duplicate = saved.find(item => item.created_at.slice(0, 10) === now.slice(0, 10)
      && Object.keys(lead).every(k => lead[k] === item[k]));
    if (duplicate) return { id: duplicate.id, delivery: "local", created: false };
    const id = "D-" + Date.now().toString(36).toUpperCase();
    saved.push({ ...lead, id, created_at: now });
    localStorage.setItem(storageKey, JSON.stringify(saved));
    return { id, delivery: "local", created: true };
  }

  function parseCar(question) {
    const s = compact(question);
    const result = {};
    if (/япон|japan|jpy|[ий]ен|¥/.test(s)) result.country = "Japan";
    if (/коре|korea|krw|вон|₩/.test(s)) result.country = "Korea";
    const year = s.match(/\b(19\d\d|20\d\d)\b/);
    const cc = s.match(/(\d{3,5})\s*(?:см[³3]|куб|cc|сс)/) || s.match(/(?:объем|двигатель|мотор)\s*[:=]?\s*(\d{3,5})\b/);
    const liters = s.match(/(\d(?:[.,]\d{1,3})?)\s*л(?:итр[а-я]*)?(?![а-я])/);
    const price = s.match(/(\d+(?:[.,]\d+)?)\s*(млн|миллион[а-я]*|тыс[а-я]*)?\.?\s*(?:jpy|krw|[ий]ен|вон|¥|₩)/)
      || s.match(/(?:цен[аой]*|за|аукцион|¥|₩|jpy|krw)\s*[:=]?\s*(\d{5,10})/);
    if (year) result.year = Number(year[1]);
    if (cc) result.engine_cc = Number(cc[1]);
    else if (liters) result.engine_cc = Math.round(Number(liters[1].replace(",", ".")) * 1000);
    if (price) {
      const factor = !price[2] ? 1 : price[2].startsWith("тыс") ? 1000 : 1e6;
      result.price_jpy_or_krw = Math.round(Number(price[1].replace(",", ".")) * factor);
    }
    return result;
  }

  function budgetFor(text) {
    const found = compact(text).match(/(\d+(?:[.,]\d+)?)\s*(млн|миллион[а-я]*|тыс[а-я]*|руб|₽)/);
    if (!found) return null;
    const factor = found[2].startsWith("м") ? 1e6 : found[2].startsWith("тыс") ? 1000 : 1;
    return Math.round(Number(found[1].replace(",", ".")) * factor);
  }

  function breakdown(r) {
    return "Автомобиль — " + money(r.price) + "\nПошлина — " + money(r.duty) +
      "\nФрахт — " + money(r.freight) + "\nБрокер — " + money(r.broker) +
      "\nКомиссия — " + money(r.commission);
  }

  function plan(question, history) {
    const {hits, named, filtered, filters} = rank(question);
    const sources = hits.slice(0, 4);
    if (sources[0]?.custom && !sources[0].car) return {sources};
    const args = parseCar(question);
    const text = tokenize(question).join(" ");
    const previous = history.filter(m => m.role === "user").reverse();
    const last = previous.find(m => m.car && (!m.example || source(m.example)));
    const examples = hits.filter(d => d.car);
    const topic = /курс|что входит|из чего/.test(text) ||
      sources.some(s => ["terms","fees","warranty","payment","contract","handover"].includes(s.id));
    const followup = /^(а |если |тогда |тот |он|для )/.test(text) || Object.keys(args).length > 0;
    const wantsPrice = sources.some(s => s.id === "cost");
    const specific = named && examples.length === 1 ? examples[0] : null;
    const selection = !topic && !specific && (named || filtered);
    let budget = budgetFor(question), car, example;
    if (selection) {
      // Keep the shortlist to two suggestions, narrowing the same comparison on a wheel follow-up.
      let models = examples;
      if (!named && filters.size === 1 && filters.has("wheel") && previous[0]) {
        const prior = rank(previous[0].text);
        if (prior.filtered && !prior.named) {
          budget ??= budgetFor(previous[0].text);
          const shortlist = prior.hits.filter(d => d.car).slice(0, 2);
          models = examples.filter(d => shortlist.some(prev => prev.id === d.id));
        }
      }
      if (budget && !named) {
        models = models.filter(d => calculate_car_cost(d.car).total <= budget);
      }
      const selected = models.slice(0, named ? 4 : 2);
      return { sources: hits.filter(s => !s.car || selected.includes(s)).slice(0, 4), selection, budget };
    }
    if (!topic && (specific || wantsPrice || (followup && (last || args.price_jpy_or_krw)))) {
      const inherit = last && !specific && (followup || /его|нее|него|этот|она|такой/.test(text));
      example = specific?.id || (inherit ? last.example : null);
      const base = specific?.car || (inherit ? last.car : {});
      car = { ...base, ...args };
      if (args.country && base.country && base.country !== args.country) {
        if (!args.price_jpy_or_krw) delete car.price_jpy_or_krw;
        example = null;
      }
      if (inherit && example) {
        const context = retrieve(source(example).title).find(d => d.id === example);
        if (context) sources.push(context);
      }
    }
    if (!sources.length && followup && previous.length) sources.push(...retrieve(previous[0].text));
    return { sources, selection, car, example, budget };
  }

  async function chat(question, history, lead, emit) {
    const started = performance.now();
    const { sources, selection, car, example, budget } = plan(question, history);
    const tools = [];
    const trace = (name, args, result) => {
      const tool = { name, arguments: args, result };
      tools.push(tool);
      emit({ type: "tool", tool });
      return result;
    };
    const calc = args => trace("calculate_car_cost", args, calculate_car_cost(args));
    emit({ type: "sources", sources });
    await sleep(220);
    let answer;
    if (lead) {
      try {
        const saved = trace("create_lead", lead, create_lead(lead));
        answer = (saved.created ? "Заявка сохранена" : "Такая заявка уже сохранена сегодня") +
          " только в этом браузере. В демо данные не отправляются менеджеру.";
      } catch {
        answer = "Заявка не сохранена. Разрешите локальное хранилище в браузере и повторите попытку.";
      }
    } else if (sources[0]?.custom && !sources[0].car) {
      answer = sources[0].text;
    } else if (isLead(question)) {
      answer = source("lead").text;
    } else if (selection) {
      const models = sources.filter(s => s.car)
        .map(s => ({ name: s.title.split(" · ")[0], car: s.car, wheel: s.wheel, drive: s.drive, total: calc(s.car).total }))
        .filter(m => !budget || m.total <= budget).sort((a, b) => a.total - b.total);
      answer = models.length ? "Ориентиры до Владивостока" + (budget ? " в пределах " + money(budget) : "") +
        ":\n" + models.map(m => "• " + m.name + " " + m.car.year + " · " + m.drive + " — " + money(m.total)).join("\n") +
        "\n\nЭто примеры без утильсбора и сертификации. " +
        (new Set(models.map(m => m.wheel)).size > 1 ? "Какой руль предпочитаете — левый или правый?" : "Оставить заявку на подбор?")
        : "В базе нет примеров с такими параметрами. Могу помочь оставить заявку на индивидуальный подбор.";
    } else if (car) {
      const missing = Object.entries({country:"страну", price_jpy_or_krw:"цену в JPY или KRW", year:"год", engine_cc:"объём в см³"})
        .filter(([k]) => car[k] === undefined).map(([, label]) => label);
      if (missing.length) {
        answer = "Для расчёта укажите " + missing.join(", ") + ". Например: Япония, 860 000 JPY, 2021 год, 1317 см³.";
      } else {
        try {
          const result = calc(car);
          const market = window.APEX_KB.rates.markets[car.country];
          const title = example ? source(example).title.split(" · ")[0] + " " : "";
          answer = title + car.year + " · " + market.label + " · " + car.engine_cc + " см³\n" +
            "Цена " + (example ? "по примеру" : "в стране покупки") + ": " +
            car.price_jpy_or_krw.toLocaleString("ru-RU") + " " + market.currency + ".\n\n" +
            breakdown(result) + "\nИтого до Владивостока ≈ " + money(result.total) +
            ".\nБез утильсбора, сертификации и хранения.";
        } catch (error) { answer = error.message; }
      }
    } else if (sources.length) {
      const topics = sources.filter(s => !s.car);
      answer = (topics.length ? topics : sources).slice(0, 2).map(s => s.text).join("\n\n");
    } else if (/привет|здравств|добры|доброе|умеешь|помощь/i.test(question)) {
      answer = "Здравствуйте! Помогу с подбором и расчётом. Например, спросите «Сколько выйдет Honda Fit 2021?»";
    } else if (/спасибо|благодар/i.test(question)) {
      answer = "Пожалуйста! Если захотите сравнить варианты, напишите модель или бюджет.";
    } else {
      answer = "По этому вопросу в базе нет подтверждённых данных. Могу рассказать о сроках, договоре, комиссии или рассчитать привоз автомобиля.";
    }
    return { answer, sources, tools, car, example, cost_rub: 0, mode: "demo",
      elapsed_ms: Math.round(performance.now() - started) };
  }

  window.ApexDemo = { chat, money, breakdown, budgetFor, isLead, calculate_car_cost, retrieve, loadLeads,
    erase: () => localStorage.removeItem(storageKey) };
})();
