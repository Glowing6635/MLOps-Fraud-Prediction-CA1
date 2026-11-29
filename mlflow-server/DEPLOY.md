# Deploying the MLflow server

This runbook sets up the MLflow server's AWS services, builds its image and
deploys it. `README.md` lists the files and settings. The work is tracked in
[PBI #26](https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/issues/26),
and the ECR deployment bundle came from
[PR #147](https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/pull/147).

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

1. Attach the parameter group `fraud-mysql84`, with `log_bin_trust_function_creators` and `require_secure_transport` both set to `1`. MLflow's database setup creates triggers, and RDS refuses those while binary logging is on unless the first setting is on. The second setting makes RDS refuse unencrypted connections. Attach the group when you create the instance, as the RDS steps in `docs/runbook.md` do, and no reboot is needed. Reboot only if you attach the group to an instance that already exists.
2. As the instance's admin user, run `CREATE DATABASE mlflow; CREATE DATABASE mlflow_auth;`. Create a `mlflow` user and grant it `ALL` on both.
3. Let the instance's security group accept port 3306 from the Beanstalk instance's security group.
4. Create an S3 bucket in `us-east-1` with public access blocked. `LabInstanceProfile` gives the server access to it.

Laptops check the RDS certificate against `src/mlops_fraud_prediction_ca1/rds-global-bundle.pem`. This is AWS's public certificate bundle for RDS. It was added to the repository on 18 Nov 2026 from https://truststore.pki.rds.amazonaws.com/global/global-bundle.pem, the same address the `Dockerfile` uses. To check the file, compare its SHA-256 with the checksum in the `Dockerfile`'s `ADD` line.

## Build and push the image

You need Docker, and the sandbox credentials pasted fresh into
`~/.aws/credentials` each session. Tags in the `mlflow-server` ECR repository
can't be overwritten, so give each new image the next tag,
`<MLflow version>-r<n>`, and put that tag in `Dockerrun.aws.json`.

From this folder, first make sure the ECR repository exists:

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

Build and push the image only if that check succeeds:

```
aws ecr get-login-password --region us-east-1 | docker login --username AWS --password-stdin <account>.dkr.ecr.us-east-1.amazonaws.com
docker buildx build --platform linux/amd64 --load -t <account>.dkr.ecr.us-east-1.amazonaws.com/mlflow-server:<tag> .
docker push <account>.dkr.ecr.us-east-1.amazonaws.com/mlflow-server:<tag>
```

`--platform linux/amd64` matches the t3 instance, even on a laptop with an ARM processor. After you change `requirements.in`, relock with `uv pip compile requirements.in --python-version 3.12 --python-platform x86_64-manylinux_2_28 --generate-hashes --no-header -o requirements.txt`.

## Deploy

You need Bash, the AWS CLI, curl and EB CLI 3.27.5. Install the EB CLI with
`uv tool install --python 3.12 awsebcli==3.27.5`.

1. Refresh the sandbox credentials in `~/.aws/credentials`. Use the same
   sandbox account and region as the published image.
2. Check that this checkout has the `Dockerrun.aws.json` and `start.sh` from
   PR #147. The script needs both.
3. For a new environment, follow the
   [disposable Quickstart](#quickstart-disposable-environment). It creates the
   four `SecureString` parameters from files, in the deployment account and
   region. The script passes only the parameter ARNs to Beanstalk.
4. For a team redeploy, put the published tag in `Dockerrun.aws.json`. Then
   run this from `mlflow-server/` with the existing CNAME:

```bash
MLFLOW_TEAM_REDEPLOY=1 EB_ENV_NAME=mlflow SSM_PREFIX=/mlflow/ ./deploy.sh sp-buy-mlflow
```

The script deploys with these settings:

| Setting | Value |
| --- | --- |
| Application and environment | `mlflow-server` and explicit `EB_ENV_NAME` |
| Parameter Store path | Explicit `SSM_PREFIX`. Use `/mlflow-<env>/` for disposable deployments. |
| Disposable instance group | Dedicated `DB_CLIENT_SG` attached in its VPC and available default-for-AZ subnets in zones offering `t3.small` |
| Region | `us-east-1`. Set `AWS_DEFAULT_REGION` to change it, so it matches the resources and image. |
| Platform and capacity | Docker, single instance, `t3.small` (2 GB) |
| Service role and instance profile | Existing sandbox `LabRole` and `LabInstanceProfile` |
| Container and proxy ports | 5000 and 80 |
| Upload limit | 200 MB, set in `.platform/nginx/conf.d/upload_size.conf` |

### What the script does

When it creates an environment, the script passes all seven
[MLflow settings](README.md#settings) through an EB saved configuration. It
gives `eb create --cfg` the template's name, and deletes the local saved
configuration when it exits. Beanstalk pulls the image from ECR and looks up
the four parameters for the
container. On creation, the script resolves the DB client's security group
in the deployment region and sets `VPCId`, `Subnets`, and
`AssociatePublicIpAddress` in the
[Beanstalk VPC namespace](https://docs.aws.amazon.com/elasticbeanstalk/latest/dg/command-options-general.html#command-options-general-ec2vpc).
It keeps only the subnets in zones that offer `t3.small`, since Beanstalk
rejects the whole list if one zone lacks it. The sandbox session needs
`ec2:DescribeSecurityGroups`, `ec2:DescribeSubnets` and
`ec2:DescribeInstanceTypeOfferings`. Launch stops if the VPC or its available
default-for-AZ subnets in those zones cannot be resolved.

To redeploy a disposable environment, reuse the same target variables and leave
out `--create-only`.

Set `MLFLOW_ARTIFACTS_DESTINATION` on the command line when you create an
environment. Creating and redeploying both need it to be
`s3://<bucket>/artifacts` or `s3://<bucket>/<prefix>/artifacts`.

- The prefix can have several levels. Write it as the literal S3 key prefix,
  with no control characters, line breaks, or raw `?` or `#`. MLflow reads
  those two as the start of a URI query or fragment, and would write under a
  different key.
- In both cases the script checks the bucket name, on the laptop, against the
  [S3 general purpose naming rules](https://docs.aws.amazon.com/AmazonS3/latest/userguide/bucketnamingrules.html).
  It doesn't check that the bucket exists or that the server can write to it.

Before it runs `eb deploy`, the script checks the CNAME. It then uses the AWS
CLI to read the seven settings from the deployed Beanstalk configuration, and
checks that:

- the artifact destination appears exactly once among the environment
  properties
- the allowed host and origin match the CNAME
- the secret settings point to the four parameter names under the chosen
  `SSM_PREFIX`, in the current account and region.

If the read fails, or a setting is missing or wrong, the script stops. For a
setting that doesn't match, it prints only the setting's name. A redeploy keeps
the existing properties.

After a deploy, check that the printed `eb status` shows `Health: Green` and
that the last `/health` request returns OK. Then follow
[Check from each laptop](README.md#check-from-each-laptop) to check that logins,
logging and saved data work.

### Disposable environment

#### Quickstart: disposable environment

These steps create a short-lived copy of the server, test it, and remove it.
They use the team's AWS sandbox in `us-east-1` and the published image in
`Dockerrun.aws.json`. They never terminate or recreate the team environment.

Before you start:

- Get the lab owner's approval to open temporary database access and to tear
  down your disposable environment.
- Allow 18 minutes to create it and at least 15 to clean up.
- Keep a private inventory. Write in it the account, region, names, and every
  resource each step creates, as soon as it's created.
- If any step fails, go to [Disposable cleanup](#disposable-cleanup).

**0. Choose the target.**

1. Install the tools: Bash, AWS CLI v2, EB CLI 3.27.5, Python 3.12, `uv`,
   curl, and either the Oracle MySQL client or Docker running Linux
   containers.
   - On Windows use Git Bash or WSL. Some AWS steps also have
     [PowerShell commands](#windows-powershell-equivalents).
   - In Git Bash, use the native Windows CLI tools. Set `TMPDIR` to a private
     folder whose Windows permissions let only your account in, since step 3
     writes secret files there.
   - In WSL, install the Linux CLI tools inside the distribution. If you use
     Docker, turn on Docker Desktop's integration there.
2. Run `uv python install 3.12` to install a managed Python. The preflight
   runs that Python directly, so the Windows Store `python3` alias doesn't get
   in the way. If needed, install the EB CLI with
   `uv tool install --python 3.12 awsebcli==3.27.5`.
3. In one Bash session, check that `aws --version`, `eb --version`, and
   `mysql --version` or `docker info` all work.
4. Through the team's private credential channel, ask the lab custodian where
   the current `fraud-db` `db.env` file is. Ask at the same time for the
   approved account ID and the ID of the security group attached to RDS. Keep
   `db.env` outside Git.
5. Start a fresh lab session. From the checkout root, run the block below.
   First set `lab_account_id` and `rds_sg_id` to the two IDs, and replace
   `dev` with your operator label of one to seven lowercase letters or digits.
6. Continue only if `check_target` succeeds. It checks that the generated
   names differ from the team environment, CNAME, SSM path and databases. It
   also checks the team's deployed artifact bucket, and rejects names
   Beanstalk already knows. Keep the generated names unchanged for the whole
   attempt.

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

**1. Open temporary access for your address and create the databases.**

1. Follow [Scoped lab database access](#scoped-lab-database-access) up to the
   point where it creates `operator_rule_id`. That opens the database to your
   own address only, as a /32 rule.
2. Set `rds_admin_user` to `DB_USER` from the custodian's `db.env`. You'll
   type its `DB_PASSWORD` at a hidden prompt. Don't change the existing RDS
   credentials.
3. From `mlflow-server/`, download the RDS certificate bundle:

```bash
(cd .. && curl -fsSLo global-bundle.pem https://truststore.pki.rds.amazonaws.com/global/global-bundle.pem) &&
rds_ca_bundle="$(cd .. && pwd -P)/global-bundle.pem"
```

Next, define the `mysql_admin` helper. If you have the Oracle MySQL client,
use this one:

```bash
mysql_admin() {
  local ca_source="$rds_ca_bundle"
  if [[ ${OSTYPE:-} == msys* ]]; then ca_source=$(cygpath -m "$ca_source") || return; fi
  mysql --host="$rds_endpoint" --port=3306 --user="$rds_admin_user" \
    --ssl-ca="$ca_source" --ssl-mode=VERIFY_IDENTITY --password "$@"
}
```

If you use Docker, define this one instead. It mounts the certificate bundle
read-only. It sends the admin password through standard input into a private
MySQL options file, on a temporary file system inside the container. That
keeps standard output free for the SQL result the next block captures.

- In Git Bash, the path setting from step 0 stops Git Bash rewriting the
  paths inside the container.
- If your WSL Docker can only mount folders from Windows drives, run from a
  checkout on a mounted Windows drive. Or set `rds_ca_bundle` to the full path
  of the downloaded bundle there.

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

Check that nothing with your names exists yet. Both queries must return no
rows.

```bash
mysql_admin -e "SELECT SCHEMA_NAME FROM INFORMATION_SCHEMA.SCHEMATA
  WHERE SCHEMA_NAME IN ('$DB_NAME', '$AUTH_DB');
  SELECT User, Host FROM mysql.user WHERE User = '$DB_USER';"
```

Create the two databases and their user. MySQL shows the user's
`generated password` only once. This block copies it into `db_password` for
step 3 without printing it. Keep shell tracing and terminal recording off.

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

If the SQL stopped partway, run the two read-only queries again and record
what was created, before any cleanup. When the SQL is done,
[remove and check your /32 rule](#remove-the-temporary-operator-rule). If you
need SQL again for cleanup, you'll open a new /32 rule for your exact address.

**2. Give Beanstalk database access before it first starts.** This block
creates a security group of its own in the default VPC, with no inbound rules.
It then lets that group into RDS on TCP 3306. Record both IDs as they print.
The AWS CLI
[security group waiter](https://docs.aws.amazon.com/cli/latest/reference/ec2/wait/security-group-exists.html)
gives up after a fixed number of tries. If it fails, stop, and use the
recorded group ID to clean up.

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

**3. Write the four secrets.** This block stores four `SecureString`
parameters. It percent-encodes the database password from step 1, passing it
through standard input. It also generates the MLflow admin password and the
Flask secret. Keep the admin password in this shell until the step 6 check.
If you resume in a new shell, step 6 reads it back from your disposable SSM
path.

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

In a script, write each secret from a file instead, for example
`put_secret auth-admin-password < "$secret_file"`. Give each parameter name its
own `0600` file outside Git, with no newline at the end, and delete the files
afterwards. Record each parameter name that was written. If a name already
exists, clean up the confirmed writes and start a fresh attempt.

**4. Create your bucket, without versioning.** The block first checks the name
with a HEAD request. If the bucket exists, or the error is anything other than
404, pick a different name or fix the error before creating anything. In
`us-east-1` the create command leaves out `LocationConstraint`.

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

**5. Deploy.** First check that `LabInstanceProfile` can read the ECR image
and the four secrets, and write to the new bucket. Then run the block below.

- The script runs `eb init mlflow-server --platform docker --region us-east-1`
  if needed. Giving the platform skips the SSH and CodeCommit prompts.
- The script attaches the DB
  group and sets its VPC and the available default-for-AZ subnets in zones offering
  `t3.small` at creation.
- It waits up to 18 minutes, then retries `/health` for about 5 minutes while
  MLflow finishes its first start, and exits non-zero if it never answers OK.
- `--create-only` refuses to reuse an existing environment.

```bash
MLFLOW_ARTIFACTS_DESTINATION="s3://$ARTIFACT_BUCKET/artifacts" \
  ./deploy.sh "$CNAME_PREFIX" --create-only
```

Write the saved configuration name and the `Environment ID` from the create
output in your inventory, even if the wait or health check fails. Take the
`Environment ID` listed under `Environment details for: <your ENV_NAME>`,
before `Printing Status:`. In that same output, check that the application is
`mlflow-server` and the region is `us-east-1`. When the command has finished,
run this block and type the ID at its prompt:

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

If the create output didn't show the ID, don't tear anything down yet. Ask the
lab owner to work out what was created from the AWS events first. Finding an
ID by the environment's name alone isn't enough.

**6. Check health.** Look for `Health: Green` in the deployment output. Then
run this block, and check that the deployed configuration lists your group,
VPC, and subnets and that the URL returns OK.

```bash
aws elasticbeanstalk describe-configuration-settings --application-name mlflow-server \
  --environment-name "$ENV_NAME" \
  --query "ConfigurationSettings[?DeploymentStatus=='deployed'].OptionSettings[] | [?(Namespace=='aws:autoscaling:launchconfiguration' && OptionName=='SecurityGroups') || (Namespace=='aws:ec2:vpc' && (OptionName=='VPCId' || OptionName=='Subnets'))].[OptionName, Value]" \
  --output text
export MLFLOW_TRACKING_URI="http://$CNAME_PREFIX.$lab_region.elasticbeanstalk.com"
curl -fsS "$MLFLOW_TRACKING_URI/health"
```

Next, log a test run with a login, as the team's HTTP access rules require.
This block uses the MLflow admin password from step 3. Record the test run's
ID and time.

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

Whether the check passed or failed, go on to
[Disposable cleanup](#disposable-cleanup).

#### Disposable cleanup

Use the same lab credentials, and the exact names and IDs in your inventory.
If a create step gave no response, work out with the lab owner what was
created before you delete that resource. Before you start, check that
`aws sts get-caller-identity --query Account --output text` still prints
`lab_account_id`, and that both region variables are still `us-east-1`.

1. If you tried to create the environment, terminate it using the ID and ARN
   recorded in step 5. The block below checks the account and region. It then
   checks that the name matches exactly one environment, with the recorded ID
   and ARN, and that the environment carries this attempt's tag. Only then
   does it terminate the environment by ID and wait.
   - If the block fails, leave the environment's dependencies in place while
     you sort out the environment. Still remove any open operator /32 rule.
   - If the lab owner confirms the create never reached AWS, skip this step.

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

   Then delete this attempt's saved configuration. Set `template_name` to the
   name the script printed, and run
   `eb config delete "$template_name" --region "$lab_region"`.

   If you recorded an application version that this attempt created, and
   you've confirmed no other environment uses it, delete it with
   `aws elasticbeanstalk delete-application-version --application-name mlflow-server --version-label "$version_label"`.
   Add `--delete-source-bundle` only if you've checked that the bundle belongs
   to that version alone.
2. If you recorded databases or a user from step 1, you need SQL access again.
   Open and record a new /32 rule for your exact address with
   [Scoped lab database access](#scoped-lab-database-access), or reuse this
   attempt's rule if it's still there. Run only the statements for objects
   confirmed to belong to this attempt. Then run the two queries from step 1
   again to check they're gone. Always
   [revoke and check the operator rule](#remove-the-temporary-operator-rule)
   after the SQL, even if it failed.

   ```bash
   mysql_admin -e "DROP DATABASE IF EXISTS $DB_NAME;
     DROP DATABASE IF EXISTS $AUTH_DB;
     DROP USER IF EXISTS '$DB_USER'@'%';"
   ```

3. Delete only the parameter names you confirmed were written. Check that they
   appear under `DeletedParameters` in the response. Compare any names under
   `InvalidParameters` with your inventory. In a new shell, rebuild
   `parameter_names` from the inventory first.

   ```bash
   if (( ${#parameter_names[@]} )); then
     aws ssm delete-parameters --names "${parameter_names[@]}"
   fi
   ```

4. Empty only the `artifacts/` prefix of the bucket you recorded, then delete
   the bucket. Check that `aws s3api head-bucket --bucket "$bucket_created"`
   returns 404. Look into a 403 or any other failure. If the delete fails,
   check for files outside the prefix, or for versioning you didn't expect.

   ```bash
   if [[ ${bucket_created:-} == "$ARTIFACT_BUCKET" ]]; then
     aws s3api head-bucket --bucket "$bucket_created" --expected-bucket-owner "$lab_account_id" &&
       aws s3 rm "s3://$bucket_created/artifacts/" --recursive &&
       aws s3api delete-bucket --bucket "$bucket_created" --expected-bucket-owner "$lab_account_id"
   fi
   ```

5. Revoke the rule that let Beanstalk into RDS, by the exact rule ID you
   recorded. The first block does this and then counts matching rules. The
   count must be zero before you delete the group. If a request was cut off,
   recover the rule ID only if its group, source group, protocol, port and
   attempt description all match your record. If anything else still depends
   on the group, give the lab owner the IDs that are left.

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

   Run the second block only for the group recorded in step 2, and only after
   checking that the RDS group has no rule left that lets it in.

Leave the shared RDS instance, the Beanstalk application, the ECR repository
and image, the sandbox roles and the MLflow model registry in place. Clear the
disposable client settings and any local temporary credential files. If the
attempt ended early, run `unset db_password tracking_password`.

#### Scoped lab database access

These Bash commands open the team's RDS to your own address for a short time,
as a /32 rule, called the operator rule. Use them only after the lab owner has
approved direct access. Step 0 sets `lab_account_id`, `lab_region`,
`rds_instance_id`, `rds_sg_id` and `operator`. The admin username and password
come from the custodian's `db.env`, as in step 0. Keep the IDs, addresses and
credentials in your private workspace.

First, check the account and the database:

```bash
aws sts get-caller-identity --region "$lab_region" --query Account --output text
aws rds describe-db-instances --region "$lab_region" \
  --db-instance-identifier "$rds_instance_id" \
  --query 'DBInstances[0].{Arn:DBInstanceArn,Endpoint:Endpoint,Groups:VpcSecurityGroups}'
```

Check that:

- the account matches `lab_account_id`
- the RDS ARN shows the approved region and instance
- the endpoint uses port 3306
- the approved `rds_sg_id` is an active security group attached to that
  instance.

Stop if anything differs. Then set the endpoint for MySQL:

```bash
rds_endpoint=$(aws rds describe-db-instances --region "$lab_region" \
  --db-instance-identifier "$rds_instance_id" --query 'DBInstances[0].Endpoint.Address' --output text) &&
rds_endpoint=${rds_endpoint%$'\r'}
```

Get your current public IPv4 address from `https://checkip.amazonaws.com`. Do
this from the same approved network that MySQL will use. Before you use the
address, make sure it's the one this machine's database connection leaves
from. If that address changes, or this route can't reach the database, check
with the lab owner.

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

Continue only if this succeeds. Before you add the rule, save the RDS group's
current rules and their details privately. You'll need them if the next
request is cut off.

```bash
aws ec2 describe-security-group-rules --region "$lab_region" \
  --filters "Name=group-id,Values=$rds_sg_id" --output json
```

Now add one inbound TCP 3306 rule for your IPv4/32. The block gives it a new
description made of your operator label and the UTC time. Take the **new**
rule ID from the response. Record it straight away in your private cleanup
notes, with the region, group, CIDR and description.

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

If AWS says the rule already exists, that rule belongs to whoever made it,
not to you. If the response is lost or has no ID, list the group's rules
again. Take a rule ID as yours only if it wasn't in your saved list and it's
the one rule matching this attempt's description, inbound TCP 3306 and your
exact IPv4/32. If you can't tell whose a rule is, stop. Ask the lab owner to
sort it out before you revoke or retry anything.

Go back to step 1, where you'll type the existing admin password at the
hidden prompt. AWS explains how MySQL checks the RDS certificate in
[MySQL certificate verification](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/USER_ConnectToInstanceSSL.CLI.html).

After every SQL session, remove the rule as below, even if the SQL failed. If
SQL cleanup can't finish, record privately what's left, close MySQL and remove
the rule. Carry on later with a new /32 rule once the lab owner confirms
access.

##### Remove the temporary operator rule

After the last SQL command, exit MySQL. Check the lab account, region and RDS
group again. In a new shell, set `operator_rule_id` to the ID you recorded. If
this attempt created a rule, revoke only that ID. Leave every rule that was
there before.

```bash
if [[ ${operator_rule_id:-} =~ ^sgr-[0-9a-f]+$ ]]; then
  if ! aws ec2 revoke-security-group-ingress --region "$lab_region" \
      --group-id "$rds_sg_id" --security-group-rule-ids "$operator_rule_id"; then
    printf 'Revoke returned an error. Check the exact rule below.\n' >&2
  fi
fi
```

Then check for the exact rule ID in the same group, even if the revoke gave an
error:

- A count of `0` means the rule is gone.
- If the count isn't zero, wait for AWS to catch up and check again. If the
  rule is still there, revoke the same ID again.
- If the check itself fails, get the approved lab session back and repeat it.
- If you still can't confirm removal, give the lab owner the recorded group
  and rule IDs privately to follow up.

```bash
if [[ ${operator_rule_id:-} =~ ^sgr-[0-9a-f]+$ ]]; then
  aws ec2 describe-security-group-rules --region "$lab_region" \
    --filters "Name=group-id,Values=$rds_sg_id" \
              "Name=security-group-rule-id,Values=$operator_rule_id" \
    --query 'length(SecurityGroupRules)' --output json
fi
```

Once the count is zero, mark the rule as removed in your inventory. Run
`unset operator_rule_id` before you open another rule.

#### Windows PowerShell equivalents

Run `bash ./deploy.sh "$CNAME_PREFIX" --create-only` and the secret steps in
Git Bash or WSL. In Git Bash with the native Windows AWS CLI, turn off
argument path conversion as step 0 does.

You can run the AWS steps with the PowerShell commands below, after the same
account, region and target checks. Put your recorded values in the PowerShell
variables. Check `$LASTEXITCODE` after each AWS command before you go on.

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

- Create the bucket only after `head-bucket` returned 404.
- Generate the disposable secrets with the Bash block in step 3.
- To write a secret from PowerShell, set `$secretFile` to the full path of a
  file holding the exact value, with no newline at the end. Keep the file
  outside Git, in a private folder whose permissions let only your account
  in. Delete it after the `put-parameter`.
- Run the teardown commands one at a time. Check each resource against the
  same inventory first, and wait for the environment to terminate.

### Troubleshooting

- `ExpiredToken`: refresh the sandbox credentials.
- CNAME mismatch: check the selected environment, region and prefix before rerunning.
- Missing or invalid settings: check the environment's deployed configuration
  against [Settings](README.md#settings) and correct it before retrying.
- Could not verify settings: check the selected environment, the sandbox
  session and permission to run `elasticbeanstalk:DescribeConfigurationSettings`.
- Health stays red: check the image tag, the instance's access to ECR and the
  four parameters, and whether it can reach RDS.
- The web UI refuses changes: check that the allowed host and browser origin
  match the environment URL.

## Environment type and cost

A read-only look at the team environment on 24 Nov 2026 found a single
`t3.small` instance with an 8 GiB gp3 root volume and no load balancer.
The disposable deployment uses the same single-instance type. Both use the
existing `LabRole` and `LabInstanceProfile`.

The same day's read-only checks also found:

- `GET /health` returned 200 without a login.
- `GET /version` returned 401 "You are not authenticated", so the running
  server already requires a login.
- The environment properties set are `MLFLOW_ARTIFACTS_DESTINATION`,
  `MLFLOW_SERVER_ALLOWED_HOSTS` and `MLFLOW_SERVER_CORS_ALLOWED_ORIGINS`. Only
  the names were read, not the values.

Ending the lab session can terminate the Beanstalk EC2 instance and leave the
shared RDS instance running. The
[team runbook's sandbox lifecycle notes](../docs/runbook.md#between-sessions)
explain this. The table uses US East (N. Virginia) on-demand rates and the
[team RDS configuration](../docs/runbook.md#rds-database),
a Single-AZ MySQL `db.t3.micro` with 20 GiB of baseline gp3 storage.

| Item | Running | After ending the lab session |
| --- | --- | --- |
| Beanstalk `t3.small` compute | USD 0.0208/hour | USD 0/hour while the instance is stopped or terminated |
| 8 GiB gp3 root volume | 8 × USD 0.08 = USD 0.64/month | USD 0.64/month if retained, USD 0 if deleted |
| Load balancer | None | None |
| RDS `db.t3.micro` compute | USD 0.017/hour | USD 0.017/hour if RDS stays running, USD 0/hour while explicitly stopped |
| 20 GiB RDS gp3 storage | 20 × USD 0.115 = USD 2.30/month | USD 2.30/month while retained |

If EC2 is gone and RDS stays running, each 24 hours adds USD 0.408 of RDS
compute, plus storage for that time. If RDS is stopped too, storage still
costs USD 2.30/month while only the RDS volume is kept, or USD 2.94/month
while both volumes are kept. AWS restarts a stopped RDS instance after seven
days. These rates are worked out before sandbox credits. Kept S3 objects, ECR
images, chargeable backups and any billable public IPv4 addresses can add
costs that depend on use.

The rates and billing rules come from AWS:
[AWS regional t3.small pricing](https://aws.amazon.com/disaster-recovery/pricing/),
[AWS EBS pricing](https://aws.amazon.com/ebs/pricing/),
[AWS stopped EC2 billing](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/ec2-instance-lifecycle.html#lifecycle-stopped),
[AWS RDS N. Virginia price list](https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AmazonRDS/current/us-east-1/index.csv)
with the MySQL Single-AZ SKUs `AXC2TYPWXFK88MVY` and `H4R2WBBMX6VRJG4S`, and
[AWS stopped RDS billing](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/USER_StopInstance.html).

Read-only commands used: `aws ec2 describe-instances --filters Name=tag:elasticbeanstalk:environment-name,Values=mlflow --query 'Reservations[].Instances[].[InstanceId,InstanceType,State.Name,BlockDeviceMappings[0].Ebs.VolumeId]'` and `aws ec2 describe-volumes --volume-ids <id> --query 'Volumes[].[Size,VolumeType]'`.
