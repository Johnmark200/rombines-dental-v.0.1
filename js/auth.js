/**
 * Authentication Helper Module (Server-Session Backed)
 *
 * Security Remediation (F-23):
 * - Removed hardcoded demo credentials (`patient@rombines.com` / `Password123!`).
 * - Removed client-side `localStorage` password storage and session spoofing.
 * - All authentication, session validation, and role enforcement are performed
 *   exclusively on the Django backend via HttpOnly session cookies and CSRF tokens.
 */

const AuthService = {
  initDefaultData: function () {
    // Legacy client-side localStorage user seeding has been permanently retired (F-23).
    try {
      localStorage.removeItem('rombines_users');
      localStorage.removeItem('rombines_session');
    } catch (e) {}
  },

  register: function () {
    return {
      success: false,
      message: 'Please use the official server-backed registration form at /accounts/signup/.'
    };
  },

  login: function () {
    return {
      success: false,
      message: 'Please use the official server-backed sign-in form at /accounts/login/.'
    };
  },

  logout: function () {
    try {
      localStorage.removeItem('rombines_users');
      localStorage.removeItem('rombines_session');
    } catch (e) {}
    window.location.href = '/';
  },

  getCurrentUser: function () {
    return null;
  },

  isAuthenticated: function () {
    return false;
  },

  updateProfile: function () {
    return {
      success: false,
      message: 'Profile updates must be submitted through the authenticated Django portal.'
    };
  },

  requireAuth: function () {
    window.location.href = '/accounts/login/';
    return null;
  }
};

AuthService.initDefaultData();
window.AuthService = AuthService;
