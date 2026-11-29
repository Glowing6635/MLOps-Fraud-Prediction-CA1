"""Exercise the deployment script with CLI stubs and no AWS calls."""

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

DEPLOY = Path(__file__).resolve().parents[2] / "mlflow-server" / "deploy.sh"
ACCOUNT = "123456789012"
REGION = "us-west-2"
DISPOSABLE_ENV = "p26-rehearsal"
DISPOSABLE_PREFIX = "/mlflow-p26-rehearsal/"
DB_CLIENT_SG = "sg-0123456789abcdef0"
VPC_ID = "vpc-0123456789abcdef0"
SUBNET_IDS = "subnet-abcdef01,subnet-0123456789abcdef0"
UNOFFERED_SUBNET = "subnet-fedcba98"
OFFERED_ZONES = f"{REGION}a {REGION}b {REGION}c"
SUBNET_ROWS = (
    f"subnet-abcdef01 {REGION}a {UNOFFERED_SUBNET} {REGION}d "
    f"subnet-0123456789abcdef0 {REGION}b"
)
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
        "aws": f"""printf '%s\\n' "$1 $2" >> aws-invoked
case "$1 $2" in
    'sts get-caller-identity') printf '%s\\r\\n' {ACCOUNT} ;;
    'ec2 describe-security-groups')
        [[ "$*" == "ec2 describe-security-groups --region {REGION} --group-ids {DB_CLIENT_SG} --query SecurityGroups[0].VpcId --output text" ]]
        printf '%s\\r\\n' "${{FIXTURE_VPC-{VPC_ID}}}"
        exit "${{FIXTURE_VPC_EXIT:-0}}"
        ;;
    'ec2 describe-instance-type-offerings')
        [[ "$*" == "ec2 describe-instance-type-offerings --region {REGION} --location-type availability-zone --filters Name=instance-type,Values=t3.small --query InstanceTypeOfferings[].[Location] --output text" ]]
        if [[ -v FIXTURE_ZONES ]]; then
            printf '%s' "$FIXTURE_ZONES"
        else
            printf '%s\\r\\n' {OFFERED_ZONES}
        fi
        exit "${{FIXTURE_ZONES_EXIT:-0}}"
        ;;
    'ec2 describe-subnets')
        [[ "$*" == "ec2 describe-subnets --region {REGION} --filters Name=vpc-id,Values={VPC_ID} Name=default-for-az,Values=true Name=state,Values=available --query Subnets[].[SubnetId,AvailabilityZone] --output text" ]]
        if [[ -v FIXTURE_SUBNETS ]]; then
            printf '%s' "$FIXTURE_SUBNETS"
        else
            printf '%s\\t%s\\r\\n' {SUBNET_ROWS}
        fi
        exit "${{FIXTURE_SUBNETS_EXIT:-0}}"
        ;;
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
    list) printf '%s\\r\\n' "${{FIXTURE_EXISTING_ENV:-}}" ;;
    status) printf 'CNAME: %s\\r\\n' "$FIXTURE_CNAME.{REGION}.elasticbeanstalk.com" ;;
    deploy) ;;
    create)
        while [[ $# -gt 1 && $1 != --cfg ]]; do shift; done
        [[ $1 == --cfg ]] || exit 99
        cp ".elasticbeanstalk/saved_configs/$2.cfg.yml" captured.yml
        ;;
    *) exit 99 ;;
esac""",
        "curl": """[[ "$*" == "-fsS --connect-timeout 5 --max-time 10 --retry 30 --retry-delay 10 --retry-max-time 300 --retry-all-errors http://$FIXTURE_CNAME.$AWS_DEFAULT_REGION.elasticbeanstalk.com/health" ]]
# Stand in for curl's own retries: the first FIXTURE_HEALTH_FAILS attempts get a 502.
for (( attempt = 0; attempt <= 30; attempt++ )); do
    echo "$attempt" >> curl-attempts
    if (( attempt >= ${FIXTURE_HEALTH_FAILS:-0} )); then
        printf OK
        exit 0
    fi
done
echo 'curl: (22) The requested URL returned error: 502' >&2
exit 22""",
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
    assert options["aws:ec2:vpc"] == {
        "VPCId": VPC_ID,
        "Subnets": SUBNET_IDS,
        "AssociatePublicIpAddress": "true",
    }
    commands = (tmp_path / "eb-invoked").read_text(encoding="utf-8").splitlines()
    assert any(
        line.startswith(f"create {DISPOSABLE_ENV} ")
        and "--single --instance_type t3.small" in line
        and "--service-role LabRole --instance_profile LabInstanceProfile" in line
        and f"--tags P26Attempt={DISPOSABLE_ENV} --timeout 18" in line
        for line in commands
    )
    assert not list((tmp_path / ".elasticbeanstalk/saved_configs").iterdir())


