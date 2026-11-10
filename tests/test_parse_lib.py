"""Regression tests for src/parse/parse_lib.py. Run from the repo root: python tests/test_parse_lib.py (or pytest)."""
import sys

sys.path.insert(0, "src/parse")
import parse_lib as P


def doc(body):
    return ("<html><body>" + body + "</body></html>").encode()


def test_source_line_wrap_inside_heading():
    t = P.html_to_text(doc('<P><A NAME="s"></A>ITEM\n1A. RISK FACTORS</P><P>Body.</P>'))
    assert "ITEM 1A. RISK FACTORS" in t.split("\n")


def test_source_line_wrap_inside_sentence_stays_one_line():
    t = P.html_to_text(doc("<P>Some of our competitors may be more successful than us, including AI, to\nimprove their operations.</P>"))
    assert "AI, to improve their operations." in t


def test_blocks_still_break_lines():
    t = P.html_to_text(doc("<P>First paragraph.</P><P>Second paragraph.</P><TABLE><TR><TD>a</TD><TD>b</TD></TR></TABLE>"))
    assert t.split("\n") == ["First paragraph.", "Second paragraph.", "a", "b"]


def test_unclosed_paragraph_tags_are_not_a_problem_here():
    t = P.html_to_text(doc("<P>One.</P>\n<P>Two.</P>\n"))
    assert t.split("\n") == ["One.", "Two."]


def test_ix_header_removed():
    t = P.html_to_text(doc("<ix:header><ix:hidden>HIDDEN XBRL</ix:hidden></ix:header><P>Visible text.</P>"))
    assert "HIDDEN" not in t and "Visible text." in t


def test_pre_blocks_keep_their_newlines():
    body = "".join("<PRE>Item 1. Business\nWe sell things.\n</PRE>" for _ in range(6))
    t = P.html_to_text(doc(body))
    assert "Item 1. Business" in t.split("\n")


def test_heading_wrapped_in_source_is_found_by_the_section_extractor():
    long = "Our risks are described here. " * 60
    t = P.html_to_text(doc(f"<P>ITEM\n1. BUSINESS</P><P>{long}</P><P>ITEM\n1A. RISK FACTORS</P><P>{long}</P><P>ITEM\n7. MD&A</P><P>{long}</P><P>ITEM 8.</P>"))
    s = P.extract_sections(t)
    assert len(s["1"]) > 1000 and len(s["1a"]) > 1000 and len(s["7"]) > 1000


if __name__ == "__main__":
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for fn in fns:
        fn()
        print("ok  ", fn.__name__)
    print(f"{len(fns)} tests passed")
