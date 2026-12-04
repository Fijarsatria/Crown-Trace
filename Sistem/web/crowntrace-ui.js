"use strict";

const systemTheme = matchMedia("(prefers-color-scheme: dark)");
const reducedMotion = matchMedia("(prefers-reduced-motion: reduce)");
addEventListener("pageswap", event => {
  if (reducedMotion.matches) event.viewTransition?.skipTransition();
});
addEventListener("pagereveal", event => {
  if (!event.viewTransition) return;
  if (reducedMotion.matches) event.viewTransition.skipTransition();
  else document.documentElement.classList.add("page-arrived");
});
let chosenTheme;
try {
  chosenTheme = localStorage.getItem("crowntrace-theme");
} catch {
  chosenTheme = null;
}

function applyTheme() {
  const dark = chosenTheme === "dark" || (chosenTheme !== "light" && systemTheme.matches);
  document.documentElement.dataset.theme = dark ? "dark" : "light";
  document.querySelector('meta[name="theme-color"]')?.setAttribute("content", dark ? "#15231d" : "#f5f7f2");
  for (const button of document.querySelectorAll(".theme-toggle")) {
    button.setAttribute("aria-pressed", String(dark));
    button.title = dark ? "Beralih ke mode terang" : "Beralih ke mode gelap";
    button.querySelector("use").setAttribute("href", "/crowntrace-icons.svg#" + (dark ? "sun" : "moon"));
  }
}

applyTheme();
systemTheme.addEventListener("change", applyTheme);

document.addEventListener("DOMContentLoaded", () => {
  applyTheme();
  for (const button of document.querySelectorAll(".theme-toggle")) {
    button.addEventListener("click", () => {
      chosenTheme = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
      try {
        localStorage.setItem("crowntrace-theme", chosenTheme);
      } catch {
        // The active page can still switch themes when browser storage is blocked.
      }
      applyTheme();
    });
  }
  setupLanding();
});

function setupLanding() {
  const heroMap = document.getElementById("hero-map");
  if (!heroMap) return;
  const buttons = [...heroMap.querySelectorAll("[data-hero-view]")];
  const slider = document.getElementById("hero-reveal");
  function revealCrowns(value, direct = false) {
    const view = value === 0 ? "photo" : value === 100 ? "crowns" : "compare";
    heroMap.toggleAttribute("data-scrubbing", direct);
    heroMap.dataset.view = view;
    heroMap.style.setProperty("--reveal", value + "%");
    slider.value = value;
    slider.setAttribute("aria-valuetext", value + "% lapisan tajuk terlihat");
    for (const button of buttons) {
      button.setAttribute("aria-pressed", String(button.dataset.heroView === view));
    }
  }
  slider.addEventListener("input", () => revealCrowns(slider.valueAsNumber, true));
  revealCrowns(slider.valueAsNumber);
  for (const button of buttons) {
    button.addEventListener("click", () => revealCrowns(button.dataset.heroView === "photo" ? 0 : 100));
  }
  if ("IntersectionObserver" in window && !reducedMotion.matches) {
    document.documentElement.classList.add("has-reveal");
    const reveal = new IntersectionObserver(entries => {
      for (const entry of entries) {
        if (entry.isIntersecting) {
          entry.target.classList.add("revealed");
          reveal.unobserve(entry.target);
        }
      }
    }, {threshold: 0, rootMargin: "0px 0px 7% 0px"});
    document.querySelectorAll("[data-reveal]").forEach(section => reveal.observe(section));
  }
}

function traceIcon(name) {
  const namespace = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(namespace, "svg");
  const use = document.createElementNS(namespace, "use");
  svg.classList.add("icon");
  svg.setAttribute("aria-hidden", "true");
  use.setAttribute("href", "/crowntrace-icons.svg#" + name);
  svg.append(use);
  return svg;
}
