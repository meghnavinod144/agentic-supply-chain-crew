# Putting the crew online with Azure Container Apps

The goal is one https link that colleagues open in any browser, create an account on (name,
email and password), and use. It should cost close to nothing, and it shouldn't be able to
run up a surprise bill.

Azure's screens change over time, so a button may be named slightly differently from what's
written here. If something doesn't match, stop and ask rather than guessing.

## How it fits together

```mermaid
flowchart LR
    push[You push to GitHub] --> build[GitHub Actions builds the container<br/>free]
    build --> ghcr[(GitHub Packages<br/>ghcr.io, free)]
    ghcr --> aca[Azure Container Apps<br/>scale to zero]
    visitor([Colleague's browser]) -->|https link + account sign-in| aca
    aca -->|Live AI| gemini[(Gemini free tier)]
```

This route skips Azure's paid container registry (about $5 a month) by using GitHub's free one.

## Costs, and how they're kept low

| Item | Cost |
|---|---|
| Container Apps | Free monthly allowance per subscription: 180,000 vCPU-seconds, 360,000 GiB-seconds and 2 million requests. At 0.5 vCPU and 1 GiB, that's roughly 100 busy hours a month. With minimum replicas at 0, an unused app costs nothing |
| Container registry | GitHub Packages, free for public images |
| Database | SQLite inside the container, no charge. It resets to the sample factory on every restart, which is what a demo wants |
| Logs | Choose not to save logs, or keep them small |
| AI | Your Gemini free tier, with at most `SCM_MAX_LIVE_RUNS_PER_DAY` Live AI runs a day |

These figures come from Azure's published prices when this project was researched. Check
Azure's current pricing before you rely on them.

**Important:**
- Azure's free account gives credit for 30 days, then needs upgrading to pay-as-you-go.
  Pay-as-you-go has **no spending cap**, so the protections are:
  - a budget alert, which emails you but doesn't stop spending, and its data can lag a day
  - max replicas of 1 and minimum replicas of 0
  - the daily Live AI cap and the sign-in
- If the app scales to zero while a run is waiting for approval, that run is lost and the
  sample factory resets. Keep the page open during a demo, or just run the crew again.

## Step by step

### 1. Publish the container (once the GitHub repository exists)
1. Push the project to GitHub. The **build website container** job runs automatically.
2. On GitHub, open your profile, then **Packages**, then the new package, then
   **Package settings**. Set its visibility to **Public**, so Azure can fetch it without a
   password. The container holds code only, no secrets.

### 2. Create the Azure account
1. Sign up at azure.microsoft.com with your **personal** email, not your work one, and enter
   your card yourself.
2. Create a **resource group** called `agentic-crew-rg`, in a region near you such as
   Central India.
3. Create a **budget** on that resource group, with alerts at $1, $5 and $10.

### 3. Create the Container App
In the Azure portal, choose **Create a resource**, then **Container App**:

| Setting | Value |
|---|---|
| Resource group | `agentic-crew-rg` |
| Name | `agentic-supply-chain-crew` |
| Environment | Create new, using the **Consumption** plan, and choose not to save logs if offered |
| Image source | Other container registries, public |
| Image | `ghcr.io/<your-github-username>/agentic-supply-chain-crew:latest` |
| CPU and memory | 0.5 vCPU, 1 GiB |
| Ingress | Enabled, accepting traffic from anywhere, target port **7860** |
| Scale | Minimum replicas **0**, maximum replicas **1** |

Keep maximum replicas at 1. The app keeps its run tracking and sign-in lockouts in memory,
and two copies wouldn't share them.

### 4. Add the hidden settings
In the Container App, open **Secrets** and add:

| Secret name | Value |
|---|---|
| `google-api-key` | Your Gemini key |
| `session-secret` | A long random value. You can make one in Terminal with `openssl rand -hex 32` |

Then add these **environment variables** to the container:

| Name | Value |
|---|---|
| `GOOGLE_API_KEY` | Reference to the secret `google-api-key` |
| `SCM_SESSION_SECRET` | Reference to the secret `session-secret` |
| `SCM_MAX_LIVE_RUNS_PER_DAY` | `5` |
| `SCM_COOKIE_SECURE` | `1` |

### 5. Keep accounts across restarts (recommended)
Accounts are stored in a small database file. Inside the container, that file is wiped each
time the app restarts or scales to zero, so everyone would have to create their account again.
To keep accounts:
1. Create a **Storage account** in `agentic-crew-rg` with **Azure Files**, and a file share
   called `accounts`. A few MB of storage costs very little, but check the price shown.
2. In the Container Apps environment, add the file share as **Azure Files storage**.
3. In the Container App, add a **volume** from that storage, mounted at `/mnt/accounts`.
4. Add the environment variable `SCM_ACCOUNTS_DB` = `/mnt/accounts/accounts.db`.

The sample factory still resets on restart, which is what a demo wants.

**Sign-up is open:** anyone with the link can create an account. The protections are the
daily Live AI cap, sign-in lockout after repeated failures, and the fact that only sample data
exists. Create your own account first, because the first account becomes the owner.

### 6. Open the link
The Container App's overview shows an **Application URL**, starting with `https://`.
That's the link for your colleagues. The first visit after a quiet spell can take a little
while, because the app is waking up.

### 7. Turning it off
To stop all costs between interviews, set maximum replicas to 0, or delete the resource
group. Deleting can't be undone, but the container is safe on GitHub.
