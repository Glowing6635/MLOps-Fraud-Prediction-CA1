"""Exercise the deployment script with CLI stubs and no AWS calls."""

import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

DEPLOY = Path(__file__).resolve().parents[2] / "mlflow-server" / "deploy.sh"
ACCOUNT = "123456789012"
REGION = "us-west-2"
DISPOSABLE_ENV = "p26-rehearsal"
DISPOSABLE_PREFIX = "/mlflow-p26-rehearsal/"
DB_CLIENT_SG = "sg-0123456789abcdef0"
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
        "aws": f"""case "$1 $2" in
    'sts get-caller-identity') echo {ACCOUNT} ;;
    'elasticbeanstalk describe-configuration-settings')
        echo 'MLFLOW_SERVER_ALLOWED_HOSTS MLFLOW_SERVER_CORS_ALLOWED_ORIGINS MLFLOW_BACKEND_STORE_URI MLFLOW_AUTH_DATABASE_URI MLFLOW_AUTH_ADMIN_PASSWORD MLFLOW_FLASK_SERVER_SECRET_KEY|{ARTIFACT_URI}|'
        ;;
    *) exit 99 ;;
esac""",
        "eb": f"""printf '%s\\n' "$*" >> eb-invoked
case "$1" in
    init)
        [[ "$*" == "init mlflow-server --platform docker --region {REGION}" ]]
        ! read -r unexpected
        ;;
    list) echo "${{FIXTURE_EXISTING_ENV:-}}" ;;
    status) echo "CNAME: $FIXTURE_CNAME.{REGION}.elasticbeanstalk.com" ;;
    deploy) ;;
    create)
        while [[ $# -gt 1 && $1 != --cfg ]]; do shift; done
        [[ $1 == --cfg ]] || exit 99
        cp ".elasticbeanstalk/saved_configs/$2.cfg.yml" captured.yml
        ;;
    *) exit 99 ;;
esac""",
        "curl": """[[ "$*" == "-fsS http://$FIXTURE_CNAME.$AWS_DEFAULT_REGION.elasticbeanstalk.com/health" ]]
echo OK""",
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

    def run(cname="p26-fixture", *, create_only=False, **overrides):
        env = {
            "PATH": f"{bin_dir}:{os.environ['PATH']}",
            "AWS_DEFAULT_REGION": REGION,
            "EB_ENV_NAME": DISPOSABLE_ENV,
            "SSM_PREFIX": DISPOSABLE_PREFIX,
            "DB_CLIENT_SG": DB_CLIENT_SG,
            "FIXTURE_CNAME": cname,
            "MLFLOW_ARTIFACTS_DESTINATION": ARTIFACT_URI,
            **overrides,
        }
        command = ["bash", str(tmp_path / "deploy.sh"), cname]
        if create_only:
            command.append("--create-only")
        return subprocess.run(
            command,
            cwd=tmp_path,
            env={key: value for key, value in env.items() if value is not None},
            capture_output=True,
            text=True,
            check=False,
        )

    return run


def test_create_passes_exact_parameter_arns_and_attaches_database_group(
    run_deploy, tmp_path
):
    result = run_deploy(create_only=True)

    assert result.returncode == 0, result.stderr
    assert result.stdout.rstrip().endswith("OK")
    config = yaml.safe_load((tmp_path / "captured.yml").read_text(encoding="utf-8"))
    options = config["OptionSettings"]
    arn = f"arn:aws:ssm:{REGION}:{ACCOUNT}:parameter{DISPOSABLE_PREFIX}"
    assert options[NAMESPACE] == {
        "MLFLOW_BACKEND_STORE_URI": arn + "backend-store-uri",
        "MLFLOW_AUTH_DATABASE_URI": arn + "auth-database-uri",
        "MLFLOW_AUTH_ADMIN_PASSWORD": arn + "auth-admin-password",
        "MLFLOW_FLASK_SERVER_SECRET_KEY": arn + "flask-secret-key",
    }
    assert options["aws:autoscaling:launchconfiguration"] == {
        "SecurityGroups": DB_CLIENT_SG
    }
    commands = (tmp_path / "eb-invoked").read_text(encoding="utf-8").splitlines()
    assert any(
        line.startswith(f"create {DISPOSABLE_ENV} ")
        and f"--tags P26Attempt={DISPOSABLE_ENV} --timeout 18" in line
        for line in commands
    )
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
    result = run_deploy(SSM_PREFIX=ssm_prefix)

    assert result.returncode == 1
    assert "Set SSM_PREFIX" in result.stderr
    assert not (tmp_path / "invoked").exists()


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"EB_ENV_NAME": None}, "Set EB_ENV_NAME"),
        ({"SSM_PREFIX": None}, "Set SSM_PREFIX"),
        ({"DB_CLIENT_SG": None}, "Set DB_CLIENT_SG"),
        ({"DB_CLIENT_SG": f"{DB_CLIENT_SG}\nInjected: true"}, "Set DB_CLIENT_SG"),
        ({"EB_ENV_NAME": "mlflow"}, "Team redeploy requires"),
        ({"SSM_PREFIX": "/mlflow/"}, "Team redeploy requires"),
        ({"cname": "sp-buy-mlflow"}, "Team redeploy requires"),
        (
            {
                "cname": "sp-buy-mlflow",
                "EB_ENV_NAME": "mlflow",
                "SSM_PREFIX": "/mlflow/",
                "MLFLOW_TEAM_REDEPLOY": "1",
                "create_only": True,
            },
            "Team redeploy requires",
        ),
    ],
)
def test_rejects_missing_or_reserved_target_before_aws_or_eb(
    run_deploy, tmp_path, overrides, message
):
    result = run_deploy(**overrides)

    assert result.returncode == 1
    assert message in result.stderr
    assert not (tmp_path / "invoked").exists()


