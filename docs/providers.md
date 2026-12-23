# Routing roles to models

Start with [the example team](../examples/team.json). A provider name is a
local alias. Map all four roles to one alias for a single model, or assign
different aliases to compare perspectives. A fresh request per role keeps
the reviews separate. Different sessions can still share blind spots.

For example, save this as `team.local.json` and substitute model IDs available
on your servers. Both aliases below use the same local
[Ollama-compatible endpoint](https://docs.ollama.com/api/openai-compatibility).

```json
{
  "providers": {
    "writer": {"kind": "openai", "model": "model-a", "base_url": "http://127.0.0.1:11434/v1"},
    "critic": {"kind": "openai", "model": "model-b", "base_url": "http://127.0.0.1:11434/v1"}
  },
  "roles": {
    "planner": "writer",
    "methods": "critic",
    "reproducibility": "writer",
    "editor": "critic"
  }
}
```

```sh
python -m ari run examples/sensors.json examples/sensors.csv -o runs/live --team team.local.json --allow-models
```

Use models that follow instructions to return a single JSON object. Start
with synthetic inputs. Before enabling calls, check every endpoint, model
and data policy. A local server can forward prompts upstream. Calls can
consume paid quota. Text from one model can reach other providers in later
stages. Treat prompts, aggregate results and generated files as sensitive.

## Changing a provider

Replace either provider object above. Substitute an available model ID for
`model-id`. HTTP credentials come from the named environment variable in
the process running ARI. Keep values outside configuration and version control.

| Interface | Configuration |
| --- | --- |
| [OpenAI Chat Completions](https://developers.openai.com/api/reference/resources/chat/subresources/completions/methods/create/) | `{"kind":"openai","model":"model-id","key_env":"OPENAI_API_KEY"}` |
| [Anthropic Messages](https://platform.claude.com/docs/en/api/messages/create) | `{"kind":"anthropic","model":"model-id","key_env":"ANTHROPIC_API_KEY"}` |
| [Gemini generateContent](https://ai.google.dev/api/generate-content) | `{"kind":"gemini","model":"model-id","key_env":"GEMINI_API_KEY"}` |
| [Codex CLI](https://developers.openai.com/codex/noninteractive/) | `{"kind":"codex","model":"model-id","timeout":300}` |

HTTP bases include the API version, such as `/v1`. ARI appends the operation
path and rejects redirects. Only `localhost`, `127.0.0.1` and `[::1]` allow
plain HTTP or an omitted key. The vendor key names above work only with
their default URLs. Give custom gateways dedicated names such as
`ARI_GATEWAY_KEY` and review the team file before running it. Use a bare
Gemini model ID without the `models/` prefix.

Codex requires a trusted CLI on `PATH` (`codex.exe` on Windows) with an
existing login. ARI pipes the prompt into a fresh `codex exec` process in
an empty temporary directory. It requests read-only, ephemeral execution,
ignores user configuration and disables shell tools, web search, apps,
plugins, hooks, computer use and the multi-agent feature. Check
[`codex exec --help`](https://developers.openai.com/codex/cli/reference/)
for flag support. CLI settings alone cannot guarantee host isolation.

The optional `timeout` is an integer from 1 to 1800 seconds, default 120.
It applies to individual blocking HTTP socket operations or the Codex
process. ARI rejects responses over 1 MiB and does not retry provider calls
automatically. A timeout can still incur charges.

## Structured responses

For a Chat Completions server supporting [JSON Schema responses](https://developers.openai.com/api/docs/guides/structured-outputs/),
add `"structured": true` to the relevant `openai` provider. ARI sends a
schema with the role's fields, allowed decisions and evidence IDs. Some
servers implement only a subset of JSON Schema. Omit this option for those
servers. ARI validates returned objects either way.

Each study makes at most four model requests per invocation. Methods and
reproducibility run concurrently. Plan server capacity accordingly. A
series of three studies can therefore make twelve requests. Restarting an
incomplete study can repeat unsaved calls.

## Data boundaries

ARI sends study text and any parent handoff to the planner. It sends
the plan and evidence to reviewers, then includes both critiques for
the editor. Only aggregates leave the paired CSV analysis. In the other
two modes the imported estimates or source summaries are themselves the
evidence and are sent in full. Even short summaries can identify people.
Use approved, de-identified content. Prefer an offline demo for evaluation.

Store local inputs under `private/` and generated outputs under `runs/`.
Keep key values out of team files, aliases, model identifiers and prompts.
Git ignores reduce accidental additions but cannot protect a file added
explicitly. Review the staged diff before publishing any future changes.

[English guide](english.md) · [日本語](../README.md)
