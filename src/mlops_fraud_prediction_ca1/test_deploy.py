"""Exercise the deployment script with CLI stubs and no AWS calls."""

import os
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

DEPLOY = Path(__file__).resolve().parents[2] / "mlflow-server" / "deploy.sh"
ACCOUNT = "123456789012"
REGION = "us-west-2"
ARTIFACT_URI = "s3://p26-fixture-bucket/rehearsal/artifacts"
NAMESPACE = "aws:elasticbeanstalk:application:environmentsecrets"


@pytest.fixture
def run_deploy(tmp_path):
    shutil.copy(DEPLOY, tmp_path)
    (tmp_path / "start.sh").touch()
    (tmp_path / "Dockerrun.aws.json").write_text(
        f'{{"Image": {{"Name": "{ACCOUNT}.dkr.ecr.{REGION}.amazonaws.com/mlflow-server:test"}}}}',
        encoding="utf-8",
    )
    commands = {
        "aws": f'[[ "$1 $2" == "sts get-caller-identity" ]] || exit 99\necho {ACCOUNT}',
        "eb": """case "$1" in
    init|list|status) ;;
    create)
        while [[ $# -gt 1 && $1 != --cfg ]]; do shift; done
        [[ $1 == --cfg ]] || exit 99
        cp ".elasticbeanstalk/saved_configs/$2.cfg.yml" captured.yml
        ;;
    *) exit 99 ;;
esac""",
        "curl": "echo OK",
    }
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for name, script in commands.items():
        command = bin_dir / name
        command.write_text(
            f"#!/bin/bash\nset -eu\necho {name} >> invoked\n{script}\n",
            encoding="utf-8",
        )
        command.chmod(0o700)

    def run(ssm_prefix, env_name):
        env = {
            "PATH": f"{bin_dir}:{os.environ['PATH']}",
            "AWS_DEFAULT_REGION": REGION,
            "EB_ENV_NAME": env_name,
            "MLFLOW_ARTIFACTS_DESTINATION": ARTIFACT_URI,
        }
        if ssm_prefix is not None:
            env["SSM_PREFIX"] = ssm_prefix
        return subprocess.run(
            ["bash", str(tmp_path / "deploy.sh"), "p26-fixture"],
            cwd=tmp_path,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )

    return run


@pytest.mark.parametrize(
    ("ssm_prefix", "env_name", "path"),
    [
        (None, "mlflow", "/mlflow/"),
        ("/mlflow-p26-rehearsal/", "p26-rehearsal", "/mlflow-p26-rehearsal/"),
    ],
)
def test_create_passes_exact_parameter_arns(
    run_deploy, tmp_path, ssm_prefix, env_name, path
):
    result = run_deploy(ssm_prefix, env_name)

    assert result.returncode == 0, result.stderr
    config = yaml.safe_load((tmp_path / "captured.yml").read_text(encoding="utf-8"))
    arn = f"arn:aws:ssm:{REGION}:{ACCOUNT}:parameter{path}"
    assert config["OptionSettings"][NAMESPACE] == {
        "MLFLOW_BACKEND_STORE_URI": arn + "backend-store-uri",
        "MLFLOW_AUTH_DATABASE_URI": arn + "auth-database-uri",
        "MLFLOW_AUTH_ADMIN_PASSWORD": arn + "auth-admin-password",
        "MLFLOW_FLASK_SERVER_SECRET_KEY": arn + "flask-secret-key",
    }
    assert not list((tmp_path / ".elasticbeanstalk/saved_configs").iterdir())


@pytest.mark.parametrize(
    "ssm_prefix",
    [
        "",
        "mlflow-test/",
        "/mlflow-test",
        "/mlflow-test//",
        "/mlflow-test'/",
        "/mlflow-test\n/",
    ],
)
def test_rejects_unsafe_prefix_before_aws_or_eb(run_deploy, tmp_path, ssm_prefix):
    result = run_deploy(ssm_prefix, "p26-rehearsal")

    assert result.returncode == 1
    assert "Set SSM_PREFIX" in result.stderr
    assert not (tmp_path / "invoked").exists()
