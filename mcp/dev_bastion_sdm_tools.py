from __future__ import annotations

import re
import shutil
from typing import Any

from aws_account_tools import _identity, _resolve_project, _run


def repair_dev_bastion_sdm_ssh(args: dict[str, Any]) -> dict[str, Any]:
    project = str(args.get("project_name") or "").strip()
    region_arg = str(args.get("region") or "").strip()
    instance_name = str(args.get("instance_name") or "").strip()
    profile_name = str(args.get("iam_instance_profile_name") or "").strip()
    aws_profile_arg = str(args.get("profile") or "").strip()
    if not instance_name or len(instance_name) > 256 or any(ord(ch) < 32 for ch in instance_name):
        raise ValueError("instance_name must be a non-empty EC2 instance ID or exact Name tag")
    if not re.fullmatch(r"[A-Za-z0-9+=,.@_-]{1,128}", profile_name):
        raise ValueError("iam_instance_profile_name contains unsupported characters")
    if region_arg and not re.fullmatch(r"[A-Za-z0-9-]{3,64}", region_arg):
        raise ValueError("region contains unsupported characters")
    profile, region, error = _resolve_project(project, aws_profile_arg, region_arg)
    if error or not profile or not region:
        return {"available": False, "changed": False, "reason": error or "AWS profile or region is unavailable"}
    aws = shutil.which("aws") or shutil.which("aws.cmd")
    if not aws:
        return {"available": False, "changed": False, "reason": "AWS CLI was not found"}
    account_id, identity_error, login_attempted = _identity(
        aws, profile, region, auto_login=bool(args.get("auto_login", False)))
    if identity_error:
        return {"available": False, "changed": False, "reason": identity_error,
                "auto_login_attempted": login_attempted}
    if instance_name.startswith("i-"):
        response, error = _run(aws, ["ec2", "describe-instances", "--instance-ids", instance_name], profile, region, 45)
    else:
        response, error = _run(aws, ["ec2", "describe-instances", "--filters",
                                     f"Name=tag:Name,Values={instance_name}"], profile, region, 45)
    if error or not isinstance(response, dict):
        return {"available": False, "changed": False, "reason": error or "EC2 returned an unexpected response"}
    reservations = response.get("Reservations") if isinstance(response.get("Reservations"), list) else []
    instances = [instance for reservation in reservations if isinstance(reservation, dict)
                 for instance in (reservation.get("Instances") or []) if isinstance(instance, dict)]
    if len(instances) != 1:
        return {"available": True, "changed": False, "instance_matches": len(instances),
                "reason": "Instance selection must resolve to exactly one EC2 instance"}
    instance = instances[0]
    instance_id = str(instance.get("InstanceId") or "")
    state = str((instance.get("State") or {}).get("Name") or "") if isinstance(instance.get("State"), dict) else ""
    if state != "running":
        return {"available": True, "changed": False, "instance_id": instance_id,
                "instance_state": state, "reason": "Development bastion must be running"}
    association = next((item for item in instance.get("IamInstanceProfileAssociations", [])
                        if isinstance(item, dict) and item.get("State") in {"associated", "associating"}), None)
    current_arn = str((association or {}).get("IamInstanceProfile", {}).get("Arn") or "")
    target, error = _run(aws, ["iam", "get-instance-profile", "--instance-profile-name", profile_name], profile, region, 30)
    if error or not isinstance(target, dict) or not isinstance(target.get("InstanceProfile"), dict):
        return {"available": False, "changed": False,
                "reason": error or "IAM returned no exact instance profile"}
    profile_record = target["InstanceProfile"]
    target_arn = str(profile_record.get("Arn") or "")
    target_roles = [str(role.get("RoleName") or "") for role in profile_record.get("Roles", []) if isinstance(role, dict)]
    if not target_arn or not target_roles:
        return {"available": True, "changed": False, "reason": "Target IAM instance profile has no attached role"}
    plan = {"project_name": project, "account_id": account_id, "profile": profile, "region": region,
            "instance_id": instance_id, "instance_state": state,
            "current_instance_profile_arn": current_arn or None,
            "target_instance_profile_name": profile_name, "target_instance_profile_arn": target_arn,
            "target_role_names": target_roles}
    if current_arn == target_arn:
        return {"available": True, "changed": False, "already_configured": True,
                "plan": plan, "auto_login_attempted": login_attempted}
    dry_run = bool(args.get("dry_run", True))
    if dry_run:
        return {"available": True, "changed": False, "dry_run": True,
                "confirmation_required": True, "plan": plan,
                "auto_login_attempted": login_attempted}
    if not bool(args.get("confirm", False)):
        return {"available": True, "changed": False, "dry_run": True,
                "confirmation_required": True, "plan": plan,
                "auto_login_attempted": login_attempted}
    if association and association.get("State") != "associated":
        return {"available": True, "changed": False, "reason": "Current IAM profile association is still transitioning",
                "plan": plan}
    if association:
        association_id = str(association.get("AssociationId") or "")
        if not association_id:
            return {"available": False, "changed": False, "reason": "EC2 association record has no association ID"}
        result, error = _run(aws, ["ec2", "replace-iam-instance-profile-association",
                                   "--association-id", association_id,
                                   "--iam-instance-profile", f"Name={profile_name}"], profile, region, 60)
    else:
        result, error = _run(aws, ["ec2", "associate-iam-instance-profile", "--instance-id", instance_id,
                                   "--iam-instance-profile", f"Name={profile_name}"], profile, region, 60)
    if error:
        return {"available": False, "changed": False, "reason": error, "plan": plan}
    return {"available": True, "changed": True, "dry_run": False,
            "association_id": str((result or {}).get("IamInstanceProfileAssociation", {}).get("AssociationId") or "") or None,
            "plan": plan, "auto_login_attempted": login_attempted}
