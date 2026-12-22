const toggle = document.getElementById("show-password");
toggle.addEventListener("change", () => {
  for (const input of toggle.form.querySelectorAll("input[autocomplete$=password]")) {
    input.type = toggle.checked ? "text" : "password";
  }
});
