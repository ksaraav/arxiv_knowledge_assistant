# Phase 5: UI + User Management

## Status: NOT STARTED

## Goal
Streamlit chat interface with JWT authentication, admin/user roles, paper browser, and feedback mechanism.

## Prerequisites
- Phase 3 complete (agent + chat API working)
- Phase 4 complete (observability for feedback tracking)

## Tasks

### 5.1 JWT Authentication — `src/auth/`
- [ ] `jwt.py` — JWT token generation, validation, refresh
- [ ] `dependencies.py` — FastAPI auth dependencies (get_current_user, require_admin)
- [ ] `service.py` — User CRUD, password hashing (bcrypt), role management
- [ ] Default admin user created on first run (admin/admin, must_change_password=true)

### 5.2 Auth API — `src/api/v1/auth.py`
- [ ] POST `/api/v1/auth/login` — username/password → JWT
- [ ] POST `/api/v1/auth/refresh` — refresh JWT token
- [ ] POST `/api/v1/auth/change-password` — change own password

### 5.3 Admin API — `src/api/v1/admin.py`
- [ ] POST `/api/v1/admin/users` — create user (admin only)
- [ ] GET `/api/v1/admin/users` — list users (admin only)
- [ ] PUT `/api/v1/admin/users/{user_id}` — update user (admin only)
- [ ] DELETE `/api/v1/admin/users/{user_id}` — delete user (admin only)

### 5.4 Protect Existing Endpoints
- [ ] Add auth dependencies to all /api/v1/ endpoints
- [ ] Papers, search, QA, chat → require user role
- [ ] Delete operations → require admin role

### 5.5 Streamlit UI — `ui/app.py`
- [ ] Login page with JWT token management
- [ ] Chat interface with SSE streaming
- [ ] Paper browser: list papers, view details, view markdown
- [ ] Search page: ArXiv search + indexed paper search
- [ ] Pipeline status monitor: trigger processing, view progress
- [ ] Session history: past conversations
- [ ] Feedback buttons: 👍/👎 per response
- [ ] Admin panel: user management (admin only)

### 5.6 Docker Integration
- [ ] Add Streamlit service to docker-compose.yml
- [ ] Port 8501
- [ ] Connect to FastAPI backend

### 5.7 Tests
- [ ] Unit: JWT token create/validate/refresh
- [ ] Unit: password hashing
- [ ] Integration: login flow
- [ ] Integration: protected endpoints return 401 without token
- [ ] Integration: admin-only endpoints return 403 for regular users

## Completion Criteria
- [ ] Users can login via Streamlit UI
- [ ] Chat interface works with streaming
- [ ] Paper browser shows processed papers
- [ ] Admin can manage users
- [ ] Feedback buttons work
- [ ] All endpoints require authentication
