// AMBITION Government Job Academy - UI Helpers & Accessibility Enhancements
document.addEventListener("DOMContentLoaded", () => {
    // Auto-close mobile navbar when a link inside it is clicked
    const navCollapse = document.getElementById("ambMainNav");
    if (navCollapse && window.bootstrap) {
        navCollapse.querySelectorAll("a.nav-link").forEach((link) => {
            link.addEventListener("click", () => {
                if (navCollapse.classList.contains("show")) {
                    const instance = window.bootstrap.Collapse.getInstance(navCollapse);
                    if (instance) instance.hide();
                }
            });
        });
    }

    // Confirm buttons with data-confirm attribute
    document.querySelectorAll("[data-confirm]").forEach((el) => {
        el.addEventListener("click", (e) => {
            const msg = el.getAttribute("data-confirm");
            if (msg && !window.confirm(msg)) {
                e.preventDefault();
            }
        });
    });

    // Loading state feedback for non-AJAX submit buttons
    document.querySelectorAll("form[data-loading-submit]").forEach((form) => {
        form.addEventListener("submit", () => {
            const btn = form.querySelector("button[type='submit']");
            if (btn) {
                btn.disabled = true;
                btn.dataset.origText = btn.innerHTML;
                btn.innerHTML = '<span class="spinner-border spinner-border-sm me-2" role="status" aria-hidden="true"></span>Processing...';
            }
        });
    });
});
