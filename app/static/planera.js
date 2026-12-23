// Visar bara matlådeval för de dagar som är valda i kalendern, och hur många dagar det blev.
const form = document.querySelector("#planera");
const boxes = form.querySelector("#lador"), amount = form.querySelector("#antal");

function update() {
  const days = [...form.querySelectorAll("[name=dag]:checked")].map((input) => input.value);
  const max = Number(form.dataset.max);
  for (const input of form.querySelectorAll("[name=lada]")) input.closest("label").hidden = !days.includes(input.value);
  if (boxes) {
    boxes.hidden = !days.length;
    amount.hidden = ![...boxes.querySelectorAll(":checked")].some((input) => days.includes(input.value));
  }
  form.querySelector("button[type=submit]").disabled = !days.length || days.length > max;
  form.querySelector("#valda-dagar").textContent = !days.length ? "Välj minst en dag. "
    : days.length > max ? `Högst ${max} dagar åt gången, ni har valt ${days.length}. `
      : `${days.length} ${days.length === 1 ? "dag vald" : "dagar valda"}. `;
}

form.addEventListener("change", update);
update();
