import logging
import sqlite3

import pytest

from app import cli, db, scheduler, telegram, usage
from app.config import load_settings
from tests.test_mcp_dispatch import HOOK_SECRET, client, env, hook, make, row  # noqa: F401
from tests.test_scheduler import on, sent  # noqa: F401
from tests.test_telegram import CHAT, TOKEN, tg  # noqa: F401

RESET7 = 1796752800  # 2026-12-09 03:00 KST... checked by text below via kst()


def job(seven, five=0.1, status="running"):
    return {"status": status, "quota": {"status": "allowed", "five_hour": {"utilization": five, "resets_at": 1796437800},
                                        "seven_day": {"utilization": seven, "resets_at": RESET7}}}


@pytest.fixture
def tgon(monkeypatch, tg):  # noqa: F811
    monkeypatch.setenv("FIXER_TELEGRAM_BOT_TOKEN", TOKEN)
    monkeypatch.setenv("FIXER_TELEGRAM_CHAT_ID", CHAT)
    return tg


def observe(hook, jid, data):
    hook.jobs[jid] = (200, data)
    return scheduler.poll_once()


def keys(tg):
    return [c["body"]["text"] for c in tg.calls]


def add_old(env, window, values, hours=30):
    col = "seven_util" if window == "seven_day" else "five_util"
    c = sqlite3.connect(env / "fixer.db")
    for i, v in enumerate(values):
        t = db.ts_after(-3600 * (hours + i))
        c.execute(f"INSERT INTO usage_samples (observed_at, {col}) VALUES (?, ?)", (t, v))
    c.commit()
    c.close()


def test_pct_alert_once_per_day(client, env, hook, on, tgon):
    sent(client, env, hook, on)
    observe(hook, "job-1", job(0.82))
    assert len(tgon.calls) == 1
    text = tgon.calls[0]["body"]["text"]
    assert "82%" in text and "80%" in text and "KST" in text and "리셋" in text
    observe(hook, "job-1", job(0.83))
    assert len(tgon.calls) == 1
    c = sqlite3.connect(env / "fixer.db")
    assert c.execute("SELECT alert_key FROM telegram_alerts").fetchall() == [("usage:seven_day:pct",)]


def test_below_threshold_silent(client, env, hook, on, tgon):
    sent(client, env, hook, on)
    observe(hook, "job-1", job(0.79))
    assert tgon.calls == []
    assert usage.latest()["seven_util"] == 0.79


def test_ratio_needs_four_old_samples(client, env, hook, on, tgon):
    sent(client, env, hook, on)
    add_old(env, "seven_day", [0.2, 0.2, 0.2])
    observe(hook, "job-1", job(0.40))
    assert tgon.calls == []
    add_old(env, "seven_day", [0.2], hours=60)
    observe(hook, "job-1", job(0.41))
    assert len(tgon.calls) == 1
    assert "평소" in tgon.calls[0]["body"]["text"]
    observe(hook, "job-1", job(0.42))
    assert len(tgon.calls) == 1  # same key, same day


def test_ratio_ignores_small_baseline_and_recent(client, env, hook, on, tgon):
    sent(client, env, hook, on)
    add_old(env, "seven_day", [0.02] * 5)
    observe(hook, "job-1", job(0.30, five=0.01))
    assert tgon.calls == []
    add_old(env, "five_hour", [0.2] * 4, hours=1)  # too recent
    observe(hook, "job-1", job(0.30, five=0.9))
    assert tgon.calls == []


def test_telegram_off_still_stores(client, env, hook, on, tg, monkeypatch):  # noqa: F811
    monkeypatch.setenv("FIXER_TELEGRAM_BOT_TOKEN", "")
    monkeypatch.setenv("FIXER_TELEGRAM_CHAT_ID", "")
    sent(client, env, hook, on)
    observe(hook, "job-1", job(0.9))
    assert tg.calls == [] and usage.latest()["seven_util"] == 0.9


def test_idle_tick_reads_recent_job_without_changing_task(client, env, hook, on, tgon):
    tid = sent(client, env, hook, on)
    hook.jobs["job-1"] = (200, {"status": "done", "pr_url": "https://github.com/menkinds/fixer/pull/1"})
    scheduler.poll_once()
    before = row(env, tid)
    n = len(hook.get_calls)
    hook.jobs["job-1"] = (200, job(0.5, status="done"))
    scheduler.tick()
    assert len(hook.get_calls) == n + 1 and hook.get_calls[-1]["path"] == "/api/jobs/job-1"
    assert usage.latest()["seven_util"] == 0.5
    assert row(env, tid) == before


