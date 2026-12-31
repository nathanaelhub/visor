"""Spec 10, US-10.2: the registrar works through the proposals. Signed in with the test tokens from test_accounts."""
from visor.models import Course, Equivalency, ExternalCourse, School, db

from tests.test_accounts import as_, client, promote  # noqa: F401  (fixture)

Q = "/api/equivalencies/queue"
BULK = "/api/equivalencies/bulk-reject"


def _claude_rows(n, school=None, start=0.5, step=0.0):
    """n Claude proposals on fresh external courses at one school; returns their ids."""
    school = school or School.query.order_by(School.name).first()
    course = Course.query.first()
    ids = []
    for i in range(n):
        ext = ExternalCourse(school_id=school.id, subject="ZZQ", number=f"{1000 + i}", title=f"Queue course {i}",
                             description=f"About topic {i}.", catalog_year="2026")
        db.session.add(ext)
        db.session.flush()
        q = Equivalency(external_course_id=ext.id, course_id=course.id if i % 2 == 0 else None,
                        kind="direct" if i % 2 == 0 else "elective", status="proposed", source="ai_proposed",
                        confidence=round(start + step * i, 3), notes=f"Proposed by Claude: reason {i}")
        db.session.add(q)
        db.session.flush()
        ids.append(q.id)
    db.session.commit()
    return ids


def test_queue_skips_placeholders_and_decided_rows(client):  # noqa: F811
    ids = _claude_rows(2)
    ext = ExternalCourse.query.filter_by(subject="ZZQ").first()
    placeholder = Equivalency(external_course_id=ext.id, kind="direct", status="proposed", source="registrar",
                              course_id=None, notes="")
    db.session.add(placeholder)
    db.session.get(Equivalency, ids[1]).status = "rejected"
    db.session.get(Equivalency, ids[1]).decided_by = "Ms. Registrar"
    db.session.commit()
    body = client.get(f"{Q}?q=ZZQ").get_json()
    assert [r["id"] for r in body["rows"]] == [ids[0]]
    row = body["rows"][0]
    assert row["external_course"]["description"] == "About topic 0." and row["notes"].startswith("Proposed by Claude")
    assert row["course"] is not None and row["confidence"] == 0.5 and row["confirmed_as"] is None
    every = client.get(f"{Q}?page=1").get_json()
    assert placeholder.id not in {r["id"] for r in every["rows"]}
    assert all(r["status"] == "proposed" for r in every["rows"])


def test_queue_filters_sorts_and_pages(client):  # noqa: F811
    ids = _claude_rows(60, start=0.1, step=0.01)  # confidences 0.10 .. 0.69
    body = client.get(f"{Q}?q=zzq").get_json()
    assert body["total"] == 60 and body["pages"] == 2 and body["page"] == 1 and len(body["rows"]) == 50
    confs = [r["confidence"] for r in body["rows"]]
    assert confs == sorted(confs, reverse=True) and confs[0] == 0.69  # highest first by default
    assert len(client.get(f"{Q}?q=zzq&page=2").get_json()["rows"]) == 10
    by_code = client.get(f"{Q}?q=zzq&sort=code").get_json()["rows"]
    assert [r["external_course"]["number"] for r in by_code[:3]] == ["1000", "1001", "1002"]
    assert client.get(f"{Q}?q=zzq&kind=elective").get_json()["total"] == 30
    assert client.get(f"{Q}?q=zzq&min_confidence=0.6").get_json()["total"] == 10
    assert client.get(f"{Q}?q=zzq&source=registrar").get_json()["total"] == 0
    assert client.get(f"{Q}?q=queue+course+7").get_json()["total"] == 1  # title search
    sid = db.session.get(Equivalency, ids[0]).external_course.school_id
    other = School.query.filter(School.id != sid).first()
    assert client.get(f"{Q}?q=zzq&school_id={other.id}").get_json()["total"] == 0
    assert client.get(f"{Q}?q=zzq&school_id={sid}").get_json()["total"] == 60
    assert client.get(f"{Q}?sort=nope").status_code == 400
    assert client.get(f"{Q}?kind=nope").status_code == 400


