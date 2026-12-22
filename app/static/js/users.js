(() => {
  const byId = id => document.getElementById(id);
  const search = byId("account-search"), role = byId("role-filter"), status = byId("status-filter");
  const dialog = byId("account-dialog"), form = byId("account-form"), save = byId("save-account");
  const rows = Array.from(document.querySelectorAll("[data-account]"), tr => ({
    tr, user: JSON.parse(tr.dataset.account)
  }));
  const notice = sessionStorage.getItem("accountNotice");
  if (notice) {
    byId("account-notice").textContent = notice;
    sessionStorage.removeItem("accountNotice");
  }
  function filter() {
    const query = search.value.trim().toLowerCase();
    let count = 0;
    for (const {tr, user} of rows) {
      const text = [user.full_name, user.username, user.email].join(" ").toLowerCase();
      tr.hidden = !text.includes(query) || (role.value && role.value !== user.role)
        || (status.value && status.value !== user.is_active);
      if (!tr.hidden) count++;
    }
    byId("result-count").textContent = count ? count + " of " + rows.length + " accounts" : "No matching accounts.";
  }
  search.oninput = role.onchange = status.onchange = filter;
  filter();

  let action, account;
  const show = (id, enabled) => {
    const group = byId(id);
    group.disabled = group.hidden = !enabled;
  };
  function openAccount(operation, user) {
    action = operation;
    account = user;
    form.reset();
    const labels = {create:"Create account", edit:"Save changes", reset:"Reset password",
      revoke:"Revoke sessions", status:user?.is_active === "TRUE" ? "Deactivate" : "Activate"};
    const hints = {
      create:"Choose the access level for this account.",
      edit:"Changing the role signs this user out on every device.",
      reset:"The previous password will stop working and all sessions will end.",
      revoke:"Sign this user out on every device. Their password will still work.",
      status:user?.is_active === "TRUE" ? "End all sessions and block sign-in. History is preserved." : "Allow this user to sign in again."
    };
    byId("account-title").textContent = user ? labels[action] + " · " + user.username : labels[action];
    byId("account-hint").textContent = hints[action];
    byId("account-error").textContent = "";
    save.textContent = labels[action];
    show("profile-fields", action === "create" || action === "edit");
    show("password-fields", action === "create" || action === "reset");
    if (action === "edit") {
      for (const key of ["full_name","username","email","role"]) form.elements[key].value = user[key];
    }
    dialog.showModal();
  }
  byId("new-account").onclick = () => openAccount("create");
  for (const {tr,user} of rows) {
    for (const button of tr.querySelectorAll("[data-action]")) {
      button.onclick = () => openAccount(button.dataset.action, user);
    }
  }
  byId("cancel-account").onclick = () => dialog.close();
  dialog.oncancel = event => { if (save.disabled) event.preventDefault(); };
  dialog.onclose = () => form.reset();
  form.onsubmit = async event => {
    event.preventDefault();
    if (save.disabled || !form.reportValidity()) return;
    const body = {...Object.fromEntries(new FormData(form)), confirmed:true};
    let url = "/api/users";
    if (account) {
      url += "/" + encodeURIComponent(account.user_id);
      body.updated_at = account.updated_at;
      if (action !== "edit") url += "/" + action;
      if (action === "status") body.active = account.is_active !== "TRUE";
    }
    save.disabled = byId("cancel-account").disabled = true;
    try {
      const response = await fetch(url, {
        method: action === "edit" ? "PUT" : "POST",
        headers: {"Content-Type":"application/json", "X-CSRF-Token":document.querySelector('meta[name="csrf-token"]').content},
        body: JSON.stringify(body)
      });
      const result = await response.json();
      if (!response.ok) throw new Error(result.detail);
      if (result.sign_out) return location.replace("/login");
      sessionStorage.setItem("accountNotice", action === "create" ? "Account created." :
        action === "revoke" ? "Sessions revoked." : action === "reset" ? "Password reset." : "Account updated.");
      location.reload();
    } catch (error) {
      byId("account-error").textContent = error.message + " Check the account before retrying.";
      save.disabled = byId("cancel-account").disabled = false;
    }
  };
})();