def test_idle_tick_without_job_does_nothing(client, env, hook, on):
    scheduler.tick()
    assert hook.get_calls == [] and usage.latest() is None


def test_same_sample_skipped_within_10_min(client, env, hook, on):
    sent(client, env, hook, on)
    observe(hook, "job-1", job(0.3))
    observe(hook, "job-1", job(0.3))
    c = sqlite3.connect(env / "fixer.db")
    assert c.execute("SELECT COUNT(*) FROM usage_samples").fetchone()[0] == 1


def test_bad_quota_ignored(client, env, hook, on):
    sent(client, env, hook, on)
    observe(hook, "job-1", {"status": "running", "quota": {"seven_day": {"utilization": "x"}, "five_hour": []}})
    assert usage.latest() is None


def test_logs_have_no_secrets(client, env, hook, on, tgon, caplog):
    caplog.set_level(logging.DEBUG)
    sent(client, env, hook, on)
    observe(hook, "job-1", job(0.95))
    scheduler.tick()
    log_text = caplog.text
    for secret in (HOOK_SECRET, TOKEN, CHAT):
        assert secret not in log_text
        assert all(secret not in t for t in keys(tgon))


def test_cli_usage(client, env, hook, on, capsys, tgon):
    assert cli.main(["usage"]) == 0
    assert "no sample yet" in capsys.readouterr().out
    sent(client, env, hook, on)
    observe(hook, "job-1", job(0.82, five=0.19))
    n = len(tgon.calls)
    assert cli.main(["usage"]) == 0
    out = capsys.readouterr().out
    assert "82%" in out and "19%" in out and "KST" in out and "usage:seven_day:pct would fire" in out
    for secret in (HOOK_SECRET, TOKEN, CHAT):
        assert secret not in out
    assert len(tgon.calls) == n


def test_page_usage_line(client, env, hook, on):
    assert "data-lucide=\"gauge\"" not in client.get("/personal").text
    sent(client, env, hook, on)
    observe(hook, "job-1", job(0.55, five=0.19))
    p = client.get("/personal").text
    assert "19%" in p and "55%" in p and 'data-lucide="gauge"' in p and "KST" in p
    c = client.get("/company").text
    assert "회사 사용량 기록 없음" in c and "사용량 5시간" not in c
    banner = c.split('class="muted usage"')[1].split("</p>")[0]
    assert "19%" not in banner and "55%" not in banner
    assert "<button" not in p.split("사용량")[1].split("</p>")[0]


def test_usage_page_trend(client, env, hook, on):
    sent(client, env, hook, on)
    assert "data-empty" in client.get("/usage").text
    add_old(env, "seven_day", [0.2, 0.4, 0.6], hours=1)
    c = sqlite3.connect(env / "fixer.db")
    c.execute("INSERT INTO usage_samples (observed_at, five_util) VALUES (?, ?)", (db.ts_after(-3600 * 24 * 20), 0.9))
    c.commit()
    c.close()
    r = client.get("/usage")
    assert r.status_code == 200 and 'data-series="lara-seven"' in r.text
    assert r.text.count("<tr><td>") >= 1 and "60%" in r.text
    peaks = lambda t: t.split("data-peaks")[1]  # noqa: E731
    assert "90%" not in peaks(r.text)  # 20 days old: outside 7 days
    assert "90%" in peaks(client.get("/usage?range=30").text)
    assert client.get("/usage?range=bad").status_code == 200  # falls back to 7
    assert 'href="/usage"' in client.get("/").text


def test_chart_points_math():
    pts = [{"t": 0, "five": 0, "seven": None}, {"t": 10, "five": 100, "seven": 50}]
    assert usage.chart_points(pts, "five") == "0,200 640,0"
    assert usage.chart_points(pts, "seven") == "640,100"
    assert usage.chart_points([], "five") == ""


