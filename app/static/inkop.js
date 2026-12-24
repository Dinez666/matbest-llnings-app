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
