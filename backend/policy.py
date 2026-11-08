"""Pure authorization/entitlement constants shared with offline integrity tools."""
ROLES = ["owner", "admin", "planning_manager", "planner", "inventory_manager", "operator", "financial_viewer", "viewer"]
RANK = {r: len(ROLES) - i for i, r in enumerate(ROLES)}
_READ = {"project:read", "material:read", "job:read", "team:read"}
_ALL = _READ | {"project:write", "material:write", "job:run", "job:cancel", "team:manage", "org:manage", "cost:read"}
PERMS = {
    "owner": _ALL,
    "admin": _ALL,
    "planning_manager": _READ | {"project:write", "material:write", "job:run", "job:cancel", "cost:read"},
    "planner": _READ | {"project:write", "job:run", "job:cancel"},
    "inventory_manager": _READ | {"material:write"},
    "operator": _READ,
    "financial_viewer": _READ | {"cost:read"},
    "viewer": _READ,
}
PLANS = {
    "personal": {"max_members": 1, "max_projects": 25, "concurrent_jobs": 1, "max_time_limit_s": 60},
    "professional": {"max_members": 5, "max_projects": 250, "concurrent_jobs": 2, "max_time_limit_s": 300},
    "business": {"max_members": 25, "max_projects": 2500, "concurrent_jobs": 4, "max_time_limit_s": 900},
    "enterprise": {"max_members": 500, "max_projects": 100000, "concurrent_jobs": 16, "max_time_limit_s": 3600},
}
