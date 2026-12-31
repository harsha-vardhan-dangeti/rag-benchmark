# Web app

The web app in `web/` is a React 19 single-page app built with Vite. It uses TanStack Query for server state,
react-router for routes, Tailwind 4 for styles, Radix for dialogs and popovers, and Recharts for the run-history
chart. It talks only to the API; it has no server of its own.

- [Run it](#run-it)
- [Routes and screens](#routes-and-screens)
- [How data flows](#how-data-flows)
- [The guided journey](#the-guided-journey)
- [Typed API client](#typed-api-client)
- [Sign-in](#sign-in)
- [Look and feel](#look-and-feel)
- [Folder layout](#folder-layout)
- [Common changes](#common-changes)

## Run it

```bash
make web            # Vite on http://localhost:5180 (strict port)
make build          # tsc -b, then vite build into web/dist
cd web && npm run lint   # oxlint
```

Configuration is read at build time from `web/.env.local` (see `web/.env.example`):

| Variable | Default | Meaning |
|---|---|---|
| `VITE_API_URL` | `http://localhost:8100` | Where the API is. |
| `VITE_COGNITO_REGION` | empty | Set both Cognito values to turn on sign-in. Empty means dev mode. |
| `VITE_COGNITO_CLIENT_ID` | empty | The user pool's web app client (`terraform output github_variables`) |

The API must list the app's origin in `CORS_ORIGINS`.

## Routes and screens

```mermaid
flowchart TD
    root["/"] -->|redirect| projects
    login["/login<br/>Login.tsx"]
    subgraph shell["Shell.tsx: header, Help, Settings link, Intro tour (RequireAuth)"]
        projects["/projects<br/>Projects.tsx<br/>project cards with verdicts,<br/>or the welcome screen"]
        settings["/settings<br/>Settings.tsx<br/>OpenAI key, budget, judge,<br/>CI tokens, usage"]
        subgraph project["/projects/:id  ProjectLayout.tsx: title, verdict chip, numbered tabs, Next bar"]
            overview["index<br/>Overview.tsx<br/>verdict, journey, history chart"]
            docs["documents<br/>Documents.tsx"]
            tsets["test-sets<br/>TestSets.tsx"]
            review["test-sets/:tsId<br/>TestSetReview.tsx<br/>approve, edit, delete, freeze"]
            setups["setups<br/>Setups.tsx"]
            runs["runs<br/>Runs.tsx"]
            board["runs/:runId<br/>Scoreboard.tsx<br/>ranking, insights, compare two setups,<br/>per-question results, set baseline"]
        end
    end
    projects --> project
    tsets --> review
    runs --> board
```

`Overview` is loaded lazily because it pulls in Recharts; every other page is in the main bundle. Unknown paths
redirect to `/projects`.

## How data flows

Every API call goes through a hook in `web/src/api/hooks.ts`. Screens never call `fetch` themselves.

```mermaid
flowchart LR
    page["Page component"] -->|"useRun(id)"| hook["hooks.ts<br/>useQuery / useMutation"]
    hook -->|"api.GET('/runs/{run_id}')"| client["client.ts<br/>openapi-fetch + auth header"]
    client --> api["FastAPI"]
    api --> client
    client -->|"unwrap(): data,<br/>or ApiError with detail"| hook
    hook -->|"cached by query key"| page
    hook -.->|"refetchInterval while<br/>status is not final"| client
    mut["useMutation onSuccess"] -.->|"invalidateQueries"| hook
```

Polling is built into the queries that watch background work, and switches itself off when the work is done:

| Hook | Polls every | While |
|---|---|---|
| `useDocumentSets`, `useDocumentSet` | 3 s | a set is `pending` or `indexing` |
| `useTestSets`, `useTestSet` | 3 s | a set is `drafting` |
| `useSetups` | 4 s | a setup's index is not ready |
| `useRuns` | 3 s | a run is not final |
| `useRun` | 2.5 s | the run is not `completed`, `failed` or `budget_exceeded` |

Query defaults (in `main.tsx`): one retry, no refetch on window focus, data fresh for 5 seconds.

## Compare two setups

The scoreboard's **Compare two setups** section (`components/CompareSetups.tsx`, below the board) shows two setups
of a finished run question by question, from `GET /runs/{id}/compare` through `useCompare`:

- **Picking the pair.** Two selects and a swap button. By default B is the recommended setup and A the best-ranked
  other one. The pair lives in the URL (`?a=…&b=…`), so the view can be shared; ids that are not setups of this
  run fall back to the defaults.
- **Summary line.** How many questions B fixes and breaks relative to A, both fail and both pass, then the p95
  latency and per-question cost difference (B minus A).
- **Groups.** "Only B passed", "Only A passed", "Both failed", "Both passed". A question passes with no error and
  quality ≥ 0.5 (`pass_mark` in the glossary). The first two open by default. A group fetches its questions only
  when open, 50 at a time, with "Show more".
- **Rows.** Each side shows quality, the evidence rank ("evidence at #1", "evidence not in top 5", or "no evidence
  quote") and latency. Expanding a row shows the correct answer, the evidence, both answers and both passage lists.
- **Links to a question.** `?q=<test_case_id>` finds the question's group from its results (`useResults` with
  `test_case_id`), opens that group, loads pages until the question appears, expands it and scrolls to it. Insight
  examples on the board link here with `?a=<other setup>&b=<recommended>&q=…#compare`.

## The guided journey

`web/src/lib/progress.ts: useProjectProgress(projectId)` reads documents, test sets, setups, runs and baselines,
and works out where the project stands. The tabs, the "Next" bar under them and the Overview all read from it, so
they always agree.

```mermaid
flowchart LR
    d["documents<br/>done: a set is ready"] --> q["questions<br/>done: a test set is frozen"]
    q --> s["setups<br/>done: every setup's index is ready"]
    s --> r["run<br/>done: a run completed"]
    r -.-> c["ci (optional)<br/>done: a baseline is set<br/>and a CI run exists"]
```

Each step carries `done`, `working` (something is running in the background), a one-sentence `status`, a `why`
for newcomers, and an `action` with a label and a link. The first step that is not done is "next".

Other guidance pieces:

- **Intro tour** (`components/Intro.tsx`): five pages, shown once per browser (`localStorage` key
  `rbk:intro:seen`). `openIntro()` in `lib/intro.ts` reopens it.
- **Glossary** (`lib/glossary.ts`): plain-language definitions. `<Term k="chunk_size">` underlines a word and
  shows its definition; `<Explain k=… />` adds a `?` icon. `Help.tsx` lists every term.
- **Guides** (`<Guide id=…>` in `components/bits.tsx`): dismissible explanations on each screen.

## Typed API client

`web/src/api/schema.d.ts` is generated from the backend's Pydantic models, so a renamed field breaks the web
build instead of failing at runtime.

```mermaid
flowchart LR
    py["backend/app/schemas.py<br/>Pydantic models"] --> fa["FastAPI<br/>app.openapi()"]
    fa --> oj["web/openapi.json"]
    oj -->|"openapi-typescript"| ts["web/src/api/schema.d.ts"]
    ts --> cl["client.ts<br/>createClient&lt;paths&gt;"]
    cl --> hk["hooks.ts"]
```

Run `make gen-api` after any change to `schemas.py` or to a route's signature, and commit both generated files.
File uploads are the one exception to `openapi-fetch`: `uploadFiles()` in `client.ts` builds the multipart form
itself, keeping folder paths from `webkitRelativePath`.

## Sign-in

`auth/cognito.ts` talks to Amazon Cognito's public API directly with `fetch` (no SDK). Sign-in is on only when
both `VITE_COGNITO_*` values are set.

- **Dev mode** (not set): `RequireAuth` lets everyone in, and no `Authorization` header is sent. The API must be
  in `AUTH_MODE=dev`.
- **Cognito mode**: `RequireAuth` sends signed-out users to `/login`, and `client.ts` adds the ID token to every
  request, refreshing it first when it is about to expire. The API verifies it (see
  [Auth and security](auth-and-security.md)).

```mermaid
stateDiagram-v2
    [*] --> SignIn: /login
    SignIn --> CreateAccount: New here?
    CreateAccount --> Confirm: SignUp, Cognito emails a code
    SignIn --> Confirm: account not confirmed yet
    Confirm --> Confirm: Send a new code
    Confirm --> SignedIn: ConfirmSignUp, then InitiateAuth
    SignIn --> SignedIn: InitiateAuth (USER_PASSWORD_AUTH)
    SignedIn --> SignedIn: refresh the ID token (REFRESH_TOKEN_AUTH)
    SignedIn --> [*]: Sign out (RevokeToken)
```

## Look and feel

Design tokens are CSS variables in `web/src/index.css` (Tailwind 4 `@theme`), used as classes such as `bg-ink`,
`text-steel` and `ring-rule`.

| Token | Value | Used for |
|---|---|---|
| `ink` | `#1e2430` | Text, dark panels, primary buttons |
| `steel` / `steel-light` | `#5b6b7e` / `#9aa6b4` | Secondary text, inactive bars |
| `rule` | `#d5dae0` | Borders and rings |
| `floor` | `#edeff2` | Page background, hover rows |
| `panel` | `#ffffff` | Cards |
| `marker` | `#f2c230` | Only the winner and evidence highlights |
| `pass` / `fail` / `wait` | `#2f8f5b` / `#c2412d` / `#8a6d12` | Status colours, each with a `-soft` background |

Type: **Archivo** (variable, with a width axis) for the interface, expanded (`wdth` 125) for headings; **Source
Serif 4** (`.doc`) for text quoted from documents, so evidence reads as a document and not as UI. `mark.evidence`
highlights the evidence quote.

Keep marker yellow for "the winner" and "the evidence". If it shows up anywhere else it stops meaning anything.

## Folder layout

```
web/src/
  main.tsx              routes, QueryClient
  index.css             tokens, fonts, base styles
  api/
    client.ts           openapi-fetch client, auth header, unwrap(), uploadFiles()
    hooks.ts            every query and mutation, with polling
    schema.d.ts         generated; do not edit
  auth/                 Cognito sign-in (cognito.ts), RequireAuth
  components/
    Shell.tsx           header and outlet
    Intro.tsx           first-open tour
    Help.tsx            help panel
    Term.tsx            glossary terms and ? icons
    CompareSetups.tsx   the scoreboard's Compare two setups section
    bits.tsx            TargetMark, Status, Panel, ScoreBar, Guide, Loading, Empty, ErrorNote
    ui/                 button, dialog, input primitives
  lib/
    progress.ts         the journey: which step is next
    glossary.ts         plain-language terms and the four steps (JOURNEY)
    format.ts           numbers, ms, ₹, dates, metric labels, setup descriptions
    intro.ts            tour storage key and open event
    utils.ts            cn() class merging
  pages/                one file per route
```

## Common changes

- **A new screen:** add the page under `pages/`, add the route in `main.tsx`, and, if it is a project step, a tab in
  `ProjectLayout.tsx` and a step in `progress.ts`.
- **A new field from the API:** change `schemas.py`, run `make gen-api`, then use the field; TypeScript points at
  every place that needs it.
- **A new term:** add it to `GLOSSARY` and wrap the word in `<Term k="…">`.
- **Before committing:** `make build` (types and bundle) and `npm run lint` in `web/`.
