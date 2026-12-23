from pathlib import Path

# Pocket ID OIDC. The Pocket ID operator writes the client credentials to the
# netbox-oidc-credentials Secret, mounted at /run/secrets/oidc.
SOCIAL_AUTH_OIDC_OIDC_ENDPOINT = "https://auth.greyrock.io"
SOCIAL_AUTH_OIDC_KEY = Path("/run/secrets/oidc/CLIENT_ID").read_text().strip()
SOCIAL_AUTH_OIDC_SECRET = Path("/run/secrets/oidc/CLIENT_SECRET").read_text().strip()
# Pocket ID signs ID tokens with RS256.
SOCIAL_AUTH_OIDC_JWT_ALGORITHMS = ["RS256"]
SOCIAL_AUTH_OIDC_SCOPE = ["openid", "profile", "email"]
SOCIAL_AUTH_OIDC_USE_PKCE = True
SOCIAL_AUTH_REDIRECT_IS_HTTPS = True
SOCIAL_AUTH_BACKEND_ATTRS = {"oidc": ("Pocket ID", "login")}
