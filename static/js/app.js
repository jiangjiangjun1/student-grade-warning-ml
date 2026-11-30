const sidebar = document.querySelector("#appSidebar");
const backdrop = document.querySelector("[data-sidebar-backdrop]");
const sidebarToggle = document.querySelector("[data-sidebar-toggle]");

function closeSidebar() {
  sidebar?.classList.remove("open");
  backdrop?.classList.remove("open");
}

sidebarToggle?.addEventListener("click", () => {
  sidebar?.classList.toggle("open");
  backdrop?.classList.toggle("open");
});

backdrop?.addEventListener("click", closeSidebar);

document.querySelectorAll("[data-password-toggle]").forEach((button) => {
  button.addEventListener("click", () => {
    const input = document.querySelector(button.dataset.passwordToggle);
    if (!input) return;
    input.type = input.type === "password" ? "text" : "password";
    button.setAttribute(
      "aria-label",
      input.type === "password" ? "显示密码" : "隐藏密码"
    );
  });
});

document.querySelectorAll("form[data-confirm]").forEach((form) => {
  form.addEventListener("submit", (event) => {
    if (!window.confirm(form.dataset.confirm)) {
      event.preventDefault();
    }
  });
});
