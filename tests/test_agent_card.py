from app import flow
from tests.test_mcp_dispatch import client, env, hook  # noqa: F401

LONG_KO = "가나다라마바사 에이전트는 개인 작업을 맡아요. " * 6


def test_clean_removes_block_ids_headings_marks():
    t = "# 모토코 ^abc-123\n- **회사** 러너 ^x9\n1. [링크](http://x/y) 설명 <b>굵게</b>\n> 인용 `코드` ~~삭제~~"
    out = flow.clean_profile(t)
    assert out == "모토코 회사 러너 링크 설명 굵게 인용 코드 삭제"
    assert "^" not in out and "#" not in out and "*" not in out and "<" not in out and "(" not in out


def test_clean_keeps_caret_inside_words_and_snake_case():
    assert flow.clean_profile("a^b snake_case x") == "a^b snake_case x"
    assert flow.clean_profile("[[노트|별칭]] 와 [[그냥]]") == "별칭 와 그냥"
    assert flow.clean_profile(None) == "" and flow.clean_profile("  \n ") == ""


def test_clip_short_text_unchanged():
    assert flow.clip_profile("짧은 글이에요.") == "짧은 글이에요."


def test_clip_cuts_at_korean_sentence_end():
    out = flow.clip_profile(LONG_KO)
    assert len(out) <= 200 and out.endswith("요.") and "…" not in out


def test_clip_cuts_at_english_sentence_end():
    t = "First sentence here. " + "word " * 60 + "Done!"
    assert flow.clip_profile(t) == "First sentence here."
    assert flow.clip_profile("What now? " + "x " * 120) == "What now?"


def test_clip_without_sentence_end_cuts_at_space_with_ellipsis():
    out = flow.clip_profile(" ".join(["단어"] * 150))
    assert out.endswith("…") and len(out) <= 201 and out[:-1].split(" ")[-1] == "단어"


def test_clip_no_space_no_end():
    assert flow.clip_profile("가" * 500) == "가" * 199 + "…"


def test_decimal_point_is_not_a_sentence_end():
    assert flow.clip_profile("버전 3.5 " + "가" * 300).endswith("…")


def test_card_has_same_size_rules_and_skeleton(client, env):
    html = client.get("/").text
    assert "width:360px" in html and "min-height:320px" in html and "calc(100vw - 32px)" in html
    assert 'id="agent-skel"' in html and "더 보기" in html and 'aria-controls="prof-lara"' in html
    assert "기록 없음</dd>" not in html
    assert "마지막 접속</dt>" in html and "FIXER 최근 호출</dt>" in html and "남은 사용량</dt>" in html
    assert 'data-f="contact" class="empty">—' in html
