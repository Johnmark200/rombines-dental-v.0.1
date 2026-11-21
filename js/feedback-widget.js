/* ==========================================================================
   Rombines Dental Clinic - Unified Star-Rating & Feedback Widget
   Supports 3 contexts:
     - public_website
     - application
     - patient_portal
   ========================================================================== */
(function () {
  'use strict';

  const CONFIG_ENDPOINT = '/feedback/api/config/';
  const SUBMIT_ENDPOINT = '/feedback/api/submit/';

  const SOURCE_SPECS = {
    public_website: {
      kicker: 'Website Feedback',
      title: 'How was your experience with our website?',
      subtitle: 'Tell us what worked well or how we can make browsing and booking even smoother.',
      prompt: 'Tap a star to rate your website experience',
      labels: {
        5: '5 Stars — Excellent',
        4: '4 Stars — Very Good',
        3: '3 Stars — Good',
        2: '2 Stars — Fair',
        1: '1 Star — Poor',
      },
      categories: [
        'Website Design and Appearance',
        'Website Navigation',
        'Appointment Request Process',
        'Information and Content',
        'Website Performance',
        'General Suggestions',
        'Other',
      ],
      showVisitorFields: true,
      showSubRatings: false,
      showPatientFields: false,
    },
    application: {
      kicker: 'Application Experience',
      title: 'Rate Your Application Experience',
      subtitle: 'Share quick feedback on usability, speed, and tools so we can keep improving your workflow.',
      prompt: 'How would you rate your overall experience using our application?',
      labels: {
        5: '5 Stars — Excellent',
        4: '4 Stars — Very Good',
        3: '3 Stars — Good',
        2: '2 Stars — Fair',
        1: '1 Star — Poor',
      },
      categories: [
        'Overall Application Experience',
        'Ease of Use',
        'Navigation and Accessibility',
        'Application Performance',
        'Features and Functionality',
        'Other',
      ],
      subRatingDimensions: [
        { key: 'overall_experience', label: 'Overall Experience' },
        { key: 'ease_of_use', label: 'Ease of Use' },
        { key: 'navigation_accessibility', label: 'Navigation & Accessibility' },
        { key: 'performance', label: 'Performance' },
        { key: 'features_functionality', label: 'Features & Functionality' },
      ],
      inviteTitle: 'Enjoying the Rombines Workspace?',
      inviteCopy: 'Take 20 seconds to rate your overall experience with the application and suggest improvements.',
      showVisitorFields: false,
      showSubRatings: true,
      showPatientFields: false,
    },
    patient_portal: {
      kicker: 'Patient Care Feedback',
      title: 'We Value Your Feedback!',
      subtitle: 'Your experience matters to us. Please share your thoughts so we can continue improving our dental services.',
      prompt: 'How satisfied are you with your experience at our dental clinic?',
      labels: {
        5: '5 Stars — Very Satisfied',
        4: '4 Stars — Satisfied',
        3: '3 Stars — Neutral',
        2: '2 Stars — Dissatisfied',
        1: '1 Star — Very Dissatisfied',
      },
      categories: [
        'Dental Services',
        'Dentist and Staff',
        'Appointment Scheduling',
        'Waiting Time and Queue Management',
        'Clinic Environment and Cleanliness',
        'Patient Portal Experience',
        'Overall Patient Experience',
        'Other',
      ],
      inviteTitle: 'We Value Your Feedback!',
      inviteCopy: 'Your experience matters to us. Please share your thoughts so we can continue improving our dental services.',
      showVisitorFields: false,
      showSubRatings: false,
      showPatientFields: true,
    },
  };

  function getCsrfToken() {
    const match = document.cookie.match(/(?:^|;\s*)csrftoken=([^;]+)/);
    return match ? decodeURIComponent(match[1]) : '';
  }

  function storageKey(source) {
    return 'rombines_fb_cooldown_' + source;
  }

  function isInCooldown(source) {
    try {
      const until = Number(localStorage.getItem(storageKey(source)) || 0);
      return Date.now() < until;
    } catch (_) {
      return false;
    }
  }

  function setCooldownHours(source, hours) {
    try {
      const ms = Math.max(1, Number(hours || 24)) * 3600 * 1000;
      localStorage.setItem(storageKey(source), String(Date.now() + ms));
    } catch (_) {}
  }

  function hasActiveCriticalWorkflow() {
    if (document.querySelector('.modal-overlay.open, .glass-modal-backdrop.open, .fb-modal-backdrop.open')) {
      return true;
    }
    const active = document.activeElement;
    if (active && ['INPUT', 'TEXTAREA', 'SELECT'].includes(active.tagName)) {
      return true;
    }
    return false;
  }

  let modalEl = null;
  let inviteEl = null;
  let activeSource = 'public_website';
  let selectedRating = 0;
  let subRatings = {};
  let wouldRecommend = null;
  let lastTriggerEl = null;
  let remoteConfig = null;
  let submitting = false;

  function ensureModal() {
    if (modalEl) return modalEl;
    modalEl = document.createElement('div');
    modalEl.className = 'fb-modal-backdrop';
    modalEl.id = 'rombines-feedback-modal';
    modalEl.setAttribute('role', 'dialog');
    modalEl.setAttribute('aria-modal', 'true');
    modalEl.setAttribute('aria-labelledby', 'fb-modal-title');
    modalEl.addEventListener('click', function (e) {
      if (e.target === modalEl) closeModal();
    });
    document.body.appendChild(modalEl);
    document.addEventListener('keydown', function (e) {
      if (e.key === 'Escape' && modalEl && modalEl.classList.contains('open')) {
        closeModal();
      }
    });
    return modalEl;
  }

  function renderModalContent(source) {
    const spec = SOURCE_SPECS[source] || SOURCE_SPECS.public_website;
    activeSource = source;
    selectedRating = 0;
    subRatings = {};
    wouldRecommend = null;
    submitting = false;

    const categoryOptions = spec.categories
      .map(function (c) {
        return '<option value="' + c.replace(/"/g, '&quot;') + '">' + c + '</option>';
      })
      .join('');

    let subRatingsHtml = '';
    if (spec.showSubRatings && spec.subRatingDimensions) {
      subRatingsHtml =
        '<div class="fb-field"><label>Rate Specific Areas (Optional)</label><div class="fb-subratings-grid">' +
        spec.subRatingDimensions
          .map(function (dim) {
            const stars = [1, 2, 3, 4, 5]
              .map(function (n) {
                return (
                  '<button type="button" class="fb-mini-star" data-sub-key="' +
                  dim.key +
                  '" data-sub-val="' +
                  n +
                  '" aria-label="' +
                  dim.label +
                  ' ' +
                  n +
                  ' stars">&#9733;</button>'
                );
              })
              .join('');
            return '<div class="fb-subrating-item"><span>' + dim.label + '</span><div class="fb-mini-stars">' + stars + '</div></div>';
          })
          .join('') +
        '</div></div>';
    }

    let visitorHtml = '';
    if (spec.showVisitorFields) {
      visitorHtml =
        '<div class="fb-field-row">' +
        '  <div class="fb-field">' +
        '    <label for="fb-visitor-name">Your Name (Optional)</label>' +
        '    <input type="text" id="fb-visitor-name" maxlength="120" placeholder="e.g. Maria Santos">' +
        '  </div>' +
        '  <div class="fb-field">' +
        '    <label for="fb-visitor-email">Email Address (Optional)</label>' +
        '    <input type="email" id="fb-visitor-email" maxlength="254" placeholder="e.g. maria@example.com">' +
        '  </div>' +
        '</div>';
    }

    let patientExtraHtml = '';
    if (spec.showPatientFields) {
      patientExtraHtml =
        '<div class="fb-field">' +
        '  <label for="fb-suggestions">Suggestions for Improvement (Optional)</label>' +
        '  <textarea id="fb-suggestions" maxlength="1500" placeholder="Share any ideas that could make your next visit even better..."></textarea>' +
        '</div>' +
        '<div class="fb-field">' +
        '  <label>Would you recommend Rombines Dental Clinic to others? (Optional)</label>' +
        '  <div class="fb-recommend-row">' +
        '    <button type="button" class="fb-choice-pill" data-recommend="yes">Yes, definitely</button>' +
        '    <button type="button" class="fb-choice-pill" data-recommend="no">Not at this time</button>' +
        '  </div>' +
        '</div>' +
        '<div class="fb-privacy-note">' +
        '  <span>&#128274;</span>' +
        '  <span>Your feedback is private and used strictly for quality improvement. Please do not include sensitive medical details or passwords.</span>' +
        '</div>';
    }

    const starButtons = [1, 2, 3, 4, 5]
      .map(function (n) {
        return (
          '<button type="button" class="fb-star-btn" role="radio" aria-checked="false" data-rating="' +
          n +
          '" aria-label="' +
          spec.labels[n] +
          '">&#9733;</button>'
        );
      })
      .join('');

    const dialog = ensureModal();
    dialog.innerHTML =
      '<div class="fb-modal-dialog">' +
      '  <div class="fb-modal-header">' +
      '    <div>' +
      '      <span class="fb-modal-kicker">' + spec.kicker + '</span>' +
      '      <h2 class="fb-modal-title" id="fb-modal-title">' + spec.title + '</h2>' +
      '      <p class="fb-modal-subtitle">' + spec.subtitle + '</p>' +
      '    </div>' +
      '    <button type="button" class="fb-close-btn" id="fb-close-x" aria-label="Close feedback dialog">&times;</button>' +
      '  </div>' +
      '  <form id="fb-form" novalidate>' +
      '    <div class="fb-hp-field" aria-hidden="true"><label for="fb-hp">Website</label><input type="text" id="fb-hp" name="website_hp" tabindex="-1" autocomplete="off"></div>' +
      '    <div class="fb-star-section">' +
      '      <p class="fb-star-prompt">' + spec.prompt + ' <span style="color:#c96d62;">*</span></p>' +
      '      <div class="fb-stars-row" role="radiogroup" aria-label="Star rating">' + starButtons + '</div>' +
      '      <div class="fb-rating-label" id="fb-rating-label" aria-live="polite">Select a star rating</div>' +
      '    </div>' +
      '    <div class="fb-field">' +
      '      <label for="fb-category">Feedback Category</label>' +
      '      <select id="fb-category" required>' + categoryOptions + '</select>' +
      '    </div>' +
      subRatingsHtml +
      '    <div class="fb-field">' +
      '      <label for="fb-comments">' + (spec.showPatientFields ? 'Written Feedback (Optional)' : 'Comments or Suggestions (Optional)') + '</label>' +
      '      <textarea id="fb-comments" maxlength="2000" placeholder="Share your thoughts with our team..."></textarea>' +
      '    </div>' +
      patientExtraHtml +
      visitorHtml +
      '    <div class="fb-alert fb-alert-error" id="fb-error-box" role="alert"></div>' +
      '    <div class="fb-actions-row">' +
      '      <button type="button" class="fb-btn fb-btn-ghost" id="fb-cancel-btn">Cancel</button>' +
      '      <button type="submit" class="fb-btn fb-btn-primary" id="fb-submit-btn">Submit Feedback</button>' +
      '    </div>' +
      '  </form>' +
      '</div>';

    bindModalEvents(spec);
  }

  function updateStarsUI(spec, hoverVal) {
    const stars = modalEl.querySelectorAll('.fb-star-btn');
    const displayVal = hoverVal || selectedRating;
    stars.forEach(function (btn) {
      const val = Number(btn.getAttribute('data-rating'));
      btn.classList.toggle('is-selected', val <= selectedRating);
      btn.classList.toggle('is-hover', hoverVal > 0 && val <= hoverVal);
      btn.setAttribute('aria-checked', String(val === selectedRating));
    });
    const labelEl = modalEl.querySelector('#fb-rating-label');
    if (labelEl) {
      labelEl.textContent = displayVal ? spec.labels[displayVal] : 'Select a star rating';
    }
  }

  function bindModalEvents(spec) {
    const closeX = modalEl.querySelector('#fb-close-x');
    const cancelBtn = modalEl.querySelector('#fb-cancel-btn');
    if (closeX) closeX.addEventListener('click', closeModal);
    if (cancelBtn) cancelBtn.addEventListener('click', closeModal);

    const stars = modalEl.querySelectorAll('.fb-star-btn');
    stars.forEach(function (btn) {
      const val = Number(btn.getAttribute('data-rating'));
      btn.addEventListener('mouseenter', function () {
        updateStarsUI(spec, val);
      });
      btn.addEventListener('mouseleave', function () {
        updateStarsUI(spec, 0);
      });
      btn.addEventListener('click', function () {
        selectedRating = val;
        updateStarsUI(spec, 0);
      });
      btn.addEventListener('keydown', function (e) {
        if (e.key === 'ArrowRight' || e.key === 'ArrowUp') {
          e.preventDefault();
          selectedRating = Math.min(5, (selectedRating || val) + 1);
          updateStarsUI(spec, 0);
        } else if (e.key === 'ArrowLeft' || e.key === 'ArrowDown') {
          e.preventDefault();
          selectedRating = Math.max(1, (selectedRating || val) - 1);
          updateStarsUI(spec, 0);
        }
      });
    });

    modalEl.querySelectorAll('.fb-mini-star').forEach(function (btn) {
      btn.addEventListener('click', function () {
        const key = btn.getAttribute('data-sub-key');
        const val = Number(btn.getAttribute('data-sub-val'));
        subRatings[key] = val;
        modalEl.querySelectorAll('.fb-mini-star[data-sub-key="' + key + '"]').forEach(function (s) {
          s.classList.toggle('is-selected', Number(s.getAttribute('data-sub-val')) <= val);
        });
      });
    });

    modalEl.querySelectorAll('.fb-choice-pill').forEach(function (btn) {
      btn.addEventListener('click', function () {
        const val = btn.getAttribute('data-recommend');
        wouldRecommend = val === 'yes';
        modalEl.querySelectorAll('.fb-choice-pill').forEach(function (b) {
          b.classList.toggle('active', b === btn);
        });
      });
    });

    const form = modalEl.querySelector('#fb-form');
    if (form) {
      form.addEventListener('submit', function (e) {
        e.preventDefault();
        submitFeedback();
      });
    }
  }

  function showError(msg) {
    const errBox = modalEl && modalEl.querySelector('#fb-error-box');
    if (errBox) {
      errBox.textContent = msg;
      errBox.classList.add('show');
    }
  }

  function clearError() {
    const errBox = modalEl && modalEl.querySelector('#fb-error-box');
    if (errBox) {
      errBox.textContent = '';
      errBox.classList.remove('show');
    }
  }

  async function submitFeedback() {
    if (submitting) return;
    clearError();

    if (!selectedRating || selectedRating < 1 || selectedRating > 5) {
      showError('Please select a star rating before submitting.');
      return;
    }

    const submitBtn = modalEl.querySelector('#fb-submit-btn');
    const categoryEl = modalEl.querySelector('#fb-category');
    const commentsEl = modalEl.querySelector('#fb-comments');
    const suggestionsEl = modalEl.querySelector('#fb-suggestions');
    const nameEl = modalEl.querySelector('#fb-visitor-name');
    const emailEl = modalEl.querySelector('#fb-visitor-email');
    const hpEl = modalEl.querySelector('#fb-hp');

    const payload = {
      source: activeSource,
      rating: selectedRating,
      category: categoryEl ? categoryEl.value : '',
      comments: commentsEl ? commentsEl.value.trim() : '',
      suggestions: suggestionsEl ? suggestionsEl.value.trim() : '',
      would_recommend: wouldRecommend,
      sub_ratings: subRatings,
      visitor_name: nameEl ? nameEl.value.trim() : '',
      visitor_email: emailEl ? emailEl.value.trim() : '',
      website_hp: hpEl ? hpEl.value : '',
    };

    submitting = true;
    if (submitBtn) {
      submitBtn.disabled = true;
      submitBtn.textContent = 'Submitting...';
    }

    try {
      const resp = await fetch(SUBMIT_ENDPOINT, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'X-CSRFToken': getCsrfToken(),
          'X-Requested-With': 'XMLHttpRequest',
        },
        credentials: 'same-origin',
        body: JSON.stringify(payload),
      });

      const data = await resp.json().catch(function () {
        return { message: 'Unexpected server response.' };
      });

      if (!resp.ok) {
        showError(data.message || 'Unable to submit feedback right now. Please try again.');
        submitting = false;
        if (submitBtn) {
          submitBtn.disabled = false;
          submitBtn.textContent = 'Submit Feedback';
        }
        return;
      }

      // Persist cooldown after successful submission
      const cooldownHrs =
        remoteConfig && remoteConfig[activeSource] ? remoteConfig[activeSource].cooldown_hours : 168;
      setCooldownHours(activeSource, cooldownHrs);
      dismissInvite();

      const dialogInner = modalEl.querySelector('.fb-modal-dialog');
      if (dialogInner) {
        dialogInner.innerHTML =
          '<div class="fb-thankyou">' +
          '  <div class="fb-thankyou-icon" aria-hidden="true">&#10003;</div>' +
          '  <h3>Thank You for Your Feedback!</h3>' +
          '  <p>' + (data.message || 'Your feedback has been recorded and helps us serve you better.') + '</p>' +
          '  <button type="button" class="fb-btn fb-btn-primary" id="fb-done-btn">Done</button>' +
          '</div>';
        const doneBtn = dialogInner.querySelector('#fb-done-btn');
        if (doneBtn) {
          doneBtn.addEventListener('click', closeModal);
          doneBtn.focus();
        }
      }
    } catch (_) {
      showError('Network error while sending feedback. Please check your connection and try again.');
      submitting = false;
      if (submitBtn) {
        submitBtn.disabled = false;
        submitBtn.textContent = 'Submit Feedback';
      }
    }
  }

  function openModal(source) {
    lastTriggerEl = document.activeElement;
    dismissInvite();
    renderModalContent(source || activeSource);
    modalEl.classList.add('open');
    const firstStar = modalEl.querySelector('.fb-star-btn');
    if (firstStar) setTimeout(function () { firstStar.focus(); }, 60);
  }

  function closeModal() {
    if (modalEl) {
      modalEl.classList.remove('open');
    }
    if (lastTriggerEl && typeof lastTriggerEl.focus === 'function') {
      lastTriggerEl.focus();
    }
  }

  function dismissInvite() {
    if (inviteEl && inviteEl.parentNode) {
      inviteEl.parentNode.removeChild(inviteEl);
      inviteEl = null;
    }
  }

  function showInviteToast(source, cooldownHours) {
    if (inviteEl || hasActiveCriticalWorkflow() || isInCooldown(source)) return;
    const spec = SOURCE_SPECS[source];
    if (!spec) return;

    inviteEl = document.createElement('aside');
    inviteEl.className = 'fb-invite-toast' + (source === 'patient_portal' ? ' is-patient' : '');
    inviteEl.setAttribute('role', 'region');
    inviteEl.setAttribute('aria-label', spec.inviteTitle);
    inviteEl.innerHTML =
      '<div class="fb-invite-head">' +
      '  <h3 class="fb-invite-title">' + spec.inviteTitle + '</h3>' +
      '  <button type="button" class="fb-invite-close" aria-label="Dismiss invitation">&times;</button>' +
      '</div>' +
      '<p class="fb-invite-copy">' + spec.inviteCopy + '</p>' +
      '<div class="fb-invite-actions">' +
      '  <button type="button" class="fb-btn fb-btn-primary" id="fb-invite-open">Rate Now &#9733;</button>' +
      '  <button type="button" class="fb-btn fb-btn-ghost" id="fb-invite-later">Later</button>' +
      '</div>';

    document.body.appendChild(inviteEl);

    inviteEl.querySelector('#fb-invite-open').addEventListener('click', function () {
      openModal(source);
    });
    inviteEl.querySelector('#fb-invite-later').addEventListener('click', function () {
      setCooldownHours(source, 24);
      dismissInvite();
    });
    inviteEl.querySelector('.fb-invite-close').addEventListener('click', function () {
      setCooldownHours(source, cooldownHours || 168);
      dismissInvite();
    });
  }

  function mountPublicFloatingButton() {
    if (document.getElementById('rombines-public-feedback-btn')) return;
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.id = 'rombines-public-feedback-btn';
    btn.className = 'fb-floating-trigger';
    btn.setAttribute('aria-label', 'How was your experience with our website? Open feedback form');
    btn.innerHTML =
      '<span class="fb-floating-star" aria-hidden="true">&#9733;</span>' +
      '<span>How was your experience with our website?</span>';
    btn.addEventListener('click', function () {
      openModal('public_website');
    });
    document.body.appendChild(btn);
  }

  async function init(source) {
    activeSource = source || 'public_website';
    try {
      const resp = await fetch(CONFIG_ENDPOINT, { credentials: 'same-origin' });
      if (resp.ok) {
        const json = await resp.json();
        remoteConfig = json.config || null;
      }
    } catch (_) {
      remoteConfig = null;
    }

    const srcCfg = remoteConfig && remoteConfig[activeSource] ? remoteConfig[activeSource] : { enabled: true, cooldown_hours: 168, delay_seconds: 12 };
    if (!srcCfg.enabled) return;

    if (activeSource === 'public_website') {
      mountPublicFloatingButton();
    } else if (activeSource === 'application' || activeSource === 'patient_portal') {
      if (!isInCooldown(activeSource)) {
        const delayMs = Math.max(3, Number(srcCfg.delay_seconds || 10)) * 1000;
        window.setTimeout(function () {
          showInviteToast(activeSource, srcCfg.cooldown_hours);
        }, delayMs);
      }
    }
  }

  window.RombinesFeedback = {
    init: init,
    open: openModal,
    close: closeModal,
  };

  document.addEventListener('DOMContentLoaded', function () {
    const marker = document.querySelector('[data-feedback-source]');
    if (marker) {
      const src = marker.getAttribute('data-feedback-source');
      if (src) init(src);
    }
  });
})();
