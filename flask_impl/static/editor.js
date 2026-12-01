document.addEventListener("click", (event) => {
  const add = event.target.closest("[data-add]");
  if (add) {
    const group = add.closest("[data-entries]");
    const entry = group.querySelector("template").content.cloneNode(true);
    const firstInput = entry.querySelector("input");
    group.querySelector("[data-list]").append(entry);
    firstInput.focus();
  }

  const remove = event.target.closest("[data-remove]");
  if (remove) {
    const entry = remove.closest("[data-entry]");
    const addButton = entry.closest("[data-entries]").querySelector("[data-add]");
    entry.remove();
    addButton.focus();
  }
});

document.addEventListener("submit", (event) => {
  const message = event.target.dataset.confirm;
  if (message && !window.confirm(message)) {
    event.preventDefault();
  }
});

document.addEventListener("input", (event) => {
  if (!["experience_from", "experience_to"].includes(event.target.name)) {
    return;
  }
  const entry = event.target.closest("[data-entry]");
  const start = entry.querySelector('[name="experience_from"]');
  const end = entry.querySelector('[name="experience_to"]');
  end.min = start.value;
});
