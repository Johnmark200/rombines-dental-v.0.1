/**
 * Rombines Dental Clinic - Authentication Service
 * Clean frontend authentication module with backend abstraction, session management,
 * and robust form validation.
 */

class AuthService {
  constructor() {
    this.STORAGE_USERS_KEY = "rombines_users_v1";
    this.STORAGE_SESSION_KEY = "rombines_session_v1";

    this.initDefaultData();
  }

  /**
   * Seeds demo patient record if user registry is completely empty
   */
  initDefaultData() {
    const existing = localStorage.getItem(this.STORAGE_USERS_KEY);
    if (!existing) {
      const demoUsers = [
        {
          id: "PT-2026-081",
          name: "Eleanor Vance",
          email: "patient@rombines.com",
          username: "eleanor_v",
          password: "Password123!",
          phone: "+1 (555) 234-5678",
          address: "142 Oakridge Avenue, Suite 4B",
          createdAt: "2026-01-15T08:00:00.000Z"
        }
      ];
      localStorage.setItem(this.STORAGE_USERS_KEY, JSON.stringify(demoUsers));
    }
  }

  /**
   * Retrieves all registered users from persistence
   * @returns {Array} List of user accounts
   */
  getUsers() {
    try {
      return JSON.parse(localStorage.getItem(this.STORAGE_USERS_KEY)) || [];
    } catch (e) {
      console.error("Failed to parse users database", e);
      return [];
    }
  }

  /**
   * Saves users list to persistence
   */
  saveUsers(users) {
    localStorage.setItem(this.STORAGE_USERS_KEY, JSON.stringify(users));
  }

  /**
   * Validates Registration form input
   * @param {Object} data 
   * @returns {Object} { isValid: boolean, errors: Object }
   */
  validateSignupForm(data) {
    const errors = {};
    const emailRegex = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

    if (!data.name || data.name.trim().length < 2) {
      errors.name = "Please enter your full legal name.";
    }

    if (!data.email || !emailRegex.test(data.email.trim())) {
      errors.email = "Please provide a valid email address.";
    }

    if (!data.username || data.username.trim().length < 3) {
      errors.username = "Username must be at least 3 characters.";
    } else if (!/^[a-zA-Z0-9_.-]+$/.test(data.username.trim())) {
      errors.username = "Username can only contain letters, numbers, hyphens, and underscores.";
    }

    if (!data.password || data.password.length < 8) {
      errors.password = "Password must be at least 8 characters long.";
    }

    if (data.password !== data.confirmPassword) {
      errors.confirmPassword = "Passwords do not match.";
    }

    if (!data.termsAccepted) {
      errors.terms = "You must agree to the Terms of Service and Privacy Policy.";
    }

    return {
      isValid: Object.keys(errors).length === 0,
      errors
    };
  }

  /**
   * Validates Login form input
   * @param {Object} data 
   * @returns {Object} { isValid: boolean, errors: Object }
   */
  validateLoginForm(data) {
    const errors = {};

    if (!data.identifier || data.identifier.trim().length === 0) {
      errors.identifier = "Please enter your email or username.";
    }

    if (!data.password || data.password.length === 0) {
      errors.password = "Please enter your password.";
    }

    return {
      isValid: Object.keys(errors).length === 0,
      errors
    };
  }

  /**
   * Registers a new patient account
   * @param {Object} userData 
   * @returns {Promise<Object>}
   */
  async signUp(userData) {
    // Simulate API request latency
    await new Promise((resolve) => setTimeout(resolve, 450));

    const validation = this.validateSignupForm(userData);
    if (!validation.isValid) {
      return { isOk: false, errors: validation.errors, message: "Please resolve the form errors." };
    }

    const users = this.getUsers();
    const cleanEmail = userData.email.trim().toLowerCase();
    const cleanUsername = userData.username.trim().toLowerCase();

    // Check duplicate email
    if (users.some((u) => u.email.toLowerCase() === cleanEmail)) {
      return {
        isOk: false,
        errors: { email: "An account with this email address already exists." },
        message: "An account with this email address already exists."
      };
    }

    // Check duplicate username
    if (users.some((u) => u.username.toLowerCase() === cleanUsername)) {
      return {
        isOk: false,
        errors: { username: "This username is already taken. Please choose another." },
        message: "This username is already taken."
      };
    }

    // Generate unique patient record
    const newId = "PT-" + new Date().getFullYear() + "-" + Math.floor(100 + Math.random() * 900);
    const newUser = {
      id: newId,
      name: userData.name.trim(),
      email: cleanEmail,
      username: cleanUsername,
      password: userData.password,
      phone: userData.phone ? userData.phone.trim() : "",
      createdAt: new Date().toISOString()
    };

    users.push(newUser);
    this.saveUsers(users);

    // Automatically establish active session
    this.createSession(newUser);

    return {
      isOk: true,
      user: { id: newUser.id, name: newUser.name, email: newUser.email, username: newUser.username },
      message: "Registration successful! Welcome to Rombines Dental Clinic."
    };
  }

