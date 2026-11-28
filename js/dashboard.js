/**
 * Rombines Dental Clinic - Patient Dashboard Controller
 * Manages patient session verification, appointment viewing, booking, and profile metrics.
 */

document.addEventListener("DOMContentLoaded", async () => {
  if (!window.rombinesAuth) return;

  // Protect route
  const isAuthed = window.rombinesAuth.requireAuth("signin.html");
  if (!isAuthed) return;

  const currentUser = window.rombinesAuth.getCurrentUser();
  renderUserProfile(currentUser);
  await renderAppointments(currentUser);
  initQuickBookingForm(currentUser);

  if (window.lucide) {
    window.lucide.createIcons();
  }
});

/**
 * Populates user details into dashboard elements
 */
function renderUserProfile(user) {
  if (!user) return;

  const userInitials = (user.name || "User")
    .split(" ")
    .map((n) => n[0])
    .join("")
    .substring(0, 2)
    .toUpperCase();

  const nameElem = document.getElementById("dash-user-name");
  const greetingElem = document.getElementById("dash-greeting");
  const idElem = document.getElementById("dash-user-id");
  const emailElem = document.getElementById("dash-user-email");
  const phoneElem = document.getElementById("dash-user-phone");
  const avatarElem = document.getElementById("dash-user-avatar");

  if (nameElem) nameElem.textContent = user.name || "Patient";
  if (greetingElem) greetingElem.textContent = "Welcome back, " + (user.name ? user.name.split(" ")[0] : "Patient");
  if (idElem) idElem.textContent = "Patient ID: " + (user.id || "PT-2026-NEW");
  if (emailElem) emailElem.textContent = user.email || "patient@rombines.com";
  if (phoneElem) phoneElem.textContent = user.phone || "Not provided";
  if (avatarElem) avatarElem.textContent = userInitials;
}

/**
 * Displays user's appointments and updates metrics
 */
async function renderAppointments(user) {
  const container = document.getElementById("dash-appointments-list");
  if (!container || !window.rombinesForms) return;

  const allAppointments = await window.rombinesForms.getAppointments();
  // Filter appointments for this user (or match by email or demo account)
  const userAppointments = allAppointments.filter((apt) => {
    if (!user || !user.email) return true;
    return !apt.email || apt.email.toLowerCase() === user.email.toLowerCase() || user.email === "patient@rombines.com";
  });

  // Update metrics
  const totalCount = userAppointments.length;
  const upcomingCount = userAppointments.filter((a) => a.status === "Confirmed").length;
  const pendingCount = userAppointments.filter((a) => a.status === "Pending").length;

  const metricTotal = document.getElementById("metric-total");
  const metricUpcoming = document.getElementById("metric-upcoming");
  const metricPending = document.getElementById("metric-pending");

  if (metricTotal) metricTotal.textContent = totalCount;
  if (metricUpcoming) metricUpcoming.textContent = upcomingCount;
  if (metricPending) metricPending.textContent = pendingCount;

  if (userAppointments.length === 0) {
    container.innerHTML = `
      <div class="state-message">
        <p>You have no active appointment requests.</p>
        <button type="button" class="btn btn-outline mt-2" onclick="openBookingModal()">Request an Appointment</button>
      </div>
    `;
    return;
  }

  container.innerHTML = "";
  userAppointments.forEach((apt) => {
    const item = document.createElement("article");
    item.className = "appointment-item";

    const dateParts = apt.date ? apt.date.split("-") : ["2026", "10", "15"];
    const day = dateParts.length === 3 ? dateParts[2] : "15";
    const month = dateParts.length === 3 ? getMonthAbbrev(parseInt(dateParts[1], 10)) : "OCT";

    const statusClass =
      apt.status === "Confirmed"
        ? "status-confirmed"
        : apt.status === "Pending"
        ? "status-review"
        : "status-completed";

    item.innerHTML = `
      <div class="appointment-meta">
        <div class="appointment-date-badge">
          <div class="date-day">${day}</div>
          <div class="date-month">${month}</div>
        </div>
        <div class="appointment-details">
          <h4>${escapeHtml(apt.subject || "Dental Appointment")}</h4>
          <p>${escapeHtml(apt.message || "Consultation with Rombines Clinic Team")}</p>
          <p style="font-size: 0.78rem; color: var(--secondary); margin-top: 0.25rem;">
            Ref: ${apt.id} · Preferred: ${escapeHtml(apt.date || "Scheduled")} (${escapeHtml(apt.time || "TBD")})
          </p>
        </div>
      </div>
      <div class="appointment-status-wrap">
        <span class="status-pill ${statusClass}">${apt.status}</span>
        <button type="button" class="btn btn-outline" style="min-height: 2.2rem; padding: 0.4rem 0.75rem; font-size: 0.78rem;" onclick="cancelAppointment('${apt.id}')">
          Cancel
        </button>
      </div>
    `;

    container.appendChild(item);
  });
}

function getMonthAbbrev(monthIndex) {
  const months = ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"];
  return months[monthIndex - 1] || "DATE";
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

/**
 * Handles appointment cancellation
 */
window.cancelAppointment = function (appointmentId) {
  if (!confirm("Are you sure you wish to cancel this appointment request (" + appointmentId + ")?")) {
    return;
  }

  const all = window.rombinesForms.getAppointments();
  const updated = all.filter((a) => a.id !== appointmentId);
  localStorage.setItem(window.rombinesForms.APPOINTMENTS_KEY, JSON.stringify(updated));

  const currentUser = window.rombinesAuth.getCurrentUser();
  await renderAppointments(currentUser);
};

/**
 * Quick booking modal within dashboard
 */
function initQuickBookingForm(user) {
  const form = document.getElementById("dash-booking-form");
  if (!form) return;

  form.addEventListener("submit", (e) => {
    e.preventDefault();
    const serviceSelect = document.getElementById("dash-booking-service");
    const dateInput = document.getElementById("dash-booking-date");
    const notesInput = document.getElementById("dash-booking-notes");

    if (!serviceSelect.value) {
      alert("Please select a care service.");
      return;
    }

    window.rombinesForms.saveAppointment({
      name: user.name,
      email: user.email,
      subject: serviceSelect.value,
      message: notesInput.value.trim() || "Appointment request submitted from Patient Portal.",
      date: dateInput.value || "2026-10-20",
      time: "Morning (09:00 - 12:00)"
    });

    form.reset();
    closeBookingModal();
    renderAppointments(user);
    alert("Your appointment request has been scheduled and is under review!");
  });
}

window.openBookingModal = function () {
  const modal = document.getElementById("booking-modal-backdrop");
  if (modal) modal.classList.add("open");
};

window.closeBookingModal = function () {
  const modal = document.getElementById("booking-modal-backdrop");
  if (modal) modal.classList.remove("open");
};
