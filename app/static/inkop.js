// Bockar av utan att ladda om sidan, och hämtar vad andra har bockat av.
// Utan JavaScript fungerar knapparna som vanliga formulär.
const forms = document.querySelectorAll("form.bock");
const { version } = document.currentScript.dataset;

function show(form, done) {
  const button = form.querySelector("button");
  button.setAttribute("aria-pressed", String(done));
  button.value = done ? "0" : "1";
  form.closest("li").classList.toggle("klar", done);
}

forms.forEach((form) => {
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const done = form.querySelector("button").value === "1";
    show(form, done);
    form.dataset.busy = "1";
    try {
      const response = await fetch(form.action, { method: "POST", body: new URLSearchParams({ klar: done ? "1" : "0" }) });
      if (response.status === 404) {
        show(form, !done);
        refresh(translate("Listan har ändrats."));
      } else if (!response.ok || new URL(response.url).pathname !== "/inkop") throw new Error();
    } catch {
      show(form, !done);
      alertOnce();
    } finally {
      delete form.dataset.busy;
    }
  });
});

function alertOnce() {
  if (document.querySelector("#offline")) return;
  const text = document.createElement("p");
  text.id = "offline";
  text.className = "fel";
  text.setAttribute("role", "alert");
  text.textContent = translate("Det gick inte att spara. Kontrollera anslutningen och försök igen.");
  document.querySelector("h1").after(text);
}

async function sync() {
  if (document.hidden) return;
  try {
    const response = await fetch("/inkop/klara");
    if (!response.ok || new URL(response.url).pathname !== "/inkop/klara") return;
    const state = await response.json();
    document.querySelector("#offline")?.remove();
    // Någon har lagt till, bytt eller gjort om listan. Då stämmer inte raderna på den här sidan längre.
    if (state.version !== version) return refresh(translate("Listan har ändrats."));
    forms.forEach((form) => {
      if (!form.dataset.busy && form.dataset.id in state.klara) show(form, state.klara[form.dataset.id]);
    });
  } catch { /* Nästa försök kommer strax. */ }
}

setInterval(sync, 10000);
document.addEventListener("visibilitychange", sync);

// Kopierar det som är kvar att köpa, en vara per rad. Keep och Anteckningar gör då varje rad till en egen kryssruta.
// navigator.clipboard finns bara på https, och appen används oftast över http på hemmanätet.
const copyButton = document.querySelector("#kopiera");

function copy(text) {
  const area = document.createElement("textarea");
  area.value = text;
  area.readOnly = true;
  document.querySelector("#kopierat").after(area);
  area.select();
  area.setSelectionRange(0, text.length);
  const copied = document.execCommand("copy");
  if (copied) area.remove(); // Annars ligger texten kvar, så att den går att kopiera för hand.
  return copied;
}

if (copyButton) {
  copyButton.hidden = false;
  copyButton.addEventListener("click", () => {
    const note = document.querySelector("#kopierat");
    if (note.nextElementSibling?.matches("textarea")) note.nextElementSibling.remove();
    const lines = [...document.querySelectorAll("li[data-rad]:not(.klar)")].map((row) => row.dataset.rad);
    note.hidden = false;
    if (!lines.length) note.textContent = translate("Det finns inget kvar att köpa.");
    else note.textContent = translate(copy(lines.join("\n"))
      ? "Kopierat. Klistra in i en anteckning och slå på kryssrutor där, så blir varje rad en ruta."
      : "Det gick inte att kopiera. Markera texten och kopiera den själv.");
    copyButton.focus();
  });
}
