const login = document.querySelector("#login");
const inbox = document.querySelector("#inbox");
const statusLine = document.querySelector("#staff-status");
const detail = document.querySelector("#detail");
const update = document.querySelector("#update-form");
const detailStatus = document.querySelector("#detail-status");
const filter = document.querySelector("#filter");
const statusNames = { new: "New", reviewing: "Reviewing", closed: "Closed" };
let quoteId;
let inboxData;

function element(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}

async function call(path, body) {
  const response = await fetch(path, body === undefined ? {} : {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  });
  const data = await response.json();
  if (!response.ok) throw Object.assign(new Error(data.error), { status: response.status });
  return data;
}

function setStatus(text, isError = false) {
  statusLine.textContent = text;
  statusLine.className = "form-status" + (isError ? " error" : "");
}

function showDetail(quote) {
  quoteId = quote.id;
  document.querySelector("#detail-title").textContent = quote.reference + " · " + quote.product;
  const list = document.querySelector("#request-detail");
  list.replaceChildren();
  const artwork = { ready: "Ready to print", pending: "Still in progress", needed: "Needs design help" };
  for (const [label, value] of [
    ["Customer", quote.name], ["Email", quote.email], ["Quantity", quote.quantity],
    ["Size", quote.size], ["Print sides", quote.sides], ["Needed by", quote.due],
    ["Artwork", artwork[quote.artwork]], ["Notes", quote.notes], ["Production flags", quote.flags.join(", ")],
  ]) list.append(element("dt", label), element("dd", value || "—"));
  update.elements.status.value = quote.status;
  detailStatus.textContent = "";
  detail.showModal();
}

function drawRows() {
  const rows = document.querySelector("#rows");
  rows.replaceChildren();
  const filtered = inboxData.quotes.filter((quote) => !filter.value || quote.status === filter.value);
  if (!filtered.length) {
    const empty = element("td", filter.value ? "No requests with this status." : "No requests yet. New submissions appear here.");
    empty.colSpan = 6;
    const tr = element("tr");
    tr.append(empty);
    rows.append(tr);
  }
  for (const quote of filtered) {
    const tr = element("tr");
    const product = element("td");
    const open = element("button", quote.reference + " · " + quote.product, "row-link");
    open.type = "button";
    open.addEventListener("click", () => showDetail(quote));
    product.append(open);
    const flags = element("td");
    quote.flags.forEach((flag) => flags.append(element("span", flag, "flag")));
    if (!quote.flags.length) flags.textContent = "—";
    tr.append(product, element("td", quote.name), element("td", quote.quantity),
      element("td", quote.due || "—"), flags, element("td", statusNames[quote.status]));
    rows.append(tr);
  }
}

async function loadInbox() {
  try {
    inboxData = await call("/api/staff/quotes");
    login.hidden = true;
    inbox.hidden = false;
    setStatus("");
    const counts = document.querySelector("#counts");
    counts.replaceChildren(...Object.entries(statusNames).map(([key, label]) =>
      element("span", (inboxData.counts[key] || 0) + " " + label, "stat")));
    const events = document.querySelector("#events");
    events.replaceChildren(...inboxData.events.map((event) =>
      element("li", event.reference + " — " + event.message + " · " + new Date(event.created_at).toLocaleString())));
    if (!events.children.length) events.append(element("li", "No activity yet."));
    drawRows();
  } catch (error) {
    login.hidden = error.status !== 401;
    inbox.hidden = true;
    setStatus(error.status === 401 ? "" : (error.message || "Cannot load the inbox."), error.status !== 401);
  }
}

filter.addEventListener("change", drawRows);
login.addEventListener("submit", async (event) => {
  event.preventDefault();
  const button = login.querySelector("button");
  button.disabled = true;
  try {
    await call("/api/staff/login", {
      username: login.elements.username.value,
      password: login.elements.password.value,
    });
    login.reset();
    await loadInbox();
  } catch (error) {
    setStatus(error.message, true);
  } finally {
    button.disabled = false;
  }
});
document.querySelector("#logout").addEventListener("click", async () => {
  try {
    await call("/api/staff/logout", {});
    inboxData = undefined;
    await loadInbox();
  } catch (error) {
    setStatus(error.message, true);
  }
});
update.addEventListener("submit", async (event) => {
  event.preventDefault();
  const button = update.querySelector("button");
  button.disabled = true;
  try {
    await call("/api/staff/status", { id: quoteId, status: update.elements.status.value });
    detail.close();
    await loadInbox();
  } catch (error) {
    detailStatus.textContent = error.message;
  } finally {
    button.disabled = false;
  }
});
loadInbox();