  /**
   * Authenticates existing user
   * @param {Object} credentials { identifier, password, rememberMe }
   * @returns {Promise<Object>}
   */
  async signIn(credentials) {
    // Simulate network latency
    await new Promise((resolve) => setTimeout(resolve, 400));

    const validation = this.validateLoginForm(credentials);
    if (!validation.isValid) {
      return { isOk: false, errors: validation.errors, message: "Please fill in all required credentials." };
    }

    const query = credentials.identifier.trim().toLowerCase();
    const users = this.getUsers();

    const matchedUser = users.find(
      (u) => (u.email.toLowerCase() === query || u.username.toLowerCase() === query) && u.password === credentials.password
    );

    if (!matchedUser) {
      return {
        isOk: false,
        message: "Invalid email/username or password. Please verify your credentials."
      };
    }

    this.createSession(matchedUser, credentials.rememberMe);

    return {
      isOk: true,
      user: { id: matchedUser.id, name: matchedUser.name, email: matchedUser.email, username: matchedUser.username },
      message: "Sign in successful. Redirecting to your dashboard..."
    };
  }

  /**
   * Creates an active session
   */
  createSession(user, remember = true) {
    const sessionData = {
      user: {
        id: user.id,
        name: user.name,
        email: user.email,
        username: user.username,
        phone: user.phone || ""
      },
      token: "tok_" + Math.random().toString(36).substring(2) + Date.now().toString(36),
      expiresAt: new Date(Date.now() + 7 * 24 * 60 * 60 * 1000).toISOString()
    };

    if (remember) {
      localStorage.setItem(this.STORAGE_SESSION_KEY, JSON.stringify(sessionData));
    } else {
      sessionStorage.setItem(this.STORAGE_SESSION_KEY, JSON.stringify(sessionData));
    }
  }

  /**
   * Retrieves currently logged in user or null
   */
  getCurrentUser() {
    try {
      const stored =
        localStorage.getItem(this.STORAGE_SESSION_KEY) ||
        sessionStorage.getItem(this.STORAGE_SESSION_KEY);
      if (!stored) return null;
      const parsed = JSON.parse(stored);
      if (new Date(parsed.expiresAt) < new Date()) {
        this.signOut();
        return null;
      }
      return parsed.user;
    } catch (e) {
      return null;
    }
  }

  /**
   * Returns true if user has an active session
   */
  isAuthenticated() {
    return this.getCurrentUser() !== null;
  }

  /**
   * Guards protected pages (like dashboard.html)
   */
  requireAuth(redirectUrl = "signin.html") {
    if (!this.isAuthenticated()) {
      window.location.href = redirectUrl + "?redirect=" + encodeURIComponent(window.location.pathname);
      return false;
    }
    return true;
  }

  /**
   * Logs out current user and removes session
   */
  signOut(redirect = true) {
    localStorage.removeItem(this.STORAGE_SESSION_KEY);
    sessionStorage.removeItem(this.STORAGE_SESSION_KEY);
    if (redirect && typeof window !== "undefined" && window.location) {
      window.location.href = "index.html";
    }
  }

  /**
   * Handles password reset requests via the Django backend
   */
  async resetPassword(email) {
    try {
      const getCookie = (name) => {
        const match = document.cookie.match(new RegExp("(^| )" + name + "=([^;]+)"));
        return match ? decodeURIComponent(match[2]) : "";
      };
      const resp = await fetch("/accounts/api/password-reset/", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-CSRFToken": getCookie("csrftoken"),
        },
        body: JSON.stringify({ email: (email || "").trim() }),
      });
      const data = await resp.json();
      if (resp.ok && data.status === "ok") {
        return { isOk: true, message: data.message };
      }
      return {
        isOk: false,
        message: data.message || "This email account does not exist in our database.",
      };
    } catch (err) {
      return {
        isOk: false,
        message: "Unable to process password reset request at this time.",
      };
    }
  }
}

// Global instance
window.rombinesAuth = new AuthService();
