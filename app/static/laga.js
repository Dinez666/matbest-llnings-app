// Minns vad som är avbockat i den här mobilen, om någon råkar lämna sidan mitt i matlagningen.
const boxes = [...document.querySelectorAll(".bocka input")], KEY = "laga", name = document.querySelector(".laga").dataset.nyckel;

try {
  const saved = JSON.parse(localStorage.getItem(KEY)) ?? {};
  if (saved.name === name) boxes.forEach((box, n) => { box.checked = saved.done.includes(n); });
} catch { /* Inget sparat, eller så tillåter webbläsaren det inte. */ }

document.querySelector(".laga").addEventListener("change", () => {
  const done = boxes.flatMap((box, n) => (box.checked ? [n] : []));
  try { localStorage.setItem(KEY, JSON.stringify({ name, done })); } catch { /* Bockarna syns ändå. */ }
});

// Håller skärmen tänd. Det går bara över https.
async function stayAwake() {
  try { if (!document.hidden) await navigator.wakeLock?.request("screen"); } catch { /* Till exempel vid låg batterinivå. */ }
}

stayAwake();
document.addEventListener("visibilitychange", stayAwake);
