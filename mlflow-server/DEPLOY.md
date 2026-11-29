# Deploying the MLflow server

This runbook covers [PBI #26](https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/issues/26) using the ECR deployment bundle from [PR #147](https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/pull/147).

How to set up the MLflow server's AWS services, build its image and deploy it. `README.md` lists the files and settings.

## Architecture

```mermaid
flowchart LR
  L[Laptop: log-test-run or training] -- HTTP :80 --> N[nginx on Elastic Beanstalk]
  N -- :5000 --> M[MLflow container]
  M --> D[(RDS MySQL: mlflow and mlflow_auth)]
  M --> A[(Private S3 artifact bucket)]
  EB[Elastic Beanstalk environment] --> EC2[Single EC2 t3.small]
  EC2 --> N
  EB -. uses .-> R[LabRole]
  EC2 -. uses .-> P[LabInstanceProfile]
  EC2 -- pulls image --> E[ECR: mlflow-server]
  EC2 -- reads SecureString parameters --> S[Parameter Store]
```

## Set up RDS and S3, once

1. MLflow's database setup creates triggers, which RDS refuses while binary logging is on. Attach a parameter group, `fraud-mysql84`, with `log_bin_trust_function_creators` and `require_secure_transport` both set to `1`. The second makes RDS refuse unencrypted connections. Attach the group when you create the instance, as the RDS steps in `docs/runbook.md` (added by #10) do, and no reboot is needed. Reboot the instance only when you attach the group to one that already exists.
2. As the instance's admin user, run `CREATE DATABASE mlflow; CREATE DATABASE mlflow_auth;`, create a `mlflow` user, and grant it `ALL` on both.
3. Let the instance's security group accept port 3306 from the Beanstalk instance's security group.
4. Create an S3 bucket in `us-east-1` with public access blocked. `LabInstanceProfile` gives the server access.

Laptops check the RDS certificate against `src/mlops_fraud_prediction_ca1/rds-global-bundle.pem`, AWS's public certificate bundle for RDS. It was committed to the repository on 18 Nov 2026, from https://truststore.pki.rds.amazonaws.com/global/global-bundle.pem, the same address the `Dockerfile` uses. To check it, compare its SHA-256 with the checksum in the `Dockerfile`'s `ADD` line.

## Build and push the image

You need Docker, and the sandbox credentials in `~/.aws/credentials`, pasted fresh each session. Tags in the `mlflow-server` ECR repository can't be overwritten, so each new image gets the next tag: `<MLflow version>-r<n>`. Then put that tag in `Dockerrun.aws.json`. From this folder:

```bash
(
  if result=$(aws ecr describe-repositories --region us-east-1 --repository-names mlflow-server 2>&1); then
    exit 0
  fi
  case "$result" in
    *'(RepositoryNotFoundException)'*)
      aws ecr create-repository --region us-east-1 --repository-name mlflow-server \
        --image-tag-mutability IMMUTABLE --image-scanning-configuration scanOnPush=true ;;
    *) printf '%s\n' "$result" >&2; exit 1 ;;
  esac
)
```

Continue with the image build only after the repository check succeeds.

```
aws ecr get-login-password --region us-east-1 | docker login --username AWS --password-stdin <account>.dkr.ecr.us-east-1.amazonaws.com
docker buildx build --platform linux/amd64 --load -t <account>.dkr.ecr.us-east-1.amazonaws.com/mlflow-server:<tag> .
docker push <account>.dkr.ecr.us-east-1.amazonaws.com/mlflow-server:<tag>
```

`--platform linux/amd64` matches the t3 instance, even when the laptop has an ARM processor. After changing `requirements.in`, relock with `uv pip compile requirements.in --python-version 3.12 --python-platform x86_64-manylinux_2_28 --generate-hashes --no-header -o requirements.txt`.

## Deploy

Use Bash, AWS CLI, curl and EB CLI 3.27.5
(`uv tool install --python 3.12 awsebcli==3.27.5`).
Refresh the Learner Lab credentials in `~/.aws/credentials` and use the same sandbox
account and region as the published image. The script requires #147's
`Dockerrun.aws.json` and `start.sh` in this checkout.

For a new environment, create four `SecureString` parameters in the deployment
account and region. The [Quickstart](#quickstart-disposable-environment) shows
file-based entry. The script passes only the parameter ARNs to Beanstalk.

Use the [disposable Quickstart](#quickstart-disposable-environment) for a new
environment. For a team redeploy, select the published tag in
`Dockerrun.aws.json` and use the existing CNAME from `mlflow-server/`.

```bash
MLFLOW_TEAM_REDEPLOY=1 EB_ENV_NAME=mlflow SSM_PREFIX=/mlflow/ ./deploy.sh sp-buy-mlflow
```

| Setting | Value |
| --- | --- |
| Application and environment | `mlflow-server` and explicit `EB_ENV_NAME` |
| Parameter Store path | Explicit `SSM_PREFIX`. Use `/mlflow-<env>/` for disposable deployments. |
| Disposable instance group | Dedicated `DB_CLIENT_SG` attached in its VPC and available default-for-AZ subnets in zones offering `t3.small` |
| Region | `us-east-1` (override with `AWS_DEFAULT_REGION` to match the resources and image) |
| Platform and capacity | Docker, single instance, `t3.small` (2 GB) |
| Service role and instance profile | Existing sandbox `LabRole` and `LabInstanceProfile` |
| Container and proxy ports | 5000 and 80 |
| Upload limit | 200 MB, set in `.platform/nginx/conf.d/upload_size.conf` |

On creation, the script supplies all seven [MLflow settings](README.md#settings)
through an EB saved configuration. It gives `eb create --cfg` the logical
template name and removes the local saved configuration on exit. Beanstalk
pulls the image from ECR and resolves the four parameter references for the
container. On creation, the script resolves the DB client's security group
in the deployment region and sets `VPCId`, `Subnets`, and
`AssociatePublicIpAddress` in the
[Beanstalk VPC namespace](https://docs.aws.amazon.com/elasticbeanstalk/latest/dg/command-options-general.html#command-options-general-ec2vpc).
It keeps only the subnets in zones that offer `t3.small`, since Beanstalk
rejects the whole list if one zone lacks it. The sandbox session needs
`ec2:DescribeSecurityGroups`, `ec2:DescribeSubnets` and
`ec2:DescribeInstanceTypeOfferings`. Launch stops if the VPC or its available
default-for-AZ subnets in those zones cannot be resolved.

For a disposable redeploy, reuse the same target variables and omit `--create-only`. Before running
`eb deploy`, the script checks the CNAME and uses the AWS CLI to verify the
seven settings in the deployed Beanstalk configuration. Both creation and
redeploy require an artifact destination of `s3://<bucket>/artifacts` or
`s3://<bucket>/<prefix>/artifacts`. The script checks the bucket name against
the [S3 general purpose naming rules](https://docs.aws.amazon.com/AmazonS3/latest/userguide/bucketnamingrules.html)
locally on both paths. The optional key prefix can have multiple levels. Use
the literal S3 key prefix without control characters, line breaks, or raw
`?` or `#`. MLflow interprets those delimiters as the start of a URI query or
fragment and would write under a different key. On redeploy, the artifact
destination must appear exactly once in the deployed application environment
namespace. The allowed host and origin must match the CNAME, and the secret
settings must refer to the four parameter names under the selected
`SSM_PREFIX` in the current account and region. If the read fails or a setting is missing or invalid, the
script stops and prints only setting names for configuration mismatches. It
preserves existing properties on redeploy. Set `MLFLOW_ARTIFACTS_DESTINATION`
on the command line for creation.

Check that the printed `eb status` reports `Health: Green` and that the final
`/health` request returns OK. Follow [Check from each laptop](README.md#check-from-each-laptop)
to verify authenticated logging and persistence. The local URI check does not
test whether the bucket exists or whether the service can write to it.

### Disposable environment

#### Quickstart: disposable environment

Use the team's Learner Lab in `us-east-1` and the published image in
`Dockerrun.aws.json`. The team environment is never terminated or recreated.
Confirm the lab owner authorizes temporary DB ingress and teardown of your
disposable environment. Allow 18 minutes for create and at least 15 for cleanup.

**0. Choose the target.** Use Bash, AWS CLI v2, EB CLI 3.27.5, Python 3.12,
`uv`, curl and either the Oracle MySQL client or Docker running Linux
containers. On Windows use Git Bash or WSL
([PowerShell AWS commands](#windows-powershell-equivalents)). In Git Bash use
the native Windows CLI tools. In WSL install the Linux CLI tools in the
distribution and enable Docker Desktop integration there if using Docker.

Run `uv python install 3.12` to install a managed interpreter. The preflight
selects and runs that executable directly, which bypasses the Windows Store
`python3` alias. Install the pinned EB CLI with
`uv tool install --python 3.12 awsebcli==3.27.5` if needed. Check that
`aws --version`, `eb --version`, and `mysql --version` or `docker info`
work in the same Bash session. In native Git Bash use a private `TMPDIR`
whose Windows ACL restricts access to your account for the step 3 files.

Ask the lab custodian for the current `fraud-db` `db.env` locator
through the team's private credential channel. Get the approved account and
attached RDS security group ID at the same time. Keep `db.env` outside Git.

From the checkout root in a fresh lab session, set `lab_account_id` and
`rds_sg_id` to those IDs and replace `dev` with your operator label (one to seven lowercase letters or digits).
Continue only if `check_target` succeeds. Keep the generated names unchanged
throughout the attempt. This excludes the team environment, CNAME, SSM path
and databases. Preflight also checks the team's deployed artifact bucket and
rejects names already known to Beanstalk. Record the account, region, names
and each successful creation in a private inventory. On any failure go to
[Disposable cleanup](#disposable-cleanup).

```bash
cd mlflow-server
set +x
umask 077
export AWS_DEFAULT_REGION=us-east-1 AWS_REGION=us-east-1 AWS_PAGER=
if [[ ${OSTYPE:-} == msys* ]]; then export MSYS2_ARG_CONV_EXCL='*'; fi
lab_region=$AWS_DEFAULT_REGION
rds_instance_id=fraud-db
operator=dev
unset trial_python
if trial_python=$(uv python find --managed-python --system 3.12); then
  trial_python=${trial_python%$'\r'}
  if [[ ${OSTYPE:-} == msys* ]]; then trial_python=$(cygpath -u "$trial_python"); fi
fi
if [[ -n ${trial_python:-} ]] &&
   "$trial_python" -c 'import json, secrets, sys; sys.exit(sys.version_info[:2] != (3, 12))'; then
  suffix=$("$trial_python" -c 'import secrets, sys; sys.stdout.write(secrets.token_hex(4))')
else
  printf 'Install Python 3.12 with uv and rerun step 0.\n' >&2
  suffix=
fi
ENV_NAME="p26-${operator}-${suffix}"
CNAME_PREFIX="${ENV_NAME}-${lab_account_id:-}"
ARTIFACT_BUCKET="mlflow-${CNAME_PREFIX}"
SSM_PREFIX="/mlflow-${ENV_NAME}/"
DB_NAME="m${ENV_NAME//-/}"
AUTH_DB="${DB_NAME}auth"
DB_USER="$DB_NAME"
export EB_ENV_NAME="$ENV_NAME" SSM_PREFIX
unset MLFLOW_TEAM_REDEPLOY environment_id environment_arn
parameter_names=()

check_disposable_names() {
  # Require the exact generated values, including the SSM slashes used on writes.
  [[ ${operator:-} =~ ^[a-z0-9]{1,7}$ && ${suffix:-} =~ ^[a-f0-9]{8}$ &&
     ${lab_account_id:-} =~ ^[0-9]{12}$ &&
     ${ENV_NAME:-} == "p26-${operator}-${suffix}" &&
     ${EB_ENV_NAME:-} == "$ENV_NAME" &&
     ${CNAME_PREFIX:-} == "$ENV_NAME-$lab_account_id" &&
     ${SSM_PREFIX:-} == "/mlflow-$ENV_NAME/" &&
     ${ARTIFACT_BUCKET:-} == "mlflow-$CNAME_PREFIX" &&
     ${DB_NAME:-} == "m${ENV_NAME//-/}" &&
     ${AUTH_DB:-} == "${DB_NAME}auth" &&
     ${DB_USER:-} == "$DB_NAME" ]]
}

check_target() {
  local account team_uri team_bucket existing cname_free image registry tag
  if ! check_disposable_names; then
    printf 'Choose fresh disposable names using step 0.\n' >&2
    return 1
  fi
  [[ $lab_region == us-east-1 && $rds_sg_id =~ ^sg-[0-9a-f]+$ ]] || return 1
  account=$(aws sts get-caller-identity --region "$lab_region" --query Account --output text) || return
  [[ ${account%$'\r'} == "$lab_account_id" ]] || return 1
  team_uri=$(aws elasticbeanstalk describe-configuration-settings \
    --region "$lab_region" --application-name mlflow-server --environment-name mlflow \
    --query "ConfigurationSettings[?DeploymentStatus=='deployed'].OptionSettings[] | [?Namespace=='aws:elasticbeanstalk:application:environment' && OptionName=='MLFLOW_ARTIFACTS_DESTINATION'] | length(@) == \`1\` && [0].Value" \
    --output text) || return
  [[ $team_uri == s3://*/* ]] || return 1
  team_bucket=${team_uri#s3://}
  team_bucket=${team_bucket%%/*}
  [[ $team_bucket =~ ^[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]$ ]] || return 1
  if [[ $ARTIFACT_BUCKET == "$team_bucket" ]]; then
    printf 'The artifact bucket is used by the team environment.\n' >&2
    return 1
  fi
  existing=$(aws elasticbeanstalk describe-environments --region "$lab_region" --application-name mlflow-server \
    --environment-names "$ENV_NAME" --include-deleted --query 'length(Environments)' --output text) || return
  cname_free=$(aws elasticbeanstalk check-dns-availability --region "$lab_region" --cname-prefix "$CNAME_PREFIX" \
    --query Available --output json) || return
  [[ ${existing%$'\r'} == 0 && ${cname_free%$'\r'} == true ]] || return 1
  image=$("$trial_python" -c 'import json, sys; sys.stdout.write(json.load(open("Dockerrun.aws.json"))["Image"]["Name"])') || return
  registry="$lab_account_id.dkr.ecr.$lab_region.amazonaws.com/mlflow-server:"
  [[ $image == "$registry"* ]] || return 1
  tag=${image#"$registry"}
  aws ecr describe-images --region "$lab_region" --repository-name mlflow-server --image-ids "imageTag=$tag" >/dev/null
}
check_target && printf '%s\n' "$ENV_NAME" "$CNAME_PREFIX" "$ARTIFACT_BUCKET" "$SSM_PREFIX" "$DB_NAME" "$AUTH_DB" "$DB_USER"
```

**1. Open temporary /32 access and create the SQL objects.** Follow
[Scoped lab database access](#scoped-lab-database-access) through creation of
`operator_rule_id`. Set `rds_admin_user` from `DB_USER` in the custodian's file
and use its existing `DB_PASSWORD` at the hidden prompt. Keep the existing
RDS credentials as issued. Download the CA bundle from `mlflow-server/`.

```bash
(cd .. && curl -fsSLo global-bundle.pem https://truststore.pki.rds.amazonaws.com/global/global-bundle.pem) &&
rds_ca_bundle="$(cd .. && pwd -P)/global-bundle.pem"
```

With Oracle MySQL installed, define this helper.

```bash
mysql_admin() {
  local ca_source="$rds_ca_bundle"
  if [[ ${OSTYPE:-} == msys* ]]; then ca_source=$(cygpath -m "$ca_source") || return; fi
  mysql --host="$rds_endpoint" --port=3306 --user="$rds_admin_user" \
    --ssl-ca="$ca_source" --ssl-mode=VERIFY_IDENTITY --password "$@"
}
```

With Docker, define this helper instead. It mounts the CA read-only and
passes the existing admin password over stdin to a private MySQL options
file on a temporary in-container filesystem. This leaves stdout available
for the SQL result that the next block captures. In Git Bash, the step 0
path conversion setting keeps the in-container paths intact. If your WSL
Docker backend only supports Windows-drive bind mounts, run from a checkout
on a mounted Windows drive or set `rds_ca_bundle` to the absolute path of
the downloaded bundle there.

```bash
mysql_admin() (
  set +x
  local admin_password ca_source="$rds_ca_bundle"
  if [[ ${OSTYPE:-} == msys* ]]; then ca_source=$(cygpath -m "$ca_source") || return; fi
  IFS= read -r -s -p 'Existing RDS admin password: ' admin_password </dev/tty || return
  printf '\n' >&2
  admin_password=${admin_password//\\/\\\\}
  admin_password=${admin_password//\"/\\\"}
  printf '[client]\npassword="%s"\n' "$admin_password" |
    docker run --rm -i --mount "type=bind,source=$ca_source,target=/rds-ca.pem,readonly" \
      --tmpfs /run/mysql-client --entrypoint sh mysql:8.4 -c '
        umask 077
        cat > /run/mysql-client/client.cnf &&
          exec mysql --defaults-file=/run/mysql-client/client.cnf "$@"
      ' sh --host="$rds_endpoint" --port=3306 --user="$rds_admin_user" \
      --ssl-ca=/rds-ca.pem --ssl-mode=VERIFY_IDENTITY "$@"
)
```

Both queries must return zero rows before setup.

```bash
mysql_admin -e "SELECT SCHEMA_NAME FROM INFORMATION_SCHEMA.SCHEMATA
  WHERE SCHEMA_NAME IN ('$DB_NAME', '$AUTH_DB');
  SELECT User, Host FROM mysql.user WHERE User = '$DB_USER';"
```

MySQL returns `generated password` once. This block copies it to
`db_password` for step 3 without printing it. Keep tracing and terminal
recording off.

```bash
create_trial_db() {
  local generated
  generated=$(mysql_admin --batch --raw --skip-column-names -e "
    CREATE DATABASE $DB_NAME;
    CREATE DATABASE $AUTH_DB;
    CREATE USER '$DB_USER'@'%' IDENTIFIED BY RANDOM PASSWORD REQUIRE SSL;
    GRANT ALL ON $DB_NAME.* TO '$DB_USER'@'%';
    GRANT ALL ON $AUTH_DB.* TO '$DB_USER'@'%';
  ") || return
  IFS=$'\t' read -r _ _ db_password _ <<< "${generated%$'\r'}"
  [[ -n $db_password ]]
}
create_trial_db
```

If SQL stopped partway, repeat the two read-only queries and record the new
objects before cleanup. After SQL setup, [remove and verify your /32 rule](#remove-the-temporary-operator-rule).
You will open a fresh exact /32 for final SQL cleanup if needed.

**2. Give Beanstalk DB access before first boot.** In the default VPC,
create a dedicated group with no inbound rules and allow it into RDS on TCP
3306. Record both IDs as they print. The AWS CLI waiter has a finite
retry budget. If it fails, stop and use the recorded group ID for cleanup.
[Security group waiter](https://docs.aws.amazon.com/cli/latest/reference/ec2/wait/security-group-exists.html)

```bash
create_db_client_group() {
  local default_vpc rds_vpc
  default_vpc=$(aws ec2 describe-vpcs --region "$lab_region" --filters Name=is-default,Values=true \
    --query 'Vpcs[0].VpcId' --output text) || return
  rds_vpc=$(aws rds describe-db-instances --region "$lab_region" --db-instance-identifier "$rds_instance_id" \
    --query 'DBInstances[0].DBSubnetGroup.VpcId' --output text) || return
  default_vpc=${default_vpc%$'\r'}
  [[ $default_vpc =~ ^vpc-([0-9a-f]{8}|[0-9a-f]{17})$ && $default_vpc == "${rds_vpc%$'\r'}" ]] || return 1
  DB_CLIENT_SG=$(aws ec2 create-security-group --region "$lab_region" --vpc-id "$default_vpc" \
    --group-name "mlflow-${ENV_NAME}-db-client" --description "MLflow ${ENV_NAME} database client" \
    --query GroupId --output text) || return
  DB_CLIENT_SG=${DB_CLIENT_SG%$'\r'}
  [[ $DB_CLIENT_SG =~ ^sg-([0-9a-f]{8}|[0-9a-f]{17})$ ]] || return 1
  export DB_CLIENT_SG
  printf 'DB client group: %s\n' "$DB_CLIENT_SG"
  aws ec2 wait security-group-exists --region "$lab_region" \
    --filters "Name=group-id,Values=$DB_CLIENT_SG" "Name=vpc-id,Values=$default_vpc" || return
  eb_rule_id=$(aws ec2 authorize-security-group-ingress --region "$lab_region" --group-id "$rds_sg_id" \
    --ip-permissions "IpProtocol=tcp,FromPort=3306,ToPort=3306,UserIdGroupPairs=[{GroupId=$DB_CLIENT_SG,Description=$ENV_NAME}]" \
    --query 'SecurityGroupRules[0].SecurityGroupRuleId' --output text) || return
  eb_rule_id=${eb_rule_id%$'\r'}
  [[ $eb_rule_id =~ ^sgr-[0-9a-f]+$ ]] && printf 'RDS rule: %s\n' "$eb_rule_id"
}
create_db_client_group
```

**3. Write four SecureStrings.** The block percent-encodes the generated
disposable DB password over stdin and generates the disposable tracking admin
password and Flask secret. Keep the tracking password in this shell until the
step 6 check. For a resumed session, retrieve it from the verified disposable
SSM path inside a shell assignment as shown in step 6.

```bash
put_secret() {
  local name="$SSM_PREFIX$1" secret_file cli_file
  secret_file=$(mktemp) || return
  cli_file=$secret_file
  if [[ ${OSTYPE:-} == msys* ]]; then
    cli_file=$(cygpath -m "$secret_file") || { rm -f -- "$secret_file"; return 1; }
  fi
  (trap 'rm -f -- "$secret_file"' EXIT
   cat > "$secret_file" && [[ -s $secret_file ]] &&
     aws ssm put-parameter --name "$name" --type SecureString \
       --value "file://$cli_file" --no-overwrite) || return
  parameter_names+=("$name")
}
set_trial_secrets() {
  local encoded base flask_secret
  unset tracking_password
  encoded=$(printf '%s' "$db_password" | "$trial_python" -c 'import sys; from urllib.parse import quote; sys.stdout.write(quote(sys.stdin.read(), safe=""))') || return
  [[ -n $encoded ]] || return 1
  base="mysql+pymysql://${DB_USER}:${encoded}@${rds_endpoint}:3306"
  put_secret backend-store-uri < <(printf '%s' "$base/$DB_NAME?ssl_ca=/etc/ssl/rds-global-bundle.pem") &&
  put_secret auth-database-uri < <(printf '%s' "$base/$AUTH_DB?ssl_ca=/etc/ssl/rds-global-bundle.pem") || return
  tracking_password=$("$trial_python" -c 'import secrets, sys; sys.stdout.write(secrets.token_urlsafe(32))') || return
  [[ $tracking_password =~ ^[A-Za-z0-9_-]{43}$ ]] || return 1
  put_secret auth-admin-password < <(printf '%s' "$tracking_password") || return
  flask_secret=$("$trial_python" -c 'import secrets, sys; sys.stdout.write(secrets.token_hex(32))') || return
  [[ $flask_secret =~ ^[0-9a-f]{64}$ ]] || return 1
  put_secret flask-secret-key < <(printf '%s' "$flask_secret")
}
set_trial_secrets && unset db_password
```

For scripts, use `put_secret auth-admin-password < "$secret_file"` for each
suffix with its own `0600` file outside Git, with no trailing newline. Delete
the input files after use. Record each successful parameter name. A duplicate
requires a fresh attempt after cleaning up the confirmed writes.

**4. Create your unversioned bucket.** In `us-east-1` the create command omits
`LocationConstraint`. A successful HEAD or any error other than 404 means
choose a different name or resolve the error before creating anything.

```bash
create_trial_bucket() {
  local result
  if result=$(aws s3api head-bucket --bucket "$ARTIFACT_BUCKET" 2>&1); then
    printf 'Bucket already exists.\n' >&2
    return 1
  fi
  if [[ $result != *'(404)'* ]]; then printf '%s\n' "$result" >&2; return 1; fi
  aws s3api create-bucket --bucket "$ARTIFACT_BUCKET" || return
  bucket_created=$ARTIFACT_BUCKET
  aws s3api put-public-access-block --bucket "$bucket_created" \
    --expected-bucket-owner "$lab_account_id" \
    --public-access-block-configuration BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true
}
create_trial_bucket
```

**5. Deploy.** Confirm `LabInstanceProfile` can read the ECR image and
SecureStrings and write to the new bucket. The script runs
`eb init mlflow-server --platform docker --region us-east-1` when needed.
The platform skips SSH and CodeCommit prompts. The script attaches the DB
group and sets its VPC and the available default-for-AZ subnets in zones
offering `t3.small` at creation.
It waits up to 18 minutes, then retries `/health` for about 5 minutes while
MLflow finishes its first start, and exits non-zero if it never answers OK.
`--create-only` refuses reuse.

```bash
MLFLOW_ARTIFACTS_DESTINATION="s3://$ARTIFACT_BUCKET/artifacts" \
  ./deploy.sh "$CNAME_PREFIX" --create-only
```

Record the saved config name and the `Environment ID` from the create response
in your private inventory, even if the wait or health check fails. Use the
`Environment ID` under `Environment details for: <your ENV_NAME>` before
`Printing Status:`. Confirm the application is `mlflow-server` and the region
is `us-east-1` in that response. Enter the ID after the command returns.

```bash
record_trial_environment() {
  local create_id
  unset environment_id environment_arn
  IFS= read -r -p 'Environment ID from eb create: ' create_id || return
  [[ $create_id =~ ^e-[a-z0-9]+$ ]] || return 1
  environment_id=$create_id
  environment_arn="arn:aws:elasticbeanstalk:$lab_region:$lab_account_id:environment/mlflow-server/$ENV_NAME"
}
record_trial_environment
```

If the create response did not print the ID, stop teardown and ask the lab
owner to reconcile the create using provider events before removing its
dependencies. An ID found by name alone is insufficient.

**6. Check health.** Look for `Health: Green` in the deployment output and
confirm that the deployed configuration lists your group, VPC, and subnets
and that the URL returns OK.

```bash
aws elasticbeanstalk describe-configuration-settings --application-name mlflow-server \
  --environment-name "$ENV_NAME" \
  --query "ConfigurationSettings[?DeploymentStatus=='deployed'].OptionSettings[] | [?(Namespace=='aws:autoscaling:launchconfiguration' && OptionName=='SecurityGroups') || (Namespace=='aws:ec2:vpc' && (OptionName=='VPCId' || OptionName=='Subnets'))].[OptionName, Value]" \
  --output text
export MLFLOW_TRACKING_URI="http://$CNAME_PREFIX.$lab_region.elasticbeanstalk.com"
curl -fsS "$MLFLOW_TRACKING_URI/health"
```

For an authenticated check per the team's HTTP access rules, use the
step 3 tracking admin password. Record the synthetic test run ID and time.

```bash
run_trial_check() (
  set +x
  if [[ -z ${tracking_password:-} ]]; then
    check_disposable_names || return
    [[ $lab_region == us-east-1 ]] || return 1
    local account
    account=$(aws sts get-caller-identity --region "$lab_region" --query Account --output text) || return
    [[ ${account%$'\r'} == "$lab_account_id" ]] || return 1
    tracking_password=$(aws ssm get-parameter --region "$lab_region" \
      --name "${SSM_PREFIX}auth-admin-password" --with-decryption \
      --query Parameter.Value --output text) || return
    tracking_password=${tracking_password%$'\r'}
  fi
  [[ $tracking_password =~ ^[A-Za-z0-9_-]{43}$ ]] || return 1
  export MLFLOW_EXPERIMENT_NAME="$ENV_NAME" MLFLOW_TRACKING_USERNAME=admin
  export MLFLOW_TRACKING_PASSWORD="$tracking_password"
  cd .. && uv run log-test-run
)
run_trial_check && unset tracking_password MLFLOW_TRACKING_URI
```

Proceed to [Disposable cleanup](#disposable-cleanup) on success or failure.

#### Disposable cleanup

Use the same lab credentials and the exact names and IDs in your private
inventory. Reconcile any creation with a missing response with the lab owner
before deleting that resource. For cleanup, verify
that `aws sts get-caller-identity --query Account --output text` still prints
`lab_account_id` and that both region variables are still `us-east-1`.

1. If creation was attempted, use the ID and ARN recorded in step 5. The
   following command verifies the account and region, then checks that the name
   resolves to a single record with the recorded ID and ARN. It verifies the
   attempt tag before terminating by ID and waiting. If it fails,
   leave the app's dependencies intact while you reconcile the environment.
   Remove any open operator /32 even if this check fails. If the lab owner
   confirms the create never reached AWS, skip the termination.

   ```bash
   terminate_trial() {
     local account details found_id arn status tag
     [[ ${environment_id:-} =~ ^e-[a-z0-9]+$ && ${ENV_NAME:-} =~ ^p26-[a-z0-9]{1,7}-[a-f0-9]{8}$ &&
        ${lab_account_id:-} =~ ^[0-9]{12}$ && ${lab_region:-} == us-east-1 &&
        ${AWS_DEFAULT_REGION:-} == "$lab_region" && ${AWS_REGION:-} == "$lab_region" &&
        ${environment_arn:-} == "arn:aws:elasticbeanstalk:$lab_region:$lab_account_id:environment/mlflow-server/$ENV_NAME" ]] || return 1
     account=$(aws sts get-caller-identity --region "$lab_region" --query Account --output text) || return
     [[ ${account%$'\r'} == "$lab_account_id" ]] || return 1
     details=$(aws elasticbeanstalk describe-environments --region "$lab_region" \
       --application-name mlflow-server --environment-names "$ENV_NAME" --include-deleted \
       --query 'Environments[].[EnvironmentId,EnvironmentArn,Status]' --output text) || return
     [[ -n $details && $details != *$'\n'* ]] || return 1
     IFS=$'\t' read -r found_id arn status <<< "${details%$'\r'}"
     [[ $found_id == "$environment_id" && $arn == "$environment_arn" ]] || return 1
     case "$status" in
       Terminated) return 0 ;;
       Terminating|Launching|Updating|Ready|Aborting|LinkingFrom|LinkingTo) ;;
       *) return 1 ;;
     esac
     tag=$(aws elasticbeanstalk list-tags-for-resource --region "$lab_region" --resource-arn "$arn" \
       --query "ResourceTags[?Key=='P26Attempt'].Value | [0]" --output text) || return
     [[ ${tag%$'\r'} == "$ENV_NAME" ]] || return 1
     if [[ $status != Terminating ]]; then
       aws elasticbeanstalk terminate-environment --region "$lab_region" --environment-id "$environment_id" || return
     fi
     aws elasticbeanstalk wait environment-terminated --region "$lab_region" --environment-ids "$environment_id" --include-deleted
   }
   terminate_trial
   ```

   Remove the recorded per-attempt saved config with
   `eb config delete "$template_name" --region "$lab_region"` after setting
   `template_name` to the name printed by the script. If you recorded an
   application version created by this attempt, and confirmed no other
   environment uses it, delete that version with
   `aws elasticbeanstalk delete-application-version --application-name mlflow-server --version-label "$version_label"`.
   Add `--delete-source-bundle` only if you verified the bundle belongs
   exclusively to that version.
2. If you recorded SQL objects, reopen and record an exact /32 using
   [Scoped lab database access](#scoped-lab-database-access), or reuse this
   attempt's /32 if it is still present. Run only the statements for objects
   confirmed to belong to this attempt. Repeat the step 1 SQL queries to verify
   removal. Always [revoke and verify the operator rule](#remove-the-temporary-operator-rule)
   after SQL, including on error.

   ```bash
   mysql_admin -e "DROP DATABASE IF EXISTS $DB_NAME;
     DROP DATABASE IF EXISTS $AUTH_DB;
     DROP USER IF EXISTS '$DB_USER'@'%';"
   ```

3. Delete only the confirmed parameter names and confirm they appear in the
   `DeletedParameters` response. Reconcile any `InvalidParameters` against
   the inventory. In a new shell rebuild the array from that inventory.

   ```bash
   if (( ${#parameter_names[@]} )); then
     aws ssm delete-parameters --names "${parameter_names[@]}"
   fi
   ```

4. Empty only the recorded bucket's `artifacts/` prefix, then remove the
   bucket. Verify `aws s3api head-bucket --bucket "$bucket_created"` returns
   404. A 403 or other failure requires investigation. If deletion fails, check for objects
   outside the prefix or unexpected versioning.

   ```bash
   if [[ ${bucket_created:-} == "$ARTIFACT_BUCKET" ]]; then
     aws s3api head-bucket --bucket "$bucket_created" --expected-bucket-owner "$lab_account_id" &&
       aws s3 rm "s3://$bucket_created/artifacts/" --recursive &&
       aws s3api delete-bucket --bucket "$bucket_created" --expected-bucket-owner "$lab_account_id"
   fi
   ```

5. Revoke the EB ingress by the exact recorded rule ID. Check that the count
   is zero before deleting the dedicated group. If a request was interrupted,
   recover the rule only if its group, source group, protocol, port and attempt
   description match the record. Escalate unexpected dependencies to the
   lab owner with the outstanding IDs.

   ```bash
   if [[ ${eb_rule_id:-} =~ ^sgr-[0-9a-f]+$ ]]; then
     aws ec2 revoke-security-group-ingress --group-id "$rds_sg_id" --security-group-rule-ids "$eb_rule_id"
     aws ec2 describe-security-group-rules \
       --filters "Name=group-id,Values=$rds_sg_id" "Name=security-group-rule-id,Values=$eb_rule_id" \
       --query 'length(SecurityGroupRules)' --output json
   fi
   ```

   ```bash
   aws ec2 delete-security-group --group-id "$DB_CLIENT_SG"
   aws ec2 describe-security-groups --filters "Name=group-id,Values=$DB_CLIENT_SG" \
     --query 'length(SecurityGroups)' --output json
   ```

   Run the second block only for the dedicated group recorded in step 2, after
   verifying there is no ingress rule from it on the RDS group.
   Leave the shared RDS instance, Beanstalk application, ECR repository and
   image, sandbox roles and MLflow model registry in place. Clear the
   disposable client settings and any local temporary credential files.
   Run `unset db_password tracking_password` if the attempt ended early.

#### Scoped lab database access

Use these Bash commands for a temporary operator /32 to the team's RDS,
after the lab owner has authorized direct access. Step 0 sets
`lab_account_id`, `lab_region`, `rds_instance_id`, `rds_sg_id` and `operator`.
Get the admin username and password from the custodian's `db.env` as described
in step 0. Keep the IDs, addresses and credentials in the private workspace.

```bash
aws sts get-caller-identity --region "$lab_region" --query Account --output text
aws rds describe-db-instances --region "$lab_region" \
  --db-instance-identifier "$rds_instance_id" \
  --query 'DBInstances[0].{Arn:DBInstanceArn,Endpoint:Endpoint,Groups:VpcSecurityGroups}'
```

Confirm the caller account and RDS ARN against `lab_account_id` and the
approved region and instance. Confirm the endpoint uses port 3306 and the
approved `rds_sg_id` is an active security group attached to that instance.
Stop if any target differs. Set the endpoint for MySQL:

```bash
rds_endpoint=$(aws rds describe-db-instances --region "$lab_region" \
  --db-instance-identifier "$rds_instance_id" --query 'DBInstances[0].Endpoint.Address' --output text) &&
rds_endpoint=${rds_endpoint%$'\r'}
```

From the same approved network that MySQL will use, get your current public
IPv4 from `https://checkip.amazonaws.com`. Confirm it is the public egress
address for that machine's database connection before using it. If the egress
changes or this route cannot reach the database, check with the lab owner.

```bash
operator_ipv4=$(curl -4fsS https://checkip.amazonaws.com) &&
operator_cidr=$("$trial_python" -c '
from ipaddress import IPv4Address
from sys import argv, stdout

address = IPv4Address(argv[1])
if not address.is_global or address.is_multicast:
    raise SystemExit("Expected a public IPv4 address")
stdout.write(f"{address}/32")
' "$operator_ipv4") &&
printf '%s\n' "$operator_cidr"
```

Continue only if this succeeds. Before adding ingress, privately record the
target group's current rule IDs and their details for recovery if the request
is interrupted.

```bash
aws ec2 describe-security-group-rules --region "$lab_region" \
  --filters "Name=group-id,Values=$rds_sg_id" --output json
```

Add one inbound TCP 3306 rule for your IPv4/32. Use a fresh description that
contains the operator and UTC date. Capture the **new** rule ID from the create
response and record it immediately with the region, group, CIDR and description
in your private cleanup notes.

```bash
rule_description="p26-${operator}-$(date -u +%Y%m%dT%H%M%SZ)"
operator_rule_id=
if operator_rule_id=$(aws ec2 authorize-security-group-ingress \
  --region "$lab_region" --group-id "$rds_sg_id" \
  --ip-permissions "IpProtocol=tcp,FromPort=3306,ToPort=3306,IpRanges=[{CidrIp=$operator_cidr,Description=$rule_description}]" \
  --query 'SecurityGroupRules[0].SecurityGroupRuleId' --output text) &&
  [[ ${operator_rule_id%$'\r'} =~ ^sgr-[0-9a-f]+$ ]]; then
  operator_rule_id=${operator_rule_id%$'\r'}
  printf 'New operator rule: %s\n' "$operator_rule_id"
else
  unset operator_rule_id
  printf 'Ingress creation unconfirmed. Reconcile before continuing.\n' >&2
fi
```

A duplicate rule error leaves the existing rule under its original ownership.
If the create response is lost or has no ID, list the group's rules again.
Recover an ID only when it was absent from your preflight listing and uniquely
matches this attempt's description, inbound TCP 3306 and exact IPv4/32. If
ownership is unclear, stop and ask the lab owner to reconcile it before any
revoke or retry.

Enter the existing admin password at the hidden prompt in step 1.
[MySQL certificate verification](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/USER_ConnectToInstanceSSL.CLI.html)

Run the rule cleanup below after each SQL session, including on failure. If
SQL cleanup cannot finish, record the remaining objects privately, close
MySQL and remove the rule. Resume with a new scoped /32 when the lab owner
confirms access.

##### Remove the temporary operator rule

After the last SQL cleanup command, exit MySQL. Reconfirm the lab account,
region and RDS group, and restore the recorded `operator_rule_id` if using a
new shell. If this attempt created a rule, revoke only that ID. Leave all
pre-existing rules in place.

```bash
if [[ ${operator_rule_id:-} =~ ^sgr-[0-9a-f]+$ ]]; then
  if ! aws ec2 revoke-security-group-ingress --region "$lab_region" \
      --group-id "$rds_sg_id" --security-group-rule-ids "$operator_rule_id"; then
    printf 'Revoke returned an error. Check the exact rule below.\n' >&2
  fi
fi
```

Independently check the exact ID in the same group even if revoke returned an
error. A successful describe with count `0` confirms removal. If the count
is nonzero, recheck after AWS propagation and retry the exact-ID revoke if
the rule remains. If describe fails, recover the approved lab session and
repeat the check. If verification still fails, give the lab owner the recorded
group and rule IDs privately for follow-up.

```bash
if [[ ${operator_rule_id:-} =~ ^sgr-[0-9a-f]+$ ]]; then
  aws ec2 describe-security-group-rules --region "$lab_region" \
    --filters "Name=group-id,Values=$rds_sg_id" \
              "Name=security-group-rule-id,Values=$operator_rule_id" \
    --query 'length(SecurityGroupRules)' --output json
fi
```

Once the count is zero, mark the rule removed in your inventory and run
`unset operator_rule_id` before opening another one.

#### Windows PowerShell equivalents

Use Git Bash or WSL for `bash ./deploy.sh "$CNAME_PREFIX" --create-only` and
the secret loop. In Git Bash with native Windows AWS CLI, disable argument path
conversion as in step 0. Use these PowerShell commands for the AWS steps
after the same account, region and target checks. Reuse your recorded values
in the PowerShell variables. Inspect `$LASTEXITCODE` after each AWS command
before proceeding.

```powershell
$env:AWS_DEFAULT_REGION = 'us-east-1'
$env:AWS_REGION = 'us-east-1'
$env:AWS_PAGER = ''
$operatorRuleId = aws ec2 authorize-security-group-ingress --group-id $rdsSgId --ip-permissions "IpProtocol=tcp,FromPort=3306,ToPort=3306,IpRanges=[{CidrIp=$operatorCidr,Description=$ruleDescription}]" --query 'SecurityGroupRules[0].SecurityGroupRuleId' --output text
$dbClientSg = aws ec2 create-security-group --vpc-id $defaultVpc --group-name "mlflow-${envName}-db-client" --description "MLflow ${envName} database client" --query GroupId --output text
if ($LASTEXITCODE -ne 0 -or $dbClientSg -cnotmatch '^sg-([0-9a-f]{8}|[0-9a-f]{17})$') { throw 'DB client group creation unconfirmed.' }
Write-Output $dbClientSg
aws ec2 wait security-group-exists --region $env:AWS_REGION --filters "Name=group-id,Values=$dbClientSg" "Name=vpc-id,Values=$defaultVpc"
if ($LASTEXITCODE -ne 0) { throw 'DB client group unavailable. Use the recorded ID for cleanup.' }
$ebRuleId = aws ec2 authorize-security-group-ingress --group-id $rdsSgId --ip-permissions "IpProtocol=tcp,FromPort=3306,ToPort=3306,UserIdGroupPairs=[{GroupId=$dbClientSg,Description=$envName}]" --query 'SecurityGroupRules[0].SecurityGroupRuleId' --output text

aws ssm put-parameter --name "${ssmPrefix}${suffix}" --type SecureString --value "file://$secretFile" --no-overwrite

aws s3api head-bucket --bucket $artifactBucket
aws s3api create-bucket --bucket $artifactBucket
aws s3api put-public-access-block --bucket $artifactBucket --expected-bucket-owner $labAccountId --public-access-block-configuration 'BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true'

aws ec2 revoke-security-group-ingress --group-id $rdsSgId --security-group-rule-ids $operatorRuleId
aws ec2 describe-security-group-rules --filters "Name=group-id,Values=$rdsSgId" "Name=security-group-rule-id,Values=$operatorRuleId" --query 'length(SecurityGroupRules)' --output json
aws ec2 revoke-security-group-ingress --group-id $rdsSgId --security-group-rule-ids $ebRuleId
aws ec2 describe-security-group-rules --filters "Name=group-id,Values=$rdsSgId" "Name=security-group-rule-id,Values=$ebRuleId" --query 'length(SecurityGroupRules)' --output json
aws ec2 delete-security-group --group-id $dbClientSg
aws ssm delete-parameters --names @parameterNames
aws s3api head-bucket --bucket $artifactBucket --expected-bucket-owner $labAccountId
aws s3 rm "s3://$artifactBucket/artifacts/" --recursive
aws s3api delete-bucket --bucket $artifactBucket --expected-bucket-owner $labAccountId
```

Create the bucket only after HEAD returned 404. For native PowerShell secret
entry, `$secretFile` must be an absolute path to an exact-value, no-newline
file outside Git in a private folder whose ACL restricts access to your
account. Delete it after the put. Use the Bash block in step 3 to generate
the disposable secrets. Run teardown commands individually after matching
each resource against the same inventory and waiting for termination.

### Troubleshooting

- `ExpiredToken`: refresh the Learner Lab credentials.
- CNAME mismatch: check the selected environment, region and prefix before rerunning.
- Missing or invalid settings: check the environment's deployed configuration
  against [Settings](README.md#settings) and correct it before retrying.
- Could not verify settings: check the selected environment, the sandbox
  session and permission to run `elasticbeanstalk:DescribeConfigurationSettings`.
- Health stays red: check the image tag, instance access to ECR and the four
  parameters, and RDS connectivity. If the web UI refuses changes, check that
  the allowed host and browser origin match the environment URL.

## Environment type and cost

The team environment's read-only inventory on 24 Nov 2026 showed a single
`t3.small` instance with an 8 GiB gp3 root volume and no load balancer.
The disposable deployment uses the same single-instance type. Both use the
existing `LabRole` and `LabInstanceProfile`.

Further read-only observations (2026-11-24): `GET /health` returned 200 without a login; `GET /version` returned 401 "You are not authenticated", so the running server already requires a login. The environment properties set are `MLFLOW_ARTIFACTS_DESTINATION`, `MLFLOW_SERVER_ALLOWED_HOSTS` and `MLFLOW_SERVER_CORS_ALLOWED_ORIGINS` (names only; values not read).

Ending the Learner Lab session can terminate the Beanstalk EC2 instance while
leaving the shared RDS instance running. See the
[team runbook's sandbox lifecycle notes](../docs/runbook.md#between-sessions).
The table uses US East (N. Virginia) on-demand rates and the
[team RDS configuration](../docs/runbook.md#rds-database),
a Single-AZ MySQL `db.t3.micro` with 20 GiB of baseline gp3 storage.

| Item | Running | After ending the lab session |
| --- | --- | --- |
| Beanstalk `t3.small` compute | USD 0.0208/hour | USD 0/hour while the instance is stopped or terminated |
| 8 GiB gp3 root volume | 8 × USD 0.08 = USD 0.64/month | USD 0.64/month if retained, USD 0 if deleted |
| Load balancer | None | None |
| RDS `db.t3.micro` compute | USD 0.017/hour | USD 0.017/hour if RDS stays running, USD 0/hour while explicitly stopped |
| 20 GiB RDS gp3 storage | 20 × USD 0.115 = USD 2.30/month | USD 2.30/month while retained |

If EC2 is gone and RDS stays running, 24 hours adds USD 0.408 in RDS compute
plus prorated storage. If RDS is also stopped, the provisioned storage comes
to USD 2.30/month while only the RDS volume remains, or USD 2.94/month while
both volumes remain. AWS restarts a stopped RDS instance after seven days.
These are calculated rates before Learner Lab credits. Retained S3 objects,
ECR images, chargeable backups and any billable public IPv4s can add
usage-dependent costs.

AWS publishes the rates and billing rules.
[AWS regional t3.small pricing](https://aws.amazon.com/disaster-recovery/pricing/),
[AWS EBS pricing](https://aws.amazon.com/ebs/pricing/),
[AWS stopped EC2 billing](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/ec2-instance-lifecycle.html#lifecycle-stopped),
[AWS RDS N. Virginia price list](https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AmazonRDS/current/us-east-1/index.csv)
(MySQL Single-AZ SKUs `AXC2TYPWXFK88MVY` and `H4R2WBBMX6VRJG4S`), and
[AWS stopped RDS billing](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/USER_StopInstance.html).

Read-only commands used: `aws ec2 describe-instances --filters Name=tag:elasticbeanstalk:environment-name,Values=mlflow --query 'Reservations[].Instances[].[InstanceId,InstanceType,State.Name,BlockDeviceMappings[0].Ebs.VolumeId]'` and `aws ec2 describe-volumes --volume-ids <id> --query 'Volumes[].[Size,VolumeType]'`.
