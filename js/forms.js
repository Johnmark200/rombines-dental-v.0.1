/**
 * Rombines Dental Clinic - Forms & Appointment Handler
 * Validates submissions, saves appointments locally (so they appear in the patient portal),
 * and provides backward-compatible hooks for external SDKs.
 */

class FormsService {
  constructor() {
    this.APPOINTMENTS_KEY = "rombines_appointments_v1";
    this.initDefaultAppointments();
  }

  initDefaultAppointments() {
    if (!localStorage.getItem(this.APPOINTMENTS_KEY)) {
      const initial = [
        {
          id: "APT-9102",
          name: "Eleanor Vance",
          email: "patient@rombines.com",
          phone: "+1 (555) 234-5678",
          subject: "Routine Cleaning & Consultation",
          message: "Looking to schedule a routine dental checkup and oral cleaning.",
          date: "2026-10-14",
          time: "Morning (9:00 AM - 12:00 PM)",
          status: "Confirmed",
          createdAt: "2026-09-20T10:00:00.000Z"
        }
      ];
      localStorage.setItem(this.APPOINTMENTS_KEY, JSON.stringify(initial));
    }
  }

  async getAppointments() {
    try {
      const response = await fetch('/appointments/', {
        headers: { 'Accept': 'application/json' }
      });
      if (response.ok) {
        // Assume API returns JSON
        return await response.json();
      }
    } catch (e) {
      console.error(e);
    }
    return [];
  }

  async saveAppointment(record) {
    const response = await fetch('/appointments/create/', {
        method: 'POST',
        headers: {
            'Content-Type': 'application/json',
            'X-CSRFToken': this.getCookie('csrftoken') || ''
        },
        body: JSON.stringify(record)
    });
    if (!response.ok) {
        throw new Error('Failed to save appointment');
    }
    return await response.json();
  }
  
  getCookie(name) {
    let cookieValue = null;
    if (document.cookie && document.cookie !== '') {
        const cookies = document.cookie.split(';');
        for (let i = 0; i < cookies.length; i++) {
            const cookie = cookies[i].trim();
            if (cookie.substring(0, name.length + 1) === (name + '=')) {
                cookieValue = decodeURIComponent(cookie.substring(name.length + 1));
                break;
            }
        }
    }
    return cookieValue;
  }

  /**
   * Initializes contact & appointment forms on the current page
   */
  initContactForm(formSelector = "#contact-form") {
    const form = document.querySelector(formSelector);
    if (!form) return;

    const submitBtn = form.querySelector('button[type="submit"]');
    const errorAlert = form.querySelector(".form-alert.error") || document.getElementById("form-error");
    const successAlert = form.querySelector(".form-alert.success") || document.getElementById("form-success");

    const setAlert = (type, message) => {
      if (errorAlert) errorAlert.classList.remove("show");
      if (successAlert) successAlert.classList.remove("show");

      const target = type === "error" ? errorAlert : successAlert;
      if (target) {
        target.textContent = message;
        target.classList.add("show");
        target.scrollIntoView({ behavior: "smooth", block: "nearest" });
      }
    };

    // Set min date on date input to today to prevent past bookings
    const dateInput = form.querySelector('input[type="date"]');
    if (dateInput) {
      const today = new Date().toISOString().split("T")[0];
      dateInput.min = today;
    }

    // Pre-fill user data if patient is signed in
    if (window.rombinesAuth && window.rombinesAuth.isAuthenticated()) {
      const user = window.rombinesAuth.getCurrentUser();
      const nameInput = form.querySelector('input[name="name"]');
      const emailInput = form.querySelector('input[name="email"]');
      const phoneInput = form.querySelector('input[name="phone"]');
      if (nameInput && !nameInput.value) nameInput.value = user.name || "";
      if (emailInput && !emailInput.value) emailInput.value = user.email || "";
      if (phoneInput && !phoneInput.value && user.phone) phoneInput.value = user.phone;
    }

    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      if (errorAlert) errorAlert.classList.remove("show");
      if (successAlert) successAlert.classList.remove("show");

      const name = form.name ? form.name.value.trim() : "";
      const email = form.email ? form.email.value.trim() : "";
      const phone = form.phone ? form.phone.value.trim() : "";
      const subject = form.subject ? form.subject.value : "";
      const message = form.message ? form.message.value.trim() : "";
      const preferredDate = form.preferredDate ? form.preferredDate.value : "";
      const preferredTime = form.preferredTime ? form.preferredTime.value : "Any time";
      const emailRegex = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

      if (!name || !email || !subject || !message) {
        setAlert("error", "Please complete all required fields (Full name, Email, Service, and Notes) before submitting.");
        return;
      }

      if (!emailRegex.test(email)) {
        setAlert("error", "Please provide a valid email address so we can contact you.");
        if (form.email) form.email.focus();
        return;
      }

      if (preferredDate) {
        const selDay = new Date(preferredDate + 'T00:00:00').getDay();
        if (selDay === 0) {
          setAlert("error", "Rombines Dental Clinic is closed on Sundays. Please choose a date from Monday to Saturday.");
          if (form.preferredDate) form.preferredDate.focus();
          return;
        }
      }

      // Show submitting state
      const originalText = submitBtn ? submitBtn.textContent : "Send request";
      if (submitBtn) {
        submitBtn.disabled = true;
        submitBtn.textContent = "Processing your request...";
      }

      try {
        // Save locally for instant availability in patient dashboard
        const savedRecord = await this.saveAppointment({
          name,
          email,
          phone: phone || "Not provided",
          subject,
          service: subject,
          message,
          notes: message,
          date: preferredDate || "To be scheduled",
          time: preferredTime,
          preferredDate: preferredDate || "",
          preferred_date: preferredDate || "",
          preferredTime: preferredTime,
          preferred_time: preferredTime,
          priority: form.priority ? form.priority.value : ''
        });

        // Also call Canva dataSdk if running within Canva Codelet environment
        if (window.dataSdk && typeof window.dataSdk.create === "function") {
          try {
            await window.dataSdk.create({
              name,
              email,
              phone,
              subject,
              message,
              created_at: new Date().toISOString()
            });
          } catch (sdkError) {
            console.warn("Canva dataSdk create note:", sdkError);
          }
        }

        form.reset();

        // Restore min date after reset
        if (dateInput) {
          const today = new Date().toISOString().split("T")[0];
          dateInput.min = today;
        }

        setAlert(
          "success",
          `Thank you, ${name}! Your appointment request (${savedRecord.id}) has been submitted. Our care coordinator will review dentist availability and reach out to you via ${email} to confirm your appointment.`
        );
      } catch (err) {
        setAlert("error", "An error occurred while submitting your request. Please try again or call the clinic directly at 09654851397.");
      } finally {
        if (submitBtn) {
          submitBtn.disabled = false;
          submitBtn.textContent = originalText;
        }
      }
    });
  }
}

window.rombinesForms = new FormsService();

if (typeof document !== "undefined") {
  document.addEventListener("DOMContentLoaded", () => {
    window.rombinesForms.initContactForm("#contact-form");
  });
}