def test_create_only_refuses_an_existing_environment(run_deploy, tmp_path):
    result = run_deploy(create_only=True, FIXTURE_EXISTING_ENV=DISPOSABLE_ENV)

    assert result.returncode == 1
    assert "already exists" in result.stderr
    commands = (tmp_path / "eb-invoked").read_text(encoding="utf-8").splitlines()
    assert [command.split()[0] for command in commands] == ["init", "list"]


@pytest.mark.parametrize("existing", ["", "mlflow"])
def test_team_opt_in_only_redeploys(run_deploy, tmp_path, existing):
    result = run_deploy(
        "sp-buy-mlflow",
        EB_ENV_NAME="mlflow",
        SSM_PREFIX="/mlflow/",
        DB_CLIENT_SG=None,
        FIXTURE_EXISTING_ENV=existing,
        MLFLOW_TEAM_REDEPLOY="1",
    )

    commands = (tmp_path / "eb-invoked").read_text(encoding="utf-8").splitlines()
    assert not any(command.startswith("create ") for command in commands)
    if existing:
        assert result.returncode == 0, result.stderr
        assert f"deploy mlflow --region {REGION}" in commands
    else:
        assert result.returncode == 1
        assert "must already exist" in result.stderr


def run_doc_block(marker, setup, tmp_path, *, stdin=""):
    blocks = re.findall(
        r"^[ \t]*```bash\n(.*?)^[ \t]*```",
        DEPLOY.with_name("DEPLOY.md").read_text(encoding="utf-8"),
        flags=re.MULTILINE | re.DOTALL,
    )
    block = next(block for block in blocks if marker in block)
    return subprocess.run(
        ["bash", "-eu", "-c", f"{setup}\n{block}"],
        cwd=tmp_path,
        input=stdin,
        capture_output=True,
        text=True,
        check=False,
    )


@pytest.mark.parametrize(
    ("state", "returncode", "created"),
    [
        ("present", 0, False),
        ("absent", 0, True),
        ("denied", 1, False),
    ],
)
def test_quickstart_ecr_creates_only_on_repository_not_found(
    tmp_path, state, returncode, created
):
    result = run_doc_block(
        "aws ecr describe-repositories",
        f"""aws() {{
    case "$1 $2 {state}" in
        'ecr describe-repositories present') ;;
        'ecr describe-repositories absent') echo '(RepositoryNotFoundException)' >&2; return 254 ;;
        'ecr describe-repositories denied') echo '(AccessDeniedException)' >&2; return 254 ;;
        'ecr create-repository '*) touch created ;;
        *) return 99 ;;
    esac
}}""",
        tmp_path,
    )

    assert result.returncode == returncode, result.stderr
    assert (tmp_path / "created").exists() == created


