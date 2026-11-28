<<<<<<< HEAD
# Rombines Dental Clinic - Website & Patient Portal

A modern, accessible, and responsive multi-page web application and patient portal for **Rombines Dental Clinic** ("Confident care for every smile").

Built with a modular frontend architecture, separating HTML structure, CSS design tokens, and JavaScript modules without monolithic embedded scripts.

---

## 📁 Directory Structure

```text
rombines/
├── index.html                   # Primary landing page (Hero, Services, Announcements, Events, Booking)
├── landing_page.html            # Preserved canonical landing page, updated to modular assets
├── about.html                   # Clinic philosophy, purpose, mission, vision, and patient journey
├── contact.html                 # Direct contact info, map details, emergency instructions, and booking
├── signin.html                  # Secure patient login with validation and quick demo autofill
├── signup.html                  # Patient registration with live field validation and terms check
├── dashboard.html               # Protected Patient Portal (appointments, metrics, booking, profile)
├── privacy.html                 # Patient health data privacy policy
├── terms.html                   # Clinic terms of service and booking policies
│
├── css/
│   ├── style.css                # Design tokens, color palette, typography, buttons, cards, modals
│   ├── navigation.css           # Sticky header, brand emblem, desktop nav, and mobile drawer
│   ├── auth.css                 # Centered card layouts, form fields, password toggles, status alerts
│   ├── dashboard.css            # Patient portal sidebar/topbar layout, stats widgets, appointment list
│   └── responsive.css           # Breakpoint media queries (<=920px, <=640px) and reduced-motion
│
├── js/
│   ├── video-background.js      # Reusable background video component with mobile/poster fallbacks
│   ├── navigation.js            # Header scroll states, mobile drawer toggle, scrollspy, dynamic auth nav
│   ├── auth.js                  # Frontend auth service (signUp, signIn, signOut, sessions, validations)
│   ├── forms.js                 # Appointment booking & contact form handler with local storage sync
│   ├── dashboard.js             # Patient portal controller, appointment management, new booking modal
│   └── main.js                  # Landing page coordinator (service modals, events, announcements)
│
├── assets/
│   ├── logos/                   # Clinic SVG vector logos
│   ├── icons/                   # Favicons and SVG symbols
│   ├── images/                  # Clinic photography and poster fallbacks
│   └── videos/                  # Ambient background video loops
│
└── README.md                    # Project documentation and architecture guide
```

---

## 🎨 Visual Identity & Design Tokens

The clinic design language preserves warm, reassuring dental healthcare aesthetics:
- **Primary Navy**: `#102c3e`
- **Secondary Sage / Teal**: `#3e7774`
- **Accent Coral**: `#c96d62`
- **Background Cream**: `#f7f2e9`
- **Surface Warm Off-White**: `#fffdf8`
- **Headings Font**: `"Fraunces", serif`
- **Body Font**: `"Libre Franklin", sans-serif`
- **Icons**: Lucide Icons

---

## 🔐 Authentication & Patient Portal

### Out-of-the-Box Demo Account
A pre-seeded demo patient record is configured in `js/auth.js` for immediate testing:
- **Email**: `patient@rombines.com`
- **Password**: `Password123!`
- *Tip: On `signin.html`, click the **"Auto-Fill"** button to populate these credentials with one click.*

### Features
1. **Sign Up (`signup.html`)**:
   - Validates legal name, email format, minimum 8-character password, password confirmation matching, and mandatory terms acceptance.
   - Prevents duplicate email or username registrations.
   - Saves new patient records into `localStorage` and automatically starts an authenticated session.
2. **Sign In (`signin.html`)**:
   - Validates credentials against registered users.
   - Shows loading state and descriptive error alerts.
   - Redirects to `dashboard.html` upon success.
3. **Protected Dashboard (`dashboard.html`)**:
   - Automatically redirects unauthenticated visitors to `signin.html`.
   - Displays personalized patient greeting, patient ID, and profile details.
   - Displays real-time counts for total appointments, confirmed visits, and pending reviews.
   - Lists booked appointments with status badges (`Confirmed`, `Under Review`, `Completed`).
   - Includes appointment cancellation and a "+ New Request" modal form.
   - Any appointment booked via the landing page or contact page is immediately synchronized and appears in the dashboard!

---

## 🎥 Background Video Component (`js/video-background.js`)

A reusable, modular class supporting:
- Configurable autoplay, muted playback, loop, and playback rate.
- Configurable overlay color and opacity (`overlayOpacity: 0.55`).
- Automatic fallback to high-resolution poster image when:
  - Device is mobile (`<= 640px`) to conserve battery and bandwidth.
  - User has `prefers-reduced-motion` enabled.
  - Browser has `Save-Data` network restrictions active.
  - Video stream fails to load or browser autoplay policy intervenes.

---

## 🚀 Running the Project

The website can be hosted on any web server (e.g. Laragon, Apache, Nginx, or Live Server) or opened directly in a modern web browser:

1. **Via Django (Recommended)**:
   - Copy `.env.example` to `.env` and configure your environment variables:
     ```bash
     cp .env.example .env
     ```
   - Install dependencies:
     ```bash
     py -m pip install -r requirements.txt
     ```
   - Run database migrations and start the server:
     ```bash
     py manage.py migrate
     py manage.py runserver
     ```

2. **Via Docker Compose**:
   - Ensure `.env` is configured for your environment (`POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, `DJANGO_SECRET_KEY`).
   - Build and start the containers:
     ```bash
     docker compose up --build -d
     ```

3. **Generating a Strong Django Secret Key**:
   ```bash
   py -c "from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())"
   ```

4. **Configuring SMTP & Semaphore SMS**:
   - **Development Email**: Set `DJANGO_EMAIL_BACKEND=django.core.mail.backends.console.EmailBackend` in `.env` to print transactional emails to the console.
   - **Production SMTP**: Set `DJANGO_EMAIL_BACKEND=django.core.mail.backends.smtp.EmailBackend`, along with `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_USE_TLS`, `EMAIL_HOST_USER`, and `EMAIL_HOST_PASSWORD` in `.env`.
   - **Semaphore SMS**: Set `SEMAPHORE_API_KEY` and `SEMAPHORE_SENDER_NAME` in `.env` for live Philippine SMS delivery (leave `SEMAPHORE_API_KEY` empty for safe log simulation).

=======
# rombines-dental-v.0.1
>>>>>>> origin/main
