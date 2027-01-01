# Agent integrations

Use this guide to submit email from Open WebUI with Open Terminal (the
terminal integration), or from OpenClaw.  Both can use the same deterministic
command and the existing HTTP API.  No gateway code changes are required.

## Prerequisites

- A working HTTP-to-SMTP deployment (see [the README](../../README.md)).
  The published image is `ghcr.io/wesley-dean/http-to-smtp:1.0.0`.
- A configured API bearer token and at least one authorized recipient alias
  (for example, `wes` and `me`).  Keep explicit addresses disabled unless needed.
- An execution environment with Bash, jq, curl, and access to an
  operator-controlled HTTPS submission endpoint.
- Operator authorization for the agent and the intended action.

## Separate credentials from the agent

~~~text
Open WebUI Terminal or OpenClaw execution host
    |
    | HTTPS, recipient + subject + body
    v
Restricted submission proxy (injects API bearer token)
    |
    | authenticated API request
    v
HTTP-to-SMTP (holds SMTP credentials)
    |
    v
SMTP relay
~~~

A skill is an instruction, not a security boundary.  An agent with general
shell access can inspect its own environment, readable files, and processes.
A shell wrapper that reads a token accessible to that same account does not
isolate the token from the agent, even if it never prints the value.

Keep the API token in the gateway's configuration and in a separate trusted
adapter or proxy, and keep the SMTP credentials only in the gateway.  Do not
put either secret in the agent's environment, workspace, skill, model
configuration, command arguments, Docker labels, or terminal history.
Do not give an agent Docker administrative access or access to the proxy's
configuration or management interface.

### Example: restricted Traefik submission route

This example assumes Traefik v3, an existing HTTPS gateway endpoint, and a
dedicated private entry point reachable only from authorized execution
workloads.  Add a separate DNS name and certificate for the submission route.
The original gateway URL must remain protected by bearer authentication.

Use Traefik's [file provider](https://doc.traefik.io/traefik/reference/dynamic-configuration/file/)
to load the following example from a protected, read-only configuration file.
Replace both hostnames, the entry point, and the example source addresses.
Provision the certificate and upstream trust chain through your existing TLS
configuration.  The operator replaces the bearer placeholder with exactly
the token configured on the gateway; never commit the populated file.

~~~yaml
http:
  routers:
    email-submit:
      entryPoints:
        - mail-private
      rule: "Host(`mail-submit.example.com`) && Path(`/v1/messages`) && Method(`POST`)"
      tls: {}
      middlewares:
        - email-submit-callers
        - email-submit-rate
        - email-submit-auth
      service: email-submit-api

  middlewares:
    email-submit-callers:
      ipAllowList:
        sourceRange:
          - "192.0.2.10/32"
          - "192.0.2.11/32"
    email-submit-rate:
      rateLimit:
        average: 6
        period: 1m
        burst: 2
    email-submit-auth:
      headers:
        customRequestHeaders:
          Authorization: "Bearer REPLACE_WITH_GATEWAY_TOKEN"

  services:
    email-submit-api:
      loadBalancer:
        passHostHeader: false
        servers:
          - url: "https://mail-api.example.com"
~~~

The route matches only the submission method and path.  The header middleware
replaces any caller-supplied Authorization header.  The separate upstream
hostname must resolve to the actual API route, not back to this submission
router.  Keep certificate and hostname verification enabled on both HTTPS
hops.  The rate limit is an example per-proxy-instance control, not a durable
global quota.  Apply body, concurrency, and timeout limits appropriate to the
gateway's configured policy.  Do not configure retries on this route.

The IP allowlist is a supplemental restriction, not cryptographic workload
authentication.  If NAT, Swarm ingress, or another proxy obscures the source
address, do not assume the example identifies the caller.  Restrict entry
point access at the network boundary to the intended workload identities,
verify effective source addresses, and prefer authenticated workload
connections (for example, mutual TLS managed by trusted infrastructure) where
available.  Do not trust client-supplied forwarding headers or permit other
workloads to inherit the same access through a shared address.  If you cannot
establish those controls, use a separately authenticated trusted adapter
instead of exposing this credential-injecting route.

Anyone who can access the submission route can exercise its delegated mail
authority, without learning the bearer token.  Keep aliases narrow, limit
rates, and require an operator-approved send policy or confirmation outside
the model where appropriate.  Disable logging of headers, request bodies,
and attachments.  Rotate the token in both the gateway and trusted proxy.

