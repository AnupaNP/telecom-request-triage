"""The deployment script must stop when the model package is not approved.

A stand-in `aws` command answers like AWS would, so nothing real is called.
"""

import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ARN = "arn:aws:sagemaker:us-east-1:123456789012:model-package/telecom-triage-registry/1"

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="needs bash; runs in CI and CloudShell")


def run_deploy(tmp_path, approval, arn=ARN):
    calls = tmp_path / "calls.txt"
    fake = tmp_path / "aws"
    fake.write_text(f"""#!/usr/bin/env bash
echo "$*" >> "{calls}"
case "$*" in
  *get-caller-identity*) echo 123456789012 ;;
  *describe-model-package*) printf '{approval}\\tCompleted\\timage\\ts3://x\\tv1\\tml.t2.medium\\n' ;;
  *) exit 9 ;;
esac
""")
    fake.chmod(0o755)
    env = {**os.environ, "PATH": f"{tmp_path}:{os.environ['PATH']}", "AWS_REGION": "us-east-1",
           "ACCOUNT_ID": "123456789012", "PROJECT_STACK": "telecom-triage",
           "MODEL_EXECUTION_ROLE_ARN": "arn:aws:iam::123456789012:role/x"}
    if (ROOT / "config.env").exists():
        pytest.skip("config.env would override the test settings")
    result = subprocess.run(["bash", "scripts/deploy_approved.sh", arn], cwd=ROOT, env=env,
                            capture_output=True, text=True)
    return result, calls.read_text() if calls.exists() else ""


@pytest.mark.parametrize("approval", ["PendingManualApproval", "Rejected"])
def test_unapproved_model_is_not_deployed(tmp_path, approval):
    result, calls = run_deploy(tmp_path, approval)
    assert result.returncode == 3
    assert "Deployment blocked" in result.stderr
    assert "cloudformation deploy" not in calls


def test_package_from_another_group_is_refused(tmp_path):
    result, calls = run_deploy(tmp_path, "Approved", ARN.replace("telecom-triage-registry", "other"))
    assert result.returncode == 2
    assert "describe-model-package" not in calls
