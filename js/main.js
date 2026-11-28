/**
 * Rombines Dental Clinic - Main Landing Page Controller
 * Manages service detail modals, announcements, events, and interactive UI components.
 */

const ROMBINES_CONFIG = {
  clinicName: "Rombines Dental Clinic",
  tagline: "Confident care for every smile",
  contact: {
    address: "National Highway Tinago, Bayawan City",
    email: "rombines.dental.clinic.bayawan@gmail.com",
    phone: "09654851397",
    hours: "Mon - Sat: 8:00 AM - 5:00 PM | Sun: Closed"
  },
  services: {
    preventive: {
      title: "Preventive care",
      description: "Routine check-ups, gentle hygiene scaling, digital diagnostics, and proactive oral health planning to protect your natural smile.",
      details: "Our preventive care programs emphasize comfort, thoroughness, and education. We provide gentle cleanings, comprehensive gum health evaluations, low-radiation digital imaging, and customized home-care advice to stop complications before they start."
    },
    restorative: {
      title: "Restorative dentistry",
      description: "A comfortable, considered approach to discussing restorative options, crowns, fillings, and dental care planning.",
      details: "From tooth-colored composite restorations and custom porcelain crowns to modern bridge work and implants, we restore chewing function, structural strength, and natural aesthetics with minimally invasive techniques."
    },
    cosmetic: {
      title: "Cosmetic consultations",
      description: "Smile-focused consultations that begin with your aesthetic goals, dental alignment questions, and personalized options.",
      details: "Explore safe in-office whitening, subtle enamel contouring, porcelain veneers, and clear aligner consultations. Every cosmetic treatment plan starts with an honest discussion about your lifestyle, expectations, and budget."
    },
    emergency: {
      title: "Emergency care",
      description: "Prompt, reassuring guidance for urgent dental concerns, sudden pain, broken teeth, and immediate oral discomfort.",
      details: "Dental emergencies can feel overwhelming. We offer priority same-day emergency appointments to alleviate pain, treat fractures, manage acute infections, and stabilize dental trauma."
    }
  },
  announcements: [
    {
      title: "New Patient Consultations Open for Autumn 2026",
      description: "We are currently welcoming new individual and family patients. Online appointment requests are reviewed within 24 hours.",
      date: "October 2026",
      category: "Clinic update",
      cta: "Request an appointment",
      link: "#contact"
    },
    {
      title: "Gentle Preventive Care & Digital Diagnostic Upgrades",
      description: "We have upgraded our clinic with ultra-low radiation 3D imaging technology to ensure more comfortable, faster diagnostics.",
      date: "September 2026",
      category: "Technology",
      cta: "Explore preventive care",
      link: "#services"
    }
  ],
  events: [
    {
      title: "Community Oral Health Information Session",
      date: "Saturday, Oct 24, 2026",
      time: "10:00 AM - 11:30 AM",
      location: "Rombines Clinic Conference Room",
      description: "An open community morning exploring child dental development, gentle flossing habits, and preventing gum inflammation."
    },
    {
      title: "Cosmetic & Clear Aligner Open Day",
      date: "Thursday, Nov 12, 2026",
      time: "2:00 PM - 5:00 PM",
      location: "Main Clinic Lounge",
      description: "Meet with our cosmetic dentists for complimentary 15-minute consultations to review smile enhancement options and digital scan previews."
    }
  ]
};

// Global modal handling
const modalBackdrop = document.getElementById("detail-modal-backdrop");
const modal = document.getElementById("detail-modal");
const modalTitle = document.getElementById("modal-title");
const modalBody = document.getElementById("modal-body");
const modalActions = document.getElementById("modal-actions");
let lastFocusedElement = null;

function openModal(title, content, actions = []) {
  if (!modalBackdrop || !modal) return;

  lastFocusedElement = document.activeElement;
  modalTitle.textContent = title;
  modalBody.replaceChildren();

  if (typeof content === "string") {
    const p = document.createElement("p");
    p.textContent = content;
    modalBody.appendChild(p);
  } else {
    modalBody.appendChild(content);
  }

  modalActions.replaceChildren();
  actions.forEach((act) => modalActions.appendChild(act));

  modalBackdrop.classList.add("open");
  document.body.classList.add("menu-open");
  modal.focus();
}

function closeModal() {
  if (!modalBackdrop || !modalBackdrop.classList.contains("open")) return;
  modalBackdrop.classList.remove("open");
  document.body.classList.remove("menu-open");
  if (lastFocusedElement) lastFocusedElement.focus();
}

function createModalButton(label, className, handler) {
  const btn = document.createElement("button");
  btn.type = "button";
  btn.className = `btn ${className}`;
  btn.textContent = label;
  btn.addEventListener("click", handler);
  return btn;
}

