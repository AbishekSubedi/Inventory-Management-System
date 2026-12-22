for (const form of document.querySelectorAll("form[data-endpoint]")) {
  const id = crypto.randomUUID();
  form.onsubmit = async event => {
    event.preventDefault();
    const url = form.dataset.endpoint;
    const payload = Object.fromEntries(new FormData(form));
    const original = form.elements.entity_id;
    if (original) payload.entity_type = original.selectedOptions[0].dataset.kind;
    if (url.endsWith("/review")) {
      payload.status = event.submitter.value;
      if (!confirm(event.submitter.textContent + " this request? This decision is final.")) return;
    } else {
      payload.submission_id = id;
      if (url === "/api/adjustments" && !confirm("Record this signed stock adjustment?")) return;
    }
    const buttons = form.querySelectorAll("button");
    buttons.forEach(b => b.disabled = true);
    const message = form.querySelector("[role=alert]");
    message.textContent = "Saving…";
    try {
      const response = await fetch(url, {method:"POST", headers:{
        "Content-Type":"application/json", "X-CSRF-Token":document.querySelector('meta[name="csrf-token"]').content
      }, body:JSON.stringify(payload)});
      const result = await response.json();
      if (!response.ok) throw new Error(Array.isArray(result.detail) ? "Check the quantities and required fields." : result.detail);
      location.assign("/corrections");
    } catch (error) {
      message.textContent = error.message;
      buttons.forEach(b => b.disabled = false);
    }
  };
}
