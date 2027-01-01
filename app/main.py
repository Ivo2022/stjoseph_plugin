import mimetypes
from pathlib import Path
import os
import secrets

from pwdlib import PasswordHash
from datetime import datetime
from uuid import UUID
from dotenv import load_dotenv
from starlette.middleware.sessions import SessionMiddleware
from fastapi import FastAPI, Depends, HTTPException, Request, Form, Query
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from sqlalchemy.orm import Session
from sqlalchemy import text, inspect, bindparam

from app.database import engine, get_db
import json
from uuid import uuid4

from pydantic import BaseModel, Field
from fastapi.middleware.cors import CORSMiddleware

import logging

logger = logging.getLogger(__name__)

BASE_DIR = Path(__file__).resolve().parent

TUNNEL_MODE = os.getenv("TUNNEL_MODE", "false").lower() == "true"

app = FastAPI(
    title="St Joseph Agro-Business Dashboard",
    description="Administrator dashboard API",
    version="1.0.0",
    docs_url=None if TUNNEL_MODE else "/docs",
    redoc_url=None if TUNNEL_MODE else "/redoc",
    openapi_url=None if TUNNEL_MODE else "/openapi.json"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "https://stjosephagribiz.org",
        "https://www.stjosephagribiz.org"
    ],
    allow_credentials=False,
    allow_methods=["POST"],
    allow_headers=["Content-Type"]
)

load_dotenv()

SESSION_SECRET = os.getenv("SESSION_SECRET")

if not SESSION_SECRET:
    raise RuntimeError(
        "SESSION_SECRET is missing from the environment."
    )

app.add_middleware(
    SessionMiddleware,
    secret_key=SESSION_SECRET,
    session_cookie="stjoseph_admin_session",
    max_age=60 * 60 * 8,
    same_site="lax",
    https_only=os.getenv(
        "SESSION_HTTPS_ONLY", "false"
    ).lower() == "true"
)

# Ensure CSS files are served with the standard MIME type
mimetypes.add_type("text/css", ".css", strict=True)

# Serve CSS and JavaScript files
app.mount(
    "/static",
    StaticFiles(directory=str(BASE_DIR / "static")),
    name="static"
)

# Configure HTML templates
templates = Jinja2Templates(
    directory=str(BASE_DIR / "templates")
)

password_hasher = PasswordHash.recommended()

class VisitorTrackingRequest(BaseModel):
    visitor_uuid: str = Field(min_length=36, max_length=36)
    session_uuid: str = Field(min_length=36, max_length=36)

    event_name: str = Field(min_length=1, max_length=100)

    page_url: str | None = Field(default=None, max_length=500)
    landing_page: str | None = Field(default=None, max_length=500)
    referrer_url: str | None = Field(default=None, max_length=500)

    element_name: str | None = Field(default=None, max_length=150)

    device_type: str | None = Field(default=None, max_length=30)
    browser: str | None = Field(default=None, max_length=100)

    event_data: dict | None = None
	
def log_admin_action(
    db: Session,
    admin_id: int | None,
    action: str,
    description: str
):
    db.execute(
        text("""
            INSERT INTO admin_activity_logs
                (admin_id, action, description)
            VALUES
                (:admin_id, :action, :description)
        """),
        {
            "admin_id": admin_id,
            "action": action,
            "description": description
        }
    )

def get_current_admin(
    request: Request,
    db: Session = Depends(get_db)
):
    admin_id = request.session.get("admin_id")

    if not admin_id:
        raise HTTPException(
            status_code=401,
            detail="Authentication required"
        )

    admin = db.execute(
        text("""
            SELECT id, full_name, email, status
            FROM admin_users
            WHERE id = :admin_id
            AND status = 'active'
        """),
        {"admin_id": admin_id}
    ).mappings().first()

    if not admin:
        request.session.clear()

        raise HTTPException(
            status_code=401,
            detail="Administrator account unavailable"
        )

    roles = db.execute(
        text("""
            SELECT ar.role_name
            FROM admin_roles ar
            JOIN admin_user_roles aur
                ON ar.id = aur.role_id
            WHERE aur.admin_id = :admin_id
        """),
        {"admin_id": admin_id}
    ).scalars().all()

    admin_data = dict(admin)
    admin_data["roles"] = list(roles)

    return admin_data

