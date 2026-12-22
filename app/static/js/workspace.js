(() => {
  const settings = document.getElementById("settings");
  const sync = () => {
    if (location.hash === "#settings") {
      document.getElementById("more-menu").close();
      if (!settings.open) settings.showModal();
    } else if (settings.open) settings.close();
  };
  settings.addEventListener("close", () => {
    if (location.hash === "#settings") history.replaceState(null, "", location.pathname + location.search);
  });
  window.addEventListener("hashchange", sync);
  window.addEventListener("pageshow", sync);
  document.querySelectorAll("[data-open]").forEach(button => {
    button.onclick = () => document.getElementById(button.dataset.open).showModal();
  });
  document.querySelectorAll("[data-close]").forEach(button => {
    button.onclick = () => button.closest("dialog").close();
  });
  document.querySelectorAll("dialog.sheet").forEach(dialog => {
    dialog.addEventListener("click", event => {
      if (event.target !== dialog) return;
      const box = dialog.getBoundingClientRect();
      if (event.clientX < box.left || event.clientX > box.right ||
          event.clientY < box.top || event.clientY > box.bottom) dialog.close();
    });
  });
  sync();
})();
