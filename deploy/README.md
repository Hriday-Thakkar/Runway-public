# Deploying Runway

A push to `main` builds two images (`backend`, `web`), pushes them to this project's GitLab
container registry and updates the VM (`build_and_push` and `deploy` in `.gitlab-ci.yml`). The job
signs in with a GitLab ID token through Workload Identity Federation; no key is stored anywhere.

| | |
|---|---|
| URL | https://34-9-105-205.sslip.io (`sslip.io` is a free third-party DNS name for the IP) |
| Google Cloud project | `cs639-p4-513200` (number `394253037553`) |
| VM | `runaway-vm`, `us-central1-a`, `e2-medium`, Ubuntu 24.04, 30 GB |
| Static IP | `runaway-static-ip`, `34.9.105.205` |

## One-time setup

Run on a laptop, signed in with an account that has access to the project.

```bash
P=cs639-p4-513200
Z=us-central1-a
VM=runaway-vm
N=394253037553
REPO=cdis/cs/courses/aicoding/fa26/student-repos/final-project/project-39-runway
VM_SA=runway-vm@$P.iam.gserviceaccount.com
DEPLOY_SA=gitlab-deployer@$P.iam.gserviceaccount.com
```

### 1. APIs

```bash
gcloud services enable iam.googleapis.com iamcredentials.googleapis.com sts.googleapis.com \
  iap.googleapis.com oslogin.googleapis.com aiplatform.googleapis.com --project $P
```

### 2. The VM's own identity (for Vertex AI)

The VM stops for a minute; the static IP stays.

```bash
gcloud iam service-accounts create runway-vm --project $P
gcloud projects add-iam-policy-binding $P --member=serviceAccount:$VM_SA \
  --role=roles/aiplatform.user --condition=None
gcloud compute instances stop $VM --zone $Z --project $P
gcloud compute instances set-service-account $VM --zone $Z --project $P \
  --service-account=$VM_SA --scopes=cloud-platform
gcloud compute instances start $VM --zone $Z --project $P
```

### 3. The deploy identity and Workload Identity Federation

The condition accepts tokens only from this repository's protected `main` branch, so `main` must be
protected in GitLab (Settings, Repository, Protected branches).

```bash
gcloud iam workload-identity-pools create gitlab --location=global --project $P
gcloud iam workload-identity-pools providers create-oidc gitlab --location=global --project $P \
  --workload-identity-pool=gitlab --issuer-uri=https://git.doit.wisc.edu/ \
  --allowed-audiences=https://git.doit.wisc.edu \
  --attribute-mapping='google.subject=assertion.project_id + ":" + assertion.ref,attribute.project_path=assertion.project_path' \
  --attribute-condition="assertion.project_path == '$REPO' && assertion.ref == 'main' && assertion.ref_protected == 'true'"
gcloud iam service-accounts create gitlab-deployer --project $P
for ROLE in compute.osAdminLogin iap.tunnelResourceAccessor compute.viewer; do
  gcloud projects add-iam-policy-binding $P --member=serviceAccount:$DEPLOY_SA \
    --role=roles/$ROLE --condition=None
done
# Needed to sign in to a VM that runs as a service account.
gcloud iam service-accounts add-iam-policy-binding $VM_SA --project $P \
  --member=serviceAccount:$DEPLOY_SA --role=roles/iam.serviceAccountUser
gcloud iam service-accounts add-iam-policy-binding $DEPLOY_SA --project $P \
  --role=roles/iam.workloadIdentityUser \
  --member="principalSet://iam.googleapis.com/projects/$N/locations/global/workloadIdentityPools/gitlab/attribute.project_path/$REPO"
```

### 4. Sign-in to the VM: OS Login, and SSH only through Google's proxy

Anyone who then needs SSH needs the roles "IAP-secured Tunnel User", "Compute OS Admin Login" and
"Service Account User" (the project owner has them).

```bash
gcloud compute instances add-metadata $VM --zone $Z --project $P --metadata enable-oslogin=TRUE
gcloud compute firewall-rules create allow-ssh-from-iap --project $P \
  --allow=tcp:22 --source-ranges=35.235.240.0/20
# Check that this works before removing the open rules.
gcloud compute ssh $VM --zone $Z --project $P --tunnel-through-iap --command 'sudo true && echo ok'
gcloud compute firewall-rules delete default-allow-ssh default-allow-rdp --project $P
```

### 5. On the VM

Install Docker, then create `/srv/app/.env` from `deploy/env.template`. The database password is
generated on the VM and written straight into the file (readable by root only), so nobody has to
type, see or send it. Run from the repository root:

```bash
gcloud compute ssh $VM --zone $Z --project $P --tunnel-through-iap \
  --command 'curl -fsSL https://get.docker.com | sudo sh'
gcloud compute ssh $VM --zone $Z --project $P --tunnel-through-iap --command '
set -eu
sudo mkdir -p /srv/app
if sudo test -e /srv/app/.env; then echo ".env exists, left alone"; exit 0; fi
sudo install -m 600 /dev/null /srv/app/.env
sudo tee /srv/app/.env >/dev/null
sudo sh -c "sed -i \"s/^MYSQL_PASSWORD=\$/MYSQL_PASSWORD=\$(openssl rand -hex 24)/\" /srv/app/.env"
' < deploy/env.template
```

Never paste the file's contents into a chat, an AI session or the repository.

## After the first deploy

On the VM, in `/srv/app`:

```bash
sudo docker compose ps
sudo docker compose exec api python scripts/smoke_llm.py   # a few real model calls

# Load the demo student (see the root README for the accounts).
printf 'Demo password: '; read -rs SEED_STUDENT_PASSWORD; echo; export SEED_STUDENT_PASSWORD
sudo --preserve-env=SEED_STUDENT_PASSWORD docker compose exec -e SEED_STUDENT_PASSWORD api \
  python scripts/seed_demo.py
unset SEED_STUDENT_PASSWORD
```

## Day to day

- Logs: `sudo docker compose logs --tail=100 api` (or `worker`, `web`).
- The containers restart by themselves after a reboot.
- Roll back: re-run the `deploy` job of an earlier pipeline with the variable `FORCE_DEPLOY=1`.
  Without it the job refuses ("older than the deployed pipeline"), so a late-finishing older
  deploy cannot overwrite a newer one. Database migrations are not undone, so a rollback past a
  migration leaves the API unable to start.
- Back up the database:
  `sudo docker compose exec mysql sh -c 'MYSQL_PWD="$MYSQL_PASSWORD" mysqldump --no-tablespaces -u runway runway' > backup.sql`
- Never run `docker compose down -v`: it deletes the database and the certificates.
- Cost: the VM and the model calls are billed to the project's credit.