def require_roles(*allowed_roles):

    def role_checker(
        admin: dict = Depends(get_current_admin)
    ):

        admin_roles = set(admin["roles"])

        # Super Admin has access to every role-protected endpoint
        if "Super Admin" in admin_roles:
            return admin

        if not admin_roles.intersection(allowed_roles):
            raise HTTPException(
                status_code=403,
                detail="You do not have permission to access this resource."
            )

        return admin

    return role_checker

@app.get("/", response_class=HTMLResponse)
def dashboard(
    request: Request,
    admin: dict = Depends(get_current_admin)
):
    return templates.TemplateResponse(
        request=request,
        name="dashboard.html",
        context={
            "title": "St Joseph Dashboard",
            "admin": admin,
            "csrf_token": request.session["csrf_token"]
        }
    )


@app.get("/health/db")
def database_health(db: Session = Depends(get_db)):
    try:
        db.execute(text("SELECT 1"))
        return {"database": "connected", "status": "healthy"}
    except Exception:
        raise HTTPException(
            status_code=500,
            detail="Database connection failed"
        )


@app.get("/database/tables")
def database_tables(db: Session = Depends(get_db)):
    try:
        inspector = inspect(engine)
        tables = inspector.get_table_names()

        return {
            "tables": tables,
            "total_tables": len(tables)
        }
    except Exception:
        raise HTTPException(
            status_code=500,
            detail="Unable to retrieve database tables"
        )

@app.post("/api/visitors/track")
def track_visitor(
    payload: VisitorTrackingRequest,
    db: Session = Depends(get_db)
):
    try:
        # Validate UUIDs.
        visitor_uuid = str(UUID(payload.visitor_uuid))
        session_uuid = str(UUID(payload.session_uuid))

        now = datetime.utcnow()

        # 1. Find or create the visitor.
        visitor = db.execute(
            text("""
                SELECT id
                FROM visitors
                WHERE visitor_uuid = :visitor_uuid
            """),
            {"visitor_uuid": visitor_uuid}
        ).mappings().first()

        if visitor:
            visitor_id = visitor["id"]

            db.execute(
                text("""
                    UPDATE visitors
                    SET last_seen_at = :now
                    WHERE id = :visitor_id
                """),
                {
                    "now": now,
                    "visitor_id": visitor_id
                }
            )
        else:
            result = db.execute(
                text("""
                    INSERT INTO visitors
                        (visitor_uuid, first_seen_at, last_seen_at)
                    VALUES
                        (:visitor_uuid, :now, :now)
                """),
                {
                    "visitor_uuid": visitor_uuid,
                    "now": now
                }
            )

            visitor_id = result.lastrowid

        # 2. Check whether the session is still active.
        session = db.execute(
            text("""
                SELECT id, started_at, ended_at
                FROM visitor_sessions
                WHERE session_uuid = :session_uuid
                AND visitor_id = :visitor_id
            """),
            {
                "session_uuid": session_uuid,
                "visitor_id": visitor_id
            }
        ).mappings().first()

        if session:
            session_age = db.execute(
                text("""
                    SELECT
                        TIMESTAMPDIFF(
                            MINUTE,
                            started_at,
                            UTC_TIMESTAMP()
                        )
                    FROM visitor_sessions
                    WHERE id = :session_id
                """),
                {"session_id": session["id"]}
            ).scalar_one()

            if session["ended_at"] is not None or session_age >= 30:
                session_uuid = str(uuid4())
                session = None

        # 3. Create a session if necessary.
        if not session:
            db.execute(
                text("""
                    INSERT INTO visitor_sessions (
                        visitor_id,
                        session_uuid,
                        landing_page,
                        referrer_url,
                        started_at,
                        device_type,
                        browser
                    )
                    VALUES (
                        :visitor_id,
                        :session_uuid,
                        :landing_page,
                        :referrer_url,
                        :now,
                        :device_type,
                        :browser
                    )
                """),
                {
                    "visitor_id": visitor_id,
                    "session_uuid": session_uuid,
                    "landing_page": payload.landing_page or payload.page_url,
                    "referrer_url": payload.referrer_url,
                    "now": now,
                    "device_type": payload.device_type,
                    "browser": payload.browser
                }
            )

            session_id = db.execute(
                text("""
                    SELECT id
                    FROM visitor_sessions
                    WHERE session_uuid = :session_uuid
                """),
                {"session_uuid": session_uuid}
            ).scalar_one()

        else:
            session_id = session["id"]

        # 4. Record the event.
        db.execute(
            text("""
                INSERT INTO tracking_events (
                    session_id,
                    event_name,
                    page_url,
                    element_name,
                    event_data,
                    occurred_at
                )
                VALUES (
                    :session_id,
                    :event_name,
                    :page_url,
                    :element_name,
                    :event_data,
                    :now
                )
            """),
            {
                "session_id": session_id,
                "event_name": payload.event_name,
                "page_url": payload.page_url,
                "element_name": payload.element_name,
                "event_data": (
                    json.dumps(payload.event_data)
                    if payload.event_data is not None
                    else None
                ),
                "now": now
            }
        )

        db.commit()

        return {
            "status": "success",
            "visitor_id": visitor_id,
            "session_id": session_id,
            "session_uuid": session_uuid,
            "event_name": payload.event_name
        }

    except ValueError:
        db.rollback()
        raise HTTPException(
            status_code=400,
            detail="Invalid visitor or session UUID."
        )

    except Exception:
        db.rollback()
        logger.exception("VISITOR TRACKING ERROR")
		
        raise HTTPException(
            status_code=500,
            detail="Visitor tracking failed."
        )

