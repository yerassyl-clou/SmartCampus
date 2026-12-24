"""Decode only candidate static metadata; signatures verified separately."""
from datetime import datetime
import math
from .release_capsule import DeploymentIdentity, CapsuleNotVerified, _expected_identity
from .release_scope_v2 import _json_segment

def db_epoch(value):
    if type(value) is not str:
        raise ValueError("standing timestamp invalid")
    t=datetime.fromisoformat(value)
    if t.tzinfo is None:
        raise ValueError("standing timestamp invalid")
    return math.floor(t.timestamp())

def candidate_target(capsule,deployment_id):
    if type(capsule) is not str or not 0 < len(capsule) <= 32768:
        raise CapsuleNotVerified()
    _,body,_=capsule.split(".")
    target=_json_segment(body)["target"]
    v,g,w=target["vercel"],target["git"],target["workspace"]
    candidate=DeploymentIdentity(v["team_id"],v["project_id"],deployment_id,v["backend_hostname"],
        g["repo_id"],g["branch"],g["sha"],w["production_supabase_ref"],w["preview_supabase_ref"],
        w["metrics_workspace_id"],w["metrics_release_id"])
    if not _expected_identity(candidate):
        raise CapsuleNotVerified()
    return candidate
