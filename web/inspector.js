/* Render only observable retrieval, tool and storage events. */
(() => {
  "use strict";
  const { money, loadLeads } = window.ApexDemo;
  const parts = [
    ["price", "Авто"], ["duty", "Пошлина"], ["freight", "Фрахт"],
    ["broker", "Брокер"], ["commission", "Комиссия"]
  ];

  function node(tag, text, cls) {
    const el = document.createElement(tag);
    if (text !== undefined) el.textContent = text;
    if (cls) el.className = cls;
    return el;
  }

  function panel(id, count, fallback) {
    const section = document.getElementById(id);
    section.querySelector(".count").textContent = count || "";
    const detail = section.querySelector(".detail");
    detail.replaceChildren();
    if (!count) detail.textContent = fallback;
    return detail;
  }

  function showSources(sources) {
    const detail = panel("sources", sources.length, "Здесь появятся фрагменты базы, подходящие к вашему вопросу.");
    for (const doc of sources) {
      const item = node("article");
      const heading = node("div", undefined, "source-title");
      heading.append(node("b", doc.title));
      if (Number.isFinite(doc.score)) {
        const score = node("span", Math.round(doc.score) + "%", "score");
        score.title = "Релевантность по совпадениям в базе";
        heading.append(score);
      }
      item.append(heading, node("p", doc.text));
      if (doc.matched_terms?.length) {
        const tags = node("div", undefined, "matched-terms");
        tags.append(...doc.matched_terms.map(term => node("span", term)));
        item.append(tags);
      }
      detail.append(item);
    }
  }

  async function copyEstimate(button, content) {
    let copied = false;
    try {
      await navigator.clipboard.writeText(content);
      copied = true;
    } catch {
      const manual = node("textarea", undefined, "copy-manual");
      manual.value = content;
      manual.readOnly = true;
      manual.setAttribute("aria-label", "Выделенная смета для копирования");
      button.after(manual);
      manual.select();
      try { copied = document.execCommand("copy"); } catch { /* Leave selectable text. */ }
      if (copied) manual.remove();
      else manual.onblur = () => manual.remove();
    }
    button.textContent = copied ? "Скопировано ✓" : "Скопируйте выделенный текст";
    setTimeout(() => { button.textContent = "Скопировать расчёт"; }, 2300);
  }

  function breakdown(item, args, result) {
    const bar = node("div", undefined, "cost-bar");
    bar.setAttribute("aria-hidden", "true");
    const rows = node("div", undefined, "cost-rows");
    const market = args.country === "Japan" ? "Япония · JPY" : "Корея · KRW";
    const lines = ["APEX AUTO AI · Владивосток", market + " " + args.price_jpy_or_krw.toLocaleString("ru-RU") +
      " · " + args.year + " · " + args.engine_cc + " см³"];
    for (const [key, title] of parts) {
      const share = (100 * result[key] / result.total).toLocaleString("ru-RU", {maximumFractionDigits: 1}) + "%";
      const segment = node("span", undefined, "part-" + key);
      segment.style.flexGrow = String(result[key]);
      bar.append(segment);
      const row = node("div", undefined, "part-" + key);
      row.append(node("span", title), node("span", share), node("span", money(result[key])));
      rows.append(row);
      lines.push(title + " — " + money(result[key]) + " (" + share + ")");
    }
    const total = "Итого ≈ " + money(result.total);
    lines.push(total, "Демо-оценка без утильсбора, сертификации и хранения.");
    const actions = node("div", undefined, "cost-actions");
    const copy = node("button", "Скопировать расчёт", "copy-estimate");
    copy.onclick = () => copyEstimate(copy, lines.join("\n"));
    actions.append(node("strong", total), copy);
    item.append(bar, rows, actions);
  }

  function delivery(status) {
    return { local:"Только в браузере", sent:"Отправлена менеджеру", disabled:"Сохранена в SQLite",
      unconfirmed:"Доставка не подтверждена", pending:"Ожидает отправки" }[status] || "Статус неизвестен";
  }

  function masked(phone) {
    return "+7 ••• ••• " + phone.slice(-4);
  }

  function showTools(tools) {
    const detail = panel("tools", tools.length, "При расчёте или сохранении заявки здесь будут параметры и результат вызова.");
    for (const tool of tools) {
      const item = node("article");
      const args = { ...tool.arguments };
      if (args.phone) args.phone = masked(args.phone);
      item.append(node("b", tool.name), node("code", Object.entries(args)
        .map(([k, v]) => k + ": " + JSON.stringify(v)).join(", ")));
      if (tool.name === "calculate_car_cost") breakdown(item, args, tool.result);
      else item.append(node("p", "Заявка №" + tool.result.id + " · " + delivery(tool.result.delivery)));
      detail.append(item);
    }
  }

  function csvField(value) {
    // A user-entered spreadsheet cell must never become a formula.
    const raw = String(value);
    const safe = /^[\s\u0000-\u001f]*[=+@-]/.test(raw) ? "'" + raw : raw;
    return '"' + safe.replaceAll('"', '""') + '"';
  }

  function exportLeads(records, format) {
    const columns = ["id", "created_at", "name", "phone", "car_request", "budget"];
    const csv = format === "csv";
    const body = csv
      ? "\uFEFF" + [columns.join(","), ...records.map(row => columns.map(k => csvField(row[k])).join(","))].join("\r\n")
      : JSON.stringify(records, null, 2);
    const blob = new Blob([body], {type: csv ? "text/csv;charset=utf-8" : "application/json"});
    const link = node("a");
    link.href = URL.createObjectURL(blob);
    link.download = "apex-leads." + format;
    document.body.append(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(link.href), 5000);
  }

  function showLead(latest) {
    const records = loadLeads();
    const server = latest && latest.result.delivery !== "local" ? latest : null;
    const detail = panel("lead", records.length + Number(!!server), "Оставьте заявку, чтобы увидеть здесь её карточку.");
    if (records.length) {
      const actions = node("div", undefined, "export-actions");
      actions.append(node("span", "Локальные заявки · " + records.length));
      for (const ext of ["json", "csv"]) {
        const button = node("button", ext.toUpperCase());
        button.title = "Экспортировать все локальные заявки с полными номерами";
        button.dataset.export = ext;
        button.onclick = () => exportLeads(records, ext);
        actions.append(button);
      }
      detail.append(actions, node("p", "В экспорт попадут полные номера телефонов.", "privacy-note"));
    }
    function card(lead, status) {
      const item = node("article");
      item.append(node("b", lead.name + " · " + masked(lead.phone)),
        node("p", lead.car_request + "\nБюджет: " + money(lead.budget)),
        node("p", status, "lead-meta"));
      detail.append(item);
    }
    if (server) card(server.arguments, "№" + server.result.id + " · " + delivery(server.result.delivery));
    for (const lead of records.slice().reverse()) {
      const date = new Date(lead.created_at).toLocaleString("ru-RU", { dateStyle:"short", timeStyle:"short" });
      card(lead, "№" + lead.id + " · " + date + " · Только в браузере");
    }
  }

  window.ApexInspector = { showSources, showTools, showLead };
})();