@app.get("/api/bookings")
def get_bookings(
    admin: dict = Depends(require_roles("Farm Manager", "Booking Officer")),
    db: Session = Depends(get_db)):
    try:
        result = db.execute(
            text("""
                SELECT *
                FROM bookings
                ORDER BY id DESC
                LIMIT 50
            """)
        )

        bookings = [
            dict(row)
            for row in result.mappings().all()
        ]

        return {
            "total_returned": len(bookings),
            "bookings": bookings
        }

    except Exception:
        raise HTTPException(
            status_code=500,
            detail="Unable to retrieve bookings"
        )

@app.get("/api/finance")
def finance_dashboard(
    admin: dict = Depends(
        require_roles("Accountant")
    ),
    db: Session = Depends(get_db)
):
    return {
        "message": "Financial access granted",
        "administrator": admin["full_name"]
    }

@app.get("/api/dashboard/summary")
def dashboard_summary(
    admin: dict = Depends(require_roles("Farm Manager", "Booking Officer")),
    db: Session = Depends(get_db)):
    try:
        total_bookings = db.execute(
            text("SELECT COUNT(*) FROM bookings")
        ).scalar_one()

        pending_bookings = db.execute(
            text("""
                SELECT COUNT(*)
                FROM bookings
                WHERE status = 'pending'
            """)
        ).scalar_one()

        confirmed_bookings = db.execute(
            text("""
                SELECT COUNT(*)
                FROM bookings
                WHERE status = 'confirmed'
            """)
        ).scalar_one()

        return {
            "total_bookings": total_bookings,
            "pending_bookings": pending_bookings,
            "confirmed_bookings": confirmed_bookings
        }

    except Exception:
        raise HTTPException(
            status_code=500,
            detail="Unable to retrieve dashboard summary"
        )

@app.get("/admin/users", response_class=HTMLResponse)
def manage_admin_users(
    request: Request,
	q: str = Query(default="", max_length=100),
    admin: dict = Depends(require_roles("Super Admin")),
    db: Session = Depends(get_db)
):
    search = q.strip()

    rows = db.execute(
        text("""
            SELECT
                au.id,
                au.full_name,
                au.email,
                au.status,
                au.last_login_at,
                au.created_at,
                ar.role_name
            FROM admin_users au
            LEFT JOIN admin_user_roles aur
                ON au.id = aur.admin_id
            LEFT JOIN admin_roles ar
                ON aur.role_id = ar.id
            WHERE (
                :search = ''
                OR au.full_name LIKE :pattern
                OR au.email LIKE :pattern
            )
            ORDER BY au.id DESC, ar.role_name
        """),
        {
            "search": search,
            "pattern": f"%{search}%"
        }
    ).mappings().all()
	
    statistics = db.execute(
        text("""
            SELECT
                COUNT(*) AS total,
                SUM(status = 'active') AS active,
                SUM(status = 'inactive') AS inactive
            FROM admin_users
        """)
    ).mappings().one()

    administrators = {}

    for row in rows:
        admin_id = row["id"]

        if admin_id not in administrators:
            administrators[admin_id] = {
                "id": admin_id,
                "full_name": row["full_name"],
                "email": row["email"],
                "status": row["status"],
                "last_login_at": row["last_login_at"],
                "created_at": row["created_at"],
                "roles": []
            }

        if row["role_name"]:
            administrators[admin_id]["roles"].append(
                row["role_name"]
            )

    roles = db.execute(
        text("""
            SELECT id, role_name, description
            FROM admin_roles
            ORDER BY role_name
        """)
    ).mappings().all()

    return templates.TemplateResponse(
        request=request,
        name="admin_users.html",
        context={
            "title": "Administrator Management",
            "admin": admin,
            "administrators": list(administrators.values()),
            "available_roles": [dict(role) for role in roles],
            "csrf_token": request.session["csrf_token"],
			"search_query": search,
            "statistics": dict(statistics),
        }
    )

