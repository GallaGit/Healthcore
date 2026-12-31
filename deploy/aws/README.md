# AWS EC2 demo deploy with GitHub Actions CI/CD

> **Render stays the primary production deploy** (`render.yaml`, see [`../README.md`](../README.md)).
> This folder is an **optional DevSecOps demo**: the same single-container image
> (`deploy/single-container/Dockerfile`) deployed to one EC2 instance by a
> GitHub Actions pipeline. The Vercel frontend can point at either backend.
>
> Guía didáctica en español: [`README.es.md`](./README.es.md).

Nothing in this folder creates AWS resources by itself. The deploy job is
**off by default** and only runs on push to `main` when the repository
variable `AWS_DEPLOY_ENABLED` is `true`.

## What is in here

| Path | Purpose |
| --- | --- |
| `.github/workflows/aws-ec2-cicd.yml` | lint, tests, image build + Trivy, GHCR push, kind validation, opt-in SSM deploy |
| `.github/dependabot.yml` | weekly update PRs (uv, npm backoffice, GitHub Actions, Docker) |
| `deploy/aws/iam/github-oidc-trust-policy.json` | trust policy: only `GallaGit/Healthcore`, only `refs/heads/main`, audience `sts.amazonaws.com` |
| `deploy/aws/iam/github-deploy-policy.json` | permissions: `ssm:SendCommand` on `AWS-RunShellScript` and on instances tagged `Project=healthcore`, plus reading the command result |
| `deploy/aws/iam/ec2-instance-policy.json` | instance role add-on: read `/healthcore/*` parameters and decrypt them through SSM (attach `AmazonSSMManagedInstanceCore` too) |
| `deploy/aws/deploy.sh` | runs on the instance: Parameter Store -> `/etc/healthcore/env` (600), pull, restart, `/health` check |
| `deploy/aws/user-data.sh` | first boot of the t3.micro (Amazon Linux 2023): Docker, SSM agent, 1 GB swap |
| `deploy/k8s/` | minimal manifests, validated in CI on a temporary kind cluster |

## Pipeline

```
PR / push to main
  ├─ lint   ruff (E9,F63,F7,F82) + bash -n
  ├─ test   uv run pytest + backoffice unit tests
  ├─ image  docker build -> Trivy (SARIF to code scanning, fail on CRITICAL) -> push GHCR (main only)
  ├─ k8s    kind cluster -> kubectl apply --dry-run=server deploy/k8s
  └─ deploy (push to main AND vars.AWS_DEPLOY_ENABLED == 'true')
            OIDC -> assume IAM role -> aws ssm send-command (tag Project=healthcore)
            -> instance runs deploy.sh -> pulls ghcr.io/gallagit/healthcore-api:<sha>
```

Lint uses ruff's syntax/undefined-name rules because the full rule set and the
backoffice ESLint currently report pre-existing findings unrelated to this change.

## Costs first

* **Check your free-tier type.** AWS accounts created since mid-July 2025 are on
  the credit-based **Free plan** (credits, up to 6 months) instead of the classic
  12-month free tier. What is free depends on your account: check
  **Billing -> Free Tier** in your console before launching anything.
* **Create a Budget with a 1 USD alert before anything else** (AWS Budgets,
  zero-spend or monthly cost budget).
* Use **one t3.micro** only, 8 GB gp3 disk.
* Do **not** create: load balancer (ALB, ~16 USD/month), NAT gateway, Fargate,
  App Runner, EKS (~73 USD/month per cluster), Secrets Manager (per-secret fee).
  SSM Parameter Store standard parameters and SSM Run Command are free; GitHub
  Actions and GHCR are free for public repositories.
* **Public IPv4** addresses are billed per hour since February 2024
  (about 3.6 USD/month if not covered). Prefer the account's free allowance or
  accept that small cost knowingly.
* **Stop or terminate** the instance when the demo is over. A stopped instance
  still pays for its EBS disk. Terminate it and release any Elastic IP to pay nothing.

## Setup (CLI outline)

Replace `<ACCOUNT_ID>`, `<REGION>` (e.g. `eu-west-1`).

