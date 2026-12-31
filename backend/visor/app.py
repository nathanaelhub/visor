"""Flask app factory and API."""
from __future__ import annotations

import os
from pathlib import Path

import click
from flask import Flask, abort, jsonify, request
from sqlalchemy.pool import NullPool

from . import rules
from .models import Course, PrereqGroup, Section, Term, db

DEFAULT_DATA = Path(__file__).resolve().parents[2] / "data" / "sample"
DEFAULT_EQUIV_DATA = Path(__file__).resolve().parents[2] / "data" / "equivalencies"


def _to_rule_section(s: Section) -> rules.Section:
    return rules.Section(
        course=s.course.code,
        number=s.section_no,
        meetings=tuple(rules.Meeting(m.days, m.start_time, m.end_time) for m in s.meetings),
    )


def _section_json(s: Section) -> dict:
    return {
        "id": s.id,
        "label": f"{s.course.code}-{s.section_no}",
        "course": s.course.code,
        "title": s.course.title,
        "capacity": s.capacity,
        "enrolled": s.enrolled_count,
        "full": s.enrolled_count >= s.capacity,
        "meetings": [
            {"days": m.days, "start": m.start_time.strftime("%H:%M"), "end": m.end_time.strftime("%H:%M")}
            for m in s.meetings
        ],
    }


def _database_uri() -> str:
    """DATABASE_URL, normalised for SQLAlchemy + psycopg 3.

    Hosted Postgres (Neon, Heroku, ...) hands out ``postgresql://`` URLs, which
    SQLAlchemy would route to psycopg2. We only ship psycopg 3.
    """
    url = os.environ.get("DATABASE_URL", "sqlite:///visor-dev.db")
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://"):]
    if url.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url[len("postgresql://"):]
    return url