References: [Traefik headers](https://doc.traefik.io/traefik/master/reference/routing-configuration/http/middlewares/headers/)
and [IP allowlist](https://doc.traefik.io/traefik/reference/routing-configuration/http/middlewares/ipallowlist/).

## Install the shared command

On each authorized execution machine or container, install the following
example as `/usr/local/bin/send-email` (mode 0755), owned by the administrator
and not writable by the agent.  Bake it into the execution image or mount it
read-only for disposable containers.  Replace the example endpoint with the
restricted submission route.  No token is required in this execution
environment.

~~~bash
#!/bin/bash
set -euo pipefail
export PATH=/usr/bin:/bin

if [[ "$#" -ne 3 ]]; then
    printf '%s\n' 'Usage: send-email RECIPIENT SUBJECT BODY' >&2
    exit 2
fi

jq -cn --arg recipient "$1" --arg subject "$2" --arg body "$3" \
    '{recipient: $recipient, subject: $subject, body: $body}' |
    curl --disable --silent --show-error --fail-with-body \
        --proto '=https' --connect-timeout 10 --max-time 180 \
        --header 'Content-Type: application/json' \
        --data-binary @- https://mail-submit.example.com/v1/messages
~~~

This example requires curl 7.76.0 or newer for `--fail-with-body`.
The command fixes the destination, maps exactly three arguments to JSON,
does not follow redirects, and makes no automatic retries.  The gateway
enforces the recipient policy independently.  Command arguments and tool
transcripts may expose message content; do not use this example for
confidential material without reviewing local logging and process visibility.
A timeout or nonzero exit code is not proof that a message was not accepted.

### Verify before sending

From the authorized execution environment, check the dependencies
and submit an intentionally incomplete request directly to the restricted
route.  This cannot submit mail through the documented API contract.

~~~bash
command -v bash jq curl
curl --disable --silent --show-error --include \
    --header 'Content-Type: application/json' \
    --data '{}' https://mail-submit.example.com/v1/messages
~~~

Expect HTTP 422 and `invalid_message`.  HTTP 401 indicates a token or routing
problem.  From an unauthorized execution environment, the route should be
unreachable or reject the request before it reaches the API; verify this
with the same incomplete JSON.  Verify as an operator that direct gateway
requests without a token return 401.  Do not use the health endpoint as
evidence of SMTP connectivity.

Once these checks pass, deliberately send ONE test message to your own
authorized alias.  This command sends real mail if accepted.

~~~bash
/usr/local/bin/send-email 'me' 'Integration test' 'This is a test.'
~~~

Expect JSON with `status` equal to `accepted`, `code` equal to `smtp_accepted`,
and a request ID.  Confirm arrival separately; acceptance is not mailbox
delivery.

## Configure Open WebUI (Open Terminal)

1. Install or connect Open Terminal following the
   [Open Terminal documentation](https://docs.openwebui.com/features/open-terminal/).
   Use the execution machine/container to which you installed the command,
   not necessarily the Open WebUI server.
2. In Open WebUI, open Settings and locate Integrations under Capabilities.
   Add the Open Terminal connection under Machines.  Enter the terminal
   service URL and its own connection credential in the admin settings,
   select Bearer authentication, and limit access to authorized users.
   This terminal credential is unrelated to the mail API token.  Leave
   optional Open WebUI access from the terminal disabled unless needed.
3. In a chat, choose that machine.  Check that the selected model has
   native function calling and the machine capability enabled.
4. Create an Open WebUI skill in Workspace > Skills.  Use the name
   `send-email` and description "Submit one authorized plain-text email."
   Copy the Markdown body (everything after the YAML frontmatter) from
   [the example skill](openclaw/SKILL.md) into the skill content.
   Save it, grant access only to authorized users, and activate it in the
   chat.  On versions without Skills, use the same instructions in a
   dedicated model's system prompt.
5. Ask "Send me an email about writing a script that sends email."
   Review the recipient alias, subject, and body, and authorize the
   actual send.  The model should invoke the terminal execution tool
   using the fixed command, not merely display a command in chat.

UI names vary across releases; see the official
[connection guide](https://docs.openwebui.com/features/open-terminal/setup/connecting/)
and [skill guide](https://docs.openwebui.com/features/open-terminal/use-cases/advanced-workflows/).
A model that cannot reliably invoke tools may not perform this workflow.

## Configure OpenClaw

1. Install the shared command on the host where OpenClaw's exec tool
   actually runs.  This may be its gateway container, a sandbox, or a
   paired node.  Installing it on the model server alone is insufficient.
   A paired node running a dedicated unprivileged account is one option.
2. In the configured agent workspace (usually `~/.openclaw/workspace`),
   create `skills/send-email/` and copy the supplied
   [SKILL.md](openclaw/SKILL.md) there.  For a containerized gateway, mount
   the skill file in the workspace that the gateway actually sees.

   ~~~bash
   # Run from the http-to-smtp repository checkout; change the workspace
   # path if the agent uses a different workspace.
   mkdir -p ~/.openclaw/workspace/skills/send-email
   cp doc/integrations/openclaw/SKILL.md \
       ~/.openclaw/workspace/skills/send-email/SKILL.md
   openclaw skills info send-email
   ~~~

   Ensure any configured skill allowlist includes the skill.  Start a
   fresh conversation so the updated skill is available.
3. Use the existing sandbox/execution policy.  If using a paired node,
   select it as the execution host (replace the example node name,
   and use an authorized chat session):

   ~~~text
   /exec host=node node=mail-node
   ~~~

   Inspect the effective execution and host approval policies.  Use
   allowlist or approval-based execution, granting only the narrow
   command where necessary.  Review the actual command and arguments
   before approval.  Do not enable unrestricted shell execution, add
   general-purpose interpreters or curl to the safe-bin list, or grant
   elevated privileges just to send mail.  If the sandbox intentionally
   has no network access, keep it that way and use a separately authorized
   execution boundary; do not bypass the sandbox.
4. Ask "Send Wes an email reminding him to take out the trash."  Confirm
   the proposed message, then approve the command if execution approval
   is required.  Check the returned status and request ID.

See [OpenClaw skills](https://docs.openclaw.ai/tools/skills),
[skills CLI](https://docs.openclaw.ai/cli/skills),
[exec tool](https://docs.openclaw.ai/bash), and
[exec approvals](https://docs.openclaw.ai/tools/exec-approvals).
The skill is a local instruction file, not an installed plugin or a
new native tool.  It uses the existing execution capability.

## Attachments

The shared command and skill intentionally cover plain-text submissions only.
The API also accepts binary attachments as Base64 JSON.  For attachments,
use a separately authorized adapter or, in a Terminal session with approved
file access, the following manual example.  Do not let an agent read arbitrary
paths or download an arbitrary URL merely because a prompt requests it.
Replace the example file with an operator-approved file and keep the terminal
filesystem restricted to authorized data.  This example sends real mail.

~~~bash
set -o pipefail
python3 - <<'PYTHON' |
import base64
import json
from pathlib import Path

path = Path("report.pdf")
# This example uses the default per-file gateway limit (5 MiB).
with path.open("rb") as stream:
    content = stream.read(5 * 1024 * 1024 + 1)
if len(content) > 5 * 1024 * 1024:
    raise SystemExit("Attachment exceeds the example limit")
print(json.dumps({
    "recipient": "me",
    "subject": "Report",
    "body": "Please see the attached report.",
    "attachments": [{
        "filename": path.name,
        "content_type": "application/pdf",
        "content_base64": base64.b64encode(content).decode("ascii"),
    }],
}))
PYTHON
    curl --disable --silent --show-error --fail-with-body \
        --proto '=https' --connect-timeout 10 --max-time 180 \
        --header 'Content-Type: application/json' \
        --data-binary @- https://mail-submit.example.com/v1/messages
~~~

Use the default gateway limits or a stricter adapter policy; verify the file
size before reading it.  The gateway validates request size, decoded size,
and attachment count, but does not scan content or authorize local files.
For OpenClaw, use an operator-reviewed attachment adapter if needed instead
of granting arbitrary shell/file/network access.

## Understand outcomes

| Outcome | Interpretation |
| --- | --- |
| HTTP 200 with `accepted` | SMTP accepted the message, not necessarily delivered. |
| `rejected` | The request or SMTP message was definitively rejected. |
| `failed` | Gateway reports a failure before confirmed acceptance. |
| `uncertain` or caller timeout/disconnect | Submission may have happened.  Do not retry automatically. |

For proxy errors or unexpected responses, report the outcome as unconfirmed.
Do not resend automatically; investigate using the request ID if available
and obtain a new operator decision.  Neither the gateway nor the example
command implements deduplication or a retry queue.

## Validation scope

These are configuration examples, not evidence of a running integration.
Confirm UI and approval settings against the installed platform versions
and perform the non-sending checks before authorizing a live test.
