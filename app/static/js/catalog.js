const one = (selector, parent = document) => parent.querySelector(selector);
const all = (selector, parent = document) => [...parent.querySelectorAll(selector)];
const message = one("#message");
if (message && sessionStorage.gaiaNotice) {
  message.textContent = sessionStorage.gaiaNotice;
  sessionStorage.removeItem("gaiaNotice");
}
async function save(url, method, payload, notice, button) {
  button.disabled = true;
  message.textContent = "Saving…";
  try {
    const response = await fetch(url, {method, headers: {"Content-Type":"application/json"}, body: JSON.stringify(payload)});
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
  editor.onsubmit = event => {
    event.preventDefault();
    const key = editor.dataset.key;
    const values = Object.fromEntries(Array.from(editor.elements).filter(e=>e.name).map(e=>[e.name,e.value]));
    save(key ? path+"/"+key : path, key ? "PUT":"POST", values, "Record saved.", event.submitter);
  };
  const records = all("tr[data-row]");
  for (const tr of records) {
    const row = JSON.parse(tr.dataset.row);
    const edit = one(".edit",tr), archive = one(".archive",tr);
    if (!edit) continue;
    edit.onclick = () => {
      editor.dataset.key = tr.dataset.key;
      title.textContent = original.replace("Add","Edit");
      for (const el of editor.elements) if (el.name) el.value = row[el.name];
      editor.elements[0].focus();
    };
    archive.onclick = () => {
      if (confirm("Archive " + tr.cells[0].textContent + "? Historical records will be kept."))
        save(path+"/"+tr.dataset.key+"/archive","POST",{},"Record archived.",archive);
    };
  }
  function filter() {
    for (const tr of records) {
      const row = JSON.parse(tr.dataset.row);
      tr.hidden = !tr.cells[0].textContent.toLowerCase().includes(one("#search").value.trim().toLowerCase())
        || all("[data-filter]").some(el=>el.value && row[el.dataset.filter] !== el.value);
    }
    one("#empty").hidden = records.some(tr=>!tr.hidden);
  }
  one("#search").oninput = filter;
  all("[data-filter]").forEach(el=>el.onchange = filter);
  filter();
  all(".sort").forEach((btn,index) => {
    let direction = 1;
    btn.onclick = () => {
      records.sort((a,b)=>{
        const x=a.cells[index].textContent, y=b.cells[index].textContent;
        return direction * (Number.isFinite(+x) && Number.isFinite(+y) ? +x - +y : x.localeCompare(y,undefined,{numeric:true}));
      });
      one("#records tbody").append(...records);
      direction *= -1;
    };
  });
}
const invoice = one("#invoice");
if (invoice) {
  const key = crypto.randomUUID();
  const options = all("#items option");
  const match = field => options.find(o=>o.value === field.value);
  function addLine() {
    const line = one("#line").content.firstElementChild.cloneNode(true);
    one(".remove",line).onclick = () => {
      if (all("#lines fieldset").length > 1) line.remove();
    };
    line.oninput = () => {
      const get = name => one('[name="'+name+'"]',line);
      const item = match(get("name"));
      get("name").setCustomValidity(item ? "" : "Select an inventory item from the list.");
      const quantity = Number(get("purchase_quantity").value) * Number(get("conversion_factor").value);
      const cost = get("total_cost").value;
      one("output",line).value = item ? "Base unit: " + item.dataset.unit +
        (quantity > 0 && cost !== "" ? " · " + quantity.toLocaleString() + " units · " +
          (Number(cost)/quantity).toLocaleString(undefined,{maximumFractionDigits:6}) + " per unit" : "") : "";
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
      const row = Object.fromEntries(all("input",line).map(el=>[el.name,el.value]));
      row.item_id = match(one("[name=name]",line)).dataset.id;
      delete row.name;
      payload.lines.push(row);
    }
    save("/api/purchases","POST",payload,"Invoice saved.",event.submitter);
  };
}
