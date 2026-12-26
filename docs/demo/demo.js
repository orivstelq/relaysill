"use strict";
const el = id => document.getElementById(id);
const write = (parent, tag, text = "") => {
  const node = document.createElement(tag);
  node.textContent = text;
  parent.append(node);
  return node;
};
function table(parent, columns) {
  const scroll = write(parent, "div");
  scroll.className = "table-scroll";
  scroll.tabIndex = 0;
  const grid = write(scroll, "table");
  const headers = write(write(grid, "thead"), "tr");
  for (const col of columns) write(headers, "th", col);
  const body = write(grid, "tbody");
  return values => {
    const row = write(body, "tr");
    values.forEach((value, i) => {
      const cell = write(row, i ? "td" : "th", value);
      if (typeof value === "number") cell.className = "num";
    });
  };
}

function start(recording) {
  let data, selected, matches;
  function reset() {
    selected = "supplier:hazel";
    for (const id of ["feed", "replay", "type"]) el(id).selectedIndex = 0;
    el("query").value = "";
    el("simulation").textContent = "Simulation pending";
    refresh();
  }
  function refresh() {
    data = recording[el("replay").value];
    const failed = el("feed").value === "failure";
    el("health").className = failed ? "notice" : "";
    el("health").textContent = "Effective " + data.effective + " · Through receipt " + data.known +
      (failed ? " · Later HTTP poll failed. Last committed distributor cursor " + recording.failure.cursor +
      ". Verify supply before acting." : " · All three polls completed.");
    const q = el("query").value.toLowerCase();
    matches = data.alerts.filter(a => (!el("type").value || a.category === el("type").value)
      && (a.key + " " + a.title).toLowerCase().includes(q));
    if (!matches.some(a => a.key === selected)) selected = matches[0]?.key;
    el("matches").textContent = matches.length + " matches";
    el("rows").replaceChildren();
    for (const a of matches) {
      const row = write(el("rows"), "tr");
      if (a.key === selected) row.className = "chosen";
      const button = write(write(row, "th"), "button", a.title);
      button.setAttribute("aria-pressed", String(a.key === selected));
      button.onclick = () => select(a.key);
      write(row, "td", a.category);
    }
    inspect(matches.find(a => a.key === selected));
  }
  function select(key) {
    selected = key;
    if (!matches.some(a => a.key === key)) {
      el("query").value = "";
      el("type").value = "";
    }
    refresh();
    el("inspect").focus();
    if (matchMedia("(max-width: 1023px)").matches) el("inspect").scrollIntoView();
  }
  function inspect(a) {
    const panel = el("inspect");
    panel.replaceChildren();
    if (!a) return write(panel, "h2", "No matching exceptions");
    const back = write(panel, "a", "Back to exceptions");
    back.href = "#queue";
    write(panel, "h2", a.title);
    write(panel, "p", a.detail);
    const book = data.books.find(b => a.key.endsWith(":" + b.pool) ||
      b.lines.some(l => a.key === "order:" + l.order) ||
      b.lots.some(l => a.key === "supplier:" + l.supplier));
    if (a.key.startsWith("supplier:")) {
      write(panel, "p", "Possible collective exposure across disrupted receipts. Individual causality is unverified.");
      for (const id of a.affected) {
        const button = write(panel, "button", id);
        button.className = "secondary";
        button.onclick = () => select("order:" + id);
      }
    }
    write(panel, "h3", book.pool + " · Supply and demand");
    write(panel, "p", book.initial === null ? "Unknown balance · Provisional zero" :
      "Book stock " + book.initial + " · Physical count " + (book.count ?? "unknown"));
    for (const lot of book.lots) {
      write(panel, "p", lot.lot + " · " + lot.supplier + " · " + lot.units + " units · " +
        lot.arrival.slice(0, 16).replace("T", " ") + " UTC · " + lot.reason);
    }
    const add = table(panel, ["Order", "Prior", "Inbound", "Demand", "Filled", "Short", "Balance"]);
    for (const line of book.lines) {
      add([line.order, line.prior, line.inbound, line.requested, line.allocated, line.uncovered, line.projected]);
      if (a.key === "order:" + line.order) {
        write(panel, "p", line.customer + " · Due " + line.due + " · Prior backlog " + line.backlog);
      }
    }
    write(panel, "h3", "Source evidence");
    const ids = new Set([...a.evidence,book.stock_receipt,book.count_receipt,...book.lots.map(l => l.receipt),...book.lines.map(l => l.receipt)]);
    for (const id of ids) {
      const r = data.records.find(row => row.receipt === id);
      if (!r) continue;
      const details = write(panel, "details");
      write(details, "summary", "#" + id + " · " + r.entity + " · " + r.kind);
      write(details, "p", r.source + " · Position " + r.position + " · Rank " + r.rank);
      write(details, "p", "Effective " + r.effective + " · Recorded " + r.recorded);
      write(details, "h3", "Normalized fields");
      write(details, "pre", JSON.stringify(r.data, null, 2));
      write(details, "h3", "Original event");
      write(details, "pre", JSON.stringify(r.original, null, 2));
    }
    if (book.pool !== data.variants[0].baseline.pool) return;
    write(panel, "h3", "Compare hypothetical supply");
    const label = write(panel, "label", "Recorded scenario");
    const choice = write(label, "select");
    choice.id = "scenario";
    for (const {change} of data.variants) {
      write(choice, "option", change.action === "add" ? "Add " + change.units + " units at snapshot time" :
        change.action + " " + change.lot + (change.arrival ? " to " + change.arrival : ""));
    }
    const result = write(panel, "div");
    result.setAttribute("aria-live", "polite");
    choice.onchange = () => {
      const variant = data.variants[choice.selectedIndex];
      result.replaceChildren();
      const append = table(result, ["Order", "Baseline short", "What-if short", "What-if balance"]);
      variant.hypothetical.lines.forEach((l, i) =>
        append([l.order, variant.baseline.lines[i].uncovered, l.uncovered, l.projected]));
      write(result, "p", "Recorded engine output · No supplier commitment or stock change.");
    };
    choice.onchange();
  }
  el("query").oninput = refresh;
  for (const id of ["type","replay","feed"]) el(id).onchange = refresh;
  el("reset").onclick = reset;
  for (const entry of recording.history) {
    write(el("journal"), "li", entry.actor + " · " + entry.action + " · " + entry.at.slice(0,19) + " UTC — " + entry.note);
  }
  for (const [id,state] of [["approve","approved"],["return","returned"]]) {
    el(id).onclick = () => { el("simulation").textContent = "Simulated review · " + state + " in this browser only"; };
  }
  reset();
}
fetch("recording.json").then(r => {
  if (!r.ok) throw new Error();
  return r.json();
}).then(start).catch(() => {
  el("health").textContent = "The recorded demonstration could not load. Refresh to retry.";
});
