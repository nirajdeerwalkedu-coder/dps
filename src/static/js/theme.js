/* Light / dark mode, remembered on this device. */
const saved = localStorage.getItem("theme") || "light";
document.documentElement.dataset.theme = saved;

document.addEventListener("DOMContentLoaded", () => {
  for (const button of document.querySelectorAll("[data-theme-toggle]")) {
    button.addEventListener("click", () => {
      const next = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
      document.documentElement.dataset.theme = next;
      localStorage.setItem("theme", next);
    });
  }
});

// The top bar slides away while scrolling down and returns when scrolling up
let lastY = 0;
addEventListener("scroll", () => {
  const header = document.querySelector(".site-header");
  if (header) header.classList.toggle("away", scrollY > lastY && scrollY > 80);
  lastY = scrollY;
}, { passive: true });