def test_quickstart_encodes_secret_and_passes_only_private_file_paths(tmp_path):
    result = run_doc_block(
        "set_trial_secrets()",
        """export TMPDIR="$PWD"
umask 077
SSM_PREFIX=/mlflow-p26-fixture/
DB_USER=trialuser DB_NAME=trialruns AUTH_DB=trialauth
rds_endpoint=rds.example.test
db_password='p@ss:/%\\'
parameter_names=()
aws() {
    [[ "$1 $2 $3 $5 $6 $7 $9" == 'ssm put-parameter --name --type SecureString --value --no-overwrite' ]]
    local file=${8#file://}
    [[ $8 == file://* && -f $file && $(stat -c %a "$file") == 600 ]]
    case "$4" in
        "${SSM_PREFIX}backend-store-uri")
            [[ $(< "$file") == 'mysql+pymysql://trialuser:p%40ss%3A%2F%25%5C@rds.example.test:3306/trialruns?ssl_ca=/etc/ssl/rds-global-bundle.pem' ]]
            [[ $(wc -l < "$file") == 0 ]] ;;
        "${SSM_PREFIX}auth-database-uri")
            [[ $(< "$file") == 'mysql+pymysql://trialuser:p%40ss%3A%2F%25%5C@rds.example.test:3306/trialauth?ssl_ca=/etc/ssl/rds-global-bundle.pem' ]] ;;
        "${SSM_PREFIX}auth-admin-password") [[ $(< "$file") == disposable-tracking-password ]] ;;
        "${SSM_PREFIX}flask-secret-key") [[ $(< "$file") =~ ^[a-f0-9]{64}$ ]] ;;
        *) return 99 ;;
    esac || return
    printf '%s\\n' "$4" >> puts
}
trap 'test "${#parameter_names[@]}" = 4' EXIT
""",
        tmp_path,
        stdin="disposable-tracking-password\n",
    )

    assert result.returncode == 0, result.stderr
    assert "disposable-tracking-password" not in result.stdout + result.stderr
    assert (tmp_path / "puts").read_text(encoding="utf-8").splitlines() == [
        f"/mlflow-p26-fixture/{suffix}"
        for suffix in (
            "backend-store-uri",
            "auth-database-uri",
            "auth-admin-password",
            "flask-secret-key",
        )
    ]
    assert sorted(file.name for file in tmp_path.iterdir()) == ["puts"]


@pytest.mark.parametrize(
    ("owner", "status", "returncode", "terminated", "waited"),
    [
        ("other", "Ready", 1, False, False),
        ("same", "Ready", 0, True, True),
        ("same", "Terminating", 0, False, True),
        ("same", "Terminated", 0, False, False),
    ],
)
def test_quickstart_cleanup_checks_attempt_tag_and_terminates_by_id(
    tmp_path, owner, status, returncode, terminated, waited
):
    result = run_doc_block(
        "terminate_trial()",
        f"""lab_account_id={ACCOUNT}
lab_region=us-east-1 ENV_NAME=p26-glowing-01234567 environment_id=e-fixture123
environment_arn="arn:aws:elasticbeanstalk:$lab_region:$lab_account_id:environment/mlflow-server/$ENV_NAME"
aws() {{
    [[ $1 == elasticbeanstalk ]] || return 99
    case "$2" in
        describe-environments)
            [[ "$*" == *"--environment-ids $environment_id --include-deleted"* ]] || return 99
            printf '%s\\t%s\\n' "$environment_arn" "{status}" ;;
        list-tags-for-resource)
            [[ $4 == "$environment_arn" ]] || return 99
            if [[ {owner} == same ]]; then printf '%s\\n' "$ENV_NAME"; else echo different; fi ;;
        terminate-environment)
            [[ "$*" == "elasticbeanstalk terminate-environment --environment-id $environment_id" ]] && touch terminated ;;
        wait)
            [[ "$*" == "elasticbeanstalk wait environment-terminated --environment-ids $environment_id --include-deleted" ]] && touch waited ;;
        *) return 99 ;;
    esac
}}""",
        tmp_path,
    )

    assert result.returncode == returncode, result.stderr
    assert (tmp_path / "terminated").exists() == terminated
    assert (tmp_path / "waited").exists() == waited


@pytest.mark.parametrize("team_bucket_collision", [False, True])
def test_quickstart_checks_the_live_team_bucket_in_preflight(
    tmp_path, team_bucket_collision
):
    server = tmp_path / "mlflow-server"
    server.mkdir()
    (server / "Dockerrun.aws.json").write_text(
        f'{{"Image": {{"Name": "{ACCOUNT}.dkr.ecr.us-east-1.amazonaws.com/mlflow-server:test"}}}}',
        encoding="utf-8",
    )
    team_bucket = (
        "mlflow-p26-dev-01234567-123456789012"
        if team_bucket_collision
        else "existing-team-artifact-bucket"
    )
    result = run_doc_block(
        "check_target()",
        f"""lab_account_id={ACCOUNT}
rds_sg_id=sg-0123456789abcdef0
python3() {{
    if [[ $2 == *token_hex* ]]; then echo 01234567; else command python3 "$@"; fi
}}
aws() {{
    case "$1 $2" in
        'sts get-caller-identity') echo {ACCOUNT} ;;
        'elasticbeanstalk describe-configuration-settings') echo s3://{team_bucket}/artifacts ;;
        'elasticbeanstalk describe-environments') echo 0 ;;
        'elasticbeanstalk check-dns-availability') echo true ;;
        'ecr describe-images') [[ "${{6:-}}" == imageTag=test ]] && touch image-checked ;;
        *) return 99 ;;
    esac
}}""",
        tmp_path,
    )

    assert result.returncode == int(team_bucket_collision), result.stderr
    assert (server / "image-checked").exists() != team_bucket_collision
    if not team_bucket_collision:
        assert "/mlflow-p26-dev-01234567/" in result.stdout
