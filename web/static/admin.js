document.getElementById("host").textContent = window.location.host;

fetch("/healthz")
  .then((res) => res.json())
  .then((data) => {
    document.getElementById("health").textContent = data.ok ? "admin listener ok" : "error";
  })
  .catch(() => {
    document.getElementById("health").textContent = "unreachable";
  });
