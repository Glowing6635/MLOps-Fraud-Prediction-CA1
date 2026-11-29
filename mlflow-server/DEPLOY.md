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

```
aws ecr create-repository --repository-name mlflow-server --image-tag-mutability IMMUTABLE --image-scanning-configuration scanOnPush=true
aws ecr get-login-password --region us-east-1 | docker login --username AWS --password-stdin <account>.dkr.ecr.us-east-1.amazonaws.com
docker buildx build --platform linux/amd64 --load -t <account>.dkr.ecr.us-east-1.amazonaws.com/mlflow-server:<tag> .
docker push <account>.dkr.ecr.us-east-1.amazonaws.com/mlflow-server:<tag>
```

The first command is needed only once. `--platform linux/amd64` matches the t3 instance, even when the laptop has an ARM processor. After changing `requirements.in`, relock with `uv pip compile requirements.in --python-version 3.12 --python-platform x86_64-manylinux_2_28 --generate-hashes --no-header -o requirements.txt`.

## Deploy

Use Bash, AWS CLI, curl and EB CLI 3.27.5
(`uv tool install --python 3.12 awsebcli==3.27.5`).
Refresh the Learner Lab credentials in `~/.aws/credentials` and use the same sandbox
account and region as the published image. The script requires #147's
`Dockerrun.aws.json` and `start.sh` in this checkout.

