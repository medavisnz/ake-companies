from django.conf import settings
from django.contrib.auth.views import redirect_to_login
from django.shortcuts import render

from . import access

# Pages that work without being signed in.
# "/api/" is for n8n, which has no sign-in. Every view under it must check the
# shared secret itself (see registry/api.py); a test checks that they do.
OPEN_PREFIXES = (
    "/sign-in/",
    "/oidc/",
    "/" + settings.STATIC_URL.strip("/") + "/",
    "/healthz",
    "/api/",
)
# Pages a signed-in person with no role can still use.
NO_ROLE_PREFIXES = OPEN_PREFIXES + ("/sign-out/",)


class RequireSignInAndRoleMiddleware:
    """Nothing is visible without signing in, and nothing without a role.

    A person who signs in before an Administrator has given them a role sees
    only a "waiting for access" page.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        path = request.path
        if not request.user.is_authenticated:
            if path.startswith(OPEN_PREFIXES):
                return self.get_response(request)
            return redirect_to_login(request.get_full_path())
        if not access.has_any_role(request.user) and not path.startswith(NO_ROLE_PREFIXES):
            return render(request, "accounts/no_access.html", status=403)
        return self.get_response(request)
