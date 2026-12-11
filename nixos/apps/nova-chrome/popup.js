const q = document.getElementById("q");
const status = document.getElementById("status");
q.focus();

function run(action, text) {
  status.textContent = "Sending";
  chrome.runtime.sendMessage({ action, text }, (result) => {
    status.textContent = result && result.success ? result.message || "Sent to Nova" : "Nova is not running";
    if (result && result.success) setTimeout(() => window.close(), 800);
  });
}

document.getElementById("ask").onclick = () => q.value.trim() && run("ask", q.value.trim());
document.getElementById("talk").onclick = () => run("talk", "");
document.getElementById("summarize").onclick = () => run("summarize", "");
q.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey) {
    e.preventDefault();
    document.getElementById("ask").click();
  }
});
