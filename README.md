# BriefReady

Turn a vague project request into an editable, evidence-linked brief. BriefReady separates confirmed requirements from unclear wording and missing decisions, quotes the requester’s words, and drafts a deliverables checklist and client questions.

[Try the live demo](https://briefready-rosy-five.vercel.app/#workspace)

1. Paste a request or select **Use the example**, then click **Analyse request**.
2. Review the findings and client questions. Edit the draft or clarify open decisions.
3. Copy the brief or download it as Markdown.

## Run locally

Requires Python 3.11+ and Node.js 22.12+. The default analysis uses built-in rules and requires no API keys.

**macOS and Linux** (GNU Make and Bash)

```sh
cp .env.example .env
make install
make dev
```

**Windows** (PowerShell)

```powershell
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
powershell -ExecutionPolicy Bypass -File scripts\dev.ps1
```

Open [localhost:3000](http://localhost:3000). The FastAPI backend serves [interactive API docs](http://localhost:8004/docs).

## Checks

```sh
make test
make lint
make build
make eval
```

## Deployment and docs

The demo runs on Vercel and Render. Vercel builds from the `frontend` directory and uses `VITE_API_BASE_URL` for the Render API origin. Render uses `FRONTEND_ORIGIN` for the exact Vercel production origin. Free Render storage is temporary, so demo sessions can disappear when the service restarts.

- Setup details, API examples, and optional voice, research, and AI providers. [Usage guide](docs/USAGE.md)
- Hosting configuration. [Vercel](frontend/vercel.json) · [Render](render.yaml)
- Project details. [Architecture](ARCHITECTURE.md) · [Evaluation](EVALUATION.md) · [Limitations](LIMITATIONS.md)