@app.post("/admin/users/create")
def create_admin_user(
    request: Request,
    full_name: str = Form(...),
    email: str = Form(...),
    password: str = Form(...),
    confirm_password: str = Form(...),
    role_ids: list[int] = Form(...),
    csrf_token: str = Form(...),
    admin: dict = Depends(require_roles("Super Admin")),
    db: Session = Depends(get_db)
):
    verify_csrf(request, csrf_token)

    full_name = full_name.strip()
    email = email.strip().lower()

    if not full_name or not email:
        raise HTTPException(
            status_code=400,
            detail="Name and email are required."
        )

    if len(password) < 12:
        raise HTTPException(
            status_code=400,
            detail="Password must have at least 12 characters."
        )

    if password != confirm_password:
        raise HTTPException(
            status_code=400,
            detail="Passwords do not match."
        )

    if not role_ids:
        raise HTTPException(
            status_code=400,
            detail="Assign at least one role."
        )

    existing = db.execute(
        text("""
            SELECT id
            FROM admin_users
            WHERE email = :email
        """),
        {"email": email}
    ).first()

    if existing:
        raise HTTPException(
            status_code=409,
            detail="An administrator with this email already exists."
        )

    # Confirm that all submitted roles exist.
    valid_roles = db.execute(
        text("""
            SELECT id
            FROM admin_roles
            WHERE id IN :role_ids
        """).bindparams(bindparam("role_ids", expanding=True)),
        {"role_ids": list(set(role_ids))}
    ).scalars().all()

    if set(valid_roles) != set(role_ids):
        raise HTTPException(
            status_code=400,
            detail="One or more selected roles are invalid."
        )

    password_hash = password_hasher.hash(password)

    try:
        result = db.execute(
            text("""
                INSERT INTO admin_users
                (full_name, email, password_hash, status)
                VALUES
                (:full_name, :email, :password_hash, 'active')
            """),
            {
                "full_name": full_name,
                "email": email,
                "password_hash": password_hash
            }
        )

        new_admin_id = result.lastrowid

        for role_id in set(role_ids):
            db.execute(
                text("""
                    INSERT INTO admin_user_roles
                    (admin_id, role_id)
                    VALUES (:admin_id, :role_id)
                """),
                {
                    "admin_id": new_admin_id,
                    "role_id": role_id
                }
            )
        record_admin_activity(
			db,
			admin["id"],
            "ADMIN_CREATED",
            f"Created administrator account for {full_name} ({email})."
		)
        log_admin_action(
            db,
            admin["id"],
            "ADMIN_CREATED",
            f"Created administrator account for {full_name} ({email})."
        )

        db.commit()

    except Exception:
        db.rollback()
        raise HTTPException(
            status_code=500,
            detail="Administrator creation failed."
        )

    return RedirectResponse(
        "/admin/users",
        status_code=303
    )