def test_create_drops_subnets_in_zones_without_the_instance_type(run_deploy, tmp_path):
    result = run_deploy(create_only=True)

    assert result.returncode == 0, result.stderr
    config = yaml.safe_load((tmp_path / "captured.yml").read_text(encoding="utf-8"))
    subnets = config["OptionSettings"]["aws:ec2:vpc"]["Subnets"].split(",")
    assert UNOFFERED_SUBNET not in subnets
    assert subnets == SUBNET_IDS.split(",")


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"FIXTURE_VPC_EXIT": "254"}, "Could not resolve the DB_CLIENT_SG VPC"),
        ({"FIXTURE_VPC": "None"}, "Could not resolve the DB_CLIENT_SG VPC"),
        ({"FIXTURE_VPC": ""}, "Could not resolve the DB_CLIENT_SG VPC"),
        (
            {"FIXTURE_VPC": f"{VPC_ID}\nInjected: true"},
            "Could not resolve the DB_CLIENT_SG VPC",
        ),
        (
            {"FIXTURE_SUBNETS_EXIT": "254"},
            "Could not find available default-for-AZ subnets",
        ),
        ({"FIXTURE_SUBNETS": ""}, "Could not find available default-for-AZ subnets"),
        ({"FIXTURE_SUBNETS": "None"}, "Invalid subnet ID"),
        ({"FIXTURE_SUBNETS": "subnet-abcdef01"}, "Invalid subnet ID"),
        (
            {"FIXTURE_SUBNETS": f"subnet-abcdef01\t{REGION}a\nInjected: true"},
            "Invalid subnet ID",
        ),
        ({"FIXTURE_ZONES_EXIT": "254"}, "Could not find availability zones"),
        ({"FIXTURE_ZONES": ""}, "Could not find availability zones"),
        ({"FIXTURE_ZONES": "None"}, "Invalid availability zone"),
        (
            {"FIXTURE_ZONES": f"{REGION}c\n"},
            "No default-for-AZ subnet in the DB_CLIENT_SG VPC is in a zone offering",
        ),
    ],
)
def test_create_cancels_when_client_network_cannot_be_verified(
    run_deploy, tmp_path, overrides, message
):
    result = run_deploy(create_only=True, **overrides)

    assert result.returncode == 1
    assert message in result.stderr
    assert not (tmp_path / "captured.yml").exists()
    assert not (tmp_path / ".elasticbeanstalk/saved_configs").exists()
    commands = (tmp_path / "eb-invoked").read_text(encoding="utf-8").splitlines()
    assert [command.split()[0] for command in commands] == ["init", "list"]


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


def test_health_check_retries_until_mlflow_answers(run_deploy, tmp_path):
    result = run_deploy(create_only=True, FIXTURE_HEALTH_FAILS="2")

    assert result.returncode == 0, result.stderr
    assert result.stdout.rstrip().endswith("OK")
    attempts = (tmp_path / "curl-attempts").read_text(encoding="utf-8").split()
    assert len(attempts) == 3


