/**
 * Rombines Dental Clinic - Navigation Controller
 * Handles mobile menu toggle, scrollspy, active link states, and auth state in navigation.
 */

document.addEventListener("DOMContentLoaded", () => {
  const menuToggle = document.getElementById("menu-toggle");
  const mobileMenu = document.getElementById("mobile-menu");
  const siteHeader = document.querySelector(".site-header");

  // Sticky header shadow effect
  if (siteHeader) {
    const handleScroll = () => {
      if (window.scrollY > 20) {
        siteHeader.classList.add("scrolled");
      } else {
        siteHeader.classList.remove("scrolled");
      }
    };
    window.addEventListener("scroll", handleScroll, { passive: true });
    handleScroll();
  }

  // Mobile menu open / close
  function closeMenu() {
    if (!mobileMenu || !menuToggle) return;
    mobileMenu.classList.remove("open");
    document.body.classList.remove("menu-open");
    menuToggle.setAttribute("aria-expanded", "false");
    menuToggle.setAttribute("aria-label", "Open navigation menu");
  }

  function openMenu() {
    if (!mobileMenu || !menuToggle) return;
    mobileMenu.classList.add("open");
    document.body.classList.add("menu-open");
    menuToggle.setAttribute("aria-expanded", "true");
    menuToggle.setAttribute("aria-label", "Close navigation menu");
  }

  if (menuToggle && mobileMenu) {
    menuToggle.addEventListener("click", () => {
      const isOpen = mobileMenu.classList.contains("open");
      if (isOpen) {
        closeMenu();
      } else {
        openMenu();
      }
    });

    mobileMenu.querySelectorAll("a").forEach((link) => {
      link.addEventListener("click", closeMenu);
    });
  }

  // Close menus on Escape key
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape") {
      closeMenu();
    }
  });

  // Scrollspy for in-page section links
  const navLinks = Array.from(document.querySelectorAll(".desktop-nav .nav-link, .mobile-panel .nav-link"));
  const sectionIds = ["home", "about", "services", "how-it-works", "faq", "announcements", "events", "contact"];
  const observedSections = sectionIds
    .map((id) => document.getElementById(id))
    .filter(Boolean);

  if (observedSections.length > 0 && "IntersectionObserver" in window) {
    const observer = new IntersectionObserver(
      (entries) => {
        entries.forEach((entry) => {
          if (entry.isIntersecting) {
            const currentId = "#" + entry.target.id;
            navLinks.forEach((link) => {
              const href = link.getAttribute("href");
              if (href === currentId || (href && href.endsWith(currentId))) {
                link.classList.add("active");
              } else if (href && href.startsWith("#")) {
                link.classList.remove("active");
              }
            });
          }
        });
      },
      { rootMargin: "-25% 0px -55% 0px", threshold: 0.05 }
    );

    observedSections.forEach((sec) => observer.observe(sec));
  }

  // Smooth scroll and focus helper for Book an Appointment buttons
  document.querySelectorAll('a[href="#contact"]').forEach((btn) => {
    btn.addEventListener("click", () => {
      setTimeout(() => {
        const nameField = document.getElementById("contact-name");
        if (nameField) nameField.focus();
      }, 400);
    });
  });

  // Update Navigation based on User Authentication State
  updateNavigationAuth();
});

/**
 * Updates navigation buttons based on whether user is logged in
 */
function updateNavigationAuth() {
  const desktopActions = document.querySelector(".nav-actions");
  const mobileActions = document.querySelector(".mobile-actions");
  if (!desktopActions && !mobileActions) return;

  const currentUser = window.rombinesAuth ? window.rombinesAuth.getCurrentUser() : null;

  if (currentUser) {
    const userInitials = (currentUser.name || "User")
      .split(" ")
      .map((n) => n[0])
      .join("")
      .substring(0, 2)
      .toUpperCase();

    if (desktopActions) {
      desktopActions.innerHTML = `
        <a href="dashboard.html" class="user-nav-badge" title="Go to Patient Portal">
          <span class="nav-avatar">${userInitials}</span>
          <span>${currentUser.name ? currentUser.name.split(" ")[0] : "Portal"}</span>
        </a>
        <a href="#contact" class="btn btn-coral btn-sm nav-book-btn">Book Appointment</a>
        <button type="button" class="nav-action" onclick="window.rombinesAuth.signOut()">Sign Out</button>
      `;
    }

    if (mobileActions) {
      mobileActions.innerHTML = `
        <a href="#contact" class="btn btn-coral">Book an Appointment</a>
        <a href="dashboard.html" class="btn btn-primary">Patient Portal (${currentUser.name})</a>
        <button type="button" class="btn btn-outline" onclick="window.rombinesAuth.signOut()">Sign Out</button>
      `;
    }
  } else {
    if (desktopActions) {
      desktopActions.innerHTML = `
        <a href="signin.html" class="nav-action" data-auth-action="signin">Sign In</a>
        <a href="#contact" class="btn btn-coral btn-sm nav-book-btn">Book an Appointment</a>
      `;
    }

    if (mobileActions) {
      mobileActions.innerHTML = `
        <a href="#contact" class="btn btn-coral">Book an Appointment</a>
        <a href="signin.html" class="btn btn-outline">Sign In</a>
        <a href="signup.html" class="btn btn-primary">Sign Up</a>
      `;
    }
  }
}

// Export for global access
window.updateNavigationAuth = updateNavigationAuth;
