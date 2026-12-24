"""Typed base-release seals for the public AxForge lane only.

These seals contain no Cloudflare route, proof, credential, or allowance.
They are not AxForge admission: separate Ax public purpose signatures,
edition, consent, wallet, account and native mark must still pass.
"""
from dataclasses import dataclass
import re


STANDING_MODE = "standing-v2-static"
GATE = "SMARTCAMPUS_ASSISTANT_AXFORGE_STANDING_GATE"
GATE_VALUE = "reviewed-ax-public-standing-static-v2"


@dataclass(frozen=True, slots=True)
class AxStandingRevoke:
    deployment_id: str
    sha: str
    ref: str
    revoke_sequence: int
    revoke_capsule_sha: str

    def __post_init__(self):
        if (type(self.deployment_id) is not str
                or not re.fullmatch(r"dpl_[A-Za-z0-9]{8,64}", self.deployment_id)
                or type(self.sha) is not str or not re.fullmatch(r"[a-f0-9]{40}", self.sha)
                or self.ref != "xfixvobhhzdvxajjwjlj"
                or type(self.revoke_sequence) is not int or not 0 < self.revoke_sequence < 2**63
                or type(self.revoke_capsule_sha) is not str
                or not re.fullmatch(r"[a-f0-9]{64}", self.revoke_capsule_sha)
                or self.revoke_capsule_sha == "0" * 64):
            raise ValueError("invalid standing Ax revocation seal")

    def guard(self):
        return dict(dpl=self.deployment_id, sha=self.sha, ref=self.ref,
                    base_revoke=self.revoke_sequence, base_mode=STANDING_MODE,
                    base_revoke_sha=self.revoke_capsule_sha)


@dataclass(frozen=True, slots=True)
class AxStandingBase:
    revocation: AxStandingRevoke
    issue_sequence: int
    issue_capsule_sha: str

    def __post_init__(self):
        if (type(self.revocation) is not AxStandingRevoke
                or type(self.issue_sequence) is not int or not 0 < self.issue_sequence < 2**63
                or type(self.issue_capsule_sha) is not str
                or not re.fullmatch(r"[a-f0-9]{64}", self.issue_capsule_sha)
                or self.issue_capsule_sha == "0" * 64):
            raise ValueError("invalid standing Ax static base seal")

    def guard(self):
        # No CF daily generation, quota window, wallet, proof or expiry.
        # The independently signed Ax grant supplies its own hard expiry.
        return dict(self.revocation.guard(), base_issue=self.issue_sequence,
                    base_issue_sha=self.issue_capsule_sha)
