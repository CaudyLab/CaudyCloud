/* CaudyClood - connexion */
(function () {
  "use strict";
  const form = document.getElementById("loginForm");
  const errorBox = document.getElementById("loginError");
  const submit = document.getElementById("loginSubmit");
  const reveal = document.getElementById("revealPassword");
  const password = document.getElementById("password");

  if (reveal && password) {
    reveal.addEventListener("click", function () {
      const visible = password.type === "text";
      password.type = visible ? "password" : "text";
      reveal.textContent = visible ? "Voir" : "Masquer";
    });
  }

  if (form) {
    form.addEventListener("submit", async function (event) {
      event.preventDefault();
      errorBox.hidden = true;
      submit.disabled = true;
      submit.textContent = "Connexion…";
      try {
        await CC.api("/api/auth/login", {
          method: "POST",
          body: {
            username: document.getElementById("username").value.trim(),
            password: password.value,
          },
        });
        location.href = "/";
      } catch (error) {
        errorBox.textContent = error.message;
        errorBox.hidden = false;
        submit.disabled = false;
        submit.textContent = "Se connecter";
        password.focus();
      }
    });
  }
})();