@app.post("/admin/users/{target_id}/roles")
def update_admin_roles(
    target_id: int,
    request: Request,
    role_ids: list[int] = Form(...),
    csrf_token: str = Form(...),
    admin: dict = Depends(require_roles("Super Admin")),
    db: Session = Depends(get_db)
):
    verify_csrf(request, csrf_token)

    if not role_ids:
        raise HTTPException(
            status_code=400,
            detail="Every administrator must have at least one role."
        )

    target = db.execute(
        text("""
            SELECT id
            FROM admin_users
            WHERE id = :id
        """),
        {"id": target_id}
    ).first()

    if not target:
        raise HTTPException(
            status_code=404,
            detail="Administrator not found."
        )

    role_ids = list(set(role_ids))

    valid_roles = db.execute(
        text("""
            SELECT id
            FROM admin_roles
            WHERE id IN :role_ids
        """).bindparams(
            bindparam("role_ids", expanding=True)
        ),
        {"role_ids": role_ids}
    ).scalars().all()

    if set(valid_roles) != set(role_ids):
        raise HTTPException(
            status_code=400,
            detail="Invalid role selection."
        )

    # Prevent removal of the final active Super Admin.
    currently_super_admin = db.execute(
        text("""
            SELECT 1
            FROM admin_user_roles aur
            JOIN admin_roles ar ON ar.id = aur.role_id
            WHERE aur.admin_id = :target_id
            AND ar.role_name = 'Super Admin'
        """),
        {"target_id": target_id}
    ).first()

    removing_super_admin = currently_super_admin and not db.execute(
        text("""
            SELECT 1
            FROM admin_roles
            WHERE id IN :role_ids
            AND role_name = 'Super Admin'
        """).bindparams(bindparam("role_ids", expanding=True)),
        {"role_ids": role_ids}
    ).first()

    if removing_super_admin:
        other_active_super_admins = db.execute(
            text("""
                SELECT COUNT(*)
                FROM admin_users au
                JOIN admin_user_roles aur
                    ON au.id = aur.admin_id
                JOIN admin_roles ar
                    ON ar.id = aur.role_id
                WHERE au.status = 'active'
                AND ar.role_name = 'Super Admin'
                AND au.id != :target_id
            """),
            {"target_id": target_id}
        ).scalar_one()

        if other_active_super_admins == 0:
            raise HTTPException(
                status_code=400,
                detail="Cannot remove the only active Super Admin."
            )

    try:
        db.execute(
            text("""
                DELETE FROM admin_user_roles
                WHERE admin_id = :target_id
            """),
            {"target_id": target_id}
        )

        for role_id in role_ids:
            db.execute(
                text("""
                    INSERT INTO admin_user_roles
                    (admin_id, role_id)
                    VALUES (:admin_id, :role_id)
                """),
                {
                    "admin_id": target_id,
                    "role_id": role_id
                }
            )
        record_admin_activity(
			db,
			admin["id"],
			"ADMIN_ROLES_UPDATED",
			f"Updated role assignments for administrator ID {target_id}."
		   )
        log_admin_action(
            db,
            admin["id"],
            "ADMIN_ROLES_UPDATED",
            f"Updated role assignments for administrator ID {target_id}."
        )
        db.commit()

    except Exception:
        db.rollback()
        raise HTTPException(
            status_code=500,
            detail="Role update failed."
        )

    return RedirectResponse(
        "/admin/users",
        status_code=303
    )

@app.post("/admin/users/{target_id}/status")
def update_admin_status(
    target_id: int,
    request: Request,
    status: str = Form(...),
    csrf_token: str = Form(...),
    admin: dict = Depends(require_roles("Super Admin")),
    db: Session = Depends(get_db)
):
    verify_csrf(request, csrf_token)

    if status not in ("active", "inactive"):
        raise HTTPException(
            status_code=400,
            detail="Invalid account status."
        )

    if target_id == admin["id"] and status == "inactive":
        raise HTTPException(
            status_code=400,
            detail="You cannot deactivate your own account."
        )

    target = db.execute(
        text("""
            SELECT id, status
            FROM admin_users
            WHERE id = :id
        """),
        {"id": target_id}
    ).mappings().first()

    if not target:
        raise HTTPException(
            status_code=404,
            detail="Administrator not found."
        )

    if target["status"] == "active" and status == "inactive":
        is_super_admin = db.execute(
            text("""
                SELECT 1
                FROM admin_user_roles aur
                JOIN admin_roles ar ON ar.id = aur.role_id
                WHERE aur.admin_id = :target_id
                AND ar.role_name = 'Super Admin'
            """),
            {"target_id": target_id}
        ).first()

        if is_super_admin:
            other_active_super_admins = db.execute(
                text("""
                    SELECT COUNT(*)
                    FROM admin_users au
                    JOIN admin_user_roles aur
                        ON au.id = aur.admin_id
                    JOIN admin_roles ar
                        ON ar.id = aur.role_id
                    WHERE au.status = 'active'
                    AND ar.role_name = 'Super Admin'
                    AND au.id != :target_id
                """),
                {"target_id": target_id}
            ).scalar_one()

            if other_active_super_admins == 0:
                raise HTTPException(
                    status_code=400,
                    detail="Cannot deactivate the only active Super Admin."
                )
    try:
        db.execute(
            text("""
                UPDATE admin_users
                SET status = :status
                WHERE id = :target_id
            """),
            {
                "status": status,
                "target_id": target_id
            }
        )
        record_admin_activity(
			db,
			admin["id"],
            "ADMIN_STATUS_CHANGED",
            f"Changed administrator ID {target_id} status to {status}."
		)
        log_admin_action(
            db,
            admin["id"],
            "ADMIN_STATUS_CHANGED",
            f"Changed administrator ID {target_id} status to {status}."
        )

        db.commit()

    except Exception:
        db.rollback()
        raise HTTPException(
            status_code=500,
            detail="Administrator status update failed."
        )

    return RedirectResponse(
        "/admin/users",
        status_code=303
    )


