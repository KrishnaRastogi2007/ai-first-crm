from enum import Enum, unique
from types import MappingProxyType


@unique
class Permission(str, Enum):
    """System permissions enforced across API endpoints."""

    USERS_READ = "users:read"
    USERS_MANAGE ="users:manage"

    HCP_READ = "hcps:read"
    HCP_CREATE = "hcps:create"
    HCP_UPDATE = "hcps:update"
    HCP_DELETE = "hcps:delete"
    HCP_ASSIGN = "hcps:assign"

    INTERACTION_READ = "interactions:read"
    INTERACTION_CREATE = "interactions:create"
    INTERACTION_UPDATE = "interactions:update"
    INTERACTION_DELETE = "interactions:delete"

    FOLLOWUP_READ = "followups:read"
    FOLLOWUP_CREATE = "followups:create"
    FOLLOWUP_UPDATE = "followups:update"
    FOLLOWUP_DELETE = "followups:delete"

    MAIL_READ = "mail:read"
    COMPLIANCE_REVIEW = "compliance:review"
    AUDIT_READ = "audit:read"
    CHAT_USE = "chat:use"


ROLE_PERMISSIONS = MappingProxyType(
    {
        "admin": frozenset(
            {
                Permission.USERS_READ,
                Permission.USERS_MANAGE,
                Permission.HCP_READ,
                Permission.CHAT_USE,
                Permission.HCP_CREATE,
                Permission.HCP_UPDATE,
                Permission.HCP_DELETE,
                Permission.HCP_ASSIGN,
                Permission.INTERACTION_READ,
                Permission.INTERACTION_CREATE,
                Permission.INTERACTION_UPDATE,
                Permission.INTERACTION_DELETE,
                Permission.FOLLOWUP_READ,
                Permission.FOLLOWUP_CREATE,
                Permission.FOLLOWUP_UPDATE,
                Permission.FOLLOWUP_DELETE,
                Permission.MAIL_READ,
                Permission.AUDIT_READ,
            }
        ),
        "sales_manager": frozenset(
            {
                Permission.USERS_READ,
                Permission.HCP_READ,
                Permission.CHAT_USE,
                Permission.HCP_CREATE,
                Permission.HCP_UPDATE,
                Permission.HCP_DELETE,
                Permission.HCP_ASSIGN,
                Permission.INTERACTION_READ,
                Permission.INTERACTION_CREATE,
                Permission.INTERACTION_UPDATE,
                Permission.INTERACTION_DELETE,
                Permission.FOLLOWUP_READ,
                Permission.FOLLOWUP_CREATE,
                Permission.FOLLOWUP_UPDATE,
                Permission.FOLLOWUP_DELETE,
            }
        ),
        "field_representative": frozenset(
            {
                Permission.HCP_READ,
                Permission.CHAT_USE,
                Permission.HCP_CREATE,
                Permission.HCP_UPDATE,
                Permission.HCP_DELETE,
                Permission.INTERACTION_READ,
                Permission.INTERACTION_CREATE,
                Permission.INTERACTION_UPDATE,
                Permission.FOLLOWUP_READ,
                Permission.FOLLOWUP_CREATE,
                Permission.FOLLOWUP_UPDATE,
            }
        ),
        "compliance_officer": frozenset({
            Permission.COMPLIANCE_REVIEW, Permission.AUDIT_READ, Permission.MAIL_READ,
            Permission.HCP_READ, Permission.INTERACTION_READ, Permission.FOLLOWUP_READ,
            Permission.USERS_READ,
        }),
    }
)


def has_permission(role: str, permission: Permission) -> bool:
    """Helper utility to check if a given role possesses a specific permission."""

    return role in ROLE_PERMISSIONS and permission in ROLE_PERMISSIONS[role]


def field_rep_id(user) -> int | None:
    """Return the user ID for operations scoped to a field representative."""
    return user.id if user.role == "field_representative" else None