def test_usage_page_lucy_series(client, env, hook, on):
    sent(client, env, hook, on)
    assert "data-empty" in client.get("/usage").text
    c = sqlite3.connect(env / "fixer.db")
    for pct, ago in ((10.0, -3600 * 30), (40.0, -3600 * 5), (55.0, -3600), (99.0, -3600 * 24 * 20)):
        c.execute("INSERT INTO agent_usage (agent, percent_used, recorded_at) VALUES ('lucy', ?, ?)",
                  (pct, db.ts_after(ago)))
    c.execute("INSERT INTO agent_usage (agent, percent_used, recorded_at) VALUES ('other', 77, ?)", (db.ts_after(-60),))
    c.commit()
    c.close()
    r = client.get("/usage")
    assert 'data-series="lucy"' in r.text and "data-empty" not in r.text
    line = r.text.split('data-series="lucy" d="')[1].split('"')[0]
    assert line.count(",") == 3  # 20-day-old and other-agent rows left out
    assert client.get("/usage?range=30").text.split('data-series="lucy" d="')[1].split('"')[0].count(",") == 4


def test_chart_points_shared_span():
    assert usage.chart_points([{"t": 5, "lucy": 100}], "lucy", (0, 10)) == "320,0"


def _agent(env, agent, rows):
    c = sqlite3.connect(env / "fixer.db")
    for pct, ago in rows:
        c.execute("INSERT INTO agent_usage (agent, percent_used, recorded_at) VALUES (?, ?, ?)", (agent, pct, db.ts_after(ago)))
    c.commit()
    c.close()


def test_usage_empty_series_hidden_and_muted(client, env, hook, on):
    sent(client, env, hook, on)
    add_old(env, "seven_day", [0.2, 0.4], hours=1)
    t = client.get("/usage").text
    assert 'data-series="lara-seven"' in t
    for k in ("lucy", "motoko", "muse", "lara-five"):
        assert f'data-series="{k}"' not in t
        assert f'data-legend-item="{k}" data-muted' in t
    assert t.count("기록 없음") == 4
    assert 'data-card="lucy"' not in t and 'data-card="lara-seven"' in t
    svg = t.split("data-chart")[1].split("</svg>")[0]  # the chart only, not the icons
    assert svg.count("<path") == 1 and "<polyline" not in svg


def test_usage_axis_labels_by_range(client, env, hook, on):
    sent(client, env, hook, on)
    add_old(env, "seven_day", [0.2], hours=1)
    for rng, lab in (("1", "시</text>"), ("7", "/")):
        t = client.get(f"/usage?range={rng}").text
        x = t.split("data-x-axis")[1].split("</g>")[0]
        assert lab in x and "<text" in x
        y = t.split("data-y-axis")[1].split("</g>")[0]
        assert all(f">{v}%</text>" in y for v in (0, 25, 50, 75, 100))
    import re
    assert re.search(r">\d\d/\d\d</text>", client.get("/usage?range=7").text)


def test_usage_reset_and_spike_marks(client, env, hook, on):
    sent(client, env, hook, on)
    _agent(env, "lucy", [(10.0, -3600 * 5), (60.0, -3600 * 4), (5.0, -3600 * 3)])
    t = client.get("/usage").text
    assert "data-reset" not in t  # a drop alone is not a reset
    assert t.count("data-spike") == 1 and "급증 +50p" in t
    assert 'data-card="lucy"' in t and "60%" in t
    assert "var(--neon-magenta)" in t
def test_company_tab_usage_banner(client, env):  # noqa: F811
    r = client.get("/inbox?l=company")
    assert "회사 사용량 기록 없음" in r.text
    db.record_agent_usage("motoko", 42, "주간")
    r = client.get("/inbox?l=company")
    assert "회사 사용량 42%" in r.text and "기록 없음" not in r.text


def test_company_tab_never_shows_personal_usage(client, env):  # noqa: F811
    usage.record({"five_util": 0.77, "five_reset": None, "seven_util": 0.66, "seven_reset": None}, None)
    assert "사용량 5시간 77" in client.get("/inbox?l=personal").text
    r = client.get("/inbox?l=company").text
    assert "회사 사용량 기록 없음" in r
    assert "사용량 5시간" not in r and "77%" not in r and "66%" not in r


# ---- reset times: cards and lines come from stored times, not from drops --------------------------

import time  # noqa: E402

from app import events  # noqa: E402


def _lara_resets(env, rows):
    c = sqlite3.connect(env / "fixer.db")
    for ago, five, seven in rows:
        c.execute("INSERT INTO usage_samples (observed_at, five_util, five_reset, seven_util, seven_reset)"
                  " VALUES (?, 0.1, ?, 0.2, ?)", (db.ts_after(ago), five, seven))
    c.commit()
    c.close()


def _lucy_reset(env, pct, ago, reset):
    c = sqlite3.connect(env / "fixer.db")
    c.execute("INSERT INTO agent_usage (agent, percent_used, recorded_at, reset_at) VALUES ('lucy', ?, ?, ?)",
              (pct, db.ts_after(ago), reset))
    c.commit()
    c.close()


