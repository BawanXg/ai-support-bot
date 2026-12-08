// Embeddable chat widget. Add to any page with:
//   <script src="https://your-bot-domain/static/widget.js" data-api="https://your-bot-domain" defer></script>
// It draws a chat bubble, and sends each message to POST {data-api}/chat.
(function () {
  const script = document.currentScript;
  const apiBase = (script.dataset.api || "").replace(/\/$/, "");
  const title = script.dataset.title || "Chat with us";

  // One random id per browser, so the bot remembers the conversation.
  let sessionId = localStorage.getItem("support-bot-session");
  if (!sessionId) {
    sessionId = crypto.randomUUID();
    localStorage.setItem("support-bot-session", sessionId);
  }

  const style = document.createElement("style");
  style.textContent = `
    .sb-button { position: fixed; right: 20px; bottom: 20px; width: 56px; height: 56px; border-radius: 50%;
      border: none; background: #1d4ed8; color: #fff; font-size: 24px; cursor: pointer; box-shadow: 0 4px 12px rgba(0,0,0,.2); }
    .sb-panel { position: fixed; right: 20px; bottom: 88px; width: 340px; max-width: calc(100vw - 40px); height: 460px;
      display: none; flex-direction: column; background: #fff; border-radius: 12px; overflow: hidden;
      box-shadow: 0 8px 24px rgba(0,0,0,.2); font-family: system-ui, sans-serif; font-size: 14px; }
    .sb-panel.open { display: flex; }
    .sb-header { background: #1d4ed8; color: #fff; padding: 12px 16px; font-weight: 600; }
    .sb-log { flex: 1; overflow-y: auto; padding: 12px; display: flex; flex-direction: column; gap: 8px; }
    .sb-msg { padding: 8px 12px; border-radius: 10px; max-width: 80%; white-space: pre-wrap; }
    .sb-user { align-self: flex-end; background: #1d4ed8; color: #fff; }
    .sb-bot { align-self: flex-start; background: #f1f3f5; color: #1f2933; }
    .sb-form { display: flex; border-top: 1px solid #e5e7eb; }
    .sb-form input { flex: 1; border: none; padding: 12px; font-size: 14px; outline: none; }
    .sb-form button { border: none; background: none; color: #1d4ed8; font-weight: 600; padding: 0 16px; cursor: pointer; }
  `;
  document.head.appendChild(style);

  const button = document.createElement("button");
  button.className = "sb-button";
  button.setAttribute("aria-label", "Open chat");
  button.textContent = "?";

  const panel = document.createElement("div");
  panel.className = "sb-panel";
  panel.innerHTML = `
    <div class="sb-header"></div>
    <div class="sb-log" aria-live="polite"></div>
    <form class="sb-form">
      <input type="text" maxlength="1000" placeholder="Type your question..." aria-label="Message">
      <button type="submit">Send</button>
    </form>`;
  panel.querySelector(".sb-header").textContent = title;

  const log = panel.querySelector(".sb-log");
  const form = panel.querySelector("form");
  const input = form.querySelector("input");

  // textContent (never innerHTML) so a reply can't inject HTML into the page.
  function addMessage(text, who) {
    const bubble = document.createElement("div");
    bubble.className = "sb-msg " + (who === "user" ? "sb-user" : "sb-bot");
    bubble.textContent = text;
    log.appendChild(bubble);
    log.scrollTop = log.scrollHeight;
    return bubble;
  }

  button.addEventListener("click", function () {
    panel.classList.toggle("open");
    if (panel.classList.contains("open")) input.focus();
  });

  form.addEventListener("submit", async function (event) {
    event.preventDefault();
    const message = input.value.trim();
    if (!message) return;
    input.value = "";
    addMessage(message, "user");
    const pending = addMessage("...", "bot");

    try {
      const response = await fetch(apiBase + "/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ session_id: sessionId, message: message }),
      });
      if (!response.ok) throw new Error("HTTP " + response.status);
      const data = await response.json();
      pending.textContent = data.reply;
    } catch (error) {
      pending.textContent = "Sorry, the chat is not available right now.";
    }
  });

  addMessage("Hi! How can I help you today?", "bot");
  document.body.appendChild(panel);
  document.body.appendChild(button);
})();