def test_health_check_failure_exits_with_a_clear_message(run_deploy, tmp_path):
    result = run_deploy(create_only=True, FIXTURE_HEALTH_FAILS="99")

    assert result.returncode == 1
    assert (
        "MLflow did not answer /health with OK within about five minutes."
        in result.stderr
    )
    attempts = (tmp_path / "curl-attempts").read_text(encoding="utf-8").split()
    assert len(attempts) == 31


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
    aws_calls = (tmp_path / "aws-invoked").read_text(encoding="utf-8").splitlines()
    assert not any(command.startswith("ec2 ") for command in aws_calls)
    if existing:
        assert result.returncode == 0, result.stderr
        assert f"deploy mlflow --region {REGION}" in commands
    else:
        assert result.returncode == 1
        assert "must already exist" in result.stderr


def run_doc_block(marker, setup, tmp_path, *, stdin="", before_call=""):
    blocks = re.findall(
        r"^[ \t]*```bash\n(.*?)^[ \t]*```",
        DEPLOY.with_name("DEPLOY.md").read_text(encoding="utf-8"),
        flags=re.MULTILINE | re.DOTALL,
    )
    block = next(block for block in blocks if marker in block)
    if before_call:
        definitions, call = block.rstrip().rsplit("\n", 1)
        block = f"{definitions}\n{before_call}\n{call}"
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


@pytest.mark.parametrize("wait_status", [0, 255])
def test_quickstart_waits_for_exact_db_group_before_granting_ingress(
    tmp_path, wait_status
):
    result = run_doc_block(
        "create_db_client_group()",
        f"""lab_region={REGION}
rds_instance_id=fixture-db
rds_sg_id=sg-abcdef01
ENV_NAME={DISPOSABLE_ENV}
aws() {{
    printf '%s\\n' "$1 $2" >> calls
    case "$1 $2" in
        'ec2 describe-vpcs'|'rds describe-db-instances') printf '%s\\r\\n' {VPC_ID} ;;
        'ec2 create-security-group') printf '%s\\r\\n' {DB_CLIENT_SG} ;;
        'ec2 wait')
            [[ "$*" == "ec2 wait security-group-exists --region {REGION} --filters Name=group-id,Values={DB_CLIENT_SG} Name=vpc-id,Values={VPC_ID}" ]] || return 99
            return {wait_status}
            ;;
        'ec2 authorize-security-group-ingress') printf 'sgr-abcdef01\\r\\n' ;;
        *) return 99 ;;
    esac
}}""",
        tmp_path,
    )

    assert result.returncode == wait_status, result.stderr
    assert result.stdout.splitlines()[0] == f"DB client group: {DB_CLIENT_SG}"
    calls = (tmp_path / "calls").read_text(encoding="utf-8").splitlines()
    expected = [
        "ec2 describe-vpcs",
        "rds describe-db-instances",
        "ec2 create-security-group",
        "ec2 wait",
    ]
    if wait_status == 0:
        expected.append("ec2 authorize-security-group-ingress")
        assert result.stdout.splitlines()[1] == "RDS rule: sgr-abcdef01"
    assert calls == expected


