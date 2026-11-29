# Runbook

This runbook says how to create the team's cloud services in the AWS sandbox account, how to bring them back after the sandbox stops, and which checks to repeat before the demo. The MLflow server's set-up steps are in `mlflow-server/DEPLOY.md`.

Every service uses only the sandbox's own `LabRole` and `LabInstanceProfile`. Nothing creates an IAM user, role or policy. Every command is for Bash, so on Windows run them in Git Bash, not PowerShell.

## Who runs the services

| Item | Record |
| --- | --- |
| Sandbox account hosting RDS, MLflow and S3 | Richard Go's AWS Academy sandbox, region `us-east-1` |
| Who can start it | Richard Go only |
| Demo machine | Richard Go's second computer. Its checks are in the table under "Reaching RDS from each laptop" below |
| Demo-site network | `SPStudent` |
| Backup hotspot | Richard Go's phone hotspot, `Samsung Galaxy Note20 Ultra` |

Only Richard can start the sandbox, so on demo day everything depends on him. Richard may be unable to start it because he is absent or can't sign in, AWS Academy is down, or the lab's budget or session time is used up. Then Tung Shi An signs in to his own AWS Academy sandbox and rebuilds the services there:

1. Create RDS by the "RDS database" steps below, which take about 10 minutes.
2. Load the three base files with `uv run load-batch`, which takes about 11 minutes.
3. Deploy MLflow with his deploy script from #26, which pull request #158 added to the repository.

Logged runs and registered models don't carry over to his sandbox unless they're exported from Richard's first.

## RDS database

Run these once, with the AWS CLI and the sandbox credentials in `~/.aws/credentials`. Paste the credentials in fresh each session. In Git Bash, run `export MSYS_NO_PATHCONV=1` first.

1. Create a parameter group. The MLflow server's database set-up creates triggers, and RDS refuses them unless `log_bin_trust_function_creators` is on. `require_secure_transport` makes RDS refuse connections that aren't encrypted.

   ```
   aws rds create-db-parameter-group --db-parameter-group-name fraud-mysql84 --db-parameter-group-family mysql8.4 --description "Allow MLflow's triggers"
   aws rds modify-db-parameter-group --db-parameter-group-name fraud-mysql84 --parameters "ParameterName=log_bin_trust_function_creators,ParameterValue=1,ApplyMethod=immediate"
   aws rds modify-db-parameter-group --db-parameter-group-name fraud-mysql84 --parameters "ParameterName=require_secure_transport,ParameterValue=1,ApplyMethod=immediate"
   ```

2. Choose the admin password, at least 12 characters long, and keep it out of the command history:

   ```
   read -s DB_ADMIN_PASSWORD
   ```

3. Create the instance, and wait until it is ready. This takes about 10 minutes:

   ```
   aws rds create-db-instance --db-instance-identifier fraud-db --engine mysql --engine-version 8.4 --db-instance-class db.t3.micro --allocated-storage 20 --storage-type gp3 --storage-encrypted --deletion-protection --db-name fraud --master-username fraud_admin --master-user-password "$DB_ADMIN_PASSWORD" --db-parameter-group-name fraud-mysql84 --publicly-accessible --backup-retention-period 1 --no-multi-az
   aws rds wait db-instance-available --db-instance-identifier fraud-db
   aws rds describe-db-instances --db-instance-identifier fraud-db --query "DBInstances[0].[Endpoint.Address,VpcSecurityGroups[0].VpcSecurityGroupId]" --output text
   ```

   The last command prints the instance's address and its security group. Deletion protection stops anyone deleting the instance by mistake. To delete it on purpose, first turn protection off with `aws rds modify-db-instance --db-instance-identifier fraud-db --no-deletion-protection`.

4. Let your laptop reach port 3306. Find your public address with `curl -s https://checkip.amazonaws.com`, then run:

   ```
   aws ec2 authorize-security-group-ingress --group-id <security group> --protocol tcp --port 3306 --cidr <your address>/32
   ```

