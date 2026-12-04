const chat = document.querySelector("#chat-form");
const quote = document.querySelector("#quote-form");
const messages = document.querySelector("#messages");
const mode = document.querySelector("#mode");
const status = document.querySelector("#quote-status");
const fields = ["product", "quantity", "size", "due", "sides", "artwork"];
const history = [];
let requestId = crypto.randomUUID();
let quoteVersion = 0;
const activity = "Staff will confirm pricing and delivery by email.";

function addMessage(text, role) {
  const element = document.createElement("div");
  element.className = "message " + role;
  element.textContent = text;
  messages.append(element);
  messages.scrollTop = messages.scrollHeight;
  return element;
}

function updateCount() {
  const total = fields.filter((field) => quote.elements[field].value.trim()).length;
  document.querySelector("#draft-count").textContent = total + " of 6 details";
}

async function post(path, data) {
  const response = await fetch(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(data),
  });
  const result = await response.json();
  if (!response.ok) throw new Error(result.error || "Something went wrong. Try again.");
  return result;
}

document.querySelectorAll("[data-prompt]").forEach((button) => {
  button.addEventListener("click", () => {
    chat.elements.message.value = button.dataset.prompt;
    chat.requestSubmit();
  });
});

chat.elements.message.addEventListener("keydown", (event) => {
  if (event.key !== "Enter" || event.shiftKey || event.isComposing) return;
  event.preventDefault();
  if (!event.repeat) chat.requestSubmit();
});

chat.addEventListener("submit", async (event) => {
  event.preventDefault();
  const input = chat.elements.message;
  const text = input.value.trim();
  const button = chat.querySelector('button[type="submit"]');
  if (!text || button.disabled) return;
  input.value = "";
  button.disabled = true;
  const draft = Object.fromEntries(fields.map((field) => [field, quote.elements[field].value]));
  const startVersion = quoteVersion;
  const userMessage = addMessage(text, "user");
  const pending = addMessage("Checking the print details…", "assistant pending");
  try {
    const result = await post("/api/chat", { message: text, history: history.slice(-8), draft });
    pending.remove();
    addMessage(result.reply, "assistant");
    history.push({ role: "user", text }, { role: "assistant", text: result.reply });
    mode.textContent = result.mode === "gemini" ? "Gemini active" : "Guided mode · " + result.reason;
    if (startVersion === quoteVersion) {
      for (const field of fields) {
        if (result.patch[field] !== undefined && quote.elements[field].value === draft[field]) {
          quote.elements[field].value = result.patch[field];
        }
      }
      updateCount();
    }
  } catch (error) {
    pending.remove();
    mode.textContent = "Chat unavailable · You can fill the draft manually";
    userMessage.remove();
    addMessage(error.message || "The assistant is unavailable. Try again or fill in the quote draft.", "assistant");
    if (!input.value) input.value = text;
  } finally {
    button.disabled = false;
  }
});

quote.addEventListener("input", () => {
  updateCount();
  if (status.classList.contains("success")) {
    status.textContent = activity;
    status.className = "form-status";
  }
});
quote.addEventListener("invalid", (event) => {
  const section = event.target.closest("details");
  if (section) section.open = true;
}, true);

quote.addEventListener("submit", async (event) => {
  event.preventDefault();
  const button = quote.querySelector('button[type="submit"]');
  if (button.disabled) return;
  const values = Object.fromEntries(new FormData(quote));
  button.disabled = true;
  status.className = "form-status";
  status.textContent = "Sending your request…";
  try {
    const result = await post("/api/quotes", { ...values, requestId });
    const changed = Object.keys(values).some((name) => quote.elements[name].value !== values[name]);
    if (!changed) {
      quote.reset();
      document.querySelector("#contact").open = false;
    }
    quoteVersion += 1;
    requestId = crypto.randomUUID();
    history.length = 0;
    updateCount();
    status.className = "form-status success";
    status.textContent = "Request received. Your reference is " + result.reference + ".";
  } catch (error) {
    status.className = "form-status error";
    status.textContent = error.message;
  } finally {
    button.disabled = false;
  }
});
