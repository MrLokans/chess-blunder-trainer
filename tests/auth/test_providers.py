from __future__ import annotations

from blunder_tutor.auth import (
    CREDENTIALS_PROVIDER_NAME,
    AuthDb,
    BcryptHasher,
    CredentialsProvider,
    Email,
    IdentityRepository,
    PasswordHash,
    Username,
    UserRepository,
    ValidationRules,
    make_identity_id,
    make_user_id,
)
from tests.helpers.auth import TEST_BCRYPT_COST


def _cheap_hash(password: str) -> PasswordHash:
    """Test-only cheap-cost hash for seeded users. Module-level
    `hash_password` from production code uses the library default cost
    (~160ms); this shim costs ~0.8ms.
    """
    return BcryptHasher(ValidationRules.default(), cost=TEST_BCRYPT_COST).hash(password)


async def _seed_user(
    auth_db: AuthDb,
    username: str,
    password: str,
    email: str | None = None,
) -> None:
    users = UserRepository(db=auth_db)
    identities = IdentityRepository(db=auth_db)
    uid = make_user_id()
    await users.insert(
        user_id=uid,
        username=Username(username),
        email=Email(email) if email else None,
    )
    await identities.insert(
        identity_id=make_identity_id(),
        user_id=uid,
        provider=CREDENTIALS_PROVIDER_NAME,
        provider_subject=username,
        credential=_cheap_hash(password),
    )


def _provider(
    auth_db: AuthDb, *, cost: int | None = TEST_BCRYPT_COST
) -> CredentialsProvider:
    rules = ValidationRules.default()
    return CredentialsProvider(
        identities=IdentityRepository(db=auth_db),
        hasher=BcryptHasher(rules, cost=cost),
        rules=rules,
    )


class TestCredentialsProvider:
    async def test_name_is_credentials(self, auth_db: AuthDb):
        assert _provider(auth_db).name == "credentials"

    async def test_authenticate_valid(self, auth_db: AuthDb):
        await _seed_user(auth_db, "alice", "password123")
        identity = await _provider(auth_db).authenticate(
            {"username": "alice", "password": "password123"}
        )
        assert identity is not None
        assert identity.provider_subject == "alice"
        assert identity.provider == "credentials"

    async def test_authenticate_wrong_password(self, auth_db: AuthDb):
        await _seed_user(auth_db, "alice", "password123")
        assert (
            await _provider(auth_db).authenticate(
                {"username": "alice", "password": "wrong-password"}
            )
            is None
        )

    async def test_authenticate_unknown_user(self, auth_db: AuthDb):
        assert (
            await _provider(auth_db).authenticate(
                {"username": "ghost", "password": "whatever-long"}
            )
            is None
        )

    async def test_missing_fields_returns_none(self, auth_db: AuthDb):
        provider = _provider(auth_db)
        assert await provider.authenticate({}) is None
        assert await provider.authenticate({"username": "alice"}) is None
        assert await provider.authenticate({"password": "whatever"}) is None

    async def test_malformed_username_returns_none(self, auth_db: AuthDb):
        assert (
            await _provider(auth_db).authenticate(
                {"username": "has space", "password": "password123"}
            )
            is None
        )

    async def test_case_insensitive_username(self, auth_db: AuthDb):
        await _seed_user(auth_db, "alice", "password123")
        identity = await _provider(auth_db).authenticate(
            {"username": "ALICE", "password": "password123"}
        )
        assert identity is not None

    async def test_identity_without_credential_hash(self, auth_db: AuthDb):
        users = UserRepository(db=auth_db)
        identities = IdentityRepository(db=auth_db)
        uid = make_user_id()
        await users.insert(user_id=uid, username=Username("oauthonly"), email=None)
        await identities.insert(
            identity_id=make_identity_id(),
            user_id=uid,
            provider=CREDENTIALS_PROVIDER_NAME,
            provider_subject="oauthonly",
            credential=None,
        )

        assert (
            await _provider(auth_db).authenticate(
                {"username": "oauthonly", "password": "anything-long"}
            )
            is None
        )
