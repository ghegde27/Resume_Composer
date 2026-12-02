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

document.addEventListener("click", async (event) => {
  const button = event.target.closest("[data-suggest], [data-suggestion-accept], [data-suggestion-reject]");
  if (!button) return;

  const widget = button.closest("[data-suggestion]");
  const field = widget.querySelector("textarea");
  const status = widget.querySelector("[data-suggestion-status]");
  const review = widget.querySelector("[data-suggestion-review]");
  const suggestion = widget.querySelector("[data-suggestion-text]");

  if (button.hasAttribute("data-suggestion-accept")) {
    if (!suggestion.value.trim()) {
      status.textContent = "Enter suggested text before accepting.";
      suggestion.focus();
      return;
    }
    review.hidden = true;
    field.focus();
    if (field.value !== review.dataset.source) {
      status.textContent = "The text changed. Request a new suggestion.";
      return;
    }
    field.value = suggestion.value;
    field.dispatchEvent(new Event("input", { bubbles: true }));
    status.textContent = "Suggestion accepted. Apply changes to update the preview.";
    return;
  }

  if (button.hasAttribute("data-suggestion-reject")) {
    review.hidden = true;
    widget.querySelector("[data-suggest]").focus();
    status.textContent = "Suggestion rejected.";
    return;
  }

  review.hidden = true;
  const source = field.value;
  if (!source.trim()) {
    status.textContent = "Enter resume text first.";
    field.focus();
    return;
  }
  const body = new FormData();
  body.set("csrf_token", field.form.elements.csrf_token.value);
  body.set("kind", widget.dataset.suggestion);
  body.set("text", source);
  button.disabled = true;
  status.textContent = "Generating a suggestion…";
  try {
    const response = await fetch(widget.dataset.suggestionUrl, { method: "POST", body });
    const result = await response.json();
    if (!response.ok) {
      status.textContent = result.error || "Could not generate a suggestion. Try again.";
    } else if (field.value !== source) {
      status.textContent = "The text changed. Request a new suggestion.";
    } else {
      suggestion.value = result.suggestion;
      review.dataset.source = source;
      review.hidden = false;
      status.textContent = "Suggestion ready to review.";
    }
  } catch {
    status.textContent = "Could not generate a suggestion. Try again.";
  } finally {
    button.disabled = false;
  }
});
