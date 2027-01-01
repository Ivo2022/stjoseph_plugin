from getpass import getpass

from pwdlib import PasswordHash
from sqlalchemy import text

from app.database import SessionLocal

password_hasher = PasswordHash.recommended()


def create_admin():
    print("\nST JOSEPH AGRO-BUSINESS")
    print("Create First Administrator\n")

    full_name = input("Full name: ").strip()
    email = input("Email address: ").strip().lower()
    password = getpass("Create password: ")
    confirm_password = getpass("Confirm password: ")

    if not full_name or not email:
        print("Name and email are required.")
        return

    if len(password) < 12:
        print("Use a password of at least 12 characters.")
        return

    if password != confirm_password:
        print("Passwords do not match.")
        return

    password_hash = password_hasher.hash(password)

    db = SessionLocal()

    try:
        existing = db.execute(
            text("SELECT id FROM admin_users WHERE email = :email"),
            {"email": email}
        ).first()

        if existing:
            print("An administrator with this email already exists.")
            return

        result = db.execute(
            text("""
                INSERT INTO admin_users
                (full_name, email, password_hash, status)
                VALUES (:full_name, :email, :password_hash, 'active')
            """),
            {
                "full_name": full_name,
                "email": email,
                "password_hash": password_hash
            }
        )

        db.commit()

        print(f"\nAdministrator created successfully.")
        print(f"Administrator ID: {result.lastrowid}")

    except Exception as error:
        db.rollback()
        print("Administrator creation failed:", error)

    finally:
        db.close()


if __name__ == "__main__":
    create_admin()