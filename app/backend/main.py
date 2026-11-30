from contextlib import asynccontextmanager
from fastapi import Depends, FastAPI, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from auth import TokenUser, require_roles, verify_entra_jwt
from database import Base, engine, get_db
from logging_config import configure_logging
from models import Employee
from schemas import EmployeeCreate, EmployeeOut, EmployeeUpdate, WorkspaceResponse
from webhooks import dispatch_lifecycle_webhook

logger = configure_logging()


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
    normalized_upn = payload.upn.lower()
    existing = await db.execute(select(Employee).where(Employee.upn == normalized_upn))
    if existing.scalar_one_or_none():
        raise HTTPException(status_code=409, detail="Employee UPN already exists")

    employee = Employee(
        upn=normalized_upn,
        full_name=payload.full_name,
        department=payload.department,
        role_claim=payload.role_claim,
        workstation_vm=payload.workstation_vm,
        linux_username=payload.linux_username,
        ssh_public_key=payload.ssh_public_key,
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

    if employee.workstation_vm and employee.linux_username:
        await dispatch_lifecycle_webhook("employee.onboarded", employee, user.upn)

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
        await dispatch_lifecycle_webhook("employee.offboarded", employee, user.upn)
    elif not was_active and employee.is_active and employee.workstation_vm:
        await dispatch_lifecycle_webhook("employee.onboarded", employee, user.upn)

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

    webhook_res = await dispatch_lifecycle_webhook("employee.offboarded", employee, user.upn)
    logger.info(
        "Employee offboarded and SSH key revoked",
        extra={
            "actor": user.upn,
            "roles": user.roles,
            "target_user": employee.upn,
            "action": "DELETE /api/employees",
        },
    )
    return {"status": "offboarded", "upn": employee.upn, "webhook": webhook_res}


# --- Department Workspace Endpoints (Zero Trust Role Scoped) ---
@app.get("/api/workspaces/engineering", response_model=WorkspaceResponse, tags=["Workspaces"])
async def get_engineering_workspace(
    user: TokenUser = Depends(require_roles("Employee.Engineering")),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(Employee).where(Employee.upn == user.upn, Employee.is_active.is_(True)))
    emp = result.scalar_one_or_none()
    vm = emp.workstation_vm if emp and emp.workstation_vm else "192.168.56.11"
    linux_user = emp.linux_username if emp and emp.linux_username else "abdi"

    return WorkspaceResponse(
        department="Engineering",
        assigned_vm=vm,
        linux_username=linux_user,
        ssh_command=f"ssh -i ~/.ssh/innovatech/id_ed25519_abdi {linux_user}@{vm}",
        approved_tools=["docker-ce", "kubectl", "terraform", "git", "python3-venv"],
    )


@app.get("/api/workspaces/finance", response_model=WorkspaceResponse, tags=["Workspaces"])
async def get_finance_workspace(
    user: TokenUser = Depends(require_roles("Employee.Finance")),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(Employee).where(Employee.upn == user.upn, Employee.is_active.is_(True)))
    emp = result.scalar_one_or_none()
    vm = emp.workstation_vm if emp and emp.workstation_vm else "192.168.56.12"
    linux_user = emp.linux_username if emp and emp.linux_username else "obida"

    return WorkspaceResponse(
        department="Finance",
        assigned_vm=vm,
        linux_username=linux_user,
        ssh_command=f"ssh -i ~/.ssh/innovatech/id_ed25519_obida {linux_user}@{vm}",
        approved_tools=["gnucash", "libreoffice-calc", "python3-pandas", "gpg"],
    )