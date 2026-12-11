// Nova for Chrome: sends a page or selection to Nova on Nova OS (assistant/browser_bridge.py).
const NOVA = "http://127.0.0.1:8765";

const MENU = [
  { id: "ask", title: "Ask Nova about \"%s\"", contexts: ["selection"] },
  { id: "explain", title: "Explain with Nova", contexts: ["selection"] },
  { id: "translate", title: "Translate with Nova", contexts: ["selection"] },
  { id: "read", title: "Read with Linda", contexts: ["selection"] },
  { id: "summarize", title: "Summarise this page with Nova", contexts: ["page"] },
  { id: "read-page", title: "Read this page with Linda", contexts: ["page"] },
];

chrome.runtime.onInstalled.addListener(() => {
  chrome.contextMenus.removeAll(() => {
    for (const item of MENU) chrome.contextMenus.create(item);
  });
});

function notify(message) {
  chrome.notifications.create({
    type: "basic",
    iconUrl: "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==",
    title: "Nova",
    message,
  });
}

async function send(action, text, tab) {
  try {
    const res = await fetch(`${NOVA}/api/extension`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ action, text, url: tab?.url || "", title: tab?.title || "" }),
    });
    const result = await res.json();
    if (!result.success) notify(result.error || "Nova could not do that");
    return result;
  } catch (e) {
    notify("Nova is not running. Open Nova from the menu, then try again.");
    return { success: false };
  }
}

// The selection, or the page's main text when nothing is selected.
async function grab(tab, wholePage) {
  const [res] = await chrome.scripting.executeScript({
    target: { tabId: tab.id },
    args: [wholePage],
    func: (whole) => {
      const sel = window.getSelection().toString().trim();
      if (sel && !whole) return sel;
      const main = document.querySelector("article, main, [role=main]") || document.body;
      return (main.innerText || "").trim();
    },
  });
  return res?.result || "";
}

chrome.contextMenus.onClicked.addListener(async (info, tab) => {
  switch (info.menuItemId) {
    case "summarize":
      return send("summarize", await grab(tab, true), tab);
    case "read-page":
      return send("read", await grab(tab, true), tab);
    default:
      return send(info.menuItemId, info.selectionText || "", tab);
  }
});

chrome.commands.onCommand.addListener(async (command) => {
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  if (command === "nova-talk") return send("talk", "", tab);
  if (!tab) return;
  if (command === "nova-summarize") return send("summarize", await grab(tab, true), tab);
  if (command === "nova-read") return send("read", await grab(tab, false), tab);
  if (command === "nova-send-selection") {
    const text = await grab(tab, false);
    return send("ask", `About the page "${tab.title}": ${text}`, tab);
  }
});

// The popup asks through here so it shares the error handling.
chrome.runtime.onMessage.addListener((msg, _sender, reply) => {
  chrome.tabs.query({ active: true, currentWindow: true }).then(async ([tab]) => {
    if (msg.action === "summarize" && tab) reply(await send("summarize", await grab(tab, true), tab));
    else reply(await send(msg.action, msg.text || "", tab));
  });
  return true;
});