Create the four `SecureString` parameters named in [Settings](README.md#settings)
in the same account and region before creating an environment. Use
`aws ssm put-parameter --name <parameter> --type SecureString --value <value>`
with the values described there. The script passes only parameter ARNs to the
`aws:elasticbeanstalk:application:environmentsecrets` namespace.

From a clean checkout with the published tag selected in `Dockerrun.aws.json`:

```bash
cd mlflow-server
MLFLOW_ARTIFACTS_DESTINATION=s3://example-artifact-bucket/artifacts ./deploy.sh example-mlflow
```

Replace `example-artifact-bucket` and `example-mlflow` with the private S3 bucket and a free Beanstalk
CNAME prefix. Use the existing environment's prefix for a redeploy.

| Setting | Value |
| --- | --- |
| Application and environment | `mlflow-server` and `mlflow` (override environment with `EB_ENV_NAME`) |
| Parameter Store path | `/mlflow/` (override with `SSM_PREFIX=/mlflow-<env>/`) |
| Region | `us-east-1` (override with `AWS_DEFAULT_REGION` to match the resources and image) |
| Platform and capacity | Docker, single instance, `t3.small` (2 GB) |
| Service role and instance profile | Existing sandbox `LabRole` and `LabInstanceProfile` |
| Container and proxy ports | 5000 and 80 |
| Upload limit | 200 MB, set in `.platform/nginx/conf.d/upload_size.conf` |

On creation, the script supplies all seven [MLflow settings](README.md#settings)
through an EB saved configuration. It gives `eb create --cfg` the logical
template name and removes the local saved configuration on exit. Beanstalk
pulls the image from ECR and resolves the four parameter references for the
container.

To redeploy, run `./deploy.sh <existing-cname-prefix>`. Before running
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

Use a separate environment to rehearse first boot without using the team's
databases, credentials or artifact destination. The example uses `p26-rehearsal`
for the EB environment and `/mlflow-p26-rehearsal/` for its parameters. Pick a
free CNAME and a globally unique private S3 bucket for this attempt. Use the
same sandbox account and region as the published image. Confirm that the
application, ECR image, roles and RDS instance already exist. Record the exact
environment, CNAME, four parameter names, database names, MySQL user and bucket
as you create them so you can clean up after a partial deployment.

1. Connect as RDS admin over TLS with certificate verification through the
   [approved database access route](#scoped-lab-database-access). On the
   existing instance, create two fresh schemas and a MySQL account scoped to
   them. Use unique names if these example names already exist. Keep the
   generated database password private.

   ```sql
   CREATE DATABASE mlflowp26rehearsal;
   CREATE DATABASE mlflowp26rehearsalauth;
   CREATE USER 'mlflowp26rehearsal'@'%' IDENTIFIED BY RANDOM PASSWORD;
   GRANT ALL ON mlflowp26rehearsal.* TO 'mlflowp26rehearsal'@'%';
   GRANT ALL ON mlflowp26rehearsalauth.* TO 'mlflowp26rehearsal'@'%';
   ```

2. Create a dedicated, unversioned bucket with public access blocked. Use its
   `artifacts/` prefix exclusively for this environment. Confirm
   `LabInstanceProfile` can access the bucket and read the four SecureStrings.
   Allow port 3306 from the ephemeral EB instance security group to RDS.
   If Beanstalk creates that group during deploy, identify it from the
   disposable environment's EC2 instance and add the rule from a second shell
   while first boot waits for RDS. Record the RDS security group ID and the
   temporary ingress rule ID as `eb_rule_id`.
3. Create four separate SecureStrings in the sandbox account and deployment
   region. For the two URIs, use the RDS endpoint, dedicated MySQL user and
   corresponding database above. Follow the password URI escaping rules in
   [Settings](README.md#settings).

   | Parameter name | Value |
   | --- | --- |
   | `/mlflow-p26-rehearsal/backend-store-uri` | `mysql+pymysql://mlflowp26rehearsal:<encoded-password>@<rds-endpoint>:3306/mlflowp26rehearsal?ssl_ca=/etc/ssl/rds-global-bundle.pem` |
   | `/mlflow-p26-rehearsal/auth-database-uri` | Same URI with `mlflowp26rehearsalauth` as the database |
   | `/mlflow-p26-rehearsal/auth-admin-password` | A fresh admin password of at least 12 characters |
   | `/mlflow-p26-rehearsal/flask-secret-key` | A fresh long random Flask secret |

   Enter the values through the approved secret-entry route. For CLI entry,
   set `AWS_DEFAULT_REGION` as in step 4, then run this from an interactive
   Bash shell with tracing off. Paste each value at its hidden prompt.
   [AWS CLI parameter files](https://docs.aws.amazon.com/cli/latest/userguide/cli-usage-parameters-file.html)

   ```bash
   (
     set -eu
     umask 077
     secret_file=$(mktemp)
     trap 'rm -f -- "$secret_file"' EXIT
     for suffix in backend-store-uri auth-database-uri auth-admin-password flask-secret-key; do
       IFS= read -r -s -p "Value for $suffix: " secret
       printf '\n'
       test -n "$secret"
       printf '%s' "$secret" > "$secret_file"
       unset secret
       aws ssm put-parameter --name "/mlflow-p26-rehearsal/$suffix" \
         --type SecureString --value "file://$secret_file" --no-overwrite
     done
   )
   ```

   If a name already exists, choose a new namespace and leave the existing
   parameter intact. Record which writes succeeded if the command stops early.
4. From `mlflow-server/`, deploy using the names you recorded. Replace the
   example bucket and CNAME below. Record the generated EB saved configuration
   name, environment ID and any new application version labels for this
   attempt. Keep the same environment name, CNAME and `SSM_PREFIX` for a
   redeploy.

   ```bash
   export AWS_DEFAULT_REGION=us-east-1
   export EB_ENV_NAME=p26-rehearsal
   export SSM_PREFIX=/mlflow-p26-rehearsal/
   MLFLOW_ARTIFACTS_DESTINATION=s3://example-p26-rehearsal-bucket/artifacts \
     ./deploy.sh example-p26-rehearsal
   ```

5. Check for `Health: Green` and a successful `/health` response. Confirm the
   environment's deployed settings show the four isolated parameter ARNs and
   dedicated artifact URI. From the repository root, set `MLFLOW_TRACKING_URI`
   to the disposable tracking URL (for example
   `http://example-p26-rehearsal.us-east-1.elasticbeanstalk.com`) and
   `MLFLOW_EXPERIMENT_NAME` to `p26-rehearsal`. Set
   `MLFLOW_TRACKING_USERNAME=admin` and `MLFLOW_TRACKING_PASSWORD` to the
   disposable admin password through the approved access route.
   Run `uv run redeploy-check record`, redeploy using step 4, then run
   `uv run redeploy-check verify` with the same client settings. Use only the
   synthetic test data. Record the run ID and verification outcome without
   copying credentials. Follow the team's access rules for the HTTP endpoint.

#### Scoped lab database access

Database setup and SQL cleanup in the team lab require an approved source and
an admin connection that verifies the RDS certificate and hostname. If the
approved route already reaches RDS, use it as-is. If the lab owner has approved
temporary direct access from your operator machine, use the procedure below.
Run it in Bash on that machine with `curl`, Python 3, the lab AWS CLI session,
a MySQL client that supports `VERIFY_IDENTITY`, and the trusted RDS CA bundle.

Set `lab_account_id`, `lab_region`, `rds_instance_id`, `rds_sg_id`,
`operator`, `rds_ca_bundle` and `rds_admin_user` locally from the approved lab
details. Use an operator identifier with letters, digits, hyphens or underscores.
Keep the actual IDs, addresses and credentials in the approved private workspace.

```bash
aws sts get-caller-identity --region "$lab_region" --query Account --output text
aws rds describe-db-instances --region "$lab_region" \
  --db-instance-identifier "$rds_instance_id" \
  --query 'DBInstances[0].{Arn:DBInstanceArn,Endpoint:Endpoint,Groups:VpcSecurityGroups}'
```

Confirm the caller account and RDS ARN against `lab_account_id` and the
approved region and instance. Confirm the endpoint uses port 3306 and the
approved `rds_sg_id` is an active security group attached to that instance.
Set `rds_endpoint` to the returned DNS name. Stop if any target differs.

From the same approved network that MySQL will use, get your current public
IPv4 from `https://checkip.amazonaws.com`. Confirm it is the public egress
address for that machine's database connection before using it. If the egress
changes or this route cannot reach the database, check with the lab owner.

```bash
operator_ipv4=$(curl -4fsS https://checkip.amazonaws.com) &&
operator_cidr=$(python3 -c '
from ipaddress import IPv4Address
from sys import argv

address = IPv4Address(argv[1])
if not address.is_global or address.is_multicast:
    raise SystemExit("Expected a public IPv4 address")
print(f"{address}/32")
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
  [[ $operator_rule_id =~ ^sgr-[0-9a-f]+$ ]]; then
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

Use the same approved route for setup and final SQL cleanup. Enter the admin
password at the MySQL prompt.

```bash
mysql --host="$rds_endpoint" --port=3306 --user="$rds_admin_user" \
  --ssl-ca="$rds_ca_bundle" --ssl-mode=VERIFY_IDENTITY --password
```

[AWS RDS MySQL TLS instructions](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/USER_ConnectToInstanceSSL.CLI.html)

Keep the recorded rule ID available through [Disposable cleanup](#disposable-cleanup).
Run the operator rule cleanup below even if setup, deployment or SQL cleanup
fails or is interrupted. If SQL cleanup cannot finish during the attempt,
record the remaining SQL objects privately, close the connection and remove
the rule. Resume cleanup later through an approved route.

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

#### Disposable cleanup

Confirm the caller identity and region, then match every target below to the
resources recorded for this attempt. Run the EB CLI commands from
`mlflow-server/`. Substitute your exact names if you changed the examples.
After a partial deployment, clean up only resources you confirmed this attempt
created.

1. Terminate the disposable environment with
   `eb terminate p26-rehearsal --region "$AWS_DEFAULT_REGION"` and confirm its
   name at the prompt. Verify it reaches `Terminated` using the recorded
   environment ID with
   `aws elasticbeanstalk wait environment-terminated --environment-ids "$environment_id"`.
   Delete the recorded saved configuration with
   `eb config delete "$template_name" --region "$AWS_DEFAULT_REGION"`.
   [EB CLI saved configuration commands](https://docs.aws.amazon.com/elasticbeanstalk/latest/dg/eb3-config.html)

   For each recorded application version created by this attempt, check that
   no other environment uses it, then delete it with
   `aws elasticbeanstalk delete-application-version --application-name mlflow-server --version-label "$version_label" --delete-source-bundle`.
   Verify the source bundle is dedicated to that version before using
   `--delete-source-bundle`.
2. Delete the four SecureStrings by exact name and confirm the returned
   `DeletedParameters` list. Check any `InvalidParameters` against the
   creation record before proceeding.

   ```bash
   aws ssm delete-parameters --names \
     /mlflow-p26-rehearsal/backend-store-uri \
     /mlflow-p26-rehearsal/auth-database-uri \
     /mlflow-p26-rehearsal/auth-admin-password \
     /mlflow-p26-rehearsal/flask-secret-key
   ```

3. Empty the disposable artifact prefix, then remove its dedicated bucket.
   The bucket removal will fail if objects remain outside that prefix or if
   the bucket contains object versions. Investigate before deleting anything
   else.

   ```bash
   aws s3 rm s3://example-p26-rehearsal-bucket/artifacts/ --recursive
   aws s3 rb s3://example-p26-rehearsal-bucket
   ```

4. Connect over the same RDS admin route and remove the two dedicated
   databases and the dedicated user. Then
   [remove and verify the temporary operator rule](#remove-the-temporary-operator-rule)
   if you created one. The separate EB instance ingress rule from step 2
   uses its own recorded ID. Revoke it if this attempt created it.

   ```sql
   DROP DATABASE mlflowp26rehearsal;
   DROP DATABASE mlflowp26rehearsalauth;
   DROP USER 'mlflowp26rehearsal'@'%';
   ```

   ```bash
   aws ec2 revoke-security-group-ingress --region "$AWS_DEFAULT_REGION" \
     --group-id "$rds_sg_id" --security-group-rule-ids "$eb_rule_id"
   ```

5. Clear the disposable client settings and credentials and remove the
   disposable checkout's `output/redeploy_check.json`. Keep the shared
   Beanstalk application, ECR image, RDS instance and sandbox roles in place.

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

Chosen: single instance, t3.small, no load balancer (a load balancer adds a fixed hourly charge and nothing in the plan needs two instances).

Observed on the existing environment `mlflow` (read-only `aws elasticbeanstalk describe-environments`, `describe-configuration-settings`, `ec2 describe-instances`, `ec2 describe-volumes`, `elbv2 describe-load-balancers`, checked 2026-11-24, us-east-1): `EnvironmentType=SingleInstance`, `InstanceType=t3.small`, `ServiceRole=LabRole`, `IamInstanceProfile=LabInstanceProfile`, one instance (`running`), one 8 GB gp3 root volume, no load balancer in the account, URL `sp-buy-mlflow.us-east-1.elasticbeanstalk.com`. This matches the values above.

Further read-only observations (2026-11-24): `GET /health` returned 200 without a login; `GET /version` returned 401 "You are not authenticated", so the running server already requires a login. The environment properties set are `MLFLOW_ARTIFACTS_DESTINATION`, `MLFLOW_SERVER_ALLOWED_HOSTS` and `MLFLOW_SERVER_CORS_ALLOWED_ORIGINS` (names only; values not read).

The table uses AWS on-demand list prices for US East (N. Virginia). The
stopped column assumes the EC2 instance is stopped and the root volume remains
provisioned at baseline gp3 performance. RDS, S3, ECR and any retained public
IPv4 address can have separate charges. The Learner Lab uses a credit budget.

| Item | Running | EC2 instance stopped |
| --- | --- | --- |
| t3.small compute | USD 0.0208 per hour | USD 0 per hour |
| Root EBS volume, 8 GiB gp3 | USD 0.08 per GiB-month × 8 = USD 0.64 per month | USD 0.64 per month while retained |
| Load balancer | None | None |

Sources: [AWS regional t3.small pricing](https://aws.amazon.com/disaster-recovery/pricing/),
[AWS regional gp3 pricing](https://docs.aws.amazon.com/emr/latest/ManagementGuide/emr-plan-storage-compare-volume-types.html),
[AWS EBS pricing](https://aws.amazon.com/ebs/pricing/), and
[AWS stopped-instance billing](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/ec2-instance-lifecycle.html#lifecycle-stopped).

Read-only commands used: `aws ec2 describe-instances --filters Name=tag:elasticbeanstalk:environment-name,Values=mlflow --query 'Reservations[].Instances[].[InstanceId,InstanceType,State.Name,BlockDeviceMappings[0].Ebs.VolumeId]'` and `aws ec2 describe-volumes --volume-ids <id> --query 'Volumes[].[Size,VolumeType]'`.
