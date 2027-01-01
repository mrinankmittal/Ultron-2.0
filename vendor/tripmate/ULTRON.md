# TripMate inside ULTRON 2.0

This folder is a **vendored copy** of
[entbappy/TripMate-AI-Using-MCP](https://github.com/entbappy/TripMate-AI-Using-MCP)
(MIT, 2026-07-09), the stack from
[LZAGlCqmhZQ](https://youtu.be/LZAGlCqmhZQ).

It is a **second process**. It does not replace Ultron's Eel panel or native
`plan_trip`.

## Run

From the Ultron repo root, after `pip install -e ".[tripmate]"` and a filled `.env`:

```powershell
.\.venv\Scripts\python.exe -m ultron --tripmate
```

Then open http://127.0.0.1:8000/

Required environment variables (instructor README):

- `GROQ_API_KEY`
- `DATABASE_URL` (PostgreSQL; instructor code adds `sslmode=require` unless you set it)
- `TAVILY_API_KEY`
- `AVIATIONSTACK_API_KEY`
- `OPENWEATHER_API_KEY`

Also install [uv](https://docs.astral.sh/uv/) so `uvx aviationstack-mcp` can start.

Without those keys, use Ultron instead: `python -m ultron` then `plan a trip to Jaipur`.