5. In `.env`, set `DB_HOST` to the instance's address, `DB_NAME=fraud`, `DB_USER=fraud_admin`, and `DB_PASSWORD` to the admin password. Then create the tables, and a read-only user for each engineer. Each `reader` command asks for that user's password. Give it to the engineer privately:

   ```
   uv run rds-schema tables
   uv run rds-schema reader richard
   uv run rds-schema reader spiralsky
   ```

   All three are safe to run again. Running `reader` again for the same name changes that user's password.

6. Each engineer sets `DB_USER=<name>_reader` and their own password in their `.env`, then runs `uv run rds-schema check` from their own laptop. It lists the five tables and shows that the user can only read (`GRANT SELECT`).

7. Create the user that loads batches. With the admin settings still in `.env`, run this. It asks for the new user's password:

   ```
   uv run rds-schema writer richard
   ```

   It is safe to run again, and running it again changes the password.

## Loading a batch

The base files and every later batch load with the same command. Set `DB_USER=<name>_writer` and its password in `.env`, then give the three files as URLs or paths:

```
uv run load-batch data/customers_base.csv data/orders_base.csv data/labels_base.csv
```

The files must be named `customers_<batch>.csv`, `orders_<batch>.csv` and `labels_<batch>.csv`, and `<batch>` becomes the batch ID. The command checks the files before it touches the database. It stops and changes nothing if:

- a download still fails after 3 retries
- a file is not CSV
- a column is missing or renamed
- a file has no rows

An extra column only gives a warning, and it isn't loaded.

Load `base` first, then each batch in the order it arrived, since the database treats the batch loaded last as the newest.

The command then prints, for each table, the rows added, the rows already stored and the rows rejected. Loading the same batch again is safe and adds nothing.

Run one load at a time. While a long load runs, a second load stops with MySQL's "Lock wait timeout exceeded" error, or with a duplicate-key error if both add the same row. It changes nothing, so run it again after the first one finishes.

