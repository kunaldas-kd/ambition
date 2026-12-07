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

    // Eye toggle button (Show / Hide Password) for every password input across the site
    document.querySelectorAll("input[type='password']").forEach((input) => {
        if (input.dataset.pwEnhanced === "1") return;
        input.dataset.pwEnhanced = "1";
        if (!input.classList.contains("form-control")) {
            input.classList.add("form-control");
        }

        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "btn btn-outline-secondary amb-pw-toggle";
        btn.setAttribute("aria-label", "Show password");
        btn.setAttribute("aria-pressed", "false");
        btn.title = "Show password";
        btn.innerHTML = '<i class="fa-regular fa-eye" aria-hidden="true"></i>';

        const existingGroup = input.closest(".input-group");
        if (existingGroup) {
            existingGroup.appendChild(btn);
        } else {
            const group = document.createElement("div");
            group.className = "input-group amb-pw-group";
            input.parentNode.insertBefore(group, input);
            group.appendChild(input);
            group.appendChild(btn);
        }

        btn.addEventListener("click", () => {
            const showing = input.type === "text";
            input.type = showing ? "password" : "text";
            btn.setAttribute("aria-pressed", showing ? "false" : "true");
            btn.setAttribute("aria-label", showing ? "Show password" : "Hide password");
            btn.title = showing ? "Show password" : "Hide password";
            btn.innerHTML = showing
                ? '<i class="fa-regular fa-eye" aria-hidden="true"></i>'
                : '<i class="fa-regular fa-eye-slash" aria-hidden="true"></i>';
        });
    });
});
