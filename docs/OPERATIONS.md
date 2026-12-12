# Operations

## First deployment

1. Apply strata's dev environment; note its state bucket.
2. `terraform apply -var strata_state_bucket=<bucket>` in `infra/terraform/envs/dev`
   with no `image_tag`: this creates the ECR repository and the secret only.
3. Build and push the image:
   ```bash
   GH_TOKEN=$(gh auth token) docker build --secret id=github_token,env=GH_TOKEN -t <ecr>:<tag> .
   docker push <ecr>:<tag>
   ```
4. Apply again with `-var image_tag=<tag>`.
5. Invoke the planner by hand for one source:
   `aws lambda invoke --function-name trawl-dev-plan --payload '{"sources":["greenhouse"]}' out.json`
6. Run strata's cycle and check `mart_ops__source_health`.
7. Only then set `schedule_enabled = true`.

## Reading outcomes

`ops.unit_outcome@v1` has one row per unit per run. In the warehouse:

| symptom | likely cause | action |
|---|---|---|
| `BLOCKED`, reason `HTTP 999` / `redirected to login` | LinkedIn rate limiting | lower `rate_limits.hosts.linkedin.com`, fewer terms per run |
| `BLOCKED`, `cloudflare challenge` on indeed | no browser, or browser fingerprinted | ensure `TRAWL_BROWSER=1` on the board worker |
| `BLOCKED`, `naukri ... recaptcha` | Naukri rotated client headers | update `sources.naukri.headers` in the secret |
| `FAILED`, `SourceBroken` | the site changed its markup or API | fix the source; add the new response as a fixture |
| `EMPTY` flagged `suspected_silent_block` | zero results where history says otherwise | check the source by hand with `trawl try` |
| many `deadline` stops | units too big for the timeout | lower `max_details`, split searches, raise the timeout |
| high `http_429_count` | rate too high for the host | lower that host's rate |

## Dead letters

A message reaches a DLQ only when its unit's outcome could not be published
(landing zone unreachable, IAM, a bug) or the message was malformed. Read it,
fix the cause, then redrive from the console or
`aws sqs start-message-move-task --source-arn <dlq-arn>`.
Redriving is safe: re-runs publish identical batches.

## Rotating source settings

Edit the `trawl-dev/sources` secret. Workers pick it up within five minutes.
