# Visor

Course planning and transfer advising for Lipscomb University: a degree audit and a
semester-by-semester plan to graduation, with the reason every course sits where it does, plus
transfer-credit lookup and an AI assistant that explains the plan (it can read the plan, never change it).

> **Showcase build.** This repository extends the
> [Lunatic Labs Visor](https://github.com/Lunatic-Labs/Visor) Software Studio project. It was built
> by their graduate assistant to show one way the team's design can grow; any piece can be borrowed.
> All student data is fictional. The course catalog is Lipscomb's public 2026-27 catalog.

**Live demo:** https://visor-showcase.vercel.app (fictional students; Ask Visor runs on the site's key, with a per-visitor limit)

## What it does

- **My Plan (students):** progress toward the degree, projected graduation, a term-by-term plan
  that respects prerequisites, when courses are offered, class standing and credit load, and a reason
  on every course ("Unlocks 6 later courses", "Offered Spring only", "Retake: earned D+, needs C").
- **Students (advisors):** every advisee with flags for retakes and pending transfer credit; open any
  plan, with warnings when the planner can't place something.
- **Adjust and approve (advisors, spec 06):** change a student's plan settings, pin a course to a term
  or hold it back, then approve the plan. The planner re-plans around the changes, the independent
  checker re-checks them, and an approval goes out of date when the plan changes. Saved on a staff
  deployment; on the public demo they stay in the browser tab.
- **Transfer (registrar):** what a course from another school counts as: Confirmed, Proposed (a person
  must confirm) or Unknown (flag it for a professor).
- **Ask Visor:** Claude answers questions about the plan through read-only tools that call Visor's
  own planner, catalog and equivalency table. It explains the plan; it can never change it. Bring your
  own Anthropic API key (kept in the browser session only) or set one key for the deployment.
- **Start from a transcript:** Claude reads an unofficial transcript into a course list, you check and
  edit it, and only then do the audit, plan and Ask Visor run on it. The public demo reads three
  bundled fictional transcripts (`data/demo/transcripts/`); uploading your own needs the write token.

The plan comes from a deterministic rules engine: the same record always gives the same plan, and
an independent checker re-verifies every plan in the tests.

## Run it

```bash
cd backend
pip install -r requirements-dev.txt
export DATABASE_URL=sqlite:///visor-demo.db
VISOR_DATA_DIR=../data/catalog/2026-27 VISOR_EQUIV_DATA_DIR=../data/demo flask --app wsgi seed
flask --app wsgi run --debug                     # API on :5000

cd ../frontend
npm install && npm run dev                       # http://localhost:5173
```

Ask Visor is optional: paste a key on the Ask Visor tab, or `export VISOR_ANTHROPIC_API_KEY=sk-ant-…`
before `flask run` to use one shared key. If that key isn't scoped to a workspace, also set
`VISOR_ANTHROPIC_WORKSPACE_ID=wrkspc_…` to the workspace it should use.

On macOS, port 5000 is often taken by AirPlay: run `flask --app wsgi run --debug --port 5050` and start the
frontend with `VITE_API_URL=http://localhost:5050 npm run dev`.

Checks: `cd backend && ruff check . && pytest -q` and `cd frontend && npm run build`.

## Where to look

| Path | What |
|---|---|
| `SHOWCASE.md` | Guide for the student team: what was added and what to borrow |
| `docs/user-cases/Visor-User-Cases.pdf` | 25 hands-on user cases (student, advisor, registrar, Ask Visor) with screenshots and ranked findings |
| `specs/05-design-forecast.md` | Spec for the audit, forecast and Ask Visor (extends the team's `specs/04`) |
| `backend/visor/rules/` | Pure rules: terms, grades, audit, forecast, independent plan checker |
| `backend/visor/audit_api.py`, `chat.py` | Audit/plan API and the Ask Visor relay |
| `data/catalog/2026-27/` | The real CS B.S. catalog as data, with `notes.md` listing every judgment call |
| `data/demo/` | Fictional students and sample equivalencies |
| `frontend/src/` | React app (landing, My Plan, Students, Transfer, Ask Visor) |

## Built on

This is a standalone repository, not a fork. It starts from the team's history up to their commit
[`ae99887`](https://github.com/Lunatic-Labs/Visor/commit/ae99887) (27 Oct 2026, their PR #14), and
everything after that point is new work merged here through pull requests. Keeping their commits is
why the team appears under Contributors.

| From the original Visor project | Added in this repository |
|---|---|
| Transfer equivalencies (lookup, flag, review), SIS import, data model, specs 00–04, scheduling rules | Spec 05, degree audit and forecast engine (`backend/visor/rules/`), independent plan checker, 2026-27 catalog data, Ask Visor, the new UI, user-case testing |

## Credits

- **Original Visor project:** Austin Patton, Gabriel Pop and Firas Adas, Lunatic Labs, Lipscomb
  University Software Studio, with Dr. Steve Nordstrom.
- **Showcase extensions:** Nathanael Johnson, with Claude.
- UI designed with Claude Design.