@app.get("/admin/audit-logs", response_class=HTMLResponse)
def view_audit_logs(
    request: Request,
    q: str = Query(default="", max_length=100),
    action: str = Query(default="", max_length=100),
    page: int = Query(default=1, ge=1),
    admin: dict = Depends(require_roles("Super Admin")),
    db: Session = Depends(get_db)
):
    search = q.strip()
    action_filter = action.strip()
    per_page = 50
    offset = (page - 1) * per_page

    filters = """
        WHERE (
            :search = ''
            OR al.action LIKE :pattern
            OR al.description LIKE :pattern
            OR au.full_name LIKE :pattern
            OR au.email LIKE :pattern
        )
        AND (
            :action = ''
            OR al.action = :action
        )
    """

    params = {
        "search": search,
        "pattern": f"%{search}%",
        "action": action_filter
    }

    total = db.execute(
        text(f"""
            SELECT COUNT(*)
            FROM admin_activity_logs al
            LEFT JOIN admin_users au ON al.admin_id = au.id
            {filters}
        """),
        params
    ).scalar_one()

    logs = db.execute(
        text(f"""
            SELECT
                al.id,
                al.action,
                al.description,
                al.created_at,
                au.full_name,
                au.email
            FROM admin_activity_logs al
            LEFT JOIN admin_users au ON al.admin_id = au.id
            {filters}
            ORDER BY al.id DESC
            LIMIT :limit OFFSET :offset
        """),
        {
            **params,
            "limit": per_page,
            "offset": offset
        }
    ).mappings().all()

    available_actions = db.execute(
        text("""
            SELECT DISTINCT action
            FROM admin_activity_logs
            ORDER BY action
        """)
    ).scalars().all()

    today_count = db.execute(
        text("""
            SELECT COUNT(*)
            FROM admin_activity_logs
            WHERE DATE(created_at) = UTC_DATE()
        """)
    ).scalar_one()

    total_pages = max(1, (total + per_page - 1) // per_page)

    return templates.TemplateResponse(
        request=request,
        name="audit_logs.html",
        context={
            "title": "Administrator Audit Logs",
            "admin": admin,
            "logs": [dict(log) for log in logs],
            "csrf_token": request.session["csrf_token"],
            "search_query": search,
            "action_filter": action_filter,
            "available_actions": available_actions,
            "total_logs": total,
            "today_count": today_count,
            "page": page,
            "total_pages": total_pages,
            "has_previous": page > 1,
            "has_next": page < total_pages
        }
    )


@app.get("/login", response_class=HTMLResponse)
def login_page(request: Request):

    # Redirect already authenticated administrators
    if request.session.get("admin_id"):
        return RedirectResponse("/", status_code=303)

    csrf_token = secrets.token_urlsafe(32)
    request.session["csrf_token"] = csrf_token

    return templates.TemplateResponse(
        request=request,
        name="login.html",
        context={
            "title": "Administrator Login",
            "csrf_token": csrf_token,
            "error": None
        }
    )


@app.post("/login", response_class=HTMLResponse)
def login(
    request: Request,
    email: str = Form(...),
    password: str = Form(...),
    csrf_token: str = Form(...),
    db: Session = Depends(get_db)
):

    # Verify CSRF token
    expected_token = request.session.get("csrf_token")

    if (
        not expected_token
        or not secrets.compare_digest(expected_token, csrf_token)
    ):
        raise HTTPException(
            status_code=403,
            detail="Invalid login request. Refresh the page and try again."
        )

    email = email.strip().lower()

    admin = db.execute(
        text("""
            SELECT id, full_name, email, password_hash, status
            FROM admin_users
            WHERE email = :email
        """),
        {"email": email}
    ).mappings().first()

    # Generic error avoids revealing whether an email exists
    if (
        not admin
        or admin["status"] != "active"
        or not password_hasher.verify(password, admin["password_hash"])
    ):
        new_token = secrets.token_urlsafe(32)
        request.session["csrf_token"] = new_token

        return templates.TemplateResponse(
            request=request,
            name="login.html",
            context={
                "title": "Administrator Login",
                "csrf_token": new_token,
                "error": "Invalid email or password."
            },
            status_code=401
        )

    # Start a fresh session after successful authentication
    request.session.clear()

    request.session["admin_id"] = admin["id"]
    request.session["csrf_token"] = secrets.token_urlsafe(32)

    db.execute(
        text("""
            UPDATE admin_users
            SET last_login_at = UTC_TIMESTAMP()
            WHERE id = :admin_id
        """),
        {"admin_id": admin["id"]}
    )
    record_admin_activity(
	    db,
	    admin["id"],
        "ADMIN_LOGIN",
        f"{admin['full_name']} logged in successfully."
		)
    log_admin_action(
        db,
        admin["id"],
        "ADMIN_LOGIN",
        f"{admin['full_name']} logged in successfully."
    )
    db.commit()

    return RedirectResponse("/", status_code=303)


@app.post("/logout")
def logout(
    request: Request,
    csrf_token: str = Form(...),
    admin: dict = Depends(get_current_admin),
	db: Session = Depends(get_db)
):

    expected_token = request.session.get("csrf_token")

    if (
        not expected_token
        or not secrets.compare_digest(expected_token, csrf_token)
    ):
        raise HTTPException(
            status_code=403,
            detail="Invalid logout request."
        )
    record_admin_activity(
	    db,
	    admin["id"],
        "ADMIN_LOGOUT",
        f"{admin['full_name']} logged out."
		)
    log_admin_action(
        db,
        admin["id"],
        "ADMIN_LOGOUT",
        f"{admin['full_name']} logged out."
    )

    db.commit()
	
    request.session.clear()

    return RedirectResponse("/login", status_code=303)
	
def verify_csrf(request: Request, submitted_token: str):
    expected_token = request.session.get("csrf_token")

    if (
        not expected_token
        or not secrets.compare_digest(
            expected_token,
            submitted_token
        )
    ):
        raise HTTPException(
            status_code=403,
            detail="Invalid security token. Refresh and try again."
        )
		
@app.get("/api/visitors/summary")
def visitor_summary(
    admin: dict = Depends(require_roles("Farm Manager")),
    db: Session = Depends(get_db)
):
    result = db.execute(
        text("""
            SELECT
                (SELECT COUNT(*) FROM visitors)
                    AS total_visitors,

                (SELECT COUNT(*)
                 FROM visitor_sessions)
                    AS total_sessions,

                (SELECT COUNT(*)
                 FROM tracking_events
                 WHERE event_name = 'page_view')
                    AS total_page_views,

                (SELECT COUNT(DISTINCT visitor_id)
                 FROM visitor_sessions
                 WHERE started_at >= UTC_TIMESTAMP() - INTERVAL 7 DAY)
                    AS visitors_last_7_days
        """)
    ).mappings().one()

    return dict(result)


@app.get("/api/visitors/top-pages")
def visitor_top_pages(
    admin: dict = Depends(require_roles("Farm Manager")),
    db: Session = Depends(get_db)
):
    rows = db.execute(
        text("""
            SELECT
                page_url,
                COUNT(*) AS page_views
            FROM tracking_events
            WHERE event_name = 'page_view'
            AND page_url IS NOT NULL
            GROUP BY page_url
            ORDER BY page_views DESC
            LIMIT 10
        """)
    ).mappings().all()

    return {
        "top_pages": [dict(row) for row in rows]
    }
	
@app.get("/visitors", response_class=HTMLResponse)
def visitors_dashboard(
    request: Request,
    admin: dict = Depends(require_roles("Farm Manager"))
):
    return templates.TemplateResponse(
        request=request,
        name="visitors.html",
        context={
            "title": "Visitors Analytics",
            "admin": admin,
            "csrf_token": request.session["csrf_token"]
        }
    )
	
@app.get("/api/visitors/analytics")
def visitors_analytics(
    admin: dict = Depends(require_roles("Farm Manager")),
    db: Session = Depends(get_db)
):
    try:
        summary = db.execute(text("""
			SELECT
				(SELECT COUNT(*) FROM visitors)
					AS total_visitors,

				(SELECT COUNT(*) FROM visitor_sessions)
					AS total_sessions,

				(SELECT COUNT(*)
				 FROM tracking_events
				 WHERE event_name = 'page_view')
					AS total_page_views,

				(SELECT COUNT(DISTINCT visitor_id)
				 FROM visitor_sessions
				 WHERE started_at >= UTC_TIMESTAMP() - INTERVAL 7 DAY)
					AS visitors_last_7_days,

				(SELECT COUNT(*)
				 FROM (
					SELECT visitor_id
					FROM visitor_sessions
					GROUP BY visitor_id
					HAVING COUNT(*) > 1
				 ) AS returning_counts)
					AS returning_visitors,

				(SELECT COUNT(DISTINCT visitor_id)
				 FROM visitor_sessions
				 WHERE started_at >= UTC_TIMESTAMP() - INTERVAL 7 DAY
				   AND visitor_id IN (
						SELECT visitor_id
						FROM visitor_sessions
						GROUP BY visitor_id
						HAVING COUNT(*) > 1
				   ))
					AS weekly_returning_visitors
		""")).mappings().one()
        daily = db.execute(text("""
            SELECT
                DATE(started_at) AS visit_date,
                COUNT(DISTINCT visitor_id) AS visitors,
                COUNT(*) AS sessions
            FROM visitor_sessions
            WHERE started_at >= UTC_TIMESTAMP() - INTERVAL 6 DAY
            GROUP BY DATE(started_at)
            ORDER BY visit_date
        """)).mappings().all()

        pages = db.execute(text("""
            SELECT
                page_url,
                COUNT(*) AS page_views
            FROM tracking_events
            WHERE event_name = 'page_view'
              AND page_url IS NOT NULL
            GROUP BY page_url
            ORDER BY page_views DESC
            LIMIT 10
        """)).mappings().all()

        devices = db.execute(text("""
            SELECT
                COALESCE(device_type, 'Unknown') AS device,
                COUNT(*) AS sessions
            FROM visitor_sessions
            GROUP BY device_type
            ORDER BY sessions DESC
        """)).mappings().all()

        sources = db.execute(text("""
            SELECT
                CASE
                    WHEN referrer_url IS NULL OR referrer_url = ''
                    THEN 'Direct'
                    ELSE SUBSTRING_INDEX(
                        SUBSTRING_INDEX(referrer_url, '/', 3),
                        '/',
                        -1
                    )
                END AS source,
                COUNT(*) AS sessions
            FROM visitor_sessions
            GROUP BY source
            ORDER BY sessions DESC
            LIMIT 10
        """)).mappings().all()

        return {
            "summary": dict(summary),
            "daily": [
                {
                    "date": str(row["visit_date"]),
                    "visitors": row["visitors"],
                    "sessions": row["sessions"]
                }
                for row in daily
            ],
            "top_pages": [dict(row) for row in pages],
            "devices": [dict(row) for row in devices],
            "sources": [dict(row) for row in sources]
        }

    except Exception:
        db.rollback()

        logger.exception(
            "VISITOR ANALYTICS ERROR"
    )

    raise HTTPException(
        status_code=500,
        detail="Unable to retrieve visitor analytics."
    )
	
def record_admin_activity(
    db: Session,
    admin_id: int,
    action: str,
    description: str
):
    db.execute(
        text("""
            INSERT INTO admin_activity_logs
                (admin_id, action, description)
            VALUES
                (:admin_id, :action, :description)
        """),
        {
            "admin_id": admin_id,
            "action": action,
            "description": description
        }
    )