def test_quickstart_encodes_secret_and_passes_only_private_file_paths(tmp_path):
    result = run_doc_block(
        "set_trial_secrets()",
        """export TMPDIR="$PWD"
trial_python=$(command -v python3)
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
        "${SSM_PREFIX}auth-admin-password")
            [[ $(< "$file") =~ ^[A-Za-z0-9_-]{43}$ && $(< "$file") == "$tracking_password" ]] &&
            [[ $(wc -l < "$file") == 0 ]] ;;
        "${SSM_PREFIX}flask-secret-key") [[ $(< "$file") =~ ^[a-f0-9]{64}$ ]] ;;
        *) return 99 ;;
    esac || return
    printf '%s\\n' "$4" >> puts
}
trap 'test "${#parameter_names[@]}" = 4 && test -n "$tracking_password" && test -z "${db_password+x}"' EXIT
""",
        tmp_path,
    )

    assert result.returncode == 0, result.stderr
    assert not result.stdout
    assert not result.stderr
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
    ("scenario", "status", "returncode", "terminated", "waited"),
    [
        ("missing-id", "Ready", 1, False, False),
        ("different-id", "Ready", 1, False, False),
        ("different-arn", "Ready", 1, False, False),
        ("wrong-region", "Ready", 1, False, False),
        ("wrong-account", "Ready", 1, False, False),
        ("missing-name", "Ready", 1, False, False),
        ("reused-name", "Terminated", 1, False, False),
        ("wrong-tag", "Ready", 1, False, False),
        ("matching", "Ready", 0, True, True),
        ("matching", "Terminating", 0, False, True),
        ("matching", "Terminated", 0, False, False),
    ],
)
def test_quickstart_cleanup_terminates_only_the_recorded_id(
    tmp_path, scenario, status, returncode, terminated, waited
):
    result = run_doc_block(
        "terminate_trial()",
        f"""lab_account_id={ACCOUNT}
lab_region=us-east-1 ENV_NAME=p26-dev-01234567 environment_id=e-fixture123
AWS_REGION=$lab_region AWS_DEFAULT_REGION=$lab_region
environment_arn="arn:aws:elasticbeanstalk:$lab_region:$lab_account_id:environment/mlflow-server/$ENV_NAME"
scenario={scenario}
if [[ $scenario == missing-id ]]; then unset environment_id; fi
if [[ $scenario == wrong-region ]]; then AWS_REGION=us-west-2; fi
aws() {{
    printf '%s\\n' "$1 $2" >> aws-invoked
    [[ "$3 $4" == "--region $lab_region" || "$2" == wait ]] || return 99
    case "$1 $2" in
        'sts get-caller-identity')
            if [[ $scenario == wrong-account ]]; then printf '999999999999\\r\\n'; else printf '%s\\r\\n' {ACCOUNT}; fi ;;
        'elasticbeanstalk describe-environments')
            [[ "$*" == *"--environment-names $ENV_NAME --include-deleted"* ]] || return 99
            local found_id=$environment_id arn=$environment_arn
            if [[ $scenario == missing-name ]]; then return 0; fi
            if [[ $scenario == different-id ]]; then found_id=e-other123; fi
            if [[ $scenario == different-arn ]]; then arn="${{environment_arn}}-other"; fi
            printf '%s\\t%s\\t%s\\r\\n' "$found_id" "$arn" "{status}"
            if [[ $scenario == reused-name ]]; then
                printf '%s\\t%s\\t%s\\n' e-replacement123 "$arn" Ready
            fi ;;
        'elasticbeanstalk list-tags-for-resource')
            [[ "$5 $6" == "--resource-arn $environment_arn" ]] || return 99
            if [[ $scenario == wrong-tag ]]; then printf 'different\\r\\n'; else printf '%s\\r\\n' "$ENV_NAME"; fi ;;
        'elasticbeanstalk terminate-environment')
            [[ "$*" == "elasticbeanstalk terminate-environment --region $lab_region --environment-id $environment_id" ]] &&
                touch terminated ;;
        'elasticbeanstalk wait')
            [[ "$*" == "elasticbeanstalk wait environment-terminated --region $lab_region --environment-ids $environment_id --include-deleted" ]] &&
                touch waited ;;
        *) return 99 ;;
    esac
}}""",
        tmp_path,
    )

    assert result.returncode == returncode, result.stderr
    assert (tmp_path / "terminated").exists() == terminated
    assert (tmp_path / "waited").exists() == waited
    if scenario in {"missing-id", "wrong-region"}:
        assert not (tmp_path / "aws-invoked").exists()
    elif scenario == "wrong-account":
        assert (tmp_path / "aws-invoked").read_text() == "sts get-caller-identity\n"


@pytest.mark.parametrize(
    ("operator_input", "returncode"),
    [("e-create123\n", 0), ("\n", 1), ("None\n", 1)],
)
def test_quickstart_records_only_a_valid_create_id(
    tmp_path, operator_input, returncode
):
    result = run_doc_block(
        "record_trial_environment()",
        f"""lab_account_id={ACCOUNT}
lab_region=us-east-1 ENV_NAME=p26-dev-01234567
environment_id=e-stale123 environment_arn=stale
trap 'printf "%s\\n" "${{environment_id-}}" "${{environment_arn-}}"' EXIT
""",
        tmp_path,
        stdin=operator_input,
    )

    assert result.returncode == returncode, result.stderr
    if returncode == 0:
        assert result.stdout.splitlines() == [
            "e-create123",
            f"arn:aws:elasticbeanstalk:us-east-1:{ACCOUNT}:environment/mlflow-server/p26-dev-01234567",
        ]
    else:
        assert not result.stdout.strip()