def test_bulk_reject_records_the_registrar(client):  # noqa: F811
    promote(client, "user_reg", "registrar")
    ids = _claude_rows(3)
    r = client.post(BULK, headers=as_("user_reg"), json={"ids": ids, "note": "Not equivalent in scope.",
                                                         "decided_by": "someone else"})
    assert r.status_code == 200
    rows = r.get_json()["rows"]
    assert {x["id"] for x in rows} == set(ids)
    for x in rows:
        assert x["status"] == "rejected" and x["decided_by"] == "Ms. Registrar" and x["decided_at"]
        assert "Not equivalent in scope." in x["notes"] and "Proposed by Claude" in x["notes"]
    assert client.get(f"{Q}?q=zzq").get_json()["total"] == 0


def test_bulk_reject_is_all_or_nothing(client):  # noqa: F811
    promote(client, "user_reg", "registrar")
    ids = _claude_rows(3)
    db.session.get(Equivalency, ids[2]).status = "confirmed"
    db.session.get(Equivalency, ids[2]).decided_by = "Ms. Registrar"
    db.session.commit()
    r = client.post(BULK, headers=as_("user_reg"), json={"ids": ids})
    assert r.status_code == 409 and r.get_json()["ids"] == [ids[2]]
    db.session.expire_all()
    assert [db.session.get(Equivalency, i).status for i in ids] == ["proposed", "proposed", "confirmed"]
    r = client.post(BULK, headers=as_("user_reg"), json={"ids": [ids[0], 999999]})
    assert r.status_code == 404 and r.get_json()["ids"] == [999999]
    assert db.session.get(Equivalency, ids[0]).status == "proposed"


def test_bulk_reject_caps_at_50(client):  # noqa: F811
    promote(client, "user_reg", "registrar")
    ids = _claude_rows(51)
    assert client.post(BULK, headers=as_("user_reg"), json={"ids": ids}).status_code == 400
    assert client.post(BULK, headers=as_("user_reg"), json={"ids": []}).status_code == 400
    assert client.post(BULK, headers=as_("user_reg"), json={"ids": ["1"]}).status_code == 400
    assert client.post(BULK, headers=as_("user_reg"), json={"ids": ids[:50]}).status_code == 200


def test_there_is_no_bulk_confirm(client):  # noqa: F811
    promote(client, "user_reg", "registrar")
    ids = _claude_rows(2)
    assert client.post("/api/equivalencies/bulk-confirm", headers=as_("user_reg"),
                       json={"ids": ids}).status_code in (404, 405)
    r = client.post(BULK, headers=as_("user_reg"), json={"ids": ids, "status": "confirmed"})
    assert r.status_code == 400
    db.session.expire_all()
    assert all(db.session.get(Equivalency, i).status == "proposed" for i in ids)


def test_queue_is_registrar_only(client):  # noqa: F811
    promote(client, "user_adv", "advisor")
    ids = _claude_rows(1)
    assert client.post(BULK, json={"ids": ids}).status_code == 401  # signed out
    assert client.post(BULK, headers=as_("user_stu"), json={"ids": ids}).status_code == 403
    assert client.post(BULK, headers=as_("user_adv"), json={"ids": ids}).status_code == 403
    assert client.post(BULK, headers=as_("user_admin"), json={"ids": ids}).status_code == 200
    # Reading the queue is open, like GET /api/equivalencies: the signed-out demo shows it read-only.
    assert client.get(f"{Q}?q=zzq").status_code == 200


def test_queue_says_when_a_course_already_has_a_confirmed_answer(client):  # noqa: F811
    ids = _claude_rows(1)
    q = db.session.get(Equivalency, ids[0])
    other = Course.query.filter(Course.id != q.course_id).first()
    db.session.add(Equivalency(external_course_id=q.external_course_id, course_id=other.id, kind="direct",
                               status="confirmed", source="registrar", decided_by="Ms. Registrar", notes=""))
    db.session.commit()
    row = client.get(f"{Q}?q=ZZQ").get_json()["rows"][0]
    assert row["id"] == ids[0] and row["confirmed_as"] == other.code
