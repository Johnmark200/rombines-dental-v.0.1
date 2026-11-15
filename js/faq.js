/**
 * Rombines Dental Clinic - Static Interactive FAQ Controller
 * 
 * Provides an accessible, animated accordion FAQ system with:
 * - Predefined clinic question-and-answer content (Zero AI / No external API calls)
 * - Real-time keyword search with instant client-side filtering
 * - Category filter tabs with live counter badges
 * - Keyboard accessible accordion controls (Enter/Space to toggle, Up/Down arrow navigation)
 * - Smooth expand/collapse transitions and animated indicator chevrons
 * - Direct deep-linking support via URL hashes
 */

(function () {
  "use strict";

  // Predefined clinic knowledge base categorized and verified for Rombines Dental Clinic
  const FAQ_DATA = [
    // 1. General Information
    {
      id: "faq-hours-location",
      category: "General Information",
      categorySlug: "general",
      question: "What are Rombines Dental Clinic's operating hours and location?",
      keywords: ["hours", "open", "time", "location", "address", "parking", "saturday", "sunday", "weekend", "schedule", "bayawan", "tinago"],
      answer: `
        <p>Rombines Dental Clinic is located at <strong>National Highway Tinago, Bayawan City</strong>. Dedicated patient parking is conveniently accessible right at the clinic.</p>
        <p>Our regular operational hours are:</p>
        <ul>
          <li><strong>Monday – Saturday:</strong> 8:00 AM – 5:00 PM</li>
          <li><strong>Sunday &amp; Public Holidays:</strong> Closed</li>
        </ul>
      `
    },
    {
      id: "faq-first-visit",
      category: "General Information",
      categorySlug: "general",
      question: "How should I prepare for my first dental visit?",
      keywords: ["first visit", "new patient", "prepare", "documents", "intake", "arrival", "x-rays", "medications"],
      answer: `
        <p>Please arrive <strong>10 to 15 minutes before</strong> your scheduled time to complete your patient registration and health history forms. We recommend bringing:</p>
        <ul>
          <li>A valid government-issued photo identification.</li>
          <li>Your dental insurance card or health coverage policy details (if applicable).</li>
          <li>A current list of prescription medications and medical allergies.</li>
          <li>Recent dental X-rays (taken within the past 12 months), or contact details of your previous dental clinic.</li>
        </ul>
      `
    },
    {
      id: "faq-contact-reception",
      category: "General Information",
      categorySlug: "general",
      question: "How can I contact the clinic reception desk?",
      keywords: ["contact", "phone", "email", "reception", "telephone", "reach", "secretary", "call"],
      answer: `
        <p>You can reach our reception team through any of the following channels during clinic operating hours:</p>
        <ul>
          <li><strong>Direct Cellphone:</strong> <a href="tel:09654851397" style="color: var(--secondary); font-weight: 600;">09654851397</a></li>
          <li><strong>Email Inquiries:</strong> <a href="mailto:rombines.dental.clinic.bayawan@gmail.com" style="color: var(--secondary); font-weight: 600;">rombines.dental.clinic.bayawan@gmail.com</a></li>
          <li><strong>Online Inquiries:</strong> Submit the contact form in the <a href="#contact" style="color: var(--secondary); text-decoration: underline;">Contact &amp; Scheduling section</a> below.</li>
        </ul>
      `
    },
    {
      id: "faq-treatment-pricing",
      category: "General Information",
      categorySlug: "general",
      question: "How are treatment costs determined, and do you offer price estimates?",
      keywords: ["cost", "price", "fees", "payment", "estimate", "quote", "insurance", "bill", "pricing"],
      answer: `
        <p>Dental fees vary depending on the diagnosis, tooth condition, and materials selected. Following a comprehensive clinical examination, our dentists provide a transparent, itemized treatment plan with cost estimates before any treatment begins.</p>
        <p>We accept major credit/debit cards, dental insurance claims, and flexible payment arrangements for complex restorative treatments.</p>
      `
    },

    // 2. Appointments & Scheduling
    {
      id: "faq-booking-process",
      category: "Appointments & Scheduling",
      categorySlug: "appointments",
      question: "How do I book an appointment with a dentist?",
      keywords: ["book", "appointment", "schedule", "reserve", "booking", "request", "slot", "date", "time"],
      answer: `
        <p>You can book an appointment in two convenient ways:</p>
        <ul>
          <li><strong>Online Request Form:</strong> Scroll down to our <a href="#contact" style="color: var(--secondary); text-decoration: underline;">Appointment Request section</a>, select your desired date and service, and submit your request.</li>
          <li><strong>Patient Portal:</strong> Registered patients can sign in to the <a href="signin.html" style="color: var(--secondary); text-decoration: underline;">Patient Portal</a> to select preferred dentists, view available time slots, and submit bookings directly.</li>
        </ul>
      `
    },
    {
      id: "faq-under-review",
      category: "Appointments & Scheduling",
      categorySlug: "appointments",
      question: "Why does my online appointment initially show as \"Under Review\"?",
      keywords: ["under review", "pending", "status", "confirmation", "queue", "approval", "verify", "confirmed"],
      answer: `
        <p>To eliminate double-booking and chair scheduling conflicts, all online booking requests are initially submitted to our clinic queue with the status <strong>\"Under Review\"</strong>.</p>
        <p>Our clinic care coordinator reviews the dental operatory schedule, dentist assignments, and treatment durations, then officially marks the appointment as <strong>\"Confirmed\"</strong> and sends you an email and SMS confirmation notice.</p>
      `
    },
    {
      id: "faq-reschedule-cancel",
      category: "Appointments & Scheduling",
      categorySlug: "appointments",
      question: "What is your policy for rescheduling or cancelling an appointment?",
      keywords: ["reschedule", "cancel", "change date", "cancellation", "24 hours", "postpone", "modify"],
      answer: `
        <p>We kindly request at least <strong>24 hours advance notice</strong> if you need to reschedule or cancel a visit. This courtesy allows our care coordination team to offer that reserved chair time to other patients requiring urgent dental care.</p>
        <p>To modify your appointment, call us directly at <strong>09654851397</strong> or manage your booking through the Patient Portal.</p>
      `
    },

    // 3. Dental Services & Care
    {
      id: "faq-services-offered",
      category: "Dental Services & Care",
      categorySlug: "services",
      question: "What dental services and treatments does the clinic provide?",
      keywords: ["services", "treatments", "procedures", "cleanings", "crowns", "fillings", "whitening", "preventive", "restorative"],
      answer: `
        <p>We provide comprehensive dental care across four specialized areas:</p>
        <ul>
          <li><strong>Preventive Care:</strong> Digital low-radiation imaging, gentle ultrasonic cleanings, comprehensive gum health checks, and fluoride therapies.</li>
          <li><strong>Restorative Dentistry:</strong> Tooth-colored composite fillings, custom porcelain crowns, durable bridges, and restorative planning.</li>
          <li><strong>Cosmetic Consultations:</strong> In-office laser whitening, custom take-home trays, porcelain veneers, and enamel contouring.</li>
          <li><strong>General Consultations:</strong> Full oral health assessments, digital radiography diagnosis, and customized preventive treatment plans.</li>
        </ul>
      `
    },
    {
      id: "faq-routine-cleaning",
      category: "Dental Services & Care",
      categorySlug: "services",
      question: "How often should I have a dental cleaning and examination?",
      keywords: ["cleaning", "routine", "frequency", "checkup", "prophylaxis", "scaling", "hygiene", "six months"],
      answer: `
        <p>We recommend a professional cleaning and examination every <strong>6 months</strong> for most patients. Regular maintenance visits remove calcified tartar, prevent periodontal gum disease, and identify early dental decay before it causes acute pain or requires complex restorative work.</p>
      `
    },
    {
      id: "faq-whitening-options",
      category: "Dental Services & Care",
      categorySlug: "services",
      question: "What teeth whitening options are available at Rombines Dental?",
      keywords: ["whitening", "bleaching", "cosmetic", "stains", "yellow teeth", "bright smile", "trays"],
      answer: `
        <p>We provide two clinically proven whitening methods:</p>
        <ul>
          <li><strong>In-Office Power Whitening:</strong> A single 60-minute in-chair treatment utilizing high-potency, gum-shielded whitening gel for rapid, vibrant results.</li>
          <li><strong>Custom Take-Home Trays:</strong> Precision-molded dental trays fitted to your teeth with dentist-prescribed whitening gel, allowing gradual whitening in the comfort of your home over 10–14 days.</li>
        </ul>
        <p>We begin with a brief enamel assessment to confirm your teeth and gums are suitable for whitening.</p>
      `
    },

    // 4. Patient Portal & Accounts
    {
      id: "faq-portal-features",
      category: "Patient Portal & Accounts",
      categorySlug: "portal",
      question: "What can I do within the Patient Portal?",
      keywords: ["portal", "dashboard", "account", "features", "patient id", "appointments", "records", "access"],
      answer: `
        <p>The secure Patient Portal provides registered patients with direct cloud access to their clinic records:</p>
        <ul>
          <li>View your unique <strong>Patient ID</strong> for fast check-in.</li>
          <li>Monitor current appointment status (Under Review vs. Confirmed).</li>
          <li>Request new appointments and view past visit histories.</li>
          <li>Review authorized clinical care summaries and dentist notes.</li>
          <li>Update personal contact details and emergency contact records.</li>
        </ul>
      `
    },
    {
      id: "faq-account-registration",
      category: "Patient Portal & Accounts",
      categorySlug: "portal",
      question: "How do I create a patient account or log in?",
      keywords: ["create account", "signup", "register", "sign in", "login", "password", "new user"],
      answer: `
        <p>New patients can register by clicking <a href="signup.html" style="color: var(--secondary); font-weight: 600;">Sign Up</a> in the main navigation and completing the registration form. Returning patients can access their dashboard via the <a href="signin.html" style="color: var(--secondary); font-weight: 600;">Sign In</a> page using their registered email and password.</p>
      `
    },
    {
      id: "faq-forgot-password",
      category: "Patient Portal & Accounts",
      categorySlug: "portal",
      question: "What should I do if I forget my login password?",
      keywords: ["forgot password", "reset password", "locked out", "login issue", "recover password", "credentials"],
      answer: `
        <p>On the <a href="signin.html" style="color: var(--secondary); text-decoration: underline;">Sign In page</a>, click <strong>\"Forgot Password?\"</strong>. Enter your registered email address, and our system will generate secure self-service password recovery instructions sent directly to your inbox.</p>
      `
    },

    // 5. Contact & Clinical Inquiries
    {
      id: "faq-contact-channels",
      category: "Contact & Clinical Inquiries",
      categorySlug: "contact",
      question: "How can I contact the clinic for phone or email inquiries?",
      keywords: ["contact", "phone", "email", "hours", "inquiry", "support", "call"],
      answer: `
        <p>We provide two official communication channels tailored to your needs:</p>
        <ul>
          <li><strong>Phone Contact (8:00 AM – 5:00 PM PHT):</strong> Available Monday to Saturday for authenticated patients. Sign in and specify your inquiry purpose to connect directly to our clinic line.</li>
          <li><strong>Email Inquiries (24/7):</strong> Available at any time, day or night. You can submit an email inquiry through our website contact form with automated drafting assistance.</li>
        </ul>
      `
    },
    {
      id: "faq-operating-hours",
      category: "Contact & Clinical Inquiries",
      categorySlug: "contact",
      question: "What are the clinic's operating days and duty hours?",
      keywords: ["hours", "schedule", "operating", "days", "sunday", "manila", "pht"],
      answer: `
        <p>Rombines Dental Clinic operates from <strong>Monday to Saturday, 8:00 AM to 5:00 PM Philippine Local Time (Asia/Manila)</strong>. We are closed on Sundays to allow our clinical team to rest and maintain sterilization equipment.</p>
      `
    },

    // 6. Clinic Safety & Privacy
    {
      id: "faq-privacy-protection",
      category: "Clinic Safety & Privacy",
      categorySlug: "safety",
      question: "How are my dental and personal medical records protected?",
      keywords: ["privacy", "security", "dental records", "confidentiality", "encryption", "safety", "rbac", "hipaa"],
      answer: `
        <p>We apply strict security standards and Role-Based Access Control (RBAC) to ensure your health information remains private:</p>
        <ul>
          <li>All patient charts, digital X-rays, and appointment records are stored in encrypted databases.</li>
          <li>Clinical records can only be created and modified by authorized, licensed dental providers.</li>
          <li>No conversational AI bots, LLM services, or unverified third parties have access to private clinic charts.</li>
          <li>Patients only have access to their own authorized dental files.</li>
        </ul>
      `
    },
    {
      id: "faq-sterilization-hygiene",
      category: "Clinic Safety & Privacy",
      categorySlug: "safety",
      question: "What sterilization and infection control standards are followed?",
      keywords: ["safety", "sterilization", "hygiene", "infection control", "clean", "autoclave", "disinfection", "sanitation"],
      answer: `
        <p>Rombines Dental Clinic rigorously adheres to CDC and ADA dental infection control guidelines. All reusable dental instruments undergo ultrasonic cleaning and high-temperature autoclave steam sterilization, verified with weekly biological spore testing.</p>
        <p>Operatory chairs, suction lines, and high-touch clinic surfaces are thoroughly sanitized with hospital-grade disinfectants between every single patient appointment.</p>
      `
    }
  ];

  // Expose data globally for extensibility or testing
  window.ROMBINES_FAQ_DATA = FAQ_DATA;

  class RombinesFAQController {
    constructor() {
      this.activeCategory = "all";
      this.searchQuery = "";
      this.activeQuestionId = FAQ_DATA[0] ? FAQ_DATA[0].id : null;
      this.dom = {};
    }

    init() {
      this.cacheDom();
      if (!this.dom.accordion) return;

      this.renderCategories();
      this.renderAccordion();
      this.bindEvents();
      if (this.activeQuestionId && this.dom.answerPane) {
        this.selectQuestion(this.activeQuestionId);
      }
      this.checkUrlHash();
    }

    cacheDom() {
      this.dom.section = document.getElementById("faq");
      this.dom.accordion = document.getElementById("faq-accordion");
      this.dom.answerPane = document.getElementById("faq-answer-pane");
      this.dom.boxSplit = document.querySelector(".faq-box-split");
      this.dom.categoryPills = document.getElementById("faq-category-pills");
      this.dom.searchInput = document.getElementById("faq-search-input");
      this.dom.searchClear = document.getElementById("faq-search-clear");
      this.dom.resultCount = document.getElementById("faq-result-count");
      this.dom.emptyState = document.getElementById("faq-empty-state");
      this.dom.emptyQueryText = document.getElementById("faq-empty-query");
      this.dom.resetBtn = document.getElementById("faq-reset-btn");
    }

    bindEvents() {
      // Search input with real-time filtering
      if (this.dom.searchInput) {
        this.dom.searchInput.addEventListener("input", (e) => {
          this.searchQuery = e.target.value.trim().toLowerCase();
          if (this.dom.searchClear) {
            this.dom.searchClear.style.display = this.searchQuery ? "flex" : "none";
          }
          this.filterQuestions();
        });
      }

      // Clear search button
      if (this.dom.searchClear) {
        this.dom.searchClear.addEventListener("click", () => {
          this.clearSearch();
        });
      }

      // Empty state reset button
      if (this.dom.resetBtn) {
        this.dom.resetBtn.addEventListener("click", () => {
          this.resetFilters();
        });
      }

      // Delegated question accordion click handler
      if (this.dom.accordion) {
        this.dom.accordion.addEventListener("click", (e) => {
          const btn = e.target.closest(".faq-trigger-btn");
          if (btn) {
            e.preventDefault();
            this.toggleQuestion(btn);
          }
        });
      }

      // Delegated category pill click handler
      if (this.dom.categoryPills) {
        this.dom.categoryPills.addEventListener("click", (e) => {
          const btn = e.target.closest(".faq-pill-btn");
          if (btn) {
            e.preventDefault();
            const category = btn.getAttribute("data-category");
            if (category) this.setCategory(category);
          }
        });
      }

      // Accordion keyboard accessibility
      if (this.dom.accordion) {
        this.dom.accordion.addEventListener("keydown", (e) => {
          this.handleAccordionKeydown(e);
        });
      }

      // Deep linking via window hash change
      window.addEventListener("hashchange", () => {
        this.checkUrlHash();
      });
    }

    renderCategories() {
      if (!this.dom.categoryPills) return;

      const categories = [
        { slug: "all", label: "All Questions" },
        { slug: "general", label: "General Information" },
        { slug: "appointments", label: "Appointments & Scheduling" },
        { slug: "services", label: "Dental Services & Care" },
        { slug: "portal", label: "Patient Portal & Accounts" },
        { slug: "contact", label: "Contact & Inquiries" },
        { slug: "safety", label: "Clinic Safety & Privacy" }
      ];

      this.dom.categoryPills.innerHTML = categories.map(cat => `
        <button type="button" 
                class="faq-pill-btn ${cat.slug === "all" ? "active" : ""}" 
                data-category="${cat.slug}"
                aria-pressed="${cat.slug === "all" ? "true" : "false"}">
          <span>${cat.label}</span>
        </button>
      `).join("");
    }

    renderAccordion() {
      if (!this.dom.accordion) return;

      this.dom.accordion.innerHTML = FAQ_DATA.map((item, idx) => {
        // In the design, item index 1 is expanded by default to demonstrate the open state
        const isDefaultOpen = (idx === 1);
        return `
        <article class="faq-item ${isDefaultOpen ? "expanded" : ""}" data-id="${item.id}" data-category="${item.categorySlug}">
          <h3 class="faq-item-heading" style="margin: 0;">
            <button type="button" 
                    id="faq-btn-${idx}" 
                    class="faq-trigger-btn ${isDefaultOpen ? "active" : ""}" 
                    aria-expanded="${isDefaultOpen ? "true" : "false"}" 
                    aria-controls="faq-panel-${idx}">
              <span class="faq-question-title">${item.question}</span>
              <span class="faq-icon-indicator" aria-hidden="true">
                <svg class="faq-chevron-icon" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round">
                  <polyline points="6 9 12 15 18 9"></polyline>
                </svg>
              </span>
            </button>
          </h3>
          <div id="faq-panel-${idx}" 
               class="faq-answer-panel ${isDefaultOpen ? "open" : ""}" 
               style="${isDefaultOpen ? "display: block;" : "display: none;"}"
               role="region" 
               aria-labelledby="faq-btn-${idx}">
            <div class="faq-answer-inner">
              ${item.answer}
            </div>
          </div>
        </article>
      `;
      }).join("");

      this.updateResultCount(FAQ_DATA.length, FAQ_DATA.length);

      if (window.lucide) {
        window.lucide.createIcons();
      }
    }

    selectQuestion(id) {
      const data = FAQ_DATA.find(q => q.id === id);
      if (!data) return;

      this.activeQuestionId = id;

      // Update active state on trigger buttons
      if (this.dom.accordion) {
        const items = this.dom.accordion.querySelectorAll(".faq-item");
        items.forEach(it => {
          const isTarget = it.getAttribute("data-id") === id;
          const btn = it.querySelector(".faq-trigger-btn");
          if (btn) {
            btn.classList.toggle("active", isTarget);
            btn.setAttribute("aria-expanded", String(isTarget));
          }
          it.classList.toggle("expanded", isTarget);
        });
      }

      // Populate right-side answer reader view in the single box
      if (this.dom.answerPane) {
        this.dom.answerPane.innerHTML = `
          <div class="faq-active-header">
            <span class="faq-active-cat">
              <i data-lucide="help-circle" style="width: 13px; height: 13px;"></i> ${data.category}
            </span>
            <h3 class="faq-active-title">${data.question}</h3>
          </div>
          <div class="faq-active-body">
            ${data.answer}
          </div>
          <div class="faq-active-footer">
            <span style="font-size: 0.82rem; color: #5f756e;">
              Have further questions about this? Our clinical team is ready to assist.
            </span>
            <div style="display: flex; gap: 0.5rem; flex-wrap: wrap;">
              <a href="#contact" class="btn btn-sm btn-primary">
                <i data-lucide="calendar" style="width: 14px; height: 14px; margin-right: 4px;"></i> Request Appointment
              </a>
              <a href="tel:09654851397" class="btn btn-sm btn-outline">
                <i data-lucide="phone" style="width: 14px; height: 14px; margin-right: 4px;"></i> 09654851397
              </a>
            </div>
          </div>
        `;
        if (window.lucide) {
          window.lucide.createIcons();
        }
      }
    }

    toggleQuestion(btn, forceState = null) {
      const isExpanded = btn.getAttribute("aria-expanded") === "true";
      const nextState = forceState !== null ? forceState : !isExpanded;
      const panelId = btn.getAttribute("aria-controls");
      const panel = document.getElementById(panelId);
      const article = btn.closest(".faq-item");

      btn.setAttribute("aria-expanded", String(nextState));
      btn.classList.toggle("active", nextState);

      if (panel) {
        if (nextState) {
          panel.classList.add("open");
          panel.style.display = "block";
          if (article) article.classList.add("expanded");
        } else {
          panel.classList.remove("open");
          panel.style.display = "none";
          if (article) article.classList.remove("expanded");
        }
      }
    }

    setCategory(slug) {
      this.activeCategory = slug;

      // Update pills active state
      if (this.dom.categoryPills) {
        this.dom.categoryPills.querySelectorAll(".faq-pill-btn").forEach(btn => {
          const isMatch = btn.getAttribute("data-category") === slug;
          btn.classList.toggle("active", isMatch);
          btn.setAttribute("aria-pressed", String(isMatch));
        });
      }

      this.filterQuestions();
    }

    clearSearch() {
      if (this.dom.searchInput) {
        this.dom.searchInput.value = "";
        this.dom.searchInput.focus();
      }
      if (this.dom.searchClear) {
        this.dom.searchClear.style.display = "none";
      }
      this.searchQuery = "";
      this.filterQuestions();
    }

    resetFilters() {
      this.activeCategory = "all";
      this.clearSearch();
      this.setCategory("all");
    }

    filterQuestions() {
      const items = this.dom.accordion ? this.dom.accordion.querySelectorAll(".faq-item") : [];
      let visibleCount = 0;

      items.forEach(item => {
        const id = item.getAttribute("data-id");
        const categorySlug = item.getAttribute("data-category");
        const data = FAQ_DATA.find(q => q.id === id);

        if (!data) return;

        // Category match
        const matchesCategory = this.activeCategory === "all" || categorySlug === this.activeCategory;

        // Keyword/text match
        let matchesSearch = true;
        if (this.searchQuery) {
          const qText = data.question.toLowerCase();
          const aText = data.answer.toLowerCase();
          const catText = data.category.toLowerCase();
          const kwMatch = data.keywords.some(k => k.toLowerCase().includes(this.searchQuery));

          matchesSearch = qText.includes(this.searchQuery) ||
                          aText.includes(this.searchQuery) ||
                          catText.includes(this.searchQuery) ||
                          kwMatch;
        }

        const isVisible = matchesCategory && matchesSearch;
        item.style.display = isVisible ? "" : "none";

        if (isVisible) {
          visibleCount++;
        }
      });

      this.updateResultCount(visibleCount, FAQ_DATA.length);

      // Handle empty state vs split view
      if (this.dom.emptyState) {
        if (visibleCount === 0) {
          this.dom.emptyState.style.display = "flex";
          if (this.dom.boxSplit) this.dom.boxSplit.style.display = "none";
          if (this.dom.emptyQueryText) {
            this.dom.emptyQueryText.textContent = this.searchQuery ? `"${this.searchQuery}"` : "";
          }
        } else {
          this.dom.emptyState.style.display = "none";
          if (this.dom.boxSplit) this.dom.boxSplit.style.display = "grid";

          // If currently active question is hidden, select the first visible question
          const visibleItems = Array.from(items).filter(it => it.style.display !== "none");
          const activeItemStillVisible = visibleItems.some(it => it.getAttribute("data-id") === this.activeQuestionId);
          if (!activeItemStillVisible && visibleItems.length > 0) {
            this.selectQuestion(visibleItems[0].getAttribute("data-id"));
          }
        }
      }
    }

    updateResultCount(visible, total) {
      if (!this.dom.resultCount) return;
      if (visible === total) {
        this.dom.resultCount.textContent = `Showing all ${total} questions`;
      } else {
        this.dom.resultCount.textContent = `Showing ${visible} of ${total} questions`;
      }
    }

    handleAccordionKeydown(e) {
      const target = e.target.closest(".faq-trigger-btn");
      if (!target) return;

      const visibleTriggers = Array.from(
        this.dom.accordion.querySelectorAll('.faq-item:not([style*="display: none"]) .faq-trigger-btn')
      );
      const currentIndex = visibleTriggers.indexOf(target);

      if (currentIndex === -1) return;

      let nextIndex = null;
      if (e.key === "ArrowDown") {
        e.preventDefault();
        nextIndex = (currentIndex + 1) % visibleTriggers.length;
      } else if (e.key === "ArrowUp") {
        e.preventDefault();
        nextIndex = (currentIndex - 1 + visibleTriggers.length) % visibleTriggers.length;
      } else if (e.key === "Home") {
        e.preventDefault();
        nextIndex = 0;
      } else if (e.key === "End") {
        e.preventDefault();
        nextIndex = visibleTriggers.length - 1;
      }

      if (nextIndex !== null && visibleTriggers[nextIndex]) {
        visibleTriggers[nextIndex].focus();
      }
    }

    checkUrlHash() {
      const hash = window.location.hash;
      if (!hash) return;

      const targetId = hash.replace("#", "");
      const targetItem = document.querySelector(`.faq-item[data-id="${targetId}"]`);
      if (targetItem) {
        const trigger = targetItem.querySelector(".faq-trigger-btn");
        if (trigger) {
          // Reset category to "all" if necessary so the item is visible
          if (this.activeCategory !== "all" && targetItem.getAttribute("data-category") !== this.activeCategory) {
            this.setCategory("all");
          }
          this.toggleQuestion(trigger, true);
          setTimeout(() => {
            targetItem.scrollIntoView({ behavior: "smooth", block: "center" });
          }, 150);
        }
      }
    }
  }

  // Initialize FAQ system once DOM is ready
  window.rombinesFAQ = new RombinesFAQController();
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", () => window.rombinesFAQ.init());
  } else {
    window.rombinesFAQ.init();
  }
})();
