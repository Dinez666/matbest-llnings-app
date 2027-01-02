// Knappen som lägger appen på hemskärmen. Utan skript syns stegen för både iPhone och Android.
const area = document.querySelector("#hemskarm"), button = area.querySelector("button"), steps = area.querySelector("#hemskarm-steg");
const apple = /iPhone|iPad|iPod/.test(navigator.userAgent) || (/Macintosh/.test(navigator.userAgent) && navigator.maxTouchPoints > 1);
const android = /Android/.test(navigator.userAgent);
let question = null;  // Webbläsarens egen fråga. Den finns bara på Android och datorer, och bara med https.

function show(open) {
  steps.hidden = !open;
  button.setAttribute("aria-expanded", open);
}

area.hidden = navigator.standalone === true || matchMedia("(display-mode: standalone)").matches;
area.querySelector("[data-telefon=apple]").hidden = android;
area.querySelector("[data-telefon=android]").hidden = apple;
area.querySelector("#utan-https").hidden = apple || isSecureContext;
button.hidden = false;
show(false);

addEventListener("beforeinstallprompt", (event) => {
  event.preventDefault();
  question = event;
});
addEventListener("appinstalled", () => { area.hidden = true; });

button.addEventListener("click", async () => {
  if (!question) return show(steps.hidden);
  const asked = question;
  question = null;  // Frågan går bara att ställa en gång. Nästa tryck visar stegen.
  await asked.prompt();
});
