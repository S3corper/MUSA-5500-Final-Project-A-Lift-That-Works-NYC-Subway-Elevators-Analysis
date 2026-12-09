const sidebar = document.querySelector(".reading-sidebar");
const sections = sidebar.querySelector(".section-menu");
const desktop = window.matchMedia("(min-width: 64rem)");
const links = Array.from(sections.querySelectorAll("a"), (link) => ({
  link,
  target: document.getElementById(link.hash.slice(1)),
})).filter(({ target }) => target);

let currentLink;
let pendingFrame;

function highlightCurrentSection() {
  pendingFrame = undefined;
  const readingStart = desktop.matches ? 24 : sidebar.offsetHeight + 24;
  let current = links[0];

  for (const item of links) {
    if (item.target.getBoundingClientRect().top > readingStart) break;
    current = item;
  }

  const pageEnd = document.documentElement.scrollHeight - window.innerHeight;
  if (window.scrollY >= pageEnd - 2) current = links.at(-1);

  if (current.link !== currentLink) {
    currentLink?.removeAttribute("aria-current");
    currentLink = current.link;
    currentLink.setAttribute("aria-current", "location");
  }
}

function scheduleHighlight() {
  pendingFrame ??= window.requestAnimationFrame(highlightCurrentSection);
}

function setMenuLayout() {
  sections.open = desktop.matches;
  scheduleHighlight();
}

sections.addEventListener("click", (event) => {
  const link = event.target.closest("a");
  if (!link || desktop.matches) return;

  const selected = links.find((item) => item.link === link);
  const title = selected?.target.querySelector("h1, h2, h3");
  sections.open = false;
  if (title) {
    window.requestAnimationFrame(() => {
      title.tabIndex = -1;
      title.focus({ preventScroll: true });
    });
  }
});

sections.addEventListener("keydown", (event) => {
  if (event.key === "Escape" && sections.open) {
    sections.open = false;
    sections.querySelector("summary").focus();
  }
});

window.addEventListener("scroll", scheduleHighlight, { passive: true });
window.addEventListener("resize", scheduleHighlight);
window.addEventListener("hashchange", scheduleHighlight);
desktop.addEventListener("change", setMenuLayout);
setMenuLayout();
