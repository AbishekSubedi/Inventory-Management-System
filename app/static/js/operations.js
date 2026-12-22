const operationForm = document.querySelector("form[data-operation]");
const operationStatus = document.querySelector("#op-status");
if (operationStatus && sessionStorage.operationNotice) {
  operationStatus.textContent = sessionStorage.operationNotice;
  sessionStorage.removeItem("operationNotice");
}
if (operationForm) {
  const submission = crypto.randomUUID();
  operationForm.addEventListener("submit", async event => {
    event.preventDefault();
    const button = event.submitter;
    const action = operationForm.dataset.operation;
    const key = operationForm.dataset.key;
    const fields = Object.fromEntries(new FormData(operationForm));
    let body = {...fields, submission_id:submission};
    let method = "POST";
    let url = action === "waste" ? "/api/waste" : "/api/counts";
    if (action === "draft") {
      url += "/" + key;
      method = "PUT";
      for (const id in fields) if (fields[id] === "") fields[id] = null;
      body = {quantities: fields};
    } else if (action === "complete") {
      if (!confirm("Complete this physical count? Quantities and costs will become read-only.")) return;
      url += "/" + key + "/complete";
      body = {};
    }
    const buttons = [...operationForm.querySelectorAll("button")];
    buttons.forEach(b => b.disabled = true);
    operationStatus.textContent = "Saving…";
    try {
      const response = await fetch(url, {method, headers:{"Content-Type":"application/json", "X-CSRF-Token":document.querySelector('meta[name="csrf-token"]').content}, body:JSON.stringify(body)});
      const result = await response.json();
      if (!response.ok) throw new Error(Array.isArray(result.detail) ? result.detail.map(e=>e.msg).join(". ") : result.detail);
      sessionStorage.operationNotice = {start:"Count started.",draft:"Draft saved.",complete:"Count completed.",waste:"Waste recorded."}[action];
      if (action === "start") location.assign("/counts/" + result.id);
      else if (action === "waste") location.assign("/waste");
      else location.assign("/counts/" + key + (button.value === "review" ? "?review=true" : ""));
    } catch (error) {
      operationStatus.textContent = error.message;
      buttons.forEach(b => b.disabled = false);
    }
  });
}
document.querySelector("#print-list")?.addEventListener("click", () => window.print());
