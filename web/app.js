(() => {
  "use strict";
  const $ = sel => document.querySelector(sel);
  const $$ = sel => [...document.querySelectorAll(sel)];
  const demo = window.ApexDemo;
  const { showTools, showSources, showLead } = window.ApexInspector;
  const params = new URLSearchParams(location.search);
  const mobile = matchMedia("(max-width: 900px)");
  const still = matchMedia("(prefers-reduced-motion: reduce)");
  if (params.get("embed") === "1") {
    document.body.classList.add("embedded");
    $("#xray .panel-head").append($("#sandbox-open"));
    $("#chat .panel-head").insertBefore($("#mode"), $("#reset"));
  }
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

  let offline = window.ApexSandbox.init({
    isLive: () => live,
    activate: () => {
      offline = true;
      setMode(false);
      reset();
      showTab("chat");
    }
  }) || params.get("mode") === "demo" || document.documentElement.hasAttribute("data-offline");

  async function detect() {
    setMode(false);
    if (offline || !/^https?:$/.test(location.protocol)) return;
    try {
      const response = await fetch(new URL("api/health", location.href), { cache: "no-store", signal: AbortSignal.timeout(3000) });
      if (response.ok && response.headers.get("content-type")?.includes("application/json")) {
        const data = await response.json();
        if (!offline && data.mode === "live") {
          setMode(true, data.manager);
          $("#cost").textContent = "—";
        }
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
        showTools(currentTools);
      }
      showLead(latestLead);
      $("#erase-result").textContent = "Локальные заявки удалены.";
    } catch { $("#erase-result").textContent = "Хранилище недоступно."; }
  };

  window.addEventListener("storage", () => showLead(latestLead));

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

  const sections = $$(".steps > details");
  function expand(id) {
    for (const section of sections) section.open = section.id === id;
    $(".inspector").classList.toggle("expanded", Boolean(id));
    if (!id) $(".inspector").scrollTop = 0;
  }
  for (const section of sections) {
    section.addEventListener("toggle", () => {
      if (section.open) {
        expand(section.id);
        reveal(section);
      } else if (!sections.some(s => s.open)) {
        expand("");
      }
    });
  }

  function reveal(section) {
    const area = $(".inspector");
    const outer = area.getBoundingClientRect();
    const inner = section.getBoundingClientRect();
    if (inner.top < outer.top || inner.bottom > outer.bottom) {
      // Scroll just enough to expose the estimate, retaining the sources header when possible.
      area.scrollTop += Math.min(inner.top - outer.top - 8, inner.bottom - outer.bottom + 6);
    }
  }

  function onEvent(event) {
    if (event.type === "sources") {
      showSources(event.sources);
      $("#status").textContent = event.sources.length ? "Проверяю источники…" : "Обрабатываю вопрос…";
    }
    if (event.type === "tool") {
      currentTools.push(event.tool);
      showTools(currentTools);
      if (event.tool.name === "create_lead") {
        latestLead = event.tool;
        showLead(latestLead);
        expand("lead");
      } else {
        $("#status").textContent = "Проверяю расчёт…";
        expand("tools");
      }
    }
  }

  function appendDraft(bubble, chunk) {
    if (!bubble.classList.contains("streaming")) {
      bubble.replaceChildren();
      bubble.classList.remove("pending");
      bubble.classList.add("streaming");
    }
    const follow = thread.scrollHeight - thread.scrollTop - thread.clientHeight < 44;
    bubble.append(chunk);
    if (follow) thread.scrollTop = thread.scrollHeight;
  }

  async function animateDemo(bubble, answer) {
    if (still.matches || document.hidden) return;
    const words = answer.match(/\S+\s*/gu) || [];
    const size = Math.max(1, Math.ceil(words.length / 19));
    for (let i = 0; i < words.length; i += size) {
      appendDraft(bubble, words.slice(i, i + size).join(""));
      if (document.hidden || i + size >= words.length) break;
      await new Promise(resolve => setTimeout(resolve, 23));
    }
  }

  async function remote(payload, bubble) {
    const res = await fetch(new URL("api/chat", location.href), {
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
        if (event.type === "delta") {
          appendDraft(bubble, event.text);
          bubble.classList.add("provisional");
        } else {
          onEvent(event);
        }
      }
    }
    throw new Error("Incomplete response");
  }

  function clearTrace() {
    currentTools = [];
    expand("");
    showSources([]);
    showTools(currentTools);
    showLead(latestLead);
    $("#duration").textContent = "—";
    $("#cost").textContent = live ? "—" : "0 ₽";
    $("#cost").removeAttribute("title");
  }

  function setBusy(state) {
    busy = state;
    workspace.classList.toggle("busy", busy);
    for (const b of $$(".quick button, .send, #reset, #erase, #sandbox-open")) b.disabled = busy;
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
          result = await remote({ message:text, new_session:newSession, ...(lead ? {lead, consent:true} : {}) }, bubble);
          newSession = false;
        } catch (error) {
          if (lead || error.message === "HTTP 429") throw error;
          setMode(false);
          bubble.classList.remove("streaming", "provisional");
          bubble.textContent = "Перехожу в демо-режим…";
          clearTrace();
          fallback = true;
        }
      }
      if (!result) result = await demo.chat(text, history, lead, onEvent);
      history.push({ role:"user", text, car:result.car, example:result.example },
        { role:"assistant", text:result.answer });
      history.splice(0, Math.max(0, history.length - 10));
      const answer = (fallback ? "Сервер недоступен. Отвечаю в демо-режиме.\n\n" : "") + result.answer;
      if (result.mode === "demo") await animateDemo(bubble, answer);
      // The final response may replace provisional text after the server's checks.
      bubble.textContent = answer;
      showSources(result.sources);
      currentTools = result.tools;
      showTools(currentTools);
      const saved = currentTools.find(t => t.name === "create_lead");
      if (saved) latestLead = saved;
      showLead(latestLead);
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
      bubble.classList.remove("pending", "provisional", "streaming");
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
    const requests = history.filter(m => m.role === "user" && !demo.isLead(m.text)).reverse();
    const last = requests.find(m => demo.budgetFor(m.text) || demo.retrieve(m.text).some(doc => doc.car));
    const budget = requests.map(m => demo.budgetFor(m.text)).find(Boolean);
    if (last) {
      let request = last.text;
      const prior = requests[requests.indexOf(last) + 1];
      if (/^(левый|правый) руль/i.test(request) && prior) {
        request = prior.text + ", " + request;
      }
      form.elements.car_request.value = request.slice(0, 300);
      form.elements.budget.value = budget || "";
    }
    $("#lead-dialog").showModal();
  }

  $("#lead-dialog .close").onclick = () => $("#lead-dialog").close();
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
  let visible = false, frame = 0, lastDraw = 0, gradient;
  const modalOpen = () => document.body.classList.contains("modal-open");
  function draw(now) {
    frame = 0;
    if (!visible || document.hidden || modalOpen()) return;
    if (!still.matches) frame = requestAnimationFrame(draw);
    if (now - lastDraw < 45 && !still.matches) return;
    lastDraw = now;
    const w = canvas.clientWidth, h = canvas.clientHeight;
    if (!w || !h) return;
    const dpi = Math.min(2, window.devicePixelRatio || 1);
    if (!gradient || canvas.width !== Math.round(w * dpi) || canvas.height !== Math.round(h * dpi)) {
      canvas.width = Math.round(w * dpi);
      canvas.height = Math.round(h * dpi);
      ctx.setTransform(dpi, 0, 0, dpi, 0, 0);
      gradient = ctx.createLinearGradient(0, 0, w, 0);
      for (const [pos, color] of [[0,"#8645ff00"],[.21,"#a050ff"],[.42,"#9f70ff"],[.56,"#4997ff"],[.77,"#1ce9ff"],[1,"#28ddff00"]]) gradient.addColorStop(pos, color);
    }
    ctx.clearRect(0, 0, w, h);
    const t = now * (busy ? .003 : .00055);
    ctx.strokeStyle = ctx.fillStyle = gradient;
    ctx.globalCompositeOperation = "lighter";
    const curves = mobile.matches ? 18 : 44;
    const step = mobile.matches ? 4 : 2;
    for (let i = 0; i < curves; i++) {
      const f = i / (curves - 1);
      ctx.globalAlpha = .15 + .35 * Math.pow(Math.sin(f * 4.7), 8);
      ctx.lineWidth = i % 11 ? .65 : 1.2;
      ctx.beginPath();
      for (let x = 0; x <= w; x += step) {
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
    if (visible && !document.hidden && !modalOpen()) frame = requestAnimationFrame(draw);
  }
  const dialogObserver = new MutationObserver(() => {
    document.body.classList.toggle("modal-open", Boolean($("dialog[open]")));
    resume();
  });
  for (const dialog of $$("dialog")) dialogObserver.observe(dialog, { attributes:true, attributeFilter:["open"] });
  new IntersectionObserver(([entry]) => { visible = entry.isIntersecting; resume(); }).observe(canvas);
  new ResizeObserver(resume).observe(canvas);
  document.addEventListener("visibilitychange", resume);
  still.addEventListener("change", resume);
})();