def test_parse_reset_from_note():
    ref = db.parse_ts("2026-12-15T01:00:00+00:00").timestamp()
    kst = lambda s: int(__import__("datetime").datetime.fromisoformat(s + "+09:00").timestamp())  # noqa: E731
    assert events.parse_reset("작업함. 리셋 12/17 12:48. 주간 사용량 41%", ref) == kst("2026-12-17T12:48")
    assert events.parse_reset("리셋: 목 12/17 12:48", ref) == kst("2026-12-17T12:48")
    assert events.parse_reset("리셋 01/02 03:00", ref) == kst("2027-01-02T03:00")  # next year
    assert events.parse_reset("리셋 13/40 99:99", ref) is None and events.parse_reset("주간 사용량 4%", ref) is None


def test_lucy_card_shows_reported_reset(client, env, hook, on):
    sent(client, env, hook, on)
    now = int(time.time())
    reset = now + 2 * 86400
    _lucy_reset(env, 10.0, -7200, None)
    _lucy_reset(env, 20.0, -3600, reset)
    _lucy_reset(env, 30.0, -60, None)  # a newer report without a reset keeps the last known one
    card = client.get("/usage").text.split('data-card="lucy"')[1].split("</dl>")[0]
    assert usage._fmt_time(reset) in card
    c = usage.chart_model(7)
    assert [s for s in c["series"] if s["key"] == "lucy"][0]["reset_text"] == usage._fmt_time(reset)


def test_lucy_card_dash_without_reset(client, env, hook, on):
    sent(client, env, hook, on)
    _lucy_reset(env, 10.0, -60, None)
    assert [s for s in usage.chart_model(7)["series"] if s["key"] == "lucy"][0]["reset_text"] == "—"


def test_report_usage_reset_field_and_note(client, env, hook, on):
    sent(client, env, hook, on)
    r = db.record_agent_usage("lucy", 5.0, "x", 1796000000)
    assert r["reset_at"] == 1796000000 and db.latest_agent_reset("lucy") == 1796000000
    from app.mcp import _parse_reset_arg
    assert _parse_reset_arg("2026-12-17T12:48+09:00") == _parse_reset_arg("2026-12-17T12:48") == 1797479280
    assert _parse_reset_arg(1797479280) == 1797479280 and _parse_reset_arg(None) is None


def test_event_note_reset_is_stored(client, env, hook, on):
    sent(client, env, hook, on)
    ev = {"id": 9001, "actor": "lucy", "note": "머지함 리셋 12/17 12:48 주간 사용량 41%",
          "created_at": db.ts_after(-60)}
    assert events.usage_from_event(ev)
    assert db.latest_agent_reset("lucy") is not None
    assert not events.usage_from_event(ev)  # once per event


def test_reset_lines_from_stored_times_only(client, env, hook, on):
    sent(client, env, hook, on)
    now = time.time()
    wk_past, wk_future = int(now - 2 * 86400), int(now + 86400)
    five_past = int(now - 3600 * 3)
    _lara_resets(env, [(-3600 * 50, five_past, wk_past), (-3600, int(now + 3600), wk_future),
                       (-1800, int(now + 3601), wk_future + 2)])  # jitter of a few seconds: one reset
    _lucy_reset(env, 10.0, -3600, int(now - 86400))
    for rng in (1, 7, 30):
        c = usage.chart_model(rng, now)
        keys = [r["key"] for r in c["resets"]]
        assert "lara-five" not in keys or rng == 1
    c7 = usage.chart_model(7, now)
    assert sorted(r["key"] for r in c7["resets"]) == ["lara-seven", "lucy"]  # future reset and 5h are not drawn
    assert {r["label"] for r in c7["resets"]} == {"라라 주간", "루시"}
    x = {r["key"]: r["x"] for r in c7["resets"]}
    p = usage.PLOT
    pw = p["w"] - p["l"] - p["r"]
    assert x["lara-seven"] == round(p["l"] + (5 / 7) * pw, 1)  # 2 days ago of 7
    assert x["lucy"] == round(p["l"] + (6 / 7) * pw, 1)
    c1 = usage.chart_model(1, now)
    assert [r["key"] for r in c1["resets"]] == ["lara-five", "lucy"]  # 1 day: 5h shown, weekly 2 days ago is out
    assert usage.chart_model(30, now)["resets"][0]["key"] == "lara-seven"