For the base files, the counts should match the first data analysis (issue #3): 901,312 customers, 949,889 orders and 949,872 labels added, with 444 labels rejected for "no matching order" and 2 for "no matching customer". On a laptop the first load took about 11 minutes, and a rerun about 2. "Loading rules" in `docs/data-dictionary.md` lists what is rejected and why.

`docs/data-dictionary.md` explains every table and column. The schema is frozen before data loading (issue #20) starts. After that, any change to `schema.sql` needs the team's agreement first.

## Final test-window scoring

The team scores the final champion and the rule once, with `uv run final-test`. Before it, commit `config/final_test.toml` and `final_evaluation_enabled = true`. Afterwards, commit `final_evaluation_enabled = false`. Run it only with `.env` pointing at the team's MLflow server, since a run anywhere else wouldn't count as the one scoring. The steps are in `docs/final-test.md` under "Run it".

## Running a batch

`uv run run-batch` loads a batch from three URLs, retrains and reports, as the README's "Batch command" says. Set the [frozen evaluation settings](retraining.md#frozen-evaluation-for-run-batch) before the first run. For batches after the test data is unlocked, follow [Released batches](retraining.md#released-batches).

The command first prints the database host, the database name, the MLflow experiment, and the run's `etl_run_id`, which tags every MLflow run it logs. It then runs five stages. After each one it prints its time against its budget from the [decision log](decision-log.md), with `OVER BUDGET` if it overran:

1. Fetch and validate: checks which mode is running, and the frozen validation file and champion settings. It then downloads and checks the three files, and prints the batch ID and each file's row count.
2. Clean and load: cleans the batch and loads it as `uv run load-batch` does ("Loading a batch" above).
3. Read training data: reads one labelled snapshot of the training rows for the selected mode.
4. Train and log: retrains each team candidate in `retrain.team_evaluation_inputs`, compares it with the pinned registered champion (#25) on the frozen validation export, and logs it to MLflow.
5. Report: prints each table's rows before and after, the number of MLflow runs logged with this `etl_run_id`, and a link that lists them on the MLflow server.

It ends with the total time against the 180-second limit. The total starts after the settings are read, so it leaves out start-up. If a stage fails, it prints `failed after` with its time against its budget, then the total, and the command exits with status 1. A failure before the load ends leaves the database as it was. Running the command again for a batch that is already loaded adds no rows and logs new runs.

To time a run for the three-minute check (#27), rebuild the rehearsal database with the reset command from #24 (pull request #188), point `.env` at it, and time the whole command in PowerShell. The exit status it prints last must be 0:

```powershell
Measure-Command { uv run run-batch $env:CUSTOMERS_URL $env:ORDERS_URL $env:LABELS_URL | Out-Default }; $LASTEXITCODE
```

On 29 Nov 2026, runs from a laptop outside us-east-1 took between 136.2 and 414.7 seconds in total. The two best took 154.1 and 136.2 seconds. A run in the evening, when transfers to AWS in the US were slow, took 414.7 seconds. The training read took 35.6 to 208.6 seconds against its 15-second budget, and train and log took 74.0 to 176.5 seconds against 85. So a run's time depends on the speed of the laptop's route to us-east-1, and a slower network can push the total over 180 seconds. Time the run again on the demo network.

On 30 Nov 2026, after the speed-ups the decision log records that day, the same run took 96.4 seconds with the saved copies filled. With them empty it took 254.9 seconds, since the training read then took 191.2 seconds. The stage times for each run are in [the failure log](failure-log.md).

`run-batch` keeps a copy of the training rows in `output/training-cache/`. It uses the copy only when the database still holds exactly those rows, as the [decision log](decision-log.md) explains under local copies. It does the same for the validation rows, in a second file. It also keeps the champion model, and uses it only when the alias still points at the same version. A batch prints `Training rows from the local copy` or `Training rows from the database`, with how long the check took, and the same for the validation rows and the champion.

Before a demo, or on a new laptop, run `uv run warm-cache` once with the same `.env` as the batch. It saves all three copies and prints where each one came from, so the first batch doesn't have to read from the database. On demo day, check that the batch then prints `from the local copy` for the training rows, the validation rows and the champion. Run `warm-cache` again whenever a batch says it read from the database. To read every row each time, set `TRAINING_CACHE_DIR=off`. To clear the copies, delete the folder. Keep the folder on the laptop and private, since the run trusts what it finds there once the check passes.

## Daily review queue

After a batch is loaded, this command ranks its orders with the champion, which is the version of the registered model `fraud-candidate` that the alias `champion` names in MLflow. Nothing is retrained. Use the same `.env` as for loading a batch, with the `<name>_writer` user.

```
uv run review-queue <batch>
```

The first time, run `uv run rds-schema tables` with the admin settings to add the `review_queue` table. It leaves the other tables alone.

The command prints the champion's version, then:

1. The orders ranked, the orders the holdout setting holds back, and the orders without a label. The holdout setting in `config/time_split.toml` holds back orders in the locked test window, orders dated before the training data starts, and orders without a date. The champion is scored on the `orders` columns it was trained on, which scikit-learn saves with the model, so an order without a label is scored like the rest. If a model doesn't save its input columns as plain column names, the command stops with status 1.
2. The queue: each day's top K orders, where K = 250 as the [decision log](decision-log.md) sets, or all of them on a day with fewer. The queue is stored in `review_queue` with the model version. A rerun for the same batch and model version writes nothing and logs the stored queue.
3. Precision at K: the share of fraud among queued orders with a valid label. The labels are joined only after the queue is stored. Queued orders without a valid label are counted but left out of the share.

It logs one MLflow run, `review-queue-<batch>-v<version>`. The run holds the queue as a CSV with the date, country, order ID, the customer ID from the labels file and the score, plus the counts and precision at K.

- If the batch isn't loaded, or the holdout setting holds back all its orders, the command stops with status 1 and writes nothing.
- If two runs for one batch and model version overlap, the second may stop with status 1 on a duplicate key. The first one's queue stands either way.
- If MLflow fails after the queue is stored, run the command again. It writes nothing and finishes the logging.

Precision from a rehearsal only shows that the command works. Never quote it as a result.

### Who can reach port 3306

The instance has a public address, since the engineers connect from home and campus networks. Its security group lets in only:

- one rule for each engineer's current public address, each a single address (`/32`), added with step 4 of "RDS database"
- the MLflow server's Beanstalk instances, by naming their security group as the source, so the rule still holds when Beanstalk replaces an instance

The team chose this over opening port 3306 to every address, which would leave the database's login open to the whole internet with only a password in the way. A VPN or a jump host would hide the database completely, but the sandbox gives no way to keep one running between sessions.

When an engineer's address changes, add a rule for the new one. Delete the old one with `aws ec2 revoke-security-group-ingress`, using the same options as step 4. `aws ec2 describe-security-groups --group-ids <security group>` lists the rules.

The database also refuses connections that aren't encrypted, since `require_secure_transport` is on in the `fraud-mysql84` parameter group. The shared connection code encrypts and checks the RDS certificate, so nothing else needs setting up.

## Between sessions

Ending the sandbox session doesn't stop RDS. On 17 Nov it kept running and logged no events, while Beanstalk's instance was terminated and replaced. So RDS keeps spending the sandbox budget until someone stops it.

- When the next session is a day or more away, stop it with `aws rds stop-db-instance --db-instance-identifier fraud-db`.
- A stopped RDS starts again by itself after 7 days, so stop it again then.
- At the start of the next session, start RDS before anything else, as step 2 of the restart drill shows, since it takes several minutes. The MLflow server waits up to 15 minutes for it.

Before each deadline, back up the `fraud`, `mlflow` and `mlflow_auth` databases with `mysqldump`, and the artifact bucket with `aws s3 sync s3://<bucket> <folder>`. Pressing Reset in the sandbox deletes everything in it.

## Before the sandbox stops

Each machine that will run the drill, which means each engineer's laptop and the demo machine, runs `uv run redeploy-check record` once, since the drill reads the `output/redeploy_check.json` file it saves there. Each time, it logs a run and registers a new version of the `redeploy-check` model, so a second engineer's run changes nothing the first relies on. Reset deletes the recorded run and model, so after a Reset, run it again before the next drill.

For the team rebuild check (#26), run `uv run redeploy-check record` from the repository root. Then, in Bash (Git Bash or WSL on Windows), run this from `mlflow-server/`:

```bash
MLFLOW_TEAM_REDEPLOY=1 EB_ENV_NAME=mlflow SSM_PREFIX=/mlflow/ ./deploy.sh sp-buy-mlflow
```

The argument is the CNAME prefix. During a redeploy, the script checks the deployed artifact setting and keeps it. Back at the repository root, run `uv run redeploy-check verify` and `uv run log-test-run`.

In the last team redeploy, on 29 Nov 2026, a new bundle reached health Green. `verify` found the recorded run and model version unchanged, with matching predictions, and `log-test-run` logged a run. To test a first boot on a separate target, use the [disposable Quickstart](../mlflow-server/DEPLOY.md#quickstart-disposable-environment).

## Restart drill

1. Start the sandbox.
2. Check whether RDS was stopped:

   ```
   aws rds describe-db-instances --db-instance-identifier fraud-db --query "DBInstances[0].DBInstanceStatus" --output text
   ```

   If it prints `stopped`, start it, and time how long it takes to become available, since the drill's times start after that:

   ```
   aws rds start-db-instance --db-instance-identifier fraud-db
   time aws rds wait db-instance-available --db-instance-identifier fraud-db
   ```

   The MLflow server gives up if RDS isn't ready within about 15 minutes of the server's start, and may then stay down. After the sandbox expires, Elastic Beanstalk's start-up script can also wait up to 34 minutes (`sleep 2048`) before retrying, if the replacement EC2 instance booted before the sandbox was renewed. If the MLflow URL still fails once RDS is `available`, restart the server. If `describe-environment-health` shows `NoData`, reboot its EC2 instance instead. On 28 Nov, rebooting the replacement instance brought `/health` back to 200 OK in 1:35.

   ```
   aws elasticbeanstalk restart-app-server --environment-name mlflow
   # If EB health stays Warning/NoData after sandbox expiry, reboot the running mlflow EC2 instance instead:
   aws ec2 reboot-instances --instance-ids <mlflow-instance-id>
   ```
3. Straight away, run `uv run restart-drill`. It waits until RDS answers, then MLflow. Then it checks that the recorded model loads and gives its recorded predictions. It logs a run named `restart-drill` with the times, tagged `purpose=restart-drill` so searches for model runs can skip it. It prints the time from its own start to each step, and gives up after 30 minutes.
4. Add a row to "Drill results" below. Give the RDS start-up wait from step 2 its own column, not added to the other times.

### Drill results

Times are minutes and seconds from the start of `uv run restart-drill`, so 1:04 is one minute and four seconds. The RDS start-up wait is the time that `time aws rds wait db-instance-available` printed in step 2, before the drill started. These results are also in [the failure log](failure-log.md), next to the #29 rehearsals.

| Date | RDS stopped for | RDS start-up wait | RDS answers | MLflow answers | Model check passes | Total | MLflow run |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 17 Nov 2026 | Not stopped | None | 0:06 | 0:47 | 0:58 | 1:04 | Logged |
| 26 Nov 2026 | 2:06 (16:34 to 18:40 SGT) | 6:13 | Failed, since port 3306 was blocked for the laptop's changed address | 200 OK before the drill | Not reached | Timed out at 29:58 | None |
| 28 Nov 2026 | Started by itself when the sandbox was renewed | None, already `available`. The Beanstalk reboot took 1:35 | 0:06 | 0:07 | 0:28 | 0:34 | Logged |

- On 17 Nov, ending the session terminated the MLflow server's Beanstalk instance, and Beanstalk launched a new one about a minute before the drill. That minute isn't in the times. The drill ran from Richard Go's laptop, and the network wasn't recorded.
- On 26 Nov, `fraud-db` had been stopped for 2:06 and took 6:13 to become `available`. The drill then timed out, since the laptop's public address had changed. Adding a `/32` rule for the new address to the RDS security group fixed it.
- On 28 Nov, after the sandbox expired and was renewed, rebooting the replacement MLflow EC2 instance brought `/health` back in 1:35. `uv run restart-drill` then finished in 0:34 from Richard Go's laptop, on a network that wasn't recorded.

Start on demo day **at least 30 minutes before the demo**. The slowest measured cold start adds up to 8:52: the 6:13 RDS start-up wait, the 1:35 MLflow EC2 reboot if the server is stuck waiting after the sandbox expired, and the slowest drill total of 1:04. On top of that is a **21-minute safety margin** for updating the demo network's port 3306 rule and running the pre-demo checklist again. Start 60 minutes early when possible, as "Demo day" below recommends.

## Demo day

- The day before, end and start the sandbox, run the drill, and change nothing afterwards. Note the image tag in `mlflow-server/Dockerrun.aws.json`, so the version that worked can be deployed again. Keep RDS running from then until the demo is over.
- Before any drill or live query on the demo-site network or the backup hotspot, let that network reach port 3306. Without the rule, the drill waits 30 minutes and then fails. Find the address with `curl -s https://checkip.amazonaws.com`, and add it with the `aws ec2 authorize-security-group-ingress` command from step 4 of "RDS database". The hotspot's address changes between sessions and can change during one, so add its rule each time. If the drill hangs at the RDS step, check the address again and add its rule. Afterwards, remove each rule with `aws ec2 revoke-security-group-ingress`, as "Who can reach port 3306" says.
- Start the sandbox at least an hour early. Run `uv run restart-drill` from the demo machine, and from Richard Go's laptop, which is the spare.
- Just before presenting, click Start Lab again. This resets the session timer, so the session can't end during the demo.
- Have a fallback ready: a recording of the MLflow web UI, and a copy of the champion model on the demo laptop.

## Reaching RDS from each laptop

Each laptop runs `uv run restart-drill` once on the demo-site network and once on the backup hotspot, after adding that network's port 3306 rule (see "Demo day"). To fill a cell, write the date, the network's name and the MLflow run ID that `restart-drill` prints, so the result can be checked later.

| Laptop | Demo-site network | Backup hotspot |
| --- | --- | --- |
| Richard Go's laptop | Reached RDS and MLflow, tested before 25 Nov 2026 | Reached RDS and MLflow, tested before 25 Nov 2026 |
| Richard Go's second computer, the demo machine | Not tested | Not tested |
| Tung Shi An's laptop | Not recorded | Not recorded |

## Sandbox budget

At every sprint review, open the sandbox's start page, note the budget used and the budget left, and add a row here. If what is left wouldn't last until the release, stop the services between work sessions.

| Sprint review | Used | Remaining |
| --- | --- | --- |
| Sprint 2, 24 Nov 2026 | $15 of $50 | About $35 |

## Rehearsal reset and practice batches

Follow the [rehearsal procedure from #24](rehearsal-batches.md#rebuilding-the-rehearsal-environment-reset-command). It picks the separate rehearsal database and experiment with the settings from #2, rebuilds them from the three base CSVs, and serves made-up batches from a private bucket. The live helper keeps the signed links working after it exits, and prints the command that removes them. Run that command once you have used the links, in the same signing session.

## Champion alias move and rollback

Follow the [champion rollback procedure](champion.md#move-the-alias-and-roll-back), with a signed-in MLflow client, and make one authorised registry change at a time. The [drill on the kept trial models](champion.md#verified-retained-trial-rollback) records the earlier swap of v1 and v2 and how it was undone. Check the [current alias decision](decision-log.md#d15-07--retain-v5-and-v6-and-record-extra-trees-v4) before any change to the team registry.

To rehearse on a separate local registry, follow the [steps to import the approved pair and read back the aliases](champion.md#rehearse-the-approved-pair-in-a-local-registry). They need checked originals of both approved model files. To try reloading the packaged pipeline on its own, on frozen data, use the [local reload command](feature-pipeline.md#verify-a-real-local-fit-and-reload).

## Pre-demo checklist

Run this once during a rehearsal, and again 30 minutes before the stakeholder demo. Each step says what a pass looks like. Stop at the first step that fails, and fix it before going on. The commands are for PowerShell, from the repository root. Record each timed rehearsal and its stage times in [the failure log](failure-log.md).

1. **The sandbox is started.** Start it on the sandbox's start page, paste its fresh credentials into `~/.aws/credentials`, then run `aws sts get-caller-identity`. It passes when it prints the sandbox's account.
2. **RDS is running.** `aws rds describe-db-instances --db-instance-identifier fraud-db --region us-east-1 --query 'DBInstances[0].DBInstanceStatus' --output text` prints `available`.
   - If it prints `stopped`, run `aws rds start-db-instance --db-instance-identifier fraud-db --region us-east-1`.
   - If it prints `stopping`, wait until it prints `stopped`, then run the start command.
   - After starting it, or if it prints `starting`, run `aws rds wait db-instance-available --db-instance-identifier fraud-db --region us-east-1`.
3. **Elastic Beanstalk is healthy.** `aws elasticbeanstalk describe-environments --application-name mlflow-server --environment-names mlflow --region us-east-1 --query 'Environments[0].[Status,Health]' --output text` prints `Ready` and `Green`.
4. **Each laptop reaches RDS.** On every engineer's laptop, `uv run rds-schema check` prints `Connected to`, then the database's tables. A time-out means that laptop's address is missing from the security group. To add it, find the address with `curl.exe -s https://checkip.amazonaws.com`, and the security group with `aws rds describe-db-instances --db-instance-identifier fraud-db --region us-east-1 --query 'DBInstances[0].VpcSecurityGroups[0].VpcSecurityGroupId' --output text`. Then run `aws ec2 authorize-security-group-ingress --group-id <security group> --protocol tcp --port 3306 --cidr <address>/32 --region us-east-1`.
5. **Each laptop points at the expected database and experiment, and its MLflow login works.** On every engineer's laptop, this prints the database host, name and user, the MLflow server and experiment, and the experiment's ID. It prints no password, logs nothing, and gives up within a minute if the server doesn't answer:

   ```powershell
   uv run python -c "import os, mlflow; os.environ.setdefault('MLFLOW_HTTP_REQUEST_MAX_RETRIES', '2'); os.environ.setdefault('MLFLOW_HTTP_REQUEST_TIMEOUT', '10'); from mlops_fraud_prediction_ca1.config import load_settings; s = load_settings(); print(s.db_host, s.db_name, s.db_user, s.mlflow_tracking_uri, s.mlflow_experiment_name); mlflow.set_tracking_uri(s.mlflow_tracking_uri); print(mlflow.get_experiment_by_name(s.mlflow_experiment_name).experiment_id)"
   ```

   In a rehearsal, the database is `rehearsal` and the experiment's name starts with `rehearsal`, as the reset command from #24 requires (pull request #188). At the demo, they are `fraud` and `fraud-prediction`. The host is `fraud-db`'s endpoint for both. The laptop that runs `uv run run-batch` uses a `<name>_writer` user, since a `<name>_reader` user can't load rows. An error with `error code 401` or `You are not authenticated` means the MLflow login is wrong. `'NoneType' object has no attribute 'experiment_id'` means the experiment doesn't exist.
6. **No secret reaches the rehearsal logs or MLflow records.** During one rehearsal, save the output of `uv run run-batch` to `output/rehearsal-pipeline.log` with `tee`, and save the exported Prefect flow-run logs to `output/rehearsal-prefect.log`. Then check both files and every MLflow run in the rehearsal experiment, without printing any secret:

   ```powershell
   uv run python -c "import os, pathlib, mlflow; os.environ.setdefault('MLFLOW_HTTP_REQUEST_MAX_RETRIES', '2'); os.environ.setdefault('MLFLOW_HTTP_REQUEST_TIMEOUT', '10'); from mlops_fraud_prediction_ca1.config import load_settings; s = load_settings(); secrets = [x for x in (s.db_password, s.mlflow_tracking_password) if x]; logs = [pathlib.Path(p) for p in ('output/rehearsal-pipeline.log', 'output/rehearsal-prefect.log')]; missing = [str(p) for p in logs if not p.exists()]; assert not missing, f'missing logs: {missing}'; mlflow.set_tracking_uri(s.mlflow_tracking_uri); exp = mlflow.get_experiment_by_name(s.mlflow_experiment_name); assert exp is not None; runs = mlflow.search_runs(experiment_ids=[exp.experiment_id]); log_hits = sum(sum(x in p.read_text(errors='ignore') for x in secrets) for p in logs); mlf_hits = sum(any(x in str(v) for x in secrets) for v in runs.to_numpy().ravel()); print('password_hits:', log_hits, mlf_hits)"
   ```

   It passes only when it prints `password_hits: 0 0`. Delete the saved log files after recording the pass, and never commit files under `output/`.

7. **The saved copies are filled and used.** Run `uv run warm-cache` with the demo `.env`. It prints `from the local copy` for the training rows, the validation rows and the champion, and it passes when a second run prints that too.
   - The first run on a laptop prints `from the database` and takes one to four minutes. So does a run after anything other than a new batch changes a training row.
   - A new batch with orders inside the training window prints `from the local copy and new rows`, and takes only a few seconds more.

   Keep `output/training-cache/`, and never delete it.
8. **A timed run stays inside the limit on the demo network.** Set `TRAINING_CACHE_DIR` to a folder of its own, such as `output/training-cache-rehearsal`. The demo's folder holds one copy for each window, so a rehearsal on the `rehearsal` database would replace the copies from `fraud`, and the demo would start with nothing saved. Then run `uv run warm-cache` once, and `uv run run-batch` with a rehearsal batch. Record the stage times and the network's name in [the failure log](failure-log.md). It passes when the total is under 180 seconds.

Never open, download or test the first real batch's URLs before the demo, in this checklist or anywhere else. The first thing to read them is `uv run run-batch` at the demo.