@pytest.fixture
def quickstart_preflight(tmp_path):
    server = tmp_path / "mlflow-server"
    server.mkdir()
    (server / "Dockerrun.aws.json").write_text(
        f'{{"Image": {{"Name": "{ACCOUNT}.dkr.ecr.us-east-1.amazonaws.com/mlflow-server:test"}}}}',
        encoding="utf-8",
    )

    python = tmp_path / "python 3.12"
    python.write_text(
        f"""#!/bin/bash
if [[ $2 == *token_hex* ]]; then printf 01234567; else exec "{sys.executable}" "$@"; fi
""",
        encoding="utf-8",
    )
    python.chmod(0o700)

    def run(*, before_call="", team_uri="s3://fixture-team-bucket/artifacts", count=0):
        return run_doc_block(
            "check_target()",
            f"""lab_account_id={ACCOUNT}
rds_sg_id=sg-0123456789abcdef0
uv() {{
    [[ "$*" == 'python find --managed-python --system 3.12' ]] || return 99
    printf '%s\\r\\n' "{python}"
}}
aws() {{
    printf '%s\\n' "$1 $2" >> aws-invoked
    [[ "$3 $4" == "--region us-east-1" ]] || return 99
    case "$1 $2" in
        'sts get-caller-identity') printf '%s\\r\\n' {ACCOUNT} ;;
        'elasticbeanstalk describe-configuration-settings') echo {team_uri} ;;
        'elasticbeanstalk describe-environments')
            [[ "$*" == *"--environment-names $ENV_NAME --include-deleted"* ]] || return 99
            echo {count} ;;
        'elasticbeanstalk check-dns-availability') echo true ;;
        'ecr describe-images') [[ "${{8:-}}" == imageTag=test ]] && touch image-checked ;;
        *) return 99 ;;
    esac
}}""",
            tmp_path,
            before_call=before_call,
        )

    return run


@pytest.mark.parametrize(
    "override",
    [
        "EB_ENV_NAME=mlflow",
        "EB_ENV_NAME=",
        "CNAME_PREFIX=SP-BUY-MLFLOW",
        "CNAME_PREFIX=",
        "SSM_PREFIX=/mlflow/",
        "SSM_PREFIX=/mlflow",
        "SSM_PREFIX=/mlflow-p26-dev-01234567",
        "SSM_PREFIX=/mlflow-p26-dev-01234567//",
        "SSM_PREFIX=",
        "ARTIFACT_BUCKET=",
        "DB_NAME=mlflow",
        "DB_NAME=",
        "AUTH_DB=mlflow_auth",
        "AUTH_DB=",
    ],
)
def test_quickstart_refuses_protected_or_noncanonical_names(
    tmp_path, quickstart_preflight, override
):
    result = quickstart_preflight(before_call=override)

    assert result.returncode == 1
    assert "Choose fresh disposable names" in result.stderr
    assert not (tmp_path / "mlflow-server" / "aws-invoked").exists()


@pytest.mark.parametrize(
    ("team_uri", "count", "expected"),
    [
        ("s3://fixture-team-bucket/artifacts", 0, 0),
        ("s3://mlflow-p26-dev-01234567-123456789012/path/artifacts", 0, 1),
        ("None", 0, 1),
        ("s3://fixture-team-bucket/artifacts", 1, 1),
    ],
)
def test_quickstart_checks_live_team_bucket_and_name_history(
    tmp_path, quickstart_preflight, team_uri, count, expected
):
    result = quickstart_preflight(team_uri=team_uri, count=count)

    assert result.returncode == expected, result.stderr
    assert (tmp_path / "mlflow-server" / "image-checked").exists() == (expected == 0)
    if expected == 0:
        assert "/mlflow-p26-dev-01234567/" in result.stdout
