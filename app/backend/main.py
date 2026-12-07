import asyncio
import json
import os
import urllib.request
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from auth import TokenUser, require_roles
from database import Base, engine, get_db
from logging_config import configure_logging
from models import Employee
from schemas import EmployeeCreate, EmployeeOut, EmployeeUpdate, WorkspaceResponse
from webhooks import dispatch_lifecycle_webhook

logger = configure_logging()


def trigger_workstation_sync(active_employees: list[dict]) -> dict:
    """
    Sends the full active employee map to GitHub Actions repository_dispatch
    so Terraform destroys offboarded VMs automatically.
    """
    gh_pat = os.getenv("GH_PAT", "")
    repo = os.getenv("GITHUB_REPO", "chenzinan869-web/case-study-3")
    if not gh_pat:
        return {"status": "skipped", "reason": "GH_PAT not configured"}

    employees_map = {}
    for emp in active_employees:
        dept = emp.get("department", "")
        raw_user = emp.get("linux_username") or ""
        if dept in ("Engineering", "Finance") and raw_user.strip():
            username = raw_user.lower().strip()
            employees_map[username] = {
                "linux_username": username,
                "department": dept,
            }

    payload = json.dumps({
        "event_type": "employee-lifecycle",
        "client_payload": {
            "employees_json": json.dumps(employees_map)
        },
    }).encode("utf-8")

    req = urllib.request.Request(
        f"https://api.github.com/repos/{repo}/dispatches",
        data=payload,
        headers={
            "Authorization": f"Bearer {gh_pat}",
            "Accept": "application/vnd.github+json",
            "Content-Type": "application/json",
            "X-GitHub-Api-Version": "2022-11-28",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=10) as resp:
        return {
            "status": "dispatched",
            "http_status": resp.status,
            "employees": list(employees_map.keys()),
        }


def trigger_single_workstation_provision(
    linux_username: str, department: str, recipient_email: str = "I580749@fontysict.nl"
) -> dict:
    """
    Dispatches 'provision-workstation' to GitHub Actions (auto-onboard-workstation.yml)
    to provision the VM, configure XRDP/UFW via Ansible, and generate the .bat launcher.
    """
    gh_pat = os.getenv("GH_PAT", "")
    repo = os.getenv("GITHUB_REPO", "chenzinan869-web/case-study-3")
    if not gh_pat:
        return {"status": "skipped", "reason": "GH_PAT not configured"}

    if department not in ("Engineering", "Finance") or not linux_username.strip():
        return {"status": "skipped", "reason": "No workstation required for department"}

    payload = json.dumps({
        "event_type": "provision-workstation",
        "client_payload": {
            "username": linux_username.lower().strip(),
            "email": recipient_email,
            "department": department.strip(),
        },
    }).encode("utf-8")

    req = urllib.request.Request(
        f"https://api.github.com/repos/{repo}/dispatches",
        data=payload,
        headers={
            "Authorization": f"Bearer {gh_pat}",
            "Accept": "application/vnd.github+json",
            "Content-Type": "application/json",
            "X-GitHub-Api-Version": "2022-11-28",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return {
                "status": "dispatched",
                "event_type": "provision-workstation",
                "http_status": resp.status,
                "username": linux_username.lower().strip(),
            }
    except Exception as exc:
        return {"status": "error", "event_type": "provision-workstation", "detail": str(exc)}


def trigger_single_workstation_offboard(
    linux_username: str, recipient_email: str = "i580749@fontysict.nl"
) -> dict:
    """
    Dispatches 'offboard-workstation' to GitHub Actions (auto-offboard-workstation.yml)
    to revoke SSH access via Ansible and destroy the Azure VM via Terraform.
    """
    gh_pat = os.getenv("GH_PAT", "")
    repo = os.getenv("GITHUB_REPO", "chenzinan869-web/case-study-3")
    if not gh_pat:
        return {"status": "skipped", "reason": "GH_PAT not configured"}

    if not linux_username or not linux_username.strip():
        return {"status": "skipped", "reason": "No linux_username provided"}

    payload = json.dumps({
        "event_type": "offboard-workstation",
        "client_payload": {
            "username": linux_username.lower().strip(),
            "email": recipient_email,
        },
    }).encode("utf-8")

    req = urllib.request.Request(
        f"https://api.github.com/repos/{repo}/dispatches",
        data=payload,
        headers={
            "Authorization": f"Bearer {gh_pat}",
            "Accept": "application/vnd.github+json",
            "Content-Type": "application/json",
            "X-GitHub-Api-Version": "2022-11-28",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=10) as resp:
        return {
            "status": "dispatched",
            "event_type": "offboard-workstation",
            "http_status": resp.status,
            "username": linux_username.lower().strip(),
        }


async def sync_active_workstations(db: AsyncSession) -> dict:
    result = await db.execute(select(Employee).where(Employee.is_active.is_(True)))
    active_rows = result.scalars().all()
    active_list = [
        {"linux_username": row.linux_username, "department": row.department}
        for row in active_rows
    ]
    try:
        sync_res = await asyncio.to_thread(trigger_workstation_sync, active_list)
        logger.info("GitHub Actions workstation sync triggered", extra={"sync": sync_res})
        return sync_res
    except Exception as exc:
        logger.error("Failed to dispatch GitHub Actions workstation sync", extra={"error": str(exc)})
        return {"status": "error", "detail": str(exc)}


@asynccontextmanager
async def lifespan(app: FastAPI):
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    logger.info("Innovatech HR FastAPI service initialized")
    yield
    await engine.dispose()


app = FastAPI(
    title="Innovatech Solutions — HR Self-Service & Zero Trust API",
    version="1.0.0",
    lifespan=lifespan,
)


@app.get("/healthz", tags=["Observability"])
async def healthz():
    return {"status": "ok"}


# --- Self-Service Endpoint (All Authenticated App Roles) ---
@app.get("/api/employees/me", response_model=EmployeeOut, tags=["Self-Service"])
async def get_my_profile(
    user: TokenUser = Depends(
        require_roles("HR.Admin", "Employee.Engineering", "Employee.Finance")
    ),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(Employee).where(Employee.upn == user.upn))
    employee = result.scalar_one_or_none()
    if not employee:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No HR record provisioned yet for {user.upn}. Ask HR.Admin (Zinan) to onboard.",
        )
    logger.info(
        "Self-service profile accessed",
        extra={"actor": user.upn, "roles": user.roles, "action": "GET /api/employees/me"},
    )
    return employee


# --- HR.Admin CRUD + Lifecycle Webhooks (Zinan) ---
@app.get("/api/employees", response_model=list[EmployeeOut], tags=["HR.Admin"])
async def list_employees(
    user: TokenUser = Depends(require_roles("HR.Admin")),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(Employee).order_by(Employee.id.asc()))
    return result.scalars().all()


@app.post(
    "/api/employees",
    response_model=EmployeeOut,
    status_code=status.HTTP_201_CREATED,
    tags=["HR.Admin"],
)
async def onboard_employee(
    payload: EmployeeCreate,
    user: TokenUser = Depends(require_roles("HR.Admin")),
    db: AsyncSession = Depends(get_db),
):
    derived_user = payload.linux_username.lower().strip()
    normalized_upn = (
        payload.upn.lower().strip()
        if payload.upn and payload.upn.strip()
        else f"{derived_user}@fontysict.nl"
    )
    derived_vm = (
        payload.workstation_vm.strip()
        if payload.workstation_vm and payload.workstation_vm.strip()
        else f"vm-emp-{derived_user}"
    )

    existing_query = await db.execute(select(Employee).where(Employee.upn == normalized_upn))
    existing_emp = existing_query.scalar_one_or_none()
    if existing_emp:
        if existing_emp.is_active:
            raise HTTPException(status_code=409, detail="Employee already exists")
        existing_emp.full_name = payload.full_name
        existing_emp.department = payload.department
        existing_emp.role_claim = payload.role_claim
        existing_emp.workstation_vm = derived_vm
        existing_emp.linux_username = derived_user
        existing_emp.is_active = True
        await db.commit()
        await db.refresh(existing_emp)
        await dispatch_lifecycle_webhook("employee.onboarded", existing_emp)
        prov_res = await asyncio.to_thread(
            trigger_single_workstation_provision,
            existing_emp.linux_username,
            existing_emp.department,
        )
        logger.info("Provision dispatch result (re-onboard)", extra={"provision": prov_res, "linux_username": existing_emp.linux_username, "department": existing_emp.department})
        return existing_emp

    employee = Employee(
        upn=normalized_upn,
        full_name=payload.full_name,
        department=payload.department,
        role_claim=payload.role_claim,
        workstation_vm=derived_vm,
        linux_username=derived_user,
        ssh_public_key=None,
        is_active=True,
    )
    db.add(employee)
    await db.commit()
    await db.refresh(employee)

    logger.info(
        "Employee onboarded",
        extra={
            "actor": user.upn,
            "roles": user.roles,
            "target_user": employee.upn,
            "action": "POST /api/employees",
        },
    )

    await dispatch_lifecycle_webhook("employee.onboarded", employee)
    prov_res = await asyncio.to_thread(
        trigger_single_workstation_provision,
        employee.linux_username,
        employee.department,
    )
    logger.info("Provision dispatch result", extra={"provision": prov_res, "linux_username": employee.linux_username, "department": employee.department})

    return employee


@app.patch("/api/employees/{employee_id}", response_model=EmployeeOut, tags=["HR.Admin"])
async def update_employee(
    employee_id: int,
    payload: EmployeeUpdate,
    user: TokenUser = Depends(require_roles("HR.Admin")),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(Employee).where(Employee.id == employee_id))
    employee = result.scalar_one_or_none()
    if not employee:
        raise HTTPException(status_code=404, detail="Employee not found")

    was_active = employee.is_active
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(employee, field, value)

    await db.commit()
    await db.refresh(employee)

    if was_active and not employee.is_active:
        await dispatch_lifecycle_webhook("employee.offboarded", employee)
        await asyncio.to_thread(trigger_single_workstation_offboard, employee.linux_username)
    elif not was_active and employee.is_active:
        await dispatch_lifecycle_webhook("employee.onboarded", employee)
        await asyncio.to_thread(
            trigger_single_workstation_provision,
            employee.linux_username,
            employee.department,
        )

    return employee


@app.delete("/api/employees/{employee_id}", status_code=status.HTTP_200_OK, tags=["HR.Admin"])
async def offboard_employee(
    employee_id: int,
    user: TokenUser = Depends(require_roles("HR.Admin")),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(Employee).where(Employee.id == employee_id))
    employee = result.scalar_one_or_none()
    if not employee:
        raise HTTPException(status_code=404, detail="Employee not found")

    employee.is_active = False
    employee.ssh_public_key = None
    await db.commit()
    await db.refresh(employee)

    webhook_res = await dispatch_lifecycle_webhook("employee.offboarded", employee)
    sync_res = await asyncio.to_thread(trigger_single_workstation_offboard, employee.linux_username)
    logger.info(
        "Employee offboarded and SSH key revoked",
        extra={
            "actor": user.upn,
            "roles": user.roles,
            "target_user": employee.upn,
            "action": "DELETE /api/employees",
        },
    )
    return {
        "status": "offboarded",
        "upn": employee.upn,
        "webhook": webhook_res,
        "workstation_sync": sync_res,
    }


# --- Department Workspace Endpoints (Zero Trust Role Scoped) ---
@app.get("/api/workspaces/engineering", response_model=WorkspaceResponse, tags=["Workspaces"])
async def get_engineering_workspace(
    user: TokenUser = Depends(require_roles("Employee.Engineering")),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(Employee).where(Employee.upn == user.upn, Employee.is_active.is_(True))
    )
    emp = result.scalar_one_or_none()
    vm = emp.workstation_vm if emp and emp.workstation_vm else "vm-emp-abdi (10.20.1.4)"
    linux_user = emp.linux_username if emp and emp.linux_username else "abdi"

    return WorkspaceResponse(
        department="Engineering",
        assigned_vm=vm,
        linux_username=linux_user,
        ssh_command=f"az vm run-command invoke -g rg-innovatech-nca3 -n {vm} --command-id RunShellScript",
        approved_tools=["docker.io", "git", "python3-pip", "python3-venv", "jq"],
    )


@app.get("/api/workspaces/finance", response_model=WorkspaceResponse, tags=["Workspaces"])
async def get_finance_workspace(
    user: TokenUser = Depends(require_roles("Employee.Finance")),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(Employee).where(Employee.upn == user.upn, Employee.is_active.is_(True))
    )
    emp = result.scalar_one_or_none()
    vm = emp.workstation_vm if emp and emp.workstation_vm else "vm-emp-obida (10.20.1.5)"
    linux_user = emp.linux_username if emp and emp.linux_username else "obida"

    return WorkspaceResponse(
        department="Finance",
        assigned_vm=vm,
        linux_username=linux_user,
        ssh_command=f"az vm run-command invoke -g rg-innovatech-nca3 -n {vm} --command-id RunShellScript",
        approved_tools=["gnucash", "libreoffice-calc", "curl"],
    )