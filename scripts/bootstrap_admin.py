import getpass

from app.authentication.security import hasher
from app.database.session import SessionLocal
from app.models.entities import Organization, User
from sqlalchemy import select

if __name__ == "__main__":
    email = input("Administrator email: ").strip().lower()
    org_name = input("Organization: ").strip()
    password = getpass.getpass("Password (minimum 12 characters): ")
    if len(password) < 12:
        raise SystemExit("Password too short")
    with SessionLocal() as db:
        if db.scalar(select(User).where(User.email == email)):
            raise SystemExit("Account already exists")
        org = Organization(name=org_name)
        db.add(org)
        db.flush()
        db.add(
            User(
                org_id=org.id,
                email=email,
                role="admin",
                verified=True,
                password_hash=hasher.hash(password),
            )
        )
        db.commit()
    print("Administrator created; invite clinical accounts through /api/v1/auth/invitations")
