# RAG Benchmark web app

React 19, Vite, TypeScript, React Router, TanStack Query, Tailwind CSS, Recharts, React Hook Form with Zod.

```bash
npm install
npm run dev        # http://localhost:5180
npm run build      # type-check and build into dist/
npm run gen:api    # regenerate src/api/schema.d.ts from the FastAPI schema
```

Configuration (copy `.env.example` to `.env.local`):

| Variable | Default | |
|---|---|---|
| `VITE_API_URL` | `http://localhost:8100` | The FastAPI server |
| `VITE_SUPABASE_URL` | empty | With the anon key, turns on Supabase sign-in |
| `VITE_SUPABASE_ANON_KEY` | empty | Leave both empty to use the API's dev mode |

API types are generated, never written by hand: `src/api/schema.d.ts` comes from the backend's OpenAPI schema,
and every hook in `src/api/hooks.ts` is typed from it.
