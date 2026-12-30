import base64
import httpx

from incident_zero.config import settings
from incident_zero.models import PRResult, PatchProposal, VerificationResult


class GitHubPRClient:
    """Opens a Pull Request on GitHub with RCA + sandbox verification proof."""

    API_BASE = "https://api.github.com"

    def __init__(
        self,
        token: str | None = None,
        repo: str | None = None,
        base_branch: str | None = None,
    ) -> None:
        self.token = token if token is not None else settings.github_token
        self.repo = repo if repo is not None else settings.github_repo
        self.base_branch = base_branch or settings.github_base_branch

    @property
    def is_configured(self) -> bool:
        return bool(self.token.strip() and self.repo.strip() and "/" in self.repo)

    def create_fix_pr(
        self,
        signature: str,
        proposal: PatchProposal,
        verification: VerificationResult,
    ) -> PRResult:
        branch_name = f"incidentzero/fix-{signature}"
        title = f"[IncidentZero] Fix {proposal.rca.affected_file}: {proposal.rca.fix_summary[:72]}"

        if not verification.passed:
            return PRResult(
                status="skipped",
                branch_name=branch_name,
                title=title,
                dry_run=True,
                message="Skipped PR creation because sandbox verification failed.",
            )

        if not self.is_configured:
            return PRResult(
                status="dry_run",
                branch_name=branch_name,
                title=title,
                dry_run=True,
                message="GITHUB_TOKEN/GITHUB_REPO not configured; PR preview generated in dry-run mode.",
            )

        headers = {
            "Authorization": f"Bearer {self.token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        body = self._format_pr_body(proposal, verification)

        try:
            with httpx.Client(base_url=self.API_BASE, headers=headers, timeout=20.0) as client:
                ref_resp = client.get(f"/repos/{self.repo}/git/ref/heads/{self.base_branch}")
                ref_resp.raise_for_status()
                base_sha = ref_resp.json()["object"]["sha"]

                ref_create_resp = client.post(
                    f"/repos/{self.repo}/git/refs",
                    json={"ref": f"refs/heads/{branch_name}", "sha": base_sha},
                )
                if ref_create_resp.status_code == 422:
                    owner = self.repo.split("/", 1)[0]
                    existing_prs = client.get(
                        f"/repos/{self.repo}/pulls",
                        params={"head": f"{owner}:{branch_name}", "state": "open"},
                    )
                    existing_prs.raise_for_status()
                    prs_data = existing_prs.json()
                    if prs_data:
                        return PRResult(
                            status="opened",
                            pr_url=prs_data[0].get("html_url"),
                            branch_name=branch_name,
                            title=title,
                            dry_run=False,
                            message="Reused existing open pull request.",
                        )
                elif ref_create_resp.status_code >= 400:
                    ref_create_resp.raise_for_status()

                file_resp = client.get(
                    f"/repos/{self.repo}/contents/{proposal.file_path}",
                    params={"ref": branch_name},
                )
                file_resp.raise_for_status()
                file_sha = file_resp.json()["sha"]

                encoded = base64.b64encode(proposal.updated_content.encode("utf-8")).decode("ascii")
                put_resp = client.put(
                    f"/repos/{self.repo}/contents/{proposal.file_path}",
                    json={
                        "message": f"fix: {proposal.rca.fix_summary}",
                        "content": encoded,
                        "sha": file_sha,
                        "branch": branch_name,
                    },
                )
                put_resp.raise_for_status()

                pr_resp = client.post(
                    f"/repos/{self.repo}/pulls",
                    json={
                        "title": title,
                        "head": branch_name,
                        "base": self.base_branch,
                        "body": body,
                    },
                )
                pr_resp.raise_for_status()
                pr_url = pr_resp.json().get("html_url")

            return PRResult(
                status="opened",
                pr_url=pr_url,
                branch_name=branch_name,
                title=title,
                dry_run=False,
                message="Pull request opened successfully.",
            )
        except Exception as exc:
            return PRResult(
                status="error",
                branch_name=branch_name,
                title=title,
                dry_run=False,
                message=f"GitHub API error: {exc}",
            )

    @staticmethod
    def _format_pr_body(proposal: PatchProposal, verification: VerificationResult) -> str:
        return (
            "## IncidentZero Automated Fix\n\n"
            f"**Severity:** `{proposal.rca.severity}` | **Confidence:** `{proposal.rca.confidence:.0%}` | "
            f"**Agent Mode:** `{proposal.mode}`\n\n"
            "### Root Cause Analysis\n"
            f"{proposal.rca.root_cause}\n\n"
            "### Fix Summary\n"
            f"{proposal.rca.fix_summary}\n\n"
            "### Sandbox Verification Proof\n"
            f"- **Sandbox Mode:** `{verification.sandbox_mode}`\n"
            f"- **Pytest Suite:** `{'PASSED' if verification.pytest_passed else 'FAILED'}`\n"
            f"- **HTTP Replay Status:** `{verification.replay_status_code}` "
            f"(`{'PASSED' if verification.replay_passed else 'FAILED'}`)\n\n"
            "### Human-in-the-Loop Checklist\n"
            "- [ ] Review diff and RCA\n"
            "- [ ] Confirm no unintended side effects\n"
            "- [ ] Approve & merge\n"
        )
