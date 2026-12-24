// Show the evidence that belongs to the selected number.
const buttons = [...document.querySelectorAll("button[aria-controls]")];
function select(id) {
  for (const section of document.querySelectorAll("aside section")) section.hidden = section.id !== id;
  for (const button of buttons) button.setAttribute("aria-pressed", button.getAttribute("aria-controls") === id);
}
for (const button of buttons) {
  button.addEventListener("click", () => {
    select(button.getAttribute("aria-controls"));
    if (button.classList.contains("problem")) {
      const cell = document.querySelector(`table [aria-controls="${button.getAttribute("aria-controls")}"]`);
      const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;
      cell?.scrollIntoView({ block: "center", inline: "center", behavior: calm ? "auto" : "smooth" });
    }
  });
}
const shown = document.querySelector("aside section:not([hidden])");
if (shown) select(shown.id);
