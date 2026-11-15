/**
 * Rombines Dental Clinic - Interactive Walkthrough Engine
 * Provides role-tailored guided tours, animated spotlight highlights,
 * contextual tooltips, simulated interactions, and progress tracking.
 */

(function () {
  'use strict';

  class RombinesWalkthrough {
    constructor(options = {}) {
      this.role = options.role || 'guest';
      this.userName = options.userName || 'Visitor';
      this.isAuthenticated = !!options.isAuthenticated;
      this.storageKey = `rombines_walkthrough_state_${this.role}`;
      this.currentStep = 0;
      this.steps = [];
      this.isDemoMode = false;
      this.active = false;
      this.activeTarget = null;
      this.scrollTimeout = null;
      this.resizeHandler = this.updateSpotlightPosition.bind(this);
      this.keydownHandler = this.handleKeydown.bind(this);

      this.initRoleSteps();
      this.createDOMStructure();
      this.bindTriggers();

      // Check first-time status after DOM is fully ready
      if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', () => this.checkAutoLaunch());
      } else {
        this.checkAutoLaunch();
      }
    }

    /* ======================================================================
       ROLE-BASED TOUR CONFIGURATIONS
       ====================================================================== */
    initRoleSteps() {
      if (this.role === 'admin') {
        this.steps = [
          {
            selector: '.portal-banner',
            fallbackSelector: 'aside.portal-sidebar, header.portal-header',
            title: 'Clinic Administration Dashboard',
            icon: 'shield-check',
            body: 'Welcome to the executive administration hub. From here, you have centralized oversight across staff accounts, registered patients, appointments, and HIPAA/RBAC compliance logs.',
            demoAction: null
          },
          {
            selector: '#tour-admin-stats, .stats-row',
            title: 'Real-Time Clinic Metrics',
            icon: 'bar-chart-3',
            body: 'These live metric cards compute dynamic statistics directly from the clinic database, tracking active user accounts, registered patients, and total clinical consultations.',
            demoAction: null
          },
          {
            selector: '#tour-admin-add-user, button:has([data-lucide="user-plus"]), .portal-banner button',
            title: 'Role-Based User Creation',
            icon: 'user-plus',
            body: 'Provision authorized accounts for Dentists, Receptionists, and Staff. Each role has strictly isolated permissions enforced at both the UI and database levels.',
            demoAction: {
              label: 'Preview Account Creation Modal',
              handler: () => {
                const modal = document.getElementById('modal-add-user');
                if (modal) {
                  modal.classList.add('open');
                  this.showDemoModeBanner(modal, 'Admin Demonstration: Previewing User Provisioning Form');
                }
              }
            }
          },
          {
            selector: '#tour-admin-users-card, .card:has(table.portal-table)',
            title: 'User Management & Status Control',
            icon: 'users',
            body: 'Manage accounts across the clinic. You can toggle active/deactivated statuses immediately to revoke or grant system access without deleting historical records.',
            demoAction: null
          },
          {
            selector: '#tour-admin-appointments-card, .card:has(h2:contains("Appointment Oversight")), .dashboard-grid .card:first-child',
            title: 'Appointment Oversight & Scheduling',
            icon: 'calendar',
            body: 'Monitor incoming consultation requests in real-time, view confirmation states, and review which attending dentist is assigned to each patient.',
            demoAction: null
          },
          {
            selector: '#tour-admin-audit-card, .card:has(h2:contains("Audit")), .dashboard-grid .card:last-child',
            title: 'Security & Activity Audit Log',
            icon: 'file-text',
            body: 'Every sensitive operation—including user logins, role changes, and clinical record updates—is immutably recorded in the security audit trail for accountability.',
            demoAction: null
          },
          {
            selector: '.portal-nav',
            title: 'Role Navigation & Quick Replay',
            icon: 'compass',
            body: 'Seamlessly switch between system views using the navigation sidebar. You can replay this interactive walkthrough anytime by clicking the "Interactive Tour" button in the sidebar!',
            demoAction: null
          }
        ];
      } else if (this.role === 'staff') {
        this.steps = [
          {
            selector: '.portal-banner',
            title: 'Front Desk & Scheduling Operations',
            icon: 'calendar-clock',
            body: 'This is your operational front desk dashboard. Coordinate daily consultation queues, triage patient arrivals, and confirm incoming appointment requests.',
            demoAction: null
          },
          {
            selector: '#tour-staff-register-btn, button:has([data-lucide="user-plus"]), button:contains("Register Walk-In")',
            title: 'Register Walk-In Patient',
            icon: 'user-plus',
            body: 'When an unscheduled patient visits the clinic, use this tool to register them into the masterfile and assign an automatic unique Patient ID immediately.',
            demoAction: {
              label: 'Preview Walk-In Registration',
              handler: () => {
                const modal = document.getElementById('modal-register-patient');
                if (modal) {
                  modal.classList.add('open');
                  this.showDemoModeBanner(modal, 'Front Desk Demo: Rapid Walk-In Registration');
                }
              }
            }
          },
          {
            selector: '#tour-staff-reports-btn, button:contains("PDF Reports")',
            title: 'Instant PDF Reports & Dossiers',
            icon: 'printer',
            body: 'Generate on-demand, printable clinical schedules, daily patient rosters, and executive summaries formatted for physical clipboard or archivist filing.',
            demoAction: {
              label: 'Preview Reports Dialog',
              handler: () => {
                if (typeof window.openReportsModal === 'function') {
                  window.openReportsModal();
                }
              }
            }
          },
          {
            selector: '#qr-checkin-card, .card:has(#qr-input)',
            title: 'Contactless QR Check-In Scanner',
            icon: 'qr-code',
            body: 'When patients arrive at reception with their digital QR code ticket, scan it with a barcode camera or enter their token to issue today’s queue ticket instantly.',
            demoAction: {
              label: 'Simulate Demo QR Token',
              handler: () => {
                const inp = document.getElementById('qr-input');
                if (inp) {
                  inp.value = 'RDC-DEMO-SAMPLE-2026';
                  inp.focus();
                }
              }
            }
          },
          {
            selector: '#pending-appointments-card, .card:has(table):has(.badge-priority-urgent)',
            fallbackSelector: '.stats-row',
            title: 'Prioritized Pending Queue',
            icon: 'clock',
            body: 'Incoming requests are sorted by clinical priority (Urgent, High, Normal). Review patient symptoms, assign an on-duty dentist, and send SMS/Email confirmations.',
            demoAction: null
          },
          {
            selector: '.portal-nav',
            title: 'Quick Access & Notifications',
            icon: 'bell',
            body: 'Desktop chime alerts notify you the second a patient submits an online booking. You can replay this interactive walkthrough anytime from the sidebar button!',
            demoAction: null
          }
        ];
      } else if (this.role === 'patient') {
        this.steps = [
          {
            selector: '.portal-banner',
            title: `Welcome to Your Care Portal, ${this.userName}`,
            icon: 'heart-pulse',
            body: 'Your personal dental health dashboard. Request appointments online, access treatment history, track visit statuses, and connect with dentists in emergencies.',
            demoAction: null
          },
          {
            selector: '.stat-card:first-child',
            title: 'Your Unique Patient ID',
            icon: 'id-card',
            body: 'This permanent identifier links all your clinical history, X-rays, and appointments securely across visits. Keep it handy whenever speaking with the clinic.',
            demoAction: null
          },
          {
            selector: 'button:contains("Request Appointment"), button:has([data-lucide="calendar-plus"])',
            title: 'Request a New Appointment',
            icon: 'calendar-plus',
            body: 'Select your desired dental service (e.g., Cleaning, Root Canal, Orthodontics), choose an attending dentist, and select your preferred date and time slot.',
            demoAction: {
              label: 'Simulate Booking Form',
              handler: () => {
                const modal = document.getElementById('modal-book-visit');
                if (modal) {
                  modal.classList.add('open');
                  this.showDemoModeBanner(modal, 'Interactive Demo: Safe Booking Form Preview (No real booking will be created)');
                  // Pre-populate safe sample values for demonstration
                  const serviceSelect = modal.querySelector('select[name="service"]');
                  if (serviceSelect && serviceSelect.options.length > 1) serviceSelect.selectedIndex = 1;
                  const reasonInput = modal.querySelector('textarea[name="reason"]');
                  if (reasonInput) reasonInput.value = 'Routine 6-month preventive dental checkup and teeth cleaning.';
                }
              }
            }
          },
          {
            selector: '#table-patient-appointments, .card:has(#table-patient-appointments)',
            title: 'My Visits & Contactless QR Pass',
            icon: 'qr-code',
            body: 'Track your appointment status in real-time. Once confirmed by reception, view your assigned dentist and access your QR ticket for rapid clinic check-in.',
            demoAction: null
          },
          {
            selector: '.portal-nav',
            title: 'Digital Health Records & Profile',
            icon: 'file-text',
            body: 'Review clinical records authored by your dentist, download treatment summaries, and update personal details anytime. Replay this tour whenever you need assistance!',
            demoAction: null
          }
        ];
      } else if (this.role === 'dentist') {
        this.steps = [
          {
            selector: '.portal-banner',
            title: 'Clinical Consultation Portal',
            icon: 'stethoscope',
            body: 'Your doctor workspace. Review assigned patient schedules, record clinical diagnoses and tooth charting, and manage patient consultation queues.',
            demoAction: null
          },
          {
            selector: 'button:contains("Duty"), .badge:contains("DUTY")',
            title: 'Duty Status Toggle',
            icon: 'power',
            body: 'Toggle between "On Duty" and "Off Duty" with a single click. When On Duty, the front desk can route arriving patients to your consultation schedule.',
            demoAction: null
          },
          {
            selector: 'button:contains("Author Clinical Record"), button:has([data-lucide="file-plus"])',
            title: 'Author Clinical Dental Record',
            icon: 'file-plus',
            body: 'Record patient diagnoses, clinical findings, treatment plans, and prescriptions. Mark records as patient-viewable to share post-treatment notes.',
            demoAction: {
              label: 'Preview Clinical Record Modal',
              handler: () => {
                const modal = document.getElementById('modal-add-record');
                if (modal) {
                  modal.classList.add('open');
                  this.showDemoModeBanner(modal, 'Clinical Demo: Authoring Dental Health Record');
                }
              }
            }
          },
          {
            selector: '.table-responsive, .card:has(table)',
            title: 'Patient Queue & Claim Consultations',
            icon: 'users',
            body: 'Review your upcoming scheduled patients and claim unassigned visits from the clinic waiting list when your consultation chair becomes available.',
            demoAction: null
          },
          {
            selector: '.portal-nav',
            title: 'Records Archive & Walkthrough Replay',
            icon: 'compass',
            body: 'Quickly access full longitudinal dental histories and patient profiles. You can replay this interactive walkthrough at any time from the sidebar button!',
            demoAction: null
          }
        ];
      } else {
        // Public / Guest / Visitor on Landing Page
        this.steps = [
          {
            selector: '#home .hero-content, #home',
            fallbackSelector: 'header.site-header',
            title: 'Welcome to Rombines Dental Clinic',
            icon: 'sparkles',
            body: 'Confident care for every smile. Our modern clinic combines personalized dental healthcare with an intelligent cloud portal and 24/7 AI-assisted patient care.',
            demoAction: null
          },
          {
            selector: '.desktop-nav',
            title: 'Intuitive Clinic Navigation',
            icon: 'compass',
            body: 'Easily explore our clinic philosophy, comprehensive dental treatments, patient journey steps, AI Assistant, and direct clinic contact info.',
            demoAction: null
          },
          {
            selector: '#services',
            title: 'Comprehensive Dental Services',
            icon: 'smile',
            body: 'From preventive cleanings and restorative crowns to cosmetic whitening and pediatric dentistry—explore details and preparation guides for every procedure.',
            demoAction: {
              label: 'Scroll to Services Showcase',
              handler: () => {
                const el = document.getElementById('services');
                if (el) el.scrollIntoView({ behavior: 'smooth', block: 'start' });
              }
            }
          },
          {
            selector: '#how-it-works',
            title: '3-Step Patient Journey',
            icon: 'clipboard-check',
            body: 'See how simple it is: (1) Submit an online appointment request, (2) Receive digital confirmation & QR pass, (3) Visit the clinic for personalized care.',
            demoAction: null
          },
          {
            selector: '#ai-assistant, #chatbot-toggle-btn, .chatbot-launcher',
            fallbackSelector: '#ai-assistant',
            title: '24/7 AI Dental Assistant',
            icon: 'bot',
            body: 'Need quick advice on dental pain, pre-visit preparation, or clinic schedules? Our integrated AI dental chatbot is available 24/7 to assist you.',
            demoAction: {
              label: 'Preview AI Assistant',
              handler: () => {
                const chatBtn = document.getElementById('chatbot-toggle-btn') || document.querySelector('.chatbot-launcher');
                if (chatBtn) chatBtn.click();
              }
            }
          },
          {
            selector: '#contact',
            title: 'Online Appointment Booking',
            icon: 'calendar-plus',
            body: 'Ready to visit? Submit your appointment request online in seconds. Our front desk team will promptly confirm your date and slot.',
            demoAction: null
          },
          {
            selector: '.nav-actions',
            title: 'Sign In & One-Click Role Demos',
            icon: 'log-in',
            body: 'Access your secure Patient Portal, or test drive Admin, Staff, and Dentist features with preloaded credentials on the Sign In page!',
            demoAction: null
          }
        ];
      }
    }

    /* ======================================================================
       DOM CREATION & INJECTION
       ====================================================================== */
    createDOMStructure() {
      // 1. Overlay with SVG mask
      const overlay = document.createElement('div');
      overlay.id = 'rombines-walkthrough-overlay';
      overlay.setAttribute('aria-hidden', 'true');
      overlay.innerHTML = `
        <svg id="rombines-walkthrough-svg">
          <defs>
            <mask id="rombines-walkthrough-mask" x="0" y="0" width="100%" height="100%">
              <rect x="0" y="0" width="100%" height="100%" fill="white" />
              <rect id="rombines-walkthrough-mask-rect" x="0" y="0" width="0" height="0" rx="10" fill="black" />
            </mask>
          </defs>
          <rect x="0" y="0" width="100%" height="100%" fill="rgba(16, 44, 62, 0.76)" mask="url(#rombines-walkthrough-mask)" />
        </svg>
      `;
      document.body.appendChild(overlay);

      // 2. Spotlight Border Halo Box
      const spotlight = document.createElement('div');
      spotlight.id = 'rombines-walkthrough-spotlight';
      document.body.appendChild(spotlight);

      // 3. Directional Pointer
      const pointer = document.createElement('div');
      pointer.id = 'rombines-walkthrough-pointer';
      pointer.innerHTML = `
        <svg viewBox="0 0 24 24">
          <path d="M12 2L15 9H9L12 2Z M12 22V9" stroke="currentColor" stroke-width="2" stroke-linecap="round"/>
        </svg>
      `;
      document.body.appendChild(pointer);

      // 4. Contextual Tooltip Card
      const tooltip = document.createElement('div');
      tooltip.id = 'rombines-walkthrough-tooltip';
      tooltip.setAttribute('role', 'dialog');
      tooltip.setAttribute('aria-modal', 'true');
      tooltip.setAttribute('aria-labelledby', 'wt-title');
      tooltip.innerHTML = `
        <div class="wt-tooltip-header">
          <div class="wt-badge-group">
            <span class="wt-step-badge" id="wt-step-badge">Step 1 of 6</span>
            <span class="wt-role-badge">${this.getRoleDisplayName()}</span>
          </div>
          <button type="button" class="wt-btn-close" id="wt-btn-close" aria-label="Exit Walkthrough">✕</button>
        </div>
        <div class="wt-progress-track">
          <div class="wt-progress-fill" id="wt-progress-fill"></div>
        </div>
        <h3 class="wt-tooltip-title" id="wt-title">
          <span id="wt-title-icon-wrap" class="wt-title-icon"></span>
          <span id="wt-title-text">Walkthrough Step</span>
        </h3>
        <p class="wt-tooltip-body" id="wt-body">Step explanation goes here.</p>
        <div class="wt-demo-box" id="wt-demo-box" style="display: none;">
          <div class="wt-demo-header">
            <span class="wt-demo-pulse"></span>
            <span>Interactive Guided Demonstration</span>
          </div>
          <div id="wt-demo-content">Try this action to preview the feature.</div>
          <button type="button" class="wt-demo-btn" id="wt-demo-btn">
            <span>Try Action</span>
          </button>
        </div>
        <div class="wt-tooltip-footer">
          <div class="wt-footer-left">
            <button type="button" class="wt-btn-skip" id="wt-btn-skip">Skip Step</button>
          </div>
          <div class="wt-footer-right">
            <button type="button" class="wt-btn wt-btn-prev" id="wt-btn-prev">Back</button>
            <button type="button" class="wt-btn wt-btn-next" id="wt-btn-next">Next →</button>
          </div>
        </div>
        <div class="wt-kbd-hint">
          <span>Shortcuts:</span>
          <kbd class="wt-kbd-key">←</kbd>
          <kbd class="wt-kbd-key">→</kbd>
          <span>Navigate</span> &bull;
          <kbd class="wt-kbd-key">Esc</kbd>
          <span>Exit</span>
        </div>
      `;
      document.body.appendChild(tooltip);

      // 5. Animated Welcome Experience Modal
      const welcomeModal = document.createElement('div');
      welcomeModal.id = 'rombines-welcome-modal';
      welcomeModal.setAttribute('role', 'dialog');
      welcomeModal.setAttribute('aria-modal', 'true');
      welcomeModal.setAttribute('aria-labelledby', 'wt-welcome-heading');
      welcomeModal.innerHTML = `
        <div class="wt-welcome-card">
          <div class="wt-welcome-illustration-wrap">
            <div class="wt-welcome-art">
              <div class="wt-art-circle-bg"></div>
              <div class="wt-art-shield">
                <svg width="34" height="34" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                  <path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/>
                  <path d="m9 12 2 2 4-4"/>
                </svg>
              </div>
              <div class="wt-art-orbit-chip wt-orbit-1">
                <span>⭐</span> Real-Time Care
              </div>
              <div class="wt-art-orbit-chip wt-orbit-2">
                <span>🛡️</span> RBAC Verified
              </div>
            </div>
          </div>
          <div class="wt-welcome-header">
            <span class="wt-welcome-tag">Interactive Guided Experience</span>
            <h2 class="wt-welcome-title" id="wt-welcome-heading">${this.getWelcomeHeading()}</h2>
            <p class="wt-welcome-subtitle">${this.getWelcomeSubtitle()}</p>
          </div>
          <div class="wt-welcome-grid">
            ${this.getWelcomeFeatureCards()}
          </div>
          <div class="wt-welcome-actions">
            <div class="wt-btn-row">
              <button type="button" class="wt-btn-lg wt-btn-start" id="wt-welcome-start">
                <svg width="18" height="18" viewBox="0 0 24 24" fill="currentColor">
                  <polygon points="5 3 19 12 5 21 5 3"/>
                </svg>
                <span>Start Walkthrough</span>
              </button>
              <button type="button" class="wt-btn-lg wt-btn-demo" id="wt-welcome-demo">
                <span>✨ Explore Demo</span>
              </button>
            </div>
            <div class="wt-welcome-dismiss-row">
              <label class="wt-checkbox-label">
                <input type="checkbox" id="wt-dont-show-checkbox">
                <span>Don't show automatically on next login</span>
              </label>
              <button type="button" class="wt-btn-skip-text" id="wt-welcome-skip">Skip Tutorial</button>
            </div>
          </div>
        </div>
      `;
      document.body.appendChild(welcomeModal);

      // 6. Completion Celebration Modal
      const completeModal = document.createElement('div');
      completeModal.id = 'rombines-complete-modal';
      completeModal.setAttribute('role', 'dialog');
      completeModal.setAttribute('aria-modal', 'true');
      completeModal.innerHTML = `
        <div class="wt-complete-card">
          <div class="wt-complete-icon-wrap">
            <svg width="40" height="40" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round">
              <path d="M22 11.08V12a10 10 0 1 1-5.93-9.14"/>
              <polyline points="22 4 12 14.01 9 11.01"/>
            </svg>
          </div>
          <h2 class="wt-complete-title">You're All Set!</h2>
          <p class="wt-complete-copy">
            You've completed the <strong>${this.getRoleDisplayName()}</strong> walkthrough. You now know how to navigate the portal, manage dental records, and coordinate visits effortlessly.
          </p>
          <div class="wt-btn-row" style="margin-top: 1.25rem;">
            <button type="button" class="wt-btn-lg wt-btn-finish" id="wt-complete-finish" style="flex: 1 1 180px;">
              <span>Finish Walkthrough</span>
            </button>
            <button type="button" class="wt-btn-lg wt-btn-demo" id="wt-complete-replay" style="flex: 1 1 140px;">
              <span>↺ Replay Tour</span>
            </button>
          </div>
        </div>
      `;
      document.body.appendChild(completeModal);

      this.bindModalEvents();
    }

    /* ======================================================================
       TEXT & BADGE HELPERS
       ====================================================================== */
    getRoleDisplayName() {
      switch (this.role) {
        case 'admin': return 'Administrator';
        case 'staff': return 'Staff & Front Desk';
        case 'patient': return 'Patient Portal';
        case 'dentist': return 'Dentist Clinician';
        default: return 'Public Visitor';
      }
    }

    getWelcomeHeading() {
      switch (this.role) {
        case 'admin': return 'Clinic Administration Portal';
        case 'staff': return 'Front Desk & Scheduling Center';
        case 'patient': return `Welcome to Rombines Care, ${this.userName}`;
        case 'dentist': return 'Dentist Clinical Workspace';
        default: return 'Welcome to Rombines Dental Clinic';
      }
    }

    getWelcomeSubtitle() {
      switch (this.role) {
        case 'admin':
          return 'Take a quick 2-minute interactive tour to explore role management, real-time appointment oversight, and system security logs.';
        case 'staff':
          return 'Discover how to triage daily queues, register walk-in patients, scan contactless QR passes, and export executive PDF reports.';
        case 'patient':
          return 'Learn how to book visits online, track appointment confirmations, access your digital records, and contact the clinic.';
        case 'dentist':
          return 'Explore your consultation roster, duty status toggle, dental charting records, and live queue oversight.';
        default:
          return 'Experience modern dental healthcare backed by cloud-connected records, automated scheduling, and 24/7 AI assistance.';
      }
    }

    getWelcomeFeatureCards() {
      if (this.role === 'admin') {
        return `
          <div class="wt-feature-pill">
            <div class="wt-feat-icon">🛡️</div>
            <div class="wt-feat-text">
              <strong>RBAC User Control</strong>
              <p>Provision staff, dentists, and manage account statuses.</p>
            </div>
          </div>
          <div class="wt-feature-pill">
            <div class="wt-feat-icon">📊</div>
            <div class="wt-feat-text">
              <strong>Clinic Metrics</strong>
              <p>Live statistics on patients, visits, and records.</p>
            </div>
          </div>
          <div class="wt-feature-pill">
            <div class="wt-feat-icon">📅</div>
            <div class="wt-feat-text">
              <strong>Schedule Oversight</strong>
              <p>Real-time visibility into all clinic consultations.</p>
            </div>
          </div>
          <div class="wt-feature-pill">
            <div class="wt-feat-icon">🔒</div>
            <div class="wt-feat-text">
              <strong>Security Audit Log</strong>
              <p>Automated activity tracking for clinic compliance.</p>
            </div>
          </div>
        `;
      } else if (this.role === 'staff') {
        return `
          <div class="wt-feature-pill">
            <div class="wt-feat-icon">⚡</div>
            <div class="wt-feat-text">
              <strong>Urgent Triage</strong>
              <p>Prioritized queues with high-visibility urgency badges.</p>
            </div>
          </div>
          <div class="wt-feature-pill">
            <div class="wt-feat-icon">📱</div>
            <div class="wt-feat-text">
              <strong>QR Code Scanner</strong>
              <p>Instant contactless patient check-in and queue tickets.</p>
            </div>
          </div>
          <div class="wt-feature-pill">
            <div class="wt-feat-icon">📄</div>
            <div class="wt-feat-text">
              <strong>PDF Reports</strong>
              <p>One-click printable schedules and clinical dossiers.</p>
            </div>
          </div>
          <div class="wt-feature-pill">
            <div class="wt-feat-icon">🔔</div>
            <div class="wt-feat-text">
              <strong>Desktop Alerts</strong>
              <p>Real-time audio chimes for newly booked visits.</p>
            </div>
          </div>
        `;
      } else if (this.role === 'patient') {
        return `
          <div class="wt-feature-pill">
            <div class="wt-feat-icon">📅</div>
            <div class="wt-feat-text">
              <strong>Online Booking</strong>
              <p>Choose your service, preferred dentist, and slot.</p>
            </div>
          </div>
          <div class="wt-feature-pill">
            <div class="wt-feat-icon">🎫</div>
            <div class="wt-feat-text">
              <strong>QR Check-in Pass</strong>
              <p>Fast contactless clinic arrival with mobile QR ticket.</p>
            </div>
          </div>
          <div class="wt-feature-pill">
            <div class="wt-feat-icon">🩺</div>
            <div class="wt-feat-text">
              <strong>Digital Records</strong>
              <p>Access diagnoses, clinical notes, and prescriptions.</p>
            </div>
          </div>
          <div class="wt-feature-pill">
            <div class="wt-feat-icon">💬</div>
            <div class="wt-feat-text">
              <strong>Clinic Communication</strong>
              <p>Direct phone inquiries and 24/7 email contact.</p>
            </div>
          </div>
        `;
      } else if (this.role === 'dentist') {
        return `
          <div class="wt-feature-pill">
            <div class="wt-feat-icon">🔘</div>
            <div class="wt-feat-text">
              <strong>Duty Status Switch</strong>
              <p>Toggle On Duty / Off Duty to control queue dispatch.</p>
            </div>
          </div>
          <div class="wt-feature-pill">
            <div class="wt-feat-icon">📝</div>
            <div class="wt-feat-text">
              <strong>Clinical Charting</strong>
              <p>Author longitudinal findings, plans, and rx slips.</p>
            </div>
          </div>
          <div class="wt-feature-pill">
            <div class="wt-feat-icon">👥</div>
            <div class="wt-feat-text">
              <strong>Patient Consultations</strong>
              <p>Manage scheduled appointments and claim unassigned cases.</p>
            </div>
          </div>
          <div class="wt-feature-pill">
            <div class="wt-feat-icon">⏱️</div>
            <div class="wt-feat-text">
              <strong>Live Queue Flow</strong>
              <p>Serving queue oversight with real-time status transitions.</p>
            </div>
          </div>
        `;
      } else {
        return `
          <div class="wt-feature-pill">
            <div class="wt-feat-icon">✨</div>
            <div class="wt-feat-text">
              <strong>Modern Practice</strong>
              <p>Comprehensive oral healthcare with warm, gentle care.</p>
            </div>
          </div>
          <div class="wt-feature-pill">
            <div class="wt-feat-icon">🤖</div>
            <div class="wt-feat-text">
              <strong>24/7 AI Assistant</strong>
              <p>Instant answers to dental questions and clinic inquiries.</p>
            </div>
          </div>
          <div class="wt-feature-pill">
            <div class="wt-feat-icon">📅</div>
            <div class="wt-feat-text">
              <strong>Easy Booking</strong>
              <p>Submit visit requests online in under 60 seconds.</p>
            </div>
          </div>
          <div class="wt-feature-pill">
            <div class="wt-feat-icon">🔑</div>
            <div class="wt-feat-text">
              <strong>Role Demos</strong>
              <p>Explore patient, dentist, and staff portals with demo accounts.</p>
            </div>
          </div>
        `;
      }
    }

    /* ======================================================================
       EVENT BINDINGS
       ====================================================================== */
    bindModalEvents() {
      // Welcome Modal
      const welcomeStart = document.getElementById('wt-welcome-start');
      const welcomeDemo = document.getElementById('wt-welcome-demo');
      const welcomeSkip = document.getElementById('wt-welcome-skip');
      const dontShowCheck = document.getElementById('wt-dont-show-checkbox');

      if (welcomeStart) {
        welcomeStart.addEventListener('click', () => {
          this.handleWelcomeDismiss(dontShowCheck && dontShowCheck.checked);
          this.startTour(false);
        });
      }

      if (welcomeDemo) {
        welcomeDemo.addEventListener('click', () => {
          this.handleWelcomeDismiss(dontShowCheck && dontShowCheck.checked);
          this.startTour(true); // Demo mode with automatic simulated interactions
        });
      }

      if (welcomeSkip) {
        welcomeSkip.addEventListener('click', () => {
          this.handleWelcomeDismiss(dontShowCheck && dontShowCheck.checked);
          this.hideWelcomeModal();
        });
      }

      // Tooltip Controls
      const btnClose = document.getElementById('wt-btn-close');
      const btnSkip = document.getElementById('wt-btn-skip');
      const btnPrev = document.getElementById('wt-btn-prev');
      const btnNext = document.getElementById('wt-btn-next');
      const demoBtn = document.getElementById('wt-demo-btn');

      if (btnClose) btnClose.addEventListener('click', () => this.exitTour());
      if (btnSkip) btnSkip.addEventListener('click', () => this.nextStep());
      if (btnPrev) btnPrev.addEventListener('click', () => this.prevStep());
      if (btnNext) btnNext.addEventListener('click', () => this.nextStep());
      if (demoBtn) {
        demoBtn.addEventListener('click', () => {
          const step = this.steps[this.currentStep];
          if (step && step.demoAction && typeof step.demoAction.handler === 'function') {
            step.demoAction.handler();
          }
        });
      }

      // Completion Modal
      const compFinish = document.getElementById('wt-complete-finish');
      const compReplay = document.getElementById('wt-complete-replay');

      if (compFinish) compFinish.addEventListener('click', () => this.hideCompleteModal());
      if (compReplay) compReplay.addEventListener('click', () => {
        this.hideCompleteModal();
        this.startTour(false);
      });
    }

    bindTriggers() {
      // Any button with id or class for tour triggers
      const triggers = document.querySelectorAll(
        '#btn-portal-tour, #btn-home-tour, .btn-walkthrough-header, [data-action="start-walkthrough"]'
      );
      triggers.forEach(btn => {
        btn.addEventListener('click', (e) => {
          e.preventDefault();
          this.showWelcomeModal();
        });
      });
    }

    /* ======================================================================
       AUTO LAUNCH & PERSISTENCE
       ====================================================================== */
    async checkAutoLaunch() {
      let completed = false;
      let dismissed = false;

      try {
        const localData = localStorage.getItem(this.storageKey);
        if (localData) {
          const parsed = JSON.parse(localData);
          completed = !!parsed.completed;
          dismissed = !!parsed.dismissed;
        }
      } catch (e) {}

      // If user is authenticated, query server session state as well
      if (this.isAuthenticated && !completed) {
        try {
          const res = await fetch(`/accounts/api/walkthrough-status/get/?role=${encodeURIComponent(this.role)}`);
          if (res.ok) {
            const data = await res.json();
            if (data.completed) completed = true;
          }
        } catch (e) {}
      }

      // If not completed and not dismissed, show welcome modal after brief warm-up
      if (!completed && !dismissed) {
        setTimeout(() => {
          this.showWelcomeModal();
        }, 800);
      }
    }

    handleWelcomeDismiss(dontShowAgain) {
      this.hideWelcomeModal();
      if (dontShowAgain) {
        try {
          const state = { completed: false, dismissed: true, timestamp: new Date().toISOString() };
          localStorage.setItem(this.storageKey, JSON.stringify(state));
        } catch (e) {}
      }
    }

    async saveCompletionStatus(completed = true) {
      try {
        const state = { completed, dismissed: true, timestamp: new Date().toISOString() };
        localStorage.setItem(this.storageKey, JSON.stringify(state));
      } catch (e) {}

      if (this.isAuthenticated) {
        try {
          await fetch('/accounts/api/walkthrough-status/', {
            method: 'POST',
            headers: {
              'Content-Type': 'application/json',
              'X-CSRFToken': this.getCSRFToken()
            },
            body: JSON.stringify({ completed, role: this.role })
          });
        } catch (e) {}
      }
    }

    getCSRFToken() {
      const match = document.cookie.match(/csrftoken=([^;]+)/);
      return match ? match[1] : '';
    }

    /* ======================================================================
       MODAL CONTROLS
       ====================================================================== */
    showWelcomeModal() {
      const modal = document.getElementById('rombines-welcome-modal');
      if (modal) modal.classList.add('active');
    }

    hideWelcomeModal() {
      const modal = document.getElementById('rombines-welcome-modal');
      if (modal) modal.classList.remove('active');
    }

    showCompleteModal() {
      const modal = document.getElementById('rombines-complete-modal');
      if (modal) modal.classList.add('active');
      this.saveCompletionStatus(true);
    }

    hideCompleteModal() {
      const modal = document.getElementById('rombines-complete-modal');
      if (modal) modal.classList.remove('active');
    }

    /* ======================================================================
       TOUR ENGINE: START, NEXT, PREV, EXIT
       ====================================================================== */
    startTour(isDemoMode = false) {
      if (!this.steps || this.steps.length === 0) return;
      this.isDemoMode = isDemoMode;
      this.active = true;
      this.currentStep = 0;

      const overlay = document.getElementById('rombines-walkthrough-overlay');
      if (overlay) overlay.classList.add('active');

      window.addEventListener('resize', this.resizeHandler, { passive: true });
      window.addEventListener('scroll', this.resizeHandler, { passive: true });
      document.addEventListener('keydown', this.keydownHandler);

      this.renderStep(0);
    }

    exitTour() {
      this.active = false;
      this.closeAnyDemoModals();

      const overlay = document.getElementById('rombines-walkthrough-overlay');
      const tooltip = document.getElementById('rombines-walkthrough-tooltip');
      const spotlight = document.getElementById('rombines-walkthrough-spotlight');
      const pointer = document.getElementById('rombines-walkthrough-pointer');

      if (overlay) overlay.classList.remove('active');
      if (tooltip) tooltip.classList.remove('visible');
      if (spotlight) spotlight.classList.remove('visible');
      if (pointer) pointer.classList.remove('visible');

      window.removeEventListener('resize', this.resizeHandler);
      window.removeEventListener('scroll', this.resizeHandler);
      document.removeEventListener('keydown', this.keydownHandler);
    }

    nextStep() {
      if (!this.active) return;
      this.closeAnyDemoModals();
      if (this.currentStep < this.steps.length - 1) {
        this.currentStep++;
        this.renderStep(this.currentStep);
      } else {
        this.exitTour();
        this.showCompleteModal();
      }
    }

    prevStep() {
      if (!this.active) return;
      this.closeAnyDemoModals();
      if (this.currentStep > 0) {
        this.currentStep--;
        this.renderStep(this.currentStep);
      }
    }

    handleKeydown(e) {
      if (!this.active) return;
      if (e.key === 'Escape') {
        this.exitTour();
      } else if (e.key === 'ArrowRight' || e.key === 'Enter') {
        this.nextStep();
      } else if (e.key === 'ArrowLeft') {
        this.prevStep();
      }
    }

    /* ======================================================================
       STEP RENDERING & SPOTLIGHT HIGHLIGHTING
       ====================================================================== */
    renderStep(index) {
      const step = this.steps[index];
      if (!step) return;

      const target = this.findTargetElement(step);
      this.activeTarget = target;

      // Update Tooltip Content
      const stepBadge = document.getElementById('wt-step-badge');
      const titleText = document.getElementById('wt-title-text');
      const titleIconWrap = document.getElementById('wt-title-icon-wrap');
      const bodyText = document.getElementById('wt-body');
      const progressFill = document.getElementById('wt-progress-fill');
      const btnPrev = document.getElementById('wt-btn-prev');
      const btnNext = document.getElementById('wt-btn-next');
      const demoBox = document.getElementById('wt-demo-box');
      const demoContent = document.getElementById('wt-demo-content');
      const demoBtn = document.getElementById('wt-demo-btn');

      if (stepBadge) stepBadge.textContent = `Step ${index + 1} of ${this.steps.length}`;
      if (titleText) titleText.textContent = step.title;
      if (titleIconWrap) titleIconWrap.innerHTML = this.getLucideIconSvg(step.icon);
      if (bodyText) bodyText.textContent = step.body;

      // Progress bar percentage
      const percent = Math.round(((index + 1) / this.steps.length) * 100);
      if (progressFill) progressFill.style.width = `${percent}%`;

      // Button states
      if (btnPrev) {
        btnPrev.disabled = index === 0;
      }
      if (btnNext) {
        if (index === this.steps.length - 1) {
          btnNext.className = 'wt-btn wt-btn-finish';
          btnNext.innerHTML = 'Finish Tour ✓';
        } else {
          btnNext.className = 'wt-btn wt-btn-next';
          btnNext.innerHTML = 'Next →';
        }
      }

      // Demo Action Box
      if (step.demoAction) {
        if (demoBox) demoBox.style.display = 'flex';
        if (demoContent) demoContent.textContent = step.demoAction.label || 'Try this simulated action.';
        if (demoBtn) {
          demoBtn.style.display = 'inline-flex';
          demoBtn.querySelector('span').textContent = step.demoAction.buttonText || 'Try Action';
        }
        // If in Demo Mode, automatically trigger safe demo interaction
        if (this.isDemoMode && typeof step.demoAction.handler === 'function') {
          setTimeout(() => {
            step.demoAction.handler();
          }, 350);
        }
      } else {
        if (demoBox) demoBox.style.display = 'none';
      }

      // Bring target into view smoothly
      if (target) {
        target.scrollIntoView({ behavior: 'smooth', block: 'center', inline: 'nearest' });
      }

      // Update coordinates after brief delay to allow scrolling to complete
      clearTimeout(this.scrollTimeout);
      this.scrollTimeout = setTimeout(() => {
        this.updateSpotlightPosition();
        const tooltip = document.getElementById('rombines-walkthrough-tooltip');
        if (tooltip) tooltip.classList.add('visible');
      }, 200);
    }

    findTargetElement(step) {
      let target = null;
      if (step.selector) {
        try {
          target = document.querySelector(step.selector);
        } catch (e) {
          target = this.queryByTextOrCustom(step.selector);
        }
      }
      if (!target && step.fallbackSelector) {
        try {
          target = document.querySelector(step.fallbackSelector);
        } catch (e) {
          target = this.queryByTextOrCustom(step.fallbackSelector);
        }
      }
      return target || document.body;
    }

    queryByTextOrCustom(selector) {
      if (selector.includes(':contains(')) {
        const match = selector.match(/(.*?):contains\(["']?(.*?)["']?\)/);
        if (match) {
          const tag = match[1] || '*';
          const text = match[2];
          const elements = Array.from(document.querySelectorAll(tag));
          return elements.find(el => el.textContent && el.textContent.includes(text)) || null;
        }
      }
      if (selector.includes(':has(')) {
        // Fallback for older browsers
        const parts = selector.split(':has(');
        const parentTag = parts[0] || '*';
        const innerSelector = parts[1].replace(/\)$/, '');
        const elements = Array.from(document.querySelectorAll(parentTag));
        return elements.find(el => el.querySelector(innerSelector)) || null;
      }
      return null;
    }

    /* ======================================================================
       SPOTLIGHT, POINTER & TOOLTIP POSITIONING
       ====================================================================== */
    updateSpotlightPosition() {
      if (!this.active) return;
      const target = this.activeTarget;
      const maskRect = document.getElementById('rombines-walkthrough-mask-rect');
      const spotlight = document.getElementById('rombines-walkthrough-spotlight');
      const pointer = document.getElementById('rombines-walkthrough-pointer');
      const tooltip = document.getElementById('rombines-walkthrough-tooltip');

      if (!target || target === document.body) {
        // Center spotlight in screen if target is body/fallback
        const w = Math.min(500, window.innerWidth - 40);
        const h = 240;
        const x = (window.innerWidth - w) / 2;
        const y = (window.innerHeight - h) / 2;
        this.applySpotlightCoords(x, y, w, h, 14);
        if (pointer) pointer.classList.remove('visible');
        if (tooltip) this.positionTooltipFallback(tooltip);
        return;
      }

      const rect = target.getBoundingClientRect();
      const padding = 8;
      const x = Math.max(0, rect.left - padding);
      const y = Math.max(0, rect.top - padding);
      const w = Math.min(window.innerWidth - x, rect.width + padding * 2);
      const h = Math.min(window.innerHeight - y, rect.height + padding * 2);

      this.applySpotlightCoords(x, y, w, h, 12);
      this.positionPointer(rect);
      this.positionTooltip(rect, tooltip);
    }

    applySpotlightCoords(x, y, w, h, rx) {
      const maskRect = document.getElementById('rombines-walkthrough-mask-rect');
      const spotlight = document.getElementById('rombines-walkthrough-spotlight');

      if (maskRect) {
        maskRect.setAttribute('x', x);
        maskRect.setAttribute('y', y);
        maskRect.setAttribute('width', w);
        maskRect.setAttribute('height', h);
        maskRect.setAttribute('rx', rx);
      }

      if (spotlight) {
        spotlight.style.left = `${x}px`;
        spotlight.style.top = `${y}px`;
        spotlight.style.width = `${w}px`;
        spotlight.style.height = `${h}px`;
        spotlight.classList.add('visible');
      }
    }

    positionPointer(rect) {
      const pointer = document.getElementById('rombines-walkthrough-pointer');
      if (!pointer) return;

      if (window.innerWidth <= 640) {
        pointer.classList.remove('visible');
        return;
      }

      // Point downward at top of element
      const px = rect.left + rect.width / 2 - 24;
      const py = Math.max(10, rect.top - 52);

      pointer.style.left = `${px}px`;
      pointer.style.top = `${py}px`;
      pointer.classList.add('visible');
    }

    positionTooltip(rect, tooltip) {
      if (!tooltip) return;
      if (window.innerWidth <= 640) {
        // Bottom sheet on mobile devices handled by CSS
        return;
      }

      const tw = tooltip.offsetWidth || 380;
      const th = tooltip.offsetHeight || 260;
      const margin = 18;

      let top, left;

      // Vertical decision: preference bottom, fallback top
      const spaceBelow = window.innerHeight - (rect.bottom + margin);
      const spaceAbove = rect.top - margin;

      if (spaceBelow >= th || spaceBelow >= spaceAbove) {
        top = rect.bottom + margin;
      } else {
        top = Math.max(15, rect.top - th - margin);
      }

      // Horizontal alignment: align with target left, clamp within viewport
      left = rect.left;
      if (left + tw > window.innerWidth - 20) {
        left = window.innerWidth - tw - 20;
      }
      if (left < 20) {
        left = 20;
      }

      tooltip.style.top = `${top}px`;
      tooltip.style.left = `${left}px`;
    }

    positionTooltipFallback(tooltip) {
      if (!tooltip || window.innerWidth <= 640) return;
      const tw = tooltip.offsetWidth || 380;
      const left = (window.innerWidth - tw) / 2;
      const top = Math.max(20, window.innerHeight * 0.45);
      tooltip.style.left = `${left}px`;
      tooltip.style.top = `${top}px`;
    }

    /* ======================================================================
       DEMO MODE SAFETY & CLEANUP
       ====================================================================== */
    showDemoModeBanner(modalEl, text) {
      if (!modalEl) return;
      let banner = modalEl.querySelector('.wt-demo-modal-banner');
      if (!banner) {
        banner = document.createElement('div');
        banner.className = 'wt-demo-modal-banner';
        banner.style.cssText = `
          background: #eff6ff;
          border: 1px solid #bfdbfe;
          border-radius: 8px;
          padding: 0.6rem 0.85rem;
          margin-bottom: 1rem;
          color: #1e40af;
          font-size: 0.82rem;
          display: flex;
          align-items: center;
          gap: 0.5rem;
          font-weight: 600;
        `;
        const header = modalEl.querySelector('.modal-header') || modalEl.firstElementChild;
        if (header) header.insertAdjacentElement('afterend', banner);
      }
      banner.innerHTML = `
        <span style="font-size: 1.1rem;">✨</span>
        <span>${text}</span>
      `;
    }

    closeAnyDemoModals() {
      // Safely close opened modals so the page state remains completely pristine
      const modals = document.querySelectorAll('.modal-overlay.open');
      modals.forEach(m => {
        m.classList.remove('open');
        const demoBanner = m.querySelector('.wt-demo-modal-banner');
        if (demoBanner) demoBanner.remove();
      });
    }

    /* ======================================================================
       SVG ICON HELPER
       ====================================================================== */
    getLucideIconSvg(name) {
      switch (name) {
        case 'shield-check':
          return `<svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/><path d="m9 12 2 2 4-4"/></svg>`;
        case 'bar-chart-3':
          return `<svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M3 3v18h18"/><path d="M18 17V9"/><path d="M13 17V5"/><path d="M8 17v-3"/></svg>`;
        case 'user-plus':
          return `<svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><line x1="19" x2="19" y1="8" y2="14"/><line x1="22" x2="16" y1="11" y2="11"/></svg>`;
        case 'users':
          return `<svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M22 21v-2a4 4 0 0 0-3-3.87"/><path d="M16 3.13a4 4 0 0 1 0 7.75"/></svg>`;
        case 'calendar':
        case 'calendar-clock':
          return `<svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect width="18" height="18" x="3" y="4" rx="2" ry="2"/><line x1="16" x2="16" y1="2" y2="6"/><line x1="8" x2="8" y1="2" y2="6"/><line x1="3" x2="21" y1="10" y2="10"/></svg>`;
        case 'file-text':
          return `<svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M14.5 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V7.5L14.5 2z"/><polyline points="14 2 14 8 20 8"/></svg>`;
        case 'compass':
          return `<svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="10"/><polygon points="16.24 7.76 14.12 14.12 7.76 16.24 9.88 9.88 16.24 7.76"/></svg>`;
        case 'qr-code':
          return `<svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect width="5" height="5" x="3" y="3" rx="1"/><rect width="5" height="5" x="16" y="3" rx="1"/><rect width="5" height="5" x="3" y="16" rx="1"/><path d="M21 16h-3a2 2 0 0 0-2 2v3"/><path d="M21 21v.01"/><path d="M12 7v3a2 2 0 0 1-2 2H7"/><path d="M3 12h.01"/><path d="M12 3h.01"/><path d="M12 16v.01"/><path d="M16 12h1"/><path d="M21 12v.01"/><path d="M12 21v-1"/></svg>`;
        case 'video':
          return `<svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="m22 8-6 4 6 4V8Z"/><rect width="14" height="12" x="2" y="6" rx="2" ry="2"/></svg>`;
        case 'heart-pulse':
          return `<svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M19 14c1.49-1.46 3-3.21 3-5.5A5.5 5.5 0 0 0 16.5 3c-1.76 0-3 .5-4.5 2-1.5-1.5-2.74-2-4.5-2A5.5 5.5 0 0 0 2 8.5c0 2.3 1.5 4.05 3 5.5l7 7Z"/><path d="M3.22 12H9.5l.5-1 2 4.5 2-7 1.5 3.5h5.27"/></svg>`;
        case 'sparkles':
          return `<svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="m12 3-1.912 5.813a2 2 0 0 1-1.275 1.275L3 12l5.813 1.912a2 2 0 0 1 1.275 1.275L12 21l1.912-5.813a2 2 0 0 1 1.275-1.275L21 12l-5.813-1.912a2 2 0 0 1-1.275-1.275L12 3Z"/></svg>`;
        case 'printer':
          return `<svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><polyline points="6 9 6 2 18 2 18 9"/><path d="M6 18H4a2 2 0 0 1-2-2v-5a2 2 0 0 1 2-2h16a2 2 0 0 1 2 2v5a2 2 0 0 1-2 2h-2"/><rect width="12" height="8" x="6" y="14"/></svg>`;
        case 'stethoscope':
          return `<svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M4.8 2.3A.3.3 0 1 0 5 2H4a2 2 0 0 0-2 2v5a6 6 0 0 0 6 6v0a6 6 0 0 0 6-6V4a2 2 0 0 0-2-2h-1a.2.2 0 1 0 .3.3"/><path d="M8 15v1a6 6 0 0 0 6 6v0a6 6 0 0 0 6-6v-4"/><circle cx="20" cy="10" r="2"/></svg>`;
        case 'bot':
          return `<svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect width="18" height="12" x="3" y="6" rx="2"/><circle cx="9" cy="12" r="1"/><circle cx="15" cy="12" r="1"/><path d="M12 2v4"/><path d="m5 10-2-2"/><path d="m19 10 2-2"/></svg>`;
        default:
          return `<svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="10"/><line x1="12" x2="12" y1="8" y2="12"/><line x1="12" x2="12.01" y1="16" y2="16"/></svg>`;
      }
    }
  }

  // Expose to window
  window.RombinesWalkthrough = RombinesWalkthrough;
})();