def test_no_stored_reset_no_line_and_page(client, env, hook, on):
    sent(client, env, hook, on)
    _agent(env, "lucy", [(10.0, -3600 * 5), (60.0, -3600 * 4), (5.0, -3600 * 3)])
    assert usage.chart_model(7)["resets"] == []
    t = client.get("/usage").text
    assert "50%p" not in t and "저장된 리셋 시각" in t
    now = time.time()
    _lara_resets(env, [(-3600, None, int(now - 86400))])
    t = client.get("/usage").text
    assert 'data-reset="lara-seven"' in t and "라라 주간 리셋" in t


# ---- hold-then-drop at a reset, and the lighter Lara 5-hour color ---------------------------------

def _xy(now, days):
    p = usage.PLOT
    pw, ph = p["w"] - p["l"] - p["r"], p["h"] - p["t"] - p["b"]
    t0 = now - days * 86400
    return (lambda t: round(p["l"] + (min(max(t, t0), now) - t0) / (now - t0) * pw, 1),
            lambda v: round(p["t"] + ph - min(max(v, 0), 100) / 100 * ph, 1))


def _pts(m, key):
    s = next(i for i in m["series"] if i["key"] == key)
    return s, [tuple(float(c) for c in v.split(",")) for v in s["path"][1:].split(" L")]


def test_reset_hold_then_vertical_drop(client, env, hook, on):
    sent(client, env, hook, on)
    now = time.time()
    R = int(now - 3600 * 4)
    _lucy_reset(env, 99.8, -3600 * 6, R)
    _agent(env, "lucy", [(3.0, -3600 * 2)])
    m = usage.chart_model(1, now)
    X, Y = _xy(now, 1)
    s, v = _pts(m, "lucy")
    assert len(v) == 4 and v[1] == (X(R), Y(99.8)) and v[2] == (X(R), Y(0))
    assert v[0][0] != v[1][0] and v[3][1] == Y(3.0)
    assert s["n"] == 2 and len(s["points"]) == 2  # no dot for synthetic vertices
    t = client.get("/usage").text
    assert t.split('data-series="lucy"')[1].split("</svg>")[0].count('class="pt') == 2


def test_no_reset_keeps_straight_line(client, env, hook, on):
    sent(client, env, hook, on)
    now = time.time()
    _agent(env, "lucy", [(20.0, -3600 * 6), (30.0, -3600 * 2)])
    s, v = _pts(usage.chart_model(1, now), "lucy")
    assert len(v) == 2


def test_tail_hold_and_drop(client, env, hook, on):
    sent(client, env, hook, on)
    now = time.time()
    _lucy_reset(env, 97.0, -3600 * 2, int(now + 3600))  # reset still ahead
    s, v = _pts(usage.chart_model(1, now), "lucy")
    X, Y = _xy(now, 1)
    assert len(v) == 2 and v[1] == (X(now), Y(97.0)) and len(s["points"]) == 1
    # reset already passed: hold to R, drop, continue at 0 to now
    c = sqlite3.connect(env / "fixer.db")
    c.execute("DELETE FROM agent_usage")
    c.commit()
    c.close()
    R = int(now - 600)
    _lucy_reset(env, 97.0, -3600 * 2, R)
    s, v = _pts(usage.chart_model(1, now), "lucy")
    assert v[1:] == [(X(R), Y(97.0)), (X(R), Y(0)), (X(now), Y(0))] and len(s["points"]) == 1


def test_lara_five_path_uses_resets_on_7d_view(client, env, hook, on):
    sent(client, env, hook, on)
    now = time.time()
    R = int(now - 3600 * 3)
    _lara_resets(env, [(-3600 * 5, R, R + 99999), (-3600 * 2, R + 18000, R + 99999)])
    m = usage.chart_model(7, now)
    assert not [r for r in m["resets"] if r["key"] == "lara-five"]  # lines stay hidden
    X, Y = _xy(now, 7)
    s, v = _pts(m, "lara-five")
    assert (X(R), Y(0)) in v and len(v) == 4 and s["n"] == 2


def test_lara_five_color_lighter_no_hex(client, env, hook, on):
    sent(client, env, hook, on)
    now = time.time()
    _lara_resets(env, [(-3600, None, None)])
    m = usage.chart_model(1, now)
    c = {i["key"]: i["color"] for i in m["series"]}
    assert c["lara-five"] != c["lara-seven"] and "var(--neon-cyan)" in c["lara-five"]
    assert "#" not in c["lara-five"]
