"use strict";
document.querySelectorAll("form[data-confirm]").forEach(function (form) {
  form.addEventListener("submit", function (event) {
    if (!window.confirm(form.dataset.confirm)) event.preventDefault();
  });
});
const worker = document.getElementById("worker-status");
if (worker) {
  window.setInterval(function () {
    fetch("/status", { credentials: "same-origin", redirect: "error" })
      .then(function (r) { if (!r.ok) throw new Error("status"); return r.json(); })
      .then(function (data) { worker.textContent = data.worker_online ? "Worker online" : "Worker offline"; })
      .catch(function () { worker.textContent = "Status unavailable"; });
  }, 5000);
}
