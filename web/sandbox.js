/* Personal demo KB. Save only form values and rebuild public fragments on each change. */
(() => {
  "use strict";
  const storageKey = "apex.sandbox.v1";
  const year = new Date().getUTCFullYear();
  const normalize = s => (s.toLowerCase().replaceAll("ё", "е").match(/[a-zа-я0-9]+/g) || []).join(" ");
  const number = n => n.toLocaleString("ru-RU", {maximumFractionDigits: 6});

  // Common question words should not let a custom FAQ outrank an unrelated car query.
  const stop = new Set((
    "как какой какая какие какое можно где есть что при или для вас наш наша ваш ваша ваши " +
    "сколько когда стоит стоят будет стоимость выйдет цена работает находится под ключ авто автомобиль"
  ).split(" "));

  function faqDoc(row, i) {
    const title = normalize(row.title);
    const words = title.split(" ").filter(word => word.length > 2 && !stop.has(word));
    const extra = row.keys.split(/[,;]+/).map(normalize);
    return {
      id: "local-faq-" + i, custom: true, title: row.title, text: row.text,
      keys: [...new Set([title, ...words, ...extra].filter(Boolean))]
    };
  }

  function carDoc(row, i, original) {
    const {country, model, drive, body, wheel, fuel, grade} = row;
    const {label, currency} = original.rates.markets[country];
    const car = {country, year: +row.year, engine_cc: +row.engine_cc, price_jpy_or_krw: +row.price_jpy_or_krw};
    const name = normalize(model);
    const base = original.documents.find(doc => doc.car && normalize(doc.title.split(" · ")[0]) === name);
    const keys = [name, name.split(" ").slice(1).join(" "), ...(base?.keys || [])];
    return {
      id: base?.id || "local-car-" + i, custom: true, title: model + " · " + label,
      car, body, wheel, drive, fuel, grade, keys: [...new Set(keys.filter(Boolean))],
      text: model + " " + car.year + " · " + label + " — " + body + ", " + wheel + " руль, " +
        drive + ", " + fuel + ", " + number(car.engine_cc) + " см³. Оценка " + number(+grade) +
        "/5. Цена в примере — " + number(car.price_jpy_or_krw) + " " + currency + "."
    };
  }

  function apply(original, changes) {
    const kb = structuredClone(original);
    const custom = [...changes.faq.map(faqDoc), ...changes.car.map((row, i) => carDoc(row, i, original))];
    const ids = new Set(custom.map(doc => doc.id));
    kb.documents = custom.concat(kb.documents.filter(doc => !ids.has(doc.id)));
    if (changes.rates) {
      const {commission, jpy, krw, eur} = changes.rates;
      const {markets, broker} = kb.rates;
      kb.rates.commission = +commission;
      kb.rates.eur_rub = +eur;
      markets.Japan.rub_per_unit = +jpy;
      markets.Korea.rub_per_unit = +krw;
      // The explanatory FAQ must agree with the calculator.
      kb.documents.find(d => d.id === "fees").text =
        "Комиссия за подбор и сопровождение — " + number(+commission) + " ₽, брокер — " + number(broker) +
        " ₽. Фрахт до Владивостока — " + number(markets.Japan.freight) + " ₽ из Японии или " +
        number(markets.Korea.freight) + " ₽ из Кореи.";
      kb.documents.find(d => d.id === "cost").text =
        "Смета включает цену машины, пошлину, фрахт, брокера и комиссию. Курсы в песочнице — " +
        number(+jpy) + " ₽/JPY, " + number(+krw) + " ₽/KRW и " + number(+eur) +
        " ₽/EUR. Отдельно проверяются утильсбор, сертификация, хранение и доставка по России.";
    }
    // A new document array invalidates the search index, including edits that keep the same size.
    Object.assign(window.APEX_KB, kb);
  }

  function init({isLive, activate}) {
    const defaults = structuredClone(window.APEX_KB);
    const dialog = document.createElement("dialog");
    dialog.id = "sandbox";
    dialog.setAttribute("aria-labelledby", "sandbox-title");
    // All interpolated values in this template come from the clock, never from storage.
    dialog.innerHTML = `
      <button class="icon" type="button" aria-label="Закрыть"><svg><use href="#i-close"/></svg></button>
      <h2 id="sandbox-title">Настроить БЗ <span>Sandbox</span></h2>
      <p id="sandbox-note"></p>
      <div class="kb-sections" role="group" aria-label="Что изменить">
        <button data-panel="faq" aria-controls="sandbox-faq" aria-pressed="true">FAQ</button>
        <button data-panel="car" aria-controls="sandbox-car" aria-pressed="false">Авто</button>
        <button data-panel="rates" aria-controls="sandbox-rates" aria-pressed="false">Тарифы</button>
      </div>
      <form id="sandbox-faq" autocomplete="off">
        <label>Вопрос или тема
          <input name="title" placeholder="Где находится офис?" minlength="2" maxlength="100" required>
        </label>
        <label>Ответ
          <textarea name="text" placeholder="Наш офис на Светланской, 15." rows="3" maxlength="800" required></textarea>
        </label>
        <label>Ключевые слова <span>· по желанию</span>
          <input name="keys" placeholder="адрес, офис, как добраться" maxlength="200">
        </label>
        <button class="primary">Сохранить факт</button>
      </form>
      <form id="sandbox-car" autocomplete="off" hidden>
        <div class="kb-grid">
          <label class="kb-wide">Марка и модель<input name="model" placeholder="Honda Civic" minlength="2" maxlength="60" required></label>
          <label>Страна<select name="country"><option value="Japan">Япония</option><option value="Korea">Корея</option></select></label>
          <label>Цена, <b>JPY</b><input name="price_jpy_or_krw" type="number" inputmode="numeric" min="1" max="1000000000" placeholder="980000" required></label>
          <label>Год<input type="number" name="year" inputmode="numeric" value="${year - 4}" min="1980" max="${year}" required></label>
          <label>Двигатель, см³<input name="engine_cc" inputmode="numeric" type="number" min="300" max="10000" placeholder="1498" required></label>
          <label>Кузов<select name="body"><option>седан</option><option>хэтчбек</option><option>кроссовер</option><option>универсал</option></select></label>
          <label>Руль<select name="wheel"><option>правый</option><option>левый</option></select></label>
          <label>Привод<select name="drive"><option>2WD</option><option>4WD</option></select></label>
          <label>Тип мотора<select name="fuel"><option>бензин</option><option>гибрид</option><option>дизель</option></select></label>
          <label>Оценка из 5<input name="grade" type="number" inputmode="decimal" min="1" max="5" step="0.1" value="4.5" required></label>
        </div>
        <button class="primary">Сохранить авто</button>
      </form>
      <form id="sandbox-rates" autocomplete="off" hidden>
        <div class="kb-grid">
          <label>Комиссия, ₽<input name="commission" type="number" inputmode="numeric" min="0" max="100000000" required></label>
          <label>₽ за 1 JPY<input name="jpy" type="number" inputmode="decimal" min="0.000001" max="5" step="0.000001" required></label>
          <label>₽ за 1 KRW<input name="krw" type="number" inputmode="decimal" min="0.000001" max="5" step="0.000001" required></label>
          <label>₽ за 1 EUR<input name="eur" type="number" inputmode="decimal" min="5" max="10000" step="0.01" required></label>
        </div>
        <button class="primary">Применить тарифы</button>
      </form>
      <p id="sandbox-error" role="alert"></p>
      <div class="kb-foot"><span></span><button id="sandbox-reset">Сбросить к стандартной БЗ</button></div>`;
    document.body.append(dialog);
    const find = sel => dialog.querySelector(sel);
    const error = find("#sandbox-error");
    const car = find("#sandbox-car");
    const formFor = kind => find("#sandbox-" + kind);
    const btn = document.getElementById("sandbox-open");
    const empty = () => ({faq: [], car: [], rates: null});
    let changes = empty();
    let storage, suggestion;
    const currency = () => {
      const japan = car.elements.country.value === "Japan";
      find("#sandbox-car b").textContent = japan ? "JPY" : "KRW";
      car.elements.price_jpy_or_krw.placeholder = japan ? "980000" : "15900000";
      car.elements.wheel.value = japan ? "правый" : "левый";
    };
    car.elements.country.onchange = currency;
    find(".icon").onclick = () => dialog.close();
    for (const button of dialog.querySelectorAll("[data-panel]")) {
      button.onclick = () => {
        for (const other of dialog.querySelectorAll("[data-panel]")) {
          other.setAttribute("aria-pressed", String(button === other));
          formFor(other.dataset.panel).hidden = button !== other;
        }
        error.textContent = "";
      };
    }

    // Re-validate saved entries against the same constraints as a fresh submission.
    function values(kind, stored) {
      const form = formFor(kind);
      const data = {};
      for (const field of form.querySelectorAll("[name]")) {
        const value = stored === undefined ? field.value : stored[field.name];
        if (typeof value !== "string" || (field.maxLength > 0 && value.length > field.maxLength)) {
          throw new Error();
        }
        field.value = value.trim();
        if (!field.checkValidity() || field.value.length < field.minLength ||
            (field.tagName === "SELECT" && !field.value)) throw new Error();
        data[field.name] = field.value;
      }
      if (kind !== "rates" && !normalize(data.title || data.model)) throw new Error();
      return data;
    }
    try {
      storage = window.localStorage;
      const saved = JSON.parse(storage.getItem(storageKey));
      if (saved) {
        changes = {
          faq: saved.faq.map(entry => values("faq", entry)),
          car: saved.car.map(entry => values("car", entry)),
          rates: saved.rates && values("rates", saved.rates)
        };
        apply(defaults, changes);
      }
    } catch {
      changes = empty();
      if (storage) error.textContent = "Не удалось загрузить личную базу. Используется стандартная.";
    }

    function save(next, sample) {
      try {
        if (next) storage?.setItem(storageKey, JSON.stringify(next));
        else storage?.removeItem(storageKey);
      } catch {
        error.textContent = "Не удалось сохранить изменения. Проверьте доступ к хранилищу браузера.";
        return;
      }
      error.textContent = "";
      changes = next || empty();
      apply(defaults, changes);
      dialog.close();
      activate();
      const field = document.getElementById("question");
      if (!field.value || field.value === suggestion) {
        suggestion = sample || "";
        field.value = suggestion;
        field.dispatchEvent(new Event("input"));
        if (sample) field.focus();
      }
    }

    for (const kind of ["faq", "car", "rates"]) {
      formFor(kind).onsubmit = event => {
        event.preventDefault();
        let data;
        try {
          data = values(kind);
        } catch {
          error.textContent = "Проверьте поля. В названии нужны буквы или цифры.";
          return;
        }
        if (kind === "rates") {
          save({...changes, rates: data}, "Сколько выйдет Honda Fit 2021?");
          return;
        }
        const key = kind === "car" ? "model" : "title";
        const rest = changes[kind].filter(item => normalize(item[key]) !== normalize(data[key]));
        save({...changes, [kind]: [data, ...rest]}, data.title || "Сколько выйдет " + data.model + "?");
      };
    }

    find("#sandbox-reset").onclick = () => save(null);
    const active = () => Boolean(changes.faq.length || changes.car.length || changes.rates);
    btn.onclick = () => {
      formFor("faq").reset();
      car.reset();
      currency();
      const rates = window.APEX_KB.rates;
      const fields = formFor("rates").elements;
      fields.commission.value = rates.commission;
      fields.eur.value = rates.eur_rub;
      fields.jpy.value = rates.markets.Japan.rub_per_unit;
      fields.krw.value = rates.markets.Korea.rub_per_unit;
      const offline = document.documentElement.hasAttribute("data-offline") ||
        new URLSearchParams(location.search).get("mode") === "demo" || location.protocol === "file:";
      find("#sandbox-note").textContent = (isLive()
        ? "Локальная песочница. Сохранение запустит демо без изменения базы на сервере."
        : "Локальная песочница. Проверьте изменения в новом диалоге.") +
        (storage ? " Правки хранятся в этом браузере." : " Правки действуют до перезагрузки.") +
        (active() && !offline ? " Для возврата к серверу сбросьте БЗ и обновите страницу." : "");
      find(".kb-foot span").textContent = "Свои FAQ · " + changes.faq.length + "   Авто · " + changes.car.length;
      dialog.showModal();
    };
    return active();
  }

  window.ApexSandbox = { init };
})();
