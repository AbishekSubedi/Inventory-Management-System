const one = (selector, parent = document) => parent.querySelector(selector);
const all = (selector, parent = document) => [...parent.querySelectorAll(selector)];
const message = one("#message");
if (message && sessionStorage.gaiaNotice) {
  message.textContent = sessionStorage.gaiaNotice;
  sessionStorage.removeItem("gaiaNotice");
}
async function save(url, method, payload, notice, button) {
  const message = button.closest("#editor") ? one("#editor-message") : one("#message");
  button.disabled = true;
  message.textContent = "Saving…";
  try {
    const response = await fetch(url, {method, headers: {"Content-Type":"application/json", "X-CSRF-Token":document.querySelector('meta[name="csrf-token"]').content}, body: JSON.stringify(payload)});
    const result = await response.json();
    if (!response.ok) throw new Error(Array.isArray(result.detail)
      ? result.detail.map(e => e.loc.slice(1).join(" / ") + ": " + e.msg).join(". ")
      : result.detail || "Save failed.");
    sessionStorage.gaiaNotice = notice;
    location.reload();
  } catch (error) {
    message.textContent = error.message;
    message.scrollIntoView({block:"nearest"});
    button.disabled = false;
  }
}
const editor = one("#editor");
if (editor) {
  const path = "/api/" + editor.dataset.path;
  const title = one("#editor-title");
  const original = title.textContent;
  editor.onreset = () => {delete editor.dataset.key; title.textContent = original;};
  const dialog = one("#edit-record");
  dialog.onclose = () => {
    editor.reset();
    one("#editor-message").textContent = "";
  };
  editor.onsubmit = event => {
    event.preventDefault();
    const key = editor.dataset.key;
    const values = Object.fromEntries(Array.from(editor.elements).filter(e=>e.name).map(e=>[e.name,e.value]));
    if (values.par_level === "") values.par_level = null;
    save(key ? path+"/"+key : path, key ? "PUT":"POST", values, "Record saved.", event.submitter);
  };
  for (const tr of all("tr[data-row]")) {
    const row = JSON.parse(tr.dataset.row);
    const edit = one(".edit",tr), archive = one(".archive",tr);
    const restore = one(".reactivate",tr);
    if (restore) restore.onclick = () => {
      if (confirm("Reactivate " + tr.cells[0].dataset.value + "?"))
        save(path+"/"+tr.dataset.key+"/reactivate","POST",{},"Record reactivated.",restore);
    };
    if (!edit) continue;
    edit.onclick = () => {
      editor.dataset.key = tr.dataset.key;
      title.textContent = original.replace("Add","Edit");
      for (const el of editor.elements) if (el.name) el.value = row[el.name];
      dialog.showModal();
      editor.elements[0].focus();
    };
    archive.onclick = () => {
      if (confirm("Archive " + tr.cells[0].dataset.value + "? Historical records will be kept."))
        save(path+"/"+tr.dataset.key+"/archive","POST",{},"Record archived.",archive);
    };
  }
}
if (one("#records")) {
  const records = all("tr[data-row]");
  const toggle = one("#filter-toggle"), panel = one("#catalog-filters");
  toggle.onclick = () => {
    panel.hidden = !panel.hidden;
    toggle.setAttribute("aria-expanded", String(!panel.hidden));
  };
  function filter() {
    const count = all("[data-filter]").filter(el => el.value !== (el.dataset.filter === "active" ? "TRUE" : "")).length;
    one("span",toggle).textContent = count ? "Filters (" + count + ")" : "Filters";
    for (const tr of records) {
      const row = JSON.parse(tr.dataset.row);
      tr.hidden = !tr.cells[0].dataset.value.toLowerCase().includes(one("#search").value.trim().toLowerCase())
        || all("[data-filter]").some(el=>el.value && row[el.dataset.filter] !== el.value);
    }
    one("#empty").hidden = records.some(tr=>!tr.hidden);
  }
  one("#search").oninput = filter;
  all("[data-filter]").forEach(el=>el.onchange = filter);
  filter();
  const order = one("#catalog-sort");
  const headers = all("#records .sort");
  function sortRecords() {
    const choice = Number(order.value);
    const column = Math.abs(choice) - 1;
    const sorted = [...records];
    if (choice) sorted.sort((a,b) => {
      const x = a.cells[column].dataset.value, y = b.cells[column].dataset.value;
      return Math.sign(choice) * (Number.isFinite(+x) && Number.isFinite(+y)
        ? +x - +y : x.localeCompare(y, undefined, {numeric:true}));
    });
    headers.forEach((btn,i) => btn.parentElement.setAttribute("aria-sort",
      i !== column ? "none" : choice > 0 ? "ascending" : "descending"));
    one("#records tbody").append(...sorted);
  }
  order.onchange = sortRecords;
  headers.forEach((btn,i) => {
    btn.onclick = () => {
      order.value = String(Number(order.value) === i+1 ? -(i+1) : i+1);
      sortRecords();
    };
  });
}
const invoice = one("#invoice");
if (invoice) {
  const key = crypto.randomUUID();
  function addLine() {
    const line = one("#line").content.firstElementChild.cloneNode(true);
    one(".remove",line).onclick = () => {
      if (all("#lines fieldset").length > 1) line.remove();
    };
    line.oninput = () => {
      const get = name => one('[name="'+name+'"]',line);
      const unit = get("purchase_unit").value.trim();
      const quantity = get("purchase_quantity").value;
      const price = get("unit_price").value;
      one(".price-label",line).textContent = "Price per " + (unit || "purchase unit") + " (" + invoice.dataset.currency + ")";
      one("output",line).value = quantity && price
        ? "Line cost: " + invoice.dataset.currency + " " + (Number(quantity)*Number(price)).toLocaleString(undefined,
            {minimumFractionDigits:2, maximumFractionDigits:2}) : "";
    };
    one("#lines").append(line);
  }
  one("#add").onclick = addLine;
  addLine();
  invoice.onsubmit = event => {
    event.preventDefault();
    const payload = {submission_id:key, lines:[]};
    for (const name of ["supplier_id","invoice_number","purchase_date"]) payload[name] = invoice.elements[name].value;
    for (const line of all("#lines fieldset")) {
      const row = Object.fromEntries(all("input,select",line).map(el=>[el.name,el.value]));
      payload.lines.push(row);
    }
    save("/api/purchases","POST",payload,"Invoice saved.",event.submitter);
  };
}
