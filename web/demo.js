/* Local inference for static hosting and file://. No network or provider credentials. */
(() => {
  "use strict";
  const { documents, rates } = window.APEX_KB;
  const storageKey = "apex.leads.v1";
  const money = n => n.toLocaleString("ru-RU") + " ₽";
  const yearNow = () => new Date().getUTCFullYear();
  const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
  const normalize = s => " " + (s.toLowerCase().replaceAll("ё", "е").match(/[a-zа-я0-9³¥₩]+/gu) || []).join(" ");
  const compact = s => s.toLowerCase().replaceAll("ё", "е").replace(/(\d)[ \u00a0\u202f](?=\d{3}(?!\d))/g, "$1");
  const source = id => documents.find(d => d.id === id);
  const isLead = s => /заявк|перезвон|связаться|позвоните|оставить (номер|контакт)|хочу заказ/.test(s.toLowerCase());

  function retrieve(text) {
    const query = normalize(text);
    return documents.map(doc => ({
      doc, score: doc.keys.reduce((n, k) => n + (query.includes(" " + k) ? k.split(" ").length : 0), 0)
    })).filter(m => m.score).sort((a, b) => b.score - a.score).slice(0, 4).map(m => m.doc);
  }

  function calculate_car_cost({ price_jpy_or_krw, engine_cc, year, country }) {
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

  function create_lead(lead) {
    const saved = JSON.parse(localStorage.getItem(storageKey) || "[]");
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
    const sources = retrieve(question);
    const args = parseCar(question);
    const text = normalize(question);
    const previous = history.filter(m => m.role === "user").reverse();
    const last = previous.find(m => m.car);
    const examples = sources.filter(s => s.car);
    const lastSelection = previous.find(m => /кроссовер|паркетник|suv/.test(normalize(m.text)));
    const byWheel = lastSelection && /левый|правый/.test(text);
    const selection = /кроссовер|паркетник|suv/.test(text) || byWheel;
    const topic = sources.some(s => ["terms","fees","warranty","payment","contract","handover"].includes(s.id));
    const isFollowup = /^ (а |если |тогда |тот |он|для )/.test(text) || Object.keys(args).length > 0;
    const wantsPrice = sources.some(s => s.id === "cost") && !/курс|что входит|из чего/.test(text);
    const specific = examples.length === 1 ? examples[0] : null;
    const add = id => {
      if (id && !sources.some(d => d.id === id)) sources.push(source(id));
    };
    let car, example;
    if (topic && /сколько стоит достав|цен[аы] достав|стоимость достав/.test(text)) {
      add("fees");
      sources.sort((a, b) => Number(b.id === "fees") - Number(a.id === "fees"));
    }
    if (!selection && !topic && (specific || wantsPrice || (isFollowup && (last || args.price_jpy_or_krw)))) {
      const inherit = last && !specific && (isFollowup || /его|нее|него|этот|она|такой/.test(text));
      example = specific?.id || (inherit ? last.example : null);
      const base = specific?.car || (inherit ? last.car : {});
      car = { ...base, ...args };
      if (args.country && base.country && base.country !== args.country) {
        if (!args.price_jpy_or_krw) delete car.price_jpy_or_krw;
        example = null;
      }
      add(example);
      add("cost");
    }
    if (selection) {
      if (byWheel) add(text.includes("левый") ? "kona" : "raize");
      add("cost");
    }
    if (isLead(question)) add("lead");
    if (!sources.length && isFollowup && previous.length) sources.push(...retrieve(previous[0].text));
    return { sources, selection, car, example, budget:budgetFor(question) || (byWheel && budgetFor(lastSelection.text)) };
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
    } else if (isLead(question)) {
      answer = source("lead").text;
    } else if (selection) {
      const country = parseCar(question).country;
      const models = sources.filter(s => s.car && (!country || s.car.country === country))
        .map(s => ({ name: s.title.split(" · ")[0], car: s.car, total: calc(s.car).total }))
        .filter(m => !budget || m.total <= budget).sort((a, b) => a.total - b.total);
      answer = models.length ? "Ориентиры до Владивостока" + (budget ? " в пределах " + money(budget) : "") +
        ":\n" + models.map(m => "• " + m.name + " " + m.car.year + " — " + money(m.total)).join("\n") +
        "\n\nЭто примеры без утильсбора и сертификации. " +
        (models.length > 1 ? "Какой руль предпочитаете — левый или правый?" : "Оставить заявку на подбор?")
        : "В базе нет примеров в этом бюджете. Могу помочь оставить заявку на индивидуальный подбор.";
    } else if (car) {
      const missing = Object.entries({country:"страну", price_jpy_or_krw:"цену в JPY или KRW", year:"год", engine_cc:"объём в см³"})
        .filter(([k]) => car[k] === undefined).map(([, label]) => label);
      if (missing.length) {
        answer = "Для расчёта укажите " + missing.join(", ") + ". Например: Япония, 860 000 JPY, 2021 год, 1317 см³.";
      } else {
        try {
          const result = calc(car);
          const market = rates.markets[car.country];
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
    await sleep(240);
    return { answer, sources, tools, car, example, cost_rub: 0, mode: "demo",
      elapsed_ms: Math.round(performance.now() - started) };
  }

  window.ApexDemo = { chat, money, breakdown, budgetFor, isLead, calculate_car_cost, retrieve,
    erase: () => localStorage.removeItem(storageKey) };
})();
