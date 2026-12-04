const toggle = document.getElementById("menu-toggle");
const sidebar = document.getElementById("workspace-nav");
const sidebarToggle = document.getElementById("sidebar-toggle");
const menuBackdrop = document.getElementById("menu-backdrop");
const shell = document.querySelector(".shell");
const searchLink = document.getElementById("global-search-link");
if (searchLink) {
  document.addEventListener("keydown", (event) => {
    if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") {
      event.preventDefault();
      const field = document.getElementById("global-search-input");
      if (field) field.focus();
      else window.location.assign(searchLink.href);
    }
  });
}

function setMenu(open) {
  sidebar.classList.toggle("open", open);
  toggle.setAttribute("aria-expanded", String(open));
  if (menuBackdrop) menuBackdrop.hidden = !open;
  if (open) (sidebar.querySelector("nav a[aria-current]") || sidebar.querySelector("nav a"))?.focus();
}

if (sidebarToggle && shell) {
  const updateSidebar = (collapsed) => {
    shell.classList.toggle("collapsed", collapsed);
    sidebarToggle.setAttribute("aria-expanded", String(!collapsed));
    sidebarToggle.textContent = collapsed ? "Expand sidebar" : "Collapse sidebar";
  };
  updateSidebar(localStorage.getItem("costra-sidebar") === "collapsed");
  sidebarToggle.addEventListener("click", () => {
    const collapsed = !shell.classList.contains("collapsed");
    updateSidebar(collapsed);
    localStorage.setItem("costra-sidebar", collapsed ? "collapsed" : "expanded");
  });
}

if (toggle && sidebar) {
  toggle.addEventListener("click", () => setMenu(!sidebar.classList.contains("open")));
  menuBackdrop?.addEventListener("click", () => {
    setMenu(false);
    toggle.focus();
  });
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && sidebar.classList.contains("open")) {
      setMenu(false);
      toggle.focus();
    }
  });
}

const password = document.getElementById("id_password");
const visibility = document.getElementById("password-visibility");
if (password && visibility) {
  visibility.hidden = false;
  visibility.addEventListener("click", () => {
    const show = password.type === "password";
    password.type = show ? "text" : "password";
    visibility.textContent = show ? "Hide password" : "Show password";
  });
}

const lines = document.querySelector("[data-lines]");
if (lines) {
  const add = lines.querySelector("[data-add-line]");
  const total = lines.querySelector("[name='lines-TOTAL_FORMS']");
  const maximum = Number(lines.querySelector("[name='lines-MAX_NUM_FORMS']").value);
  const template = lines.querySelector("[data-line-template]");
  const list = lines.querySelector("[data-line-list]");
  add.hidden = false;
  add.disabled = Number(total.value) >= maximum;
  add.addEventListener("click", () => {
    const count = Number(total.value);
    if (count >= maximum) return;
    list.insertAdjacentHTML("beforeend", template.innerHTML.replaceAll("__prefix__", String(count)));
    total.value = count + 1;
    list.lastElementChild.querySelector("select").focus();
    add.disabled = count + 1 >= maximum;
  });
}

const imageInput = document.querySelector("[data-product-image]");
if (imageInput) {
  const preview = document.createElement("img");
  preview.className = "product-image";
  preview.alt = "Selected product image";
  preview.hidden = true;
  imageInput.closest("p").after(preview);
  let previewUrl;
  imageInput.addEventListener("change", () => {
    if (previewUrl) URL.revokeObjectURL(previewUrl);
    const selected = imageInput.files[0];
    preview.hidden = !selected;
    if (selected) {
      previewUrl = URL.createObjectURL(selected);
      preview.src = previewUrl;
    } else {
      preview.removeAttribute("src");
    }
  });
}

const printDocument = document.getElementById("print-document");
if (printDocument) {
  printDocument.hidden = false;
  printDocument.addEventListener("click", () => window.print());
}

document.querySelectorAll(".report-filters").forEach((form) => {
  const preset = form.querySelector("select[name='preset']");
  if (!preset) return;
  const dates = form.querySelectorAll("[data-custom-date]");
  const updateDates = () => {
    dates.forEach((date) => {
      date.hidden = preset.value !== "custom" && !date.hasAttribute("data-field-error");
    });
  };
  preset.addEventListener("change", updateDates);
  updateDates();
});

const catalogSwitch = document.querySelector("[data-catalog-switch]");
const catalog = document.getElementById("catalog-records");
if (catalogSwitch && catalog) {
  const choices = catalogSwitch.querySelectorAll("[data-mode]");
  const showCatalog = (mode) => {
    catalog.classList.toggle("catalog-grid", mode === "grid");
    catalog.classList.toggle("catalog-table", mode === "table");
    choices.forEach((choice) => choice.setAttribute("aria-pressed", String(choice.dataset.mode === mode)));
  };
  showCatalog(localStorage.getItem("costra-catalog-view") === "table" ? "table" : "grid");
  catalogSwitch.hidden = false;
  choices.forEach((choice) => choice.addEventListener("click", () => {
    showCatalog(choice.dataset.mode);
    localStorage.setItem("costra-catalog-view", choice.dataset.mode);
  }));
}
