// Texterna på familjens språk, från bas.html.
const texts = JSON.parse(document.querySelector("main").dataset.texter);
const translate = (text, values = {}) => (texts[text] ?? text).replace(/\{(\w+)\}/g, (_, name) => values[name]);

// Följer ett pågående arbete och visar det nya när det är klart, utan att störa den som skriver.
let typing = false;
document.addEventListener("input", () => { typing = true; });

function refresh(text) {
  const address = document.querySelector("main").dataset.sida;
  if (!typing && !document.querySelector("details.inre[open]")) {
    // Efter ett sparat formulär skulle en omladdning skicka det igen.
    if (!address || address === location.pathname) location.reload(); else location.replace(address);
  } else if (!document.querySelector("#nytt")) {
    const note = document.createElement("p"), link = document.createElement("a");
    note.id = "nytt";
    note.className = "notis";
    note.setAttribute("role", "status");
    link.href = address || location.pathname;
    link.textContent = translate("Visa det nya");
    note.append(`${text} `, link);
    document.querySelector("h1").after(note);
  }
}

const job = document.querySelector("#jobb");

async function follow() {
  try {
    const response = document.hidden ? null : await fetch("/jobb");
    if (response?.ok && new URL(response.url).pathname === "/jobb") {
      const { running, text } = await response.json();
      if (!running) {
        job.closest(".notis").remove();
        return refresh(translate("Klart."));
      }
      job.textContent = `${text} …`;
    }
  } catch { /* Nästa försök kommer strax. */ }
  setTimeout(follow, 4000);
}

if (job) setTimeout(follow, 4000);