// Attach event listeners when DOM loads
document.addEventListener("DOMContentLoaded", () => {
  const modalCloseBtn = document.getElementById("modal-close");
  if (modalCloseBtn) {
    modalCloseBtn.addEventListener("click", closeModal);
  }

  if (modalBackdrop) {
    modalBackdrop.addEventListener("click", (e) => {
      if (e.target === modalBackdrop) closeModal();
    });
  }

  // Service modal triggers
  document.querySelectorAll("[data-service]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const key = btn.dataset.service;
      const service = ROMBINES_CONFIG.services[key];
      if (!service) return;

      const contentBox = document.createElement("div");
      const p1 = document.createElement("p");
      p1.textContent = service.details || service.description;
      contentBox.appendChild(p1);

      openModal(service.title, contentBox, [
        createModalButton("Request an Appointment", "btn-primary", () => {
          closeModal();
          if (typeof window.openAppointmentModal === "function") {
            window.openAppointmentModal();
            const subjectInput = document.getElementById("contact-subject");
            if (subjectInput) {
              subjectInput.value = service.title;
              subjectInput.dispatchEvent(new Event("change"));
            }
          } else {
            const contactElem = document.getElementById("contact");
            if (contactElem) {
              contactElem.scrollIntoView({ behavior: "smooth" });
              const subjectInput = document.getElementById("contact-subject");
              if (subjectInput) subjectInput.value = service.title;
            } else {
              window.location.href = "contact.html?service=" + encodeURIComponent(service.title);
            }
          }
        }),
        createModalButton("Close", "btn-outline", closeModal)
      ]);
    });
  });

  renderAnnouncements();
  renderEvents();
  renderContactDetails();

  if (window.lucide) {
    window.lucide.createIcons();
  }
});

function renderAnnouncements() {
  const list = document.getElementById("announcement-list");
  if (!list) return;

  list.replaceChildren();
  if (!ROMBINES_CONFIG.announcements.length) {
    list.innerHTML = '<p class="state-message">There are no current announcements to share.</p>';
    return;
  }

  ROMBINES_CONFIG.announcements.forEach((item) => {
    const card = document.createElement("article");
    card.className = "content-card";
    card.innerHTML = `
      <div class="content-body">
        <span class="badge">${item.category}</span>
        <h3>${escapeHtml(item.title)}</h3>
        <p class="content-meta">${escapeHtml(item.date)}</p>
        <p class="announcement-description">${escapeHtml(item.description)}</p>
        <a class="text-action mt-2" href="${item.link || "#contact"}">
          ${item.cta || "Learn more"} <i data-lucide="arrow-right" style="width: 16px; height: 16px;"></i>
        </a>
      </div>
    `;
    list.appendChild(card);
  });
}

function renderEvents() {
  const list = document.getElementById("event-list");
  if (!list) return;

  list.replaceChildren();
  if (!ROMBINES_CONFIG.events.length) {
    list.innerHTML = '<p class="state-message">No clinic events are currently scheduled.</p>';
    return;
  }

  ROMBINES_CONFIG.events.forEach((item) => {
    const card = document.createElement("article");
    card.className = "content-card";
    card.innerHTML = `
      <div class="content-body">
        <span class="badge">Clinic Event</span>
        <h3>${escapeHtml(item.title)}</h3>
        <p class="content-meta">${escapeHtml(item.date)} · ${escapeHtml(item.time)}</p>
        <p>${escapeHtml(item.description)}</p>
        <button type="button" class="text-action mt-2 btn-view-event">
          Event Details <i data-lucide="arrow-up-right" style="width: 16px; height: 16px;"></i>
        </button>
      </div>
    `;

    card.querySelector(".btn-view-event").addEventListener("click", () => {
      const content = document.createElement("div");
      content.innerHTML = `
        <p>${escapeHtml(item.description)}</p>
        <div style="margin-top: 1rem; padding: 0.85rem; background: var(--secondary-soft); border-radius: var(--radius-sm); font-size: 0.88rem;">
          <p style="margin: 0; font-weight: 700; color: var(--primary);">📅 When: ${item.date} (${item.time})</p>
          <p style="margin: 0.25rem 0 0 0; color: var(--muted);">📍 Where: ${item.location}</p>
        </div>
      `;
      openModal(item.title, content, [
        createModalButton("Reserve a Place", "btn-primary", () => {
          closeModal();
          if (typeof window.openAppointmentModal === "function") {
            window.openAppointmentModal();
            const subject = document.getElementById("contact-subject");
            if (subject) {
              subject.value = "Event inquiry: " + item.title;
              subject.dispatchEvent(new Event("change"));
            }
          } else {
            const contactElem = document.getElementById("contact");
            if (contactElem) {
              contactElem.scrollIntoView({ behavior: "smooth" });
              const subject = document.getElementById("contact-subject");
              if (subject) subject.value = "Event inquiry: " + item.title;
            }
          }
        }),
        createModalButton("Close", "btn-outline", closeModal)
      ]);
      if (window.lucide) window.lucide.createIcons();
    });

    list.appendChild(card);
  });
}

function renderContactDetails() {
  const container = document.getElementById("contact-details");
  if (!container) return;

  const contact = ROMBINES_CONFIG.contact;
  container.innerHTML = `
    <div class="contact-row">
      <i data-lucide="map-pin"></i>
      <div>
        <strong>Address</strong>
        <span>${escapeHtml(contact.address)}</span>
      </div>
    </div>
    <div class="contact-row">
      <i data-lucide="phone"></i>
      <div>
        <strong>Phone</strong>
        <a href="tel:${contact.phone.replace(/[^0-9]/g, "")}">${escapeHtml(contact.phone)}</a>
      </div>
    </div>
    <div class="contact-row">
      <i data-lucide="mail"></i>
      <div>
        <strong>Email</strong>
        <a href="mailto:${contact.email}">${escapeHtml(contact.email)}</a>
      </div>
    </div>
    <div class="contact-row">
      <i data-lucide="clock-3"></i>
      <div>
        <strong>Office Hours</strong>
        <span>${escapeHtml(contact.hours)}</span>
      </div>
    </div>
  `;
}

function escapeHtml(str) {
  if (!str) return "";
  return String(str)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#039;");
}
