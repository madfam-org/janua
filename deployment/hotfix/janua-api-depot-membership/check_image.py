"""Exercise only this image's native membership router with isolated synthetic data."""

import asyncio
import json
import os
from uuid import uuid4

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

# An ephemeral issuer entirely inside this offline verification container.
private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
os.environ["JWT_PRIVATE_KEY"] = private.private_bytes(
    serialization.Encoding.PEM,
    serialization.PrivateFormat.PKCS8,
    serialization.NoEncryption(),
).decode()

import httpx
from fastapi import FastAPI
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.core import redis as core_redis
from app.core.database import get_db
from app.core.jwt_manager import jwt_manager
from app.models import Base, OAuthClient, Organization, OrganizationMember, User
from app.routers.v1.oauth_provider import router


async def run():
    assert jwt_manager.algorithm == "RS256"
    engine = create_engine("sqlite://")
    Base.metadata.create_all(
        engine,
        tables=[
            t.__table__ for t in (User, Organization, OrganizationMember, OAuthClient)
        ],
    )
    with Session(engine, expire_on_commit=False) as session:
        person = User(id=uuid4(), email="member@example.test")
        org = Organization(id=uuid4(), name="Synthetic", slug=str(uuid4()))
        aud = "urn:enclii:depot:" + str(uuid4())
        client = OAuthClient(
            created_by=person.id,
            organization_id=org.id,
            client_id=str(uuid4()),
            name="Synthetic",
            client_secret_hash="unused",
            client_secret_prefix="test",
            audience=aud,
            allowed_scopes=["data-api"],
            grant_types=["authorization_code"],
        )
        member = OrganizationMember(
            user_id=person.id, organization_id=org.id, status="active"
        )
        session.add_all([person, org, client, member])
        session.flush()

        # The image ships the synchronous SQLite driver. The native route still
        # executes its actual ORM query; only the async transport is adapted.
        class Store:
            async def execute(self, query):
                return session.execute(query)

        class Revocations:
            revoked = False

            async def strict_exists(self, *keys):
                assert keys
                return int(self.revoked)

        revocations = Revocations()

        async def fake_redis():
            return revocations

        core_redis.get_redis = fake_redis
        app = FastAPI()
        app.include_router(router, prefix="/api/v1")
        app.dependency_overrides[get_db] = Store
        token, _, _ = jwt_manager.create_access_token(
            str(person.id),
            person.email,
            {
                "aud": aud,
                "scope": "data-api",
                "role": "authenticated",
                "tenant_id": str(org.id),
                "client_id": client.client_id,
            },
        )
        path = "/api/v1/oauth/data-api/membership"
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="https://fixture.invalid"
        ) as http:

            async def read(expected, headers):
                reply = await http.get(path, headers=headers)
                assert (
                    reply.status_code == expected
                    and reply.headers.get("Cache-Control") == "no-store"
                ), (reply.status_code, expected)
                return reply.json()

            await read(401, {})
            auth = {"Authorization": "Bearer " + token}
            assert await read(200, auth) == {
                "active": True,
                "sub": str(person.id),
                "tenant_id": str(org.id),
                "client_id": client.client_id,
                "aud": aud,
            }
            member.status = "removed"
            session.flush()
            await read(403, auth)
            member.status = "active"
            session.flush()
            revocations.revoked = True
            await read(401, auth)
        print(
            json.dumps(
                {
                    "fixture": "isolated",
                    "signing": "RS256",
                    "missing_bearer": 401,
                    "active_member": 200,
                    "removed_member": 403,
                    "revoked_token": 401,
                    "cache_control": "no-store",
                }
            )
        )


if __name__ == "__main__":
    asyncio.run(run())
