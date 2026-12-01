from dataclasses import dataclass
import jwt
from jwt import PyJWKClient
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from config import settings

bearer_scheme = HTTPBearer(auto_error=True)
jwks_client = PyJWKClient(settings.jwks_uri, cache_keys=True, lifespan=3600)


@dataclass(frozen=True)
class TokenUser:
    oid: str
    upn: str
    name: str
    roles: list[str]


def verify_entra_jwt(
    credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme),
) -> TokenUser:
    token = credentials.credentials
    try:
        signing_key = jwks_client.get_signing_key_from_jwt(token)
        claims = jwt.decode(
            token,
            signing_key.key,
            algorithms=["RS256"],
            audience=settings.valid_audiences,
            issuer=settings.valid_issuers,
            options={"require": ["exp", "iat", "iss", "aud"]},
        )
    except jwt.PyJWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Invalid or expired Entra ID token: {exc}",
        ) from exc

    roles = claims.get("roles", [])
    if not isinstance(roles, list):
        roles = []

    upn = (
        claims.get("preferred_username")
        or claims.get("upn")
        or claims.get("email")
        or claims.get("sub", "unknown")
    )

    return TokenUser(
        oid=claims.get("oid", claims.get("sub", "")),
        upn=upn.lower(),
        name=claims.get("name", upn),
        roles=roles,
    )


def require_roles(*allowed_roles: str):
    def _guard(user: TokenUser = Depends(verify_entra_jwt)) -> TokenUser:
        if not any(role in user.roles for role in allowed_roles):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Zero Trust RBAC denied. Required one of: {list(allowed_roles)}",
            )
        return user

    return _guard