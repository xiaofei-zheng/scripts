# LiteLLM Custom Build — APIM Key Hook

Custom LiteLLM Docker image with per-user Azure APIM Key injection.

## Problem

All users share the same `Ocp-Apim-Subscription-Key` defined in model config. We need different users/teams to use their own APIM subscription keys for cost tracking and quota isolation.

## Solution

A custom `async_pre_call_hook` that reads `apim_key` from Virtual Key metadata and injects it into the `Ocp-Apim-Subscription-Key` header before each LLM request.

```
User request (Bearer sk-xxx)
    │
    ▼
LiteLLM Auth — load Virtual Key + metadata from DB
    │
    ▼
ApimKeyHook.async_pre_call_hook()
    │  metadata has "apim_key"?
    │  YES → override Ocp-Apim-Subscription-Key header
    │  NO  → keep model config default
    │
    ▼
HTTP request to Azure APIM → LLM Provider
```

## Files

| File | Description |
|------|-------------|
| `apim_key_hook.py` | Custom hook — auto-inject `Ocp-Apim-Subscription-Key` from Virtual Key metadata |
| `Dockerfile` | Custom image based on `ghcr.io/berriai/litellm:main-latest`, injects the hook into site-packages |

## Build & Push

```bash
TAG=$(TZ='Asia/Shanghai' date +'%Y%m%d%H%M')
docker build -t primussafe/litellm:${TAG} .
docker push primussafe/litellm:${TAG}
```

## Deploy

### 1. Update ConfigMap — add `callbacks`

Add one line to `litellm_settings` in your `config.yaml`:

```yaml
litellm_settings:
  drop_params: true
  set_verbose: false
  callbacks: litellm.proxy.hooks.apim_key_hook.proxy_handler_instance  # ← add this
```

The model config `extra_headers` stays unchanged — it serves as the **default** APIM Key for users without a custom key:

```yaml
model_list:
  - model_name: gpt-4.1
    litellm_params:
      model: openai/gpt-4.1
      api_base: https://llm-api.amd.com/OpenAI
      api_key: dummy
      extra_headers:
        Ocp-Apim-Subscription-Key: "DEFAULT_APIM_KEY_HERE"
```

### 2. Update Deployment image

```bash
kubectl set image -n primus-safe deploy/litellm-deployment litellm=primussafe/litellm:${TAG}
```

## Usage

### Create a Virtual Key with custom APIM Key

**Via API:**

```bash
curl -X POST https://<litellm-url>/key/generate \
  -H "Authorization: Bearer <master_key>" \
  -H "Content-Type: application/json" \
  -d '{
    "key_alias": "User.Name@amd.com",
    "team_id": "<team_id>",
    "models": [],
    "metadata": {"apim_key": "<user-specific-apim-subscription-key>"}
  }'
```

**Via Dashboard UI:**

1. Go to **Keys** → **+ Create New Key**
2. Fill in Key Name, Models (All Team Models), Team
3. Expand **Optional Settings** → **Metadata**, enter:
   ```json
   {"apim_key": "<user-specific-apim-subscription-key>"}
   ```
4. Click **Create Key**

### Create a Virtual Key without custom APIM Key (uses default)

Simply omit `apim_key` from metadata — the hook will not intervene, and the model config's default `Ocp-Apim-Subscription-Key` will be used.

## Behavior

| Virtual Key metadata | APIM Key used | Log output |
|---------------------|---------------|------------|
| `{"apim_key": "abc123"}` | `abc123` (from metadata) | `ApimKeyHook: [User@amd.com] using METADATA apim_key: abc1****c123` |
| `{}` or no `apim_key` | Default from model config | `ApimKeyHook: [User@amd.com] no apim_key found (metadata or config)` |

## Verify

```bash
# 1. Create a test key with a fake APIM key
curl -X POST https://<litellm-url>/key/generate \
  -H "Authorization: Bearer <master_key>" \
  -H "Content-Type: application/json" \
  -d '{"key_alias":"test-verify","team_id":"<team_id>","models":[],"metadata":{"apim_key":"FAKE-KEY"}}'

# 2. Use it — should return Azure APIM 401 (proves hook overrode the default)
curl https://<litellm-url>/chat/completions \
  -H "Authorization: Bearer <returned-sk-key>" \
  -H "Content-Type: application/json" \
  -d '{"model":"gpt-4.1","messages":[{"role":"user","content":"hi"}],"max_tokens":5}'
# Expected: {"error":{"message":"...Access denied due to invalid subscription key..."}}

# 3. Check Pod logs
kubectl logs -n primus-safe deploy/litellm-deployment --tail=10 | grep ApimKeyHook
# Expected: ApimKeyHook: [test-verify] using METADATA apim_key: FAKE****-KEY

# 4. Clean up
curl -X POST https://<litellm-url>/key/delete \
  -H "Authorization: Bearer <master_key>" \
  -H "Content-Type: application/json" \
  -d '{"keys":["<returned-sk-key>"]}'
```

## Dockerfile Notes

- **Base image**: `ghcr.io/berriai/litellm:main-latest` (pre-built, includes UI)
- **Hook injection**: The hook file is copied to Python's `site-packages` path (not `/app`), because LiteLLM is pip-installed in the base image and Python resolves imports from site-packages
- **UI basePath patch**: The pre-built UI's basePath is patched from `/ui` to `/llm-gateway` via `sed` (avoids rebuilding UI which requires Google Fonts access)
- **No UI rebuild**: Skipped due to corporate proxy blocking `fonts.gstatic.com`