1. **Budget**: Billing -> Budgets -> create a monthly cost budget of 1 USD with an email alert.
2. **OIDC provider** (once per account):
   ```bash
   aws iam create-open-id-connect-provider \
     --url https://token.actions.githubusercontent.com \
     --client-id-list sts.amazonaws.com
   ```
3. **GitHub deploy role**:
   ```bash
   sed 's/<ACCOUNT_ID>/123456789012/g' deploy/aws/iam/github-oidc-trust-policy.json > /tmp/trust.json
   aws iam create-role --role-name healthcore-github-deploy --assume-role-policy-document file:///tmp/trust.json
   sed 's/<ACCOUNT_ID>/123456789012/g' deploy/aws/iam/github-deploy-policy.json > /tmp/deploy.json
   aws iam put-role-policy --role-name healthcore-github-deploy --policy-name healthcore-ssm-deploy --policy-document file:///tmp/deploy.json
   ```
4. **Instance role + profile**:
   ```bash
   aws iam create-role --role-name healthcore-ec2 \
     --assume-role-policy-document '{"Version":"2012-10-17","Statement":[{"Effect":"Allow","Principal":{"Service":"ec2.amazonaws.com"},"Action":"sts:AssumeRole"}]}'
   aws iam attach-role-policy --role-name healthcore-ec2 \
     --policy-arn arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore
   sed -e 's/<ACCOUNT_ID>/123456789012/g' -e 's/<REGION>/eu-west-1/g' deploy/aws/iam/ec2-instance-policy.json > /tmp/ec2.json
   aws iam put-role-policy --role-name healthcore-ec2 --policy-name healthcore-read-parameters --policy-document file:///tmp/ec2.json
   aws iam create-instance-profile --instance-profile-name healthcore-ec2
   aws iam add-role-to-instance-profile --instance-profile-name healthcore-ec2 --role-name healthcore-ec2
   ```
5. **Security group**: inbound TCP 80 (and 443 if you use Caddy). **No port 22**: access is through SSM.
6. **Launch** Amazon Linux 2023, t3.micro, tag `Project=healthcore`, instance profile `healthcore-ec2`, user data = `deploy/aws/user-data.sh`.
7. **Parameters** (SecureString, placeholders only here):
   ```bash
   aws ssm put-parameter --type SecureString --name /healthcore/prod/SECRET_KEY --value '<paste-yourself>'
   aws ssm put-parameter --type SecureString --name /healthcore/prod/DATABASE_URL --value '<paste-yourself>'
   # ... same for every secret listed in render.yaml, plus:
   aws ssm put-parameter --type SecureString --name /healthcore/prod/OAUTH_ISSUER_URL --value 'http://<public-ip-or-domain>'
   ```
   Store `OAUTH_JWT_PRIVATE_KEY_PEM` as-is or on one line with `\n`.
   Use different production secrets from Render if both run at the same time, or reuse them; your choice.
8. **GHCR**: after the first push on `main`, make the package `healthcore-api` **public**
   (GitHub -> Packages -> Package settings -> Change visibility). If you keep it private:
   ```bash
   aws ssm put-parameter --type String --name /healthcore/ghcr/username --value 'GallaGit'
   aws ssm put-parameter --type SecureString --name /healthcore/ghcr/token --value '<PAT with read:packages>'
   ```
9. **Repository variables** (Settings -> Secrets and variables -> Actions -> Variables):
   `AWS_ROLE_ARN=arn:aws:iam::<ACCOUNT_ID>:role/healthcore-github-deploy`,
   `AWS_REGION=<REGION>`, and finally `AWS_DEPLOY_ENABLED=true`.
10. **Verify**: re-run the workflow on `main`; the deploy job output ends with `healthy: /health answered`.
    Then `curl http://<public-ip>/health`.

Optional HTTPS: point a domain's A record to the instance, write the domain to
`/etc/healthcore/domain` on the instance (SSM session), open 443, redeploy.

## Clean up

```bash
aws ec2 terminate-instances --instance-ids <INSTANCE_ID>
```
Set `AWS_DEPLOY_ENABLED=false` first so the pipeline stops trying to deploy.
Then delete parameters, roles and the security group if you no longer need them.
