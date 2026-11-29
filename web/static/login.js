const form = document.getElementById("login-form");
const errorBox = document.getElementById("error");
const button = form.querySelector("button");

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  errorBox.textContent = "";
  button.disabled = true;
  try {
    const res = await fetch("/api/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        username: document.getElementById("username").value,
        password: document.getElementById("password").value,
      }),
    });
    if (res.ok) {
      window.location.href = "/";
      return;
    }
    const data = await res.json().catch(() => ({}));
    errorBox.textContent = res.status === 429
      ? "Too many attempts. Please wait a moment."
      : "Invalid username or password.";
    void data;
  } catch (err) {
    errorBox.textContent = "Network error. Is the host still running?";
  } finally {
    button.disabled = false;
  }
});