def create_app(config: dict | None = None) -> Flask:
    app = Flask(__name__)
    app.config["SQLALCHEMY_DATABASE_URI"] = _database_uri()
    if app.config["SQLALCHEMY_DATABASE_URI"].startswith("postgresql"):
        # Serverless: no long-lived pool; open a connection per request and drop it.
        app.config["SQLALCHEMY_ENGINE_OPTIONS"] = {"poolclass": NullPool}
    app.config.update(config or {})
    db.init_app(app)

    @app.before_request
    def _json_bodies_are_objects():
        """R3-F5: every JSON route reads an object; anything else is a 400 with a message, not a 500."""
        if request.method in ("POST", "PUT", "PATCH") and request.is_json:
            body = request.get_json(silent=True)
            if body is not None and not isinstance(body, dict):
                return jsonify({"error": "bad_request", "message": "The request body must be a JSON object."}), 400
        return None

    from .equivalencies import bp as equivalencies_bp
    app.register_blueprint(equivalencies_bp)

    # Scaled-up showcase (spec 05): degree audit + semester forecast.
    from .audit_api import bp as audit_bp
    from .chat import bp as chat_bp
    app.register_blueprint(audit_bp)
    app.register_blueprint(chat_bp)
    from .transcript import bp as transcript_bp
    app.register_blueprint(transcript_bp)
    from .advisor_edits import bp as advisor_edits_bp
    app.register_blueprint(advisor_edits_bp)
    from .accounts import bp as accounts_bp
    app.register_blueprint(accounts_bp)
    from .chat_log import bp as chat_log_bp
    app.register_blueprint(chat_log_bp)
    from .health import bp as health_bp
    app.register_blueprint(health_bp)

    with app.app_context():
        db.create_all()

    @app.cli.command("seed")
    def seed_cmd():
        """Load the sample CSVs in data/sample into the database."""
        from .seed import load, load_equivalencies, load_external_catalogs
        print(load(os.environ.get("VISOR_DATA_DIR", DEFAULT_DATA)))
        print(load_equivalencies(os.environ.get("VISOR_EQUIV_DATA_DIR", DEFAULT_EQUIV_DATA)))
        external = Path(os.environ.get("VISOR_EXTERNAL_DIR", Path(__file__).resolve().parents[2] / "data" / "external"))
        if (external / "schools.csv").exists():
            print(load_external_catalogs(external))
        if (external / "proposed_equivalencies.csv").exists():
            from .seed import load_proposals
            print({"ai_proposals": load_proposals(external / "proposed_equivalencies.csv")})

    @app.cli.command("import-sis")
    @click.argument("path", type=click.Path(exists=True, dir_okay=False))
    @click.option("--dry-run", is_flag=True, help="Parse and summarize the file without writing anything.")
    def import_sis_cmd(path, dry_run):
        """Load the registrar's SIS equivalency export (.xlsx or .csv). Keep it in data/private/."""
        from .sis_import import build_plan, load_sis_equivalencies, parse_rows, read_export
        if dry_run:
            print(build_plan(parse_rows(read_export(path))).summary())
        else:
            print(load_sis_equivalencies(path))

    @app.cli.command("transcript-eval")
    @click.argument("folder", type=click.Path(exists=True, file_okay=False))
    def transcript_eval_cmd(folder):
        """Read the fictional test transcripts with the real API and score them (spec 07, US-7.5)."""
        from .transcript_eval import client_from_env, run
        results = run(Path(folder), client_from_env())
        total = sum(r.get("expected", 0) for r in results)
        hit = sum(r.get("matched", 0) for r in results)
        print(f"{hit}/{total} course rows read exactly ({hit / total:.0%})" if total else "no transcripts found")

    @app.cli.command("propose-equivalencies")
    @click.option("--school", "schools", multiple=True, help="School slug(s) from data/external/schools.csv; all if omitted.")
    @click.option("--dry-run", is_flag=True, help="Count the requests and estimate the cost; call nothing.")
    def propose_cmd(schools, dry_run):
        """Ask Claude (Batches API) what scraped transfer courses count as. Writes proposals only (spec 07)."""
        from .propose import client_from_env, estimate, plan, run
        root = Path(__file__).resolve().parents[2] / "data"
        jobs = plan(root / "external", root / "catalog" / "2026-27" / "courses.csv", list(schools) or None)
        print(f"{len(jobs)} courses to ask about, about ${estimate(jobs):.2f}")
        if not dry_run and jobs:
            print(run(client_from_env(), jobs, root / "external" / "proposed_equivalencies.csv"))

    @app.get("/api/health")
    def health():
        return {"status": "ok"}

    @app.get("/api/terms")
    def terms():
        return jsonify([{"code": t.code, "name": t.name} for t in Term.query.order_by(Term.code)])

    def _term_sections(code: str) -> list[Section]:
        term = Term.query.filter_by(code=code).first() or abort(404, "unknown term")
        return Section.query.filter_by(term_id=term.id).all()

    @app.get("/api/terms/<code>/sections")
    def sections(code):
        return jsonify([_section_json(s) for s in _term_sections(code)])

    @app.get("/api/terms/<code>/conflicts")
    def conflicts(code):
        """Conflicts among the sections given in ?sections=CS 3233-01,CS 3433-01
        (or all sections in the term if omitted)."""
        secs = _term_sections(code)
        wanted = request.args.get("sections")
        if wanted:
            labels = {w.strip() for w in wanted.split(",")}
            secs = [s for s in secs if f"{s.course.code}-{s.section_no}" in labels]
        pairs = rules.find_conflicts([_to_rule_section(s) for s in secs])
        return jsonify([{"a": a, "b": b} for a, b in pairs])

    @app.get("/api/courses/<subject>/<number>/prereq-check")
    def prereq_check(subject, number):
        """?completed=CS 1113,MA 1314 -> which prerequisite groups are still missing."""
        course = Course.query.filter_by(subject=subject, number=number).first() or abort(404)
        groups = PrereqGroup.query.filter_by(course_id=course.id).all()
        prereqs = {course.code: [[i.required_course.code for i in g.items] for g in groups]}
        done = {c.strip() for c in request.args.get("completed", "").split(",") if c.strip()}
        return jsonify({"course": course.code, "missing": rules.missing_prereqs(course.code, prereqs, done)})

    return app
