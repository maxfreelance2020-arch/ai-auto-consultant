(() => {
  "use strict";
  const $ = sel => document.querySelector(sel);
  const $$ = sel => [...document.querySelectorAll(sel)];
  const demo = window.ApexDemo;
  const thread = $("#thread");
  const field = $("#question");
  const form = $("#application");
  const workspace = $(".workspace");
  const history = [];
  let live = false, manager = false, busy = false, newSession = true;
  let latestLead = null;
  let currentTools = [];

  function element(tag, text, cls) {
    const node = document.createElement(tag);
    if (text !== undefined) node.textContent = text;
    if (cls) node.className = cls;
    return node;
  }

  function setMode(connected, hasManager = false) {
    live = connected;
    manager = hasManager;
    $("#mode span").textContent = live ? "Онлайн · ИИ" : "Демо-режим";
    $("#mode-info").textContent = live
      ? "Подключён сервер с языковой моделью. Вопросы и последние 10 сообщений обрабатываются внешним ИИ. Заявки сохраняются в SQLite. " +
        (manager ? "Подключены уведомления менеджеру через Telegram." : "Уведомления менеджеру не настроены.")
      : "Локальный симулятор ищет ответы в базе, считает стоимость по формуле и сохраняет заявки в этом браузере. Запросы к ИИ не отправляются, токены не расходуются.";
    $("#disclaimer").textContent = live
      ? "Сообщения обрабатывает внешний ИИ. Не вводите личные данные. Расчёты приблизительные."
      : "Демонстрационный проект. Расчёты приблизительные и не являются публичной офертой.";
  }

  async function detect() {
    setMode(false);
    if (document.documentElement.hasAttribute("data-offline") || !/^https?:$/.test(location.protocol)) return;
    try {
      const response = await fetch("/api/health", { cache: "no-store", signal: AbortSignal.timeout(3000) });
      if (response.ok && response.headers.get("content-type")?.includes("application/json")) {
        const data = await response.json();
        if (data.mode === "live") setMode(true, data.manager);
      }
    } catch { /* Static hosts may have no API. */ }
  }

  const ready = detect();
  $("#mode").onclick = () => $("#about").showModal();
  $("#erase").onclick = () => {
    try {
      demo.erase();
      if (latestLead?.result.delivery === "local") {
        latestLead = null;
        currentTools = currentTools.filter(t => t.name !== "create_lead");
        showTools();
        showLead();
      }
      $("#erase-result").textContent = "Локальные заявки удалены.";
    } catch { $("#erase-result").textContent = "Хранилище недоступно."; }
  };

  function showTab(view) {
    workspace.dataset.view = view;
    for (const button of $$(".tabs button")) {
      button.setAttribute("aria-pressed", String(button.getAttribute("aria-controls") === view));
    }
    if (view === "xray") {
      $(".tabs button:last-child").classList.remove("notice");
      const section = $("details[open]");
      if (section) reveal(section);
    }
    else thread.scrollTop = thread.scrollHeight;
  }
  $$(".tabs button").forEach(button => button.onclick = () => showTab(button.getAttribute("aria-controls")));

  function message(text, mine = false) {
    const row = element("div", undefined, "message" + (mine ? " mine" : ""));
    const content = element("div", undefined, "content");
    const time = element("time", new Date().toLocaleTimeString("ru-RU", { hour:"2-digit", minute:"2-digit" }));
    if (!mine) {
      const avatar = element("div", undefined, "avatar");
      const logo = new Image();
      logo.alt = "";
      logo.src = "assets/apex.svg";
      avatar.append(logo);
      row.append(avatar);
      const author = element("div", "APEX AI", "author");
      author.append(time);
      content.append(author);
    }
    const bubble = element("div", text, "bubble");
    content.append(bubble);
    if (mine) content.append(time);
    row.append(content);
    thread.append(row);
    while (thread.childElementCount > 60) thread.firstElementChild.remove();
    thread.scrollTop = thread.scrollHeight;
    return bubble;
  }

  function panel(id, count, fallback) {
    const section = $("#" + id);
    section.querySelector(".count").textContent = count || "";
    const detail = section.querySelector(".detail");
    detail.replaceChildren();
    if (!count) detail.textContent = fallback;
    return detail;
  }

  function showSources(sources) {
    const detail = panel("sources", sources.length, "Здесь появятся фрагменты базы, подходящие к вашему вопросу.");
    for (const doc of sources) {
      const item = element("article");
      item.append(element("b", doc.title), element("p", doc.text));
      detail.append(item);
    }
  }

  function showTools() {
    const detail = panel("tools", currentTools.length, "При расчёте или сохранении заявки здесь будут параметры и результат вызова.");
    for (const tool of currentTools) {
      const item = element("article");
      const args = { ...tool.arguments };
      if (args.phone) args.phone = "+7 ••• ••• " + args.phone.slice(-4);
      item.append(element("b", tool.name), element("code", Object.entries(args).map(([k,v]) => k + ": " + JSON.stringify(v)).join("\n")));
      item.append(element("p", tool.name === "calculate_car_cost"
        ? "Итого ≈ " + demo.money(tool.result.total)
        : "Заявка №" + tool.result.id + " · " + delivery(tool.result.delivery)));
      detail.append(item);
    }
  }

  function delivery(status) {
    return { local:"Только в браузере", sent:"Отправлена менеджеру", disabled:"Сохранена в SQLite",
      unconfirmed:"Доставка не подтверждена", pending:"Ожидает отправки" }[status] || "Статус неизвестен";
  }

  function showLead() {
    const detail = panel("lead", latestLead ? "✓" : "", "Оставьте заявку, чтобы увидеть здесь её карточку.");
    if (!latestLead) return;
    const { arguments: lead, result } = latestLead;
    const item = element("article");
    item.append(element("b", "№" + result.id + " · " + delivery(result.delivery)),
      element("p", lead.name + " · +7 ••• ••• " + lead.phone.slice(-4) + "\n" +
        lead.car_request + "\nБюджет: " + demo.money(lead.budget)));
    detail.append(item);
  }

  function expand(id) {
    for (const section of $$("details")) section.open = section.id === id;
    if (!id) $(".inspector").scrollTop = 0;
  }
  $$("details").forEach(section => {
    section.addEventListener("toggle", () => {
      if (!section.open) return;
      for (const other of $$("details")) if (other !== section) other.open = false;
      reveal(section);
    });
  });
  function reveal(section) {
      const area = $(".inspector");
      if (area.scrollHeight > area.clientHeight && section.getBoundingClientRect().bottom > area.getBoundingClientRect().bottom) {
        area.scrollTop += section.getBoundingClientRect().top - area.getBoundingClientRect().top - 8;
      }
  }

  function onEvent(event) {
    if (event.type === "sources") {
      showSources(event.sources);
      $("#status").textContent = event.sources.length ? "Проверяю источники…" : "Обрабатываю вопрос…";
    }
    if (event.type === "tool") {
      currentTools.push(event.tool);
      showTools();
      if (event.tool.name === "create_lead") {
        latestLead = event.tool;
        showLead();
        expand("lead");
      } else {
        $("#status").textContent = "Проверяю расчёт…";
        expand("tools");
      }
    }
  }

  async function remote(payload) {
    const res = await fetch("/api/chat", {
      method: "POST",
      headers: { "Content-Type":"application/json", "Accept":"application/x-ndjson" },
      body: JSON.stringify(payload),
      signal: AbortSignal.timeout(70000)
    });
    if (!res.ok) throw new Error("HTTP " + res.status);
    if (!res.headers.get("Content-Type")?.includes("application/x-ndjson")) return res.json();
    const reader = res.body.getReader(), decoder = new TextDecoder();
    let buffer = "";
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, {stream:true});
      const lines = buffer.split("\n");
      buffer = lines.pop();
      for (const line of lines) {
        const event = JSON.parse(line);
        if (event.type === "done") return event;
        if (event.type === "error") throw new Error("provider");
        onEvent(event);
      }
    }
    throw new Error("Incomplete response");
  }

  function clearTrace() {
    currentTools = [];
    expand("");
    showSources([]);
    showTools();
    showLead();
    $("#duration").textContent = "—";
    $("#cost").textContent = live ? "—" : "0 ₽";
    $("#cost").removeAttribute("title");
  }

  function setBusy(state) {
    busy = state;
    workspace.classList.toggle("busy", busy);
    for (const b of $$(".quick button, .send, #reset, #erase")) b.disabled = busy;
    thread.setAttribute("aria-busy", String(busy));
  }

  function renderMetrics(result) {
    $("#duration").textContent = result.elapsed_ms < 1000 ? result.elapsed_ms + " мс"
      : (result.elapsed_ms / 1000).toFixed(2).replace(".", ",") + " с";
    $("#cost").textContent = result.cost_rub == null ? "н/д" : result.cost_rub === 0 ? "0 ₽"
      : result.cost_rub < 0.001 ? "< 0,001 ₽" : "≈ " + result.cost_rub.toLocaleString("ru-RU", { maximumFractionDigits: 3 }) + " ₽";
    $("#cost").title = result.mode === "demo" ? "Без запросов к ИИ" :
      (result.usage ? "Токены: " + result.usage.input + " входящих, " + result.usage.output + " исходящих. " : "") +
      (result.cost_rub == null ? "Нет тарифа или данных о токенах." : "Оценка по тарифам из настроек.");
  }

  function quick(expanded) {
    $(".quick-label").setAttribute("aria-expanded", String(expanded));
    $(".quick").hidden = !expanded;
    thread.scrollTop = thread.scrollHeight;
  }
  $(".quick-label").onclick = () => quick($(".quick").hidden);

  async function send(text, lead = null) {
    text = text.trim();
    if (busy || !text) return;
    setBusy(true);
    await ready;
    quick(false);
    clearTrace();
    $("#status").textContent = "Ищу в базе знаний…";
    message(text, true);
    const bubble = message("Готовлю ответ…");
    bubble.classList.add("pending");
    let fallback = false;
    try {
      let result;
      if (live) {
        try {
          result = await remote({ message:text, new_session:newSession, ...(lead ? {lead, consent:true} : {}) });
          newSession = false;
        } catch (error) {
          if (lead || error.message === "HTTP 429") throw error;
          setMode(false);
          clearTrace();
          fallback = true;
        }
      }
      if (!result) result = await demo.chat(text, history, lead, onEvent);
      history.push({ role:"user", text, car:result.car, example:result.example },
        { role:"assistant", text:result.answer });
      history.splice(0, Math.max(0, history.length - 10));
      bubble.textContent = (fallback ? "Сервер недоступен. Отвечаю в демо-режиме.\n\n" : "") + result.answer;
      showSources(result.sources);
      currentTools = result.tools;
      showTools();
      const saved = currentTools.find(t => t.name === "create_lead");
      if (saved) latestLead = saved;
      showLead();
      renderMetrics(result);
      $("#status").textContent = lead && !saved ? "Заявка не сохранена" : "Ответ готов";
      expand(saved ? "lead" : currentTools.length ? "tools" : result.sources.length ? "sources" : "");
      if (workspace.dataset.view === "chat") $(".tabs button:last-child").classList.add("notice");
    } catch (error) {
      bubble.textContent = error.message === "HTTP 429" ? "Слишком много запросов. Повторите через минуту."
        : lead ? "Сервер не подтвердил отправку заявки. Автоматически повторять её не буду."
        : "Не удалось выполнить запрос. Попробуйте ещё раз.";
      $("#status").textContent = "Запрос не завершён";
    } finally {
      bubble.classList.remove("pending");
      setBusy(false);
      if (bubble.offsetHeight > thread.clientHeight - 50) {
        thread.scrollTop += bubble.getBoundingClientRect().top - thread.getBoundingClientRect().top - 40;
      } else thread.scrollTop = thread.scrollHeight;
    }
  }

  async function openLead() {
    await ready;
    form.reset();
    $(".form-error").textContent = "";
    $("#lead-hint").textContent = live ? "Демо-проект. Используйте тестовые данные."
      : "Демо-режим. Заявка останется только в этом браузере, менеджер её не получит.";
    $(".consent span").textContent = live
      ? "Согласен на передачу данных провайдеру ИИ, запись в базу" + (manager ? " и отправку менеджеру через Telegram." : ". Уведомления менеджеру отключены.")
      : "Согласен сохранить тестовые данные в этом браузере.";
    $("#application .primary").textContent = live ? "Подтвердить заявку" : "Сохранить в браузере";
    const last = history.slice().reverse().find(m => m.role === "user" && !demo.isLead(m.text)
      && (demo.budgetFor(m.text) || demo.retrieve(m.text).some(doc => doc.car)));
    if (last) {
      form.elements.car_request.value = last.text.slice(0, 300);
      form.elements.budget.value = demo.budgetFor(last.text) || "";
    }
    $("#lead-dialog").showModal();
  }

  $(".close").onclick = () => $("#lead-dialog").close();
  form.onsubmit = event => {
    event.preventDefault();
    const data = new FormData(form);
    const phone = data.get("phone").replace(/[ ()-]/g, "");
    const name = data.get("name").trim(), request = data.get("car_request").trim();
    const amount = data.get("budget").replace(/\s/g, "");
    let error = "";
    if (!/^[a-zа-яё][a-zа-яё '.-]{1,59}$/i.test(name)) error = "Проверьте имя.";
    else if (!/^(?:\+?7|8)?\d{10}$/.test(phone)) error = "Введите российский номер с кодом +7 или 8.";
    else if (request.length < 2) error = "Опишите, какой автомобиль вы ищете.";
    else if (!/^\d+$/.test(amount) || +amount < 1 || +amount > 1e9) error = "Укажите бюджет в рублях до 1 млрд.";
    if (error) { $(".form-error").textContent = error; return; }
    $("#lead-dialog").close();
    form.reset();
    send("Оставить заявку", {name, phone:"+7" + phone.slice(-10), car_request:request, budget:+amount});
  };

  function ask(text) {
    if (busy || !text.trim()) return;
    if (demo.isLead(text)) openLead();
    else send(text);
  }
  $$(".quick button").forEach(b => b.onclick = () => ask(b.textContent));
  $("#composer").onsubmit = event => {
    event.preventDefault();
    if (busy || !field.value.trim()) return;
    ask(field.value);
    field.value = "";
    field.style.height = "";
  };
  field.oninput = () => {
    field.style.height = "auto";
    field.style.height = field.scrollHeight + "px";
  };
  field.onkeydown = event => {
    if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
      event.preventDefault();
      $("#composer").requestSubmit();
    }
  };

  function reset() {
    history.length = 0;
    newSession = true;
    latestLead = null;
    clearTrace();
    quick(true);
    thread.replaceChildren();
    $(".tabs button:last-child").classList.remove("notice");
    $("#status").textContent = "Ожидаю ваш запрос";
    const greeting = message("");
    greeting.append("Привет! Я AI-консультант ", element("strong", "APEX AUTO"), " 👋\n\n",
      "Помогу подобрать авто, рассчитать стоимость под ключ и разобраться в условиях привоза.");
  }
  $("#reset").onclick = reset;
  reset();

  // A local signal visualization. Movement reflects the request state, not model reasoning.
  const canvas = $("#wave"), ctx = canvas.getContext("2d");
  const still = matchMedia("(prefers-reduced-motion: reduce)");
  let visible = false, frame = 0, lastDraw = 0;
  function draw(now) {
    frame = 0;
    if (!visible || document.hidden) return;
    if (!still.matches) frame = requestAnimationFrame(draw);
    if (now - lastDraw < 45 && !still.matches) return;
    lastDraw = now;
    const w = canvas.clientWidth, h = canvas.clientHeight;
    if (!w || !h) return;
    const dpi = Math.min(2, window.devicePixelRatio || 1);
    if (canvas.width !== Math.round(w * dpi) || canvas.height !== Math.round(h * dpi)) {
      canvas.width = Math.round(w * dpi);
      canvas.height = Math.round(h * dpi);
    }
    ctx.setTransform(dpi, 0, 0, dpi, 0, 0);
    ctx.clearRect(0, 0, w, h);
    const t = now * (busy ? .003 : .00055);
    const gradient = ctx.createLinearGradient(0, 0, w, 0);
    for (const [pos, color] of [[0,"#8645ff00"],[.21,"#a050ff"],[.42,"#9f70ff"],[.56,"#4997ff"],[.77,"#1ce9ff"],[1,"#28ddff00"]]) gradient.addColorStop(pos, color);
    ctx.strokeStyle = ctx.fillStyle = gradient;
    ctx.globalCompositeOperation = "lighter";
    for (let i = 0; i < 44; i++) {
      const f = i / 43;
      ctx.globalAlpha = .15 + .35 * Math.pow(Math.sin(f * 4.7), 8);
      ctx.lineWidth = i % 11 ? .65 : 1.2;
      ctx.beginPath();
      for (let x = 0; x <= w; x += 2) {
        const u = x / w;
        const envelope = Math.pow(Math.sin(Math.PI * u), 1.25);
        const phase = 13 * u + Math.sin(t) * .8;
        const y = h * (.52 + envelope * (busy ? .45 : .36) *
          (Math.sin(phase - 3.8 * f + .6) * Math.cos(3.6 * u + f * 2 + .45 * Math.sin(t)) +
          .38 * Math.sin(19 * u + f * 2.8 + .6 * Math.cos(t))));
        ctx.lineTo(x, y);
      }
      ctx.stroke();
    }
    for (let i = 1; i < 125; i++) {
      const u = ((i * .618) + t * .009) % 1;
      ctx.globalAlpha = .45 + .32 * Math.sin(i + t);
      ctx.fillRect(u * w, (.5 + .43 * Math.sin(137 * i + t * .4) * Math.sin(i)) * h, 1.35, 1.35);
    }
    ctx.globalAlpha = 1;
    ctx.globalCompositeOperation = "source-over";
  }
  function resume() {
    cancelAnimationFrame(frame);
    frame = requestAnimationFrame(draw);
  }
  new IntersectionObserver(([entry]) => { visible = entry.isIntersecting; resume(); }).observe(canvas);
  new ResizeObserver(resume).observe(canvas);
  document.addEventListener("visibilitychange", resume);
  still.addEventListener("change", resume);
})();
