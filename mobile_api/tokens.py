from importlib import import_module

from django.conf import settings
from django.contrib.auth import BACKEND_SESSION_KEY, HASH_SESSION_KEY, SESSION_KEY

SessionStore = import_module(settings.SESSION_ENGINE).SessionStore


def issue_token(user, backend='django.contrib.auth.backends.ModelBackend'):
    """Create a server-side session for `user` and return its key as the bearer token."""
    store = SessionStore()
    store[SESSION_KEY] = user._meta.pk.value_to_string(user)
    store[BACKEND_SESSION_KEY] = getattr(user, 'backend', backend)
    store[HASH_SESSION_KEY] = user.get_session_auth_hash()
    store['via'] = 'mobile_api'
    ttl = getattr(settings, 'MOBILE_TOKEN_TTL_SECONDS', getattr(settings, 'SESSION_COOKIE_AGE', 28800))
    store.set_expiry(ttl)
    store.create()
    return store.session_key


def get_session_for_token(token):
    if not token or len(token) > 64:
        return None
    store = SessionStore(session_key=token)
    # `exists` avoids silently creating a new empty session for unknown keys.
    # Require `via == 'mobile_api'` so web session cookies cannot be replayed as mobile bearer tokens (F-19).
    if not store.exists(token) or SESSION_KEY not in store or store.get('via') != 'mobile_api':
        return None
    return store


def revoke_token(token):
    store = get_session_for_token(token)
    if store is not None:
        store.delete()
        return True
    return False
