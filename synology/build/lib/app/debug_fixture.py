"""Fixture mode for the debug layout checker (menkinds/debug).

DEBUG_FIXTURE=1 runs the real app on a throw-away data dir with fake data and no background work.
DEBUG_AUTH_BYPASS=1 is refused unless DEBUG_FIXTURE=1 is also set (FIXER's web UI has no login of its own,
so the bypass changes nothing here; the guard keeps the rule the same in every app).
`python -m app.debug_fixture` writes the fake data for DEBUG_FIXTURE_VARIANT (default, empty, long).
"""

import os


def enabled() -> bool:
    return os.environ.get("DEBUG_FIXTURE") == "1"


def guard() -> None:
    if os.environ.get("DEBUG_AUTH_BYPASS") == "1" and not enabled():
        raise RuntimeError("DEBUG_AUTH_BYPASS=1 without DEBUG_FIXTURE=1 is refused")


def seed(variant: str) -> int:
    """Fill the data dir. Returns how many tasks were made. Only fake names and example.test addresses."""
    from . import db, events

    db.init_db()
    db.run_startup_migrations()
    if variant == "empty":
        return 0
    n = 120 if variant == "long" else 8
    long_word = "https://example.test/" + "아주긴단어" * 30
    made = 0
    for i in range(n):
        title = f"예시 작업 {i + 1}: 화면 정리"
        body = "예시 본문입니다. " * 3
        if variant == "long" and i % 3 == 0:
            title = "아주 긴 제목 " * 20
            body = (long_word + "\n") * 5
        lane = "company" if i % 7 == 6 else "personal"
        t = db.create_task(lane, title, body=body, triage=("now", "later", "prep")[i % 3],
                           repo="menkinds/example-app", prompt="예시 지시서", priority=("top", "normal", "low")[i % 3])
        if i % 4 == 1:
            db.set_task_status(t["id"], "done")
        elif i % 4 == 2:
            db.set_task_status(t["id"], "closed")
        events.record("dispatch", "ok", actor="lucy", task_id=t["id"], repo="menkinds/example-app",
                      note=f"예시 기록 {i + 1}", notify=False, tags=["예시"])
        made += 1
    db.create_owner_question("예시 질문: 이 설정을 켤까요?", "예시 설명입니다.", None, "menkinds/example-app", None)
    return made


if __name__ == "__main__":
    if not enabled():
        raise SystemExit("set DEBUG_FIXTURE=1 (this writes fake data into FIXER_DATA_DIR)")
    print(seed(os.environ.get("DEBUG_FIXTURE_VARIANT", "default")), "tasks")
