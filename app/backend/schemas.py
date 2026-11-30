from datetime import datetime
from typing import Literal
from pydantic import BaseModel, Field


DepartmentType = Literal["HR", "Engineering", "Finance"]
RoleClaimType = Literal["HR.Admin", "Employee.Engineering", "Employee.Finance"]


class EmployeeCreate(BaseModel):
    upn: str = Field(..., examples=["abdi.eng@tenant.onmicrosoft.com"])
    full_name: str = Field(..., examples=["Abdi"])
    department: DepartmentType
    role_claim: RoleClaimType
    workstation_vm: str | None = Field(default=None, examples=["vm-eng-01"])
    linux_username: str | None = Field(default=None, examples=["abdi"])
    ssh_public_key: str | None = Field(default=None)


class EmployeeUpdate(BaseModel):
    full_name: str | None = None
    department: DepartmentType | None = None
    role_claim: RoleClaimType | None = None
    workstation_vm: str | None = None
    linux_username: str | None = None
    ssh_public_key: str | None = None
    is_active: bool | None = None


class EmployeeOut(BaseModel):
    id: int
    upn: str
    full_name: str
    department: str
    role_claim: str
    workstation_vm: str | None
    linux_username: str | None
    is_active: bool
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


class WorkspaceResponse(BaseModel): 
    department: str
    assigned_vm: str
    linux_username: str
    ssh_command: str
    approved_tools: list[str]
    cis_baseline: str = "CIS Ubuntu Linux 22.04/24.04 LTS Level 1 (Workstation)"