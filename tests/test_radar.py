"""Tests for app/radar.py: positions of the 13 context cards on the radar and the toggle helpers. No Streamlit, no network.
Run from the repo root: python tests/test_radar.py (or pytest)."""
import itertools
import math
import re
import sys

sys.path.insert(0, "app")
import radar as R

DOC = R.load()
POS = R.positions(DOC)
RECIPE_IDS = {"sentences_total", "main_population", "concrete_share", "p0_2024", "business_2026", "generative"}
PAGE_ORDER = ["home", "data", "trends", "gap", "sent", "qa"]


def test_thirteen_unique_ids_in_file_order():
    ids = [p["id"] for p in POS]
    assert len(ids) == 13 and len(set(ids)) == 13 and ids == [c["id"] for c in DOC["cards"]]


def test_all_positions_are_inside_the_circle_and_on_the_two_rings():
    for p in POS:
        assert math.hypot(p["x"], p["y"]) <= 0.88 + 1e-9, p["id"]
        assert abs(math.hypot(p["x"], p["y"]) - p["radius"]) < 1e-9
        base = R.INNER if p["has_recipe"] else R.OUTER
        assert abs(p["radius"] - base) <= R.STAGGER + 1e-9


def test_the_inner_ring_is_for_exactly_the_six_cards_with_a_recipe():
    inner = {p["id"] for p in POS if p["has_recipe"]}
    assert inner == RECIPE_IDS and len(inner) == 6
    assert all(p["radius"] < 0.6 for p in POS if p["has_recipe"]) and all(p["radius"] > 0.7 for p in POS if not p["has_recipe"])


def test_sectors_follow_the_stated_order_clockwise_from_the_top():
    assert [p["id"] for p in DOC["pages"]] == PAGE_ORDER
    for si, pid in enumerate(PAGE_ORDER):
        for p in POS:
            if p["page_id"] == pid:
                assert si * 60 <= p["angle"] <= (si + 1) * 60
    first = [p for p in POS if p["page_id"] == "home"][0]
    assert first["x"] > 0 and first["y"] > 0                  # clockwise from the top: the first sector is at the upper right
    one = [p for p in POS if p["page_id"] == "trends"][0]
    assert abs(one["angle"] - 150) < 1e-9                       # one card sits at 50 percent of the arc


def test_fractions_inside_a_sector():
    for pid, fr in (("home", [0.2, 0.8]), ("data", [0.15, 0.5, 0.85]), ("trends", [0.5]), ("gap", [0.15, 0.5, 0.85])):
        si = PAGE_ORDER.index(pid)
        angles = [p["angle"] for p in POS if p["page_id"] == pid]
        assert all(abs(a - (si * 60 + f * 60)) < 1e-9 for a, f in zip(angles, fr))


def test_the_stagger_applies_to_two_cards_of_the_same_ring():
    home = [p for p in POS if p["page_id"] == "home"]
    assert [p["radius"] for p in home] == [round(R.INNER - R.STAGGER, 4), round(R.INNER + R.STAGGER, 4)]
    qa = [p for p in POS if p["page_id"] == "qa"]
    assert [p["radius"] for p in qa] == [round(R.OUTER - R.STAGGER, 4), round(R.OUTER + R.STAGGER, 4)]
    data = [p for p in POS if p["page_id"] == "data"]
    assert [p["radius"] for p in data] == [R.OUTER] * 3          # three on one ring: no stagger


def test_no_two_dots_are_closer_than_the_minimum_in_pixels():
    for radius_px, minimum in ((176, 50), (236, 65)):
        for a, b in itertools.combinations(POS, 2):
            d = math.hypot(a["x"] - b["x"], a["y"] - b["y"]) * radius_px
            assert d >= minimum, (a["id"], b["id"], round(d, 1), radius_px)


def test_toggle_card_adds_removes_and_respects_the_limit():
    assert R.toggle_card([], "rho") == ["rho"] and R.toggle_card(["rho"], "rho") == []
    six = ["sentences_total", "main_population", "ai_per_10k", "rd_coverage", "rd_ratio", "concrete_share"]
    assert R.toggle_card(six, "rho") == six and R.toggle_card(six, "rd_ratio") == [i for i in six if i != "rd_ratio"]


def test_toggle_sector_adds_up_to_six_and_removes_when_all_are_selected():
    data = ["ai_per_10k", "rd_coverage", "rd_ratio"]
    assert R.toggle_sector([], data) == data
    assert R.toggle_sector(data, data) == []
    assert R.toggle_sector(["rho"] + data, data) == ["rho"]
    assert R.toggle_sector(["ai_per_10k"], data) == ["ai_per_10k", "rd_coverage", "rd_ratio"]
    five = ["sentences_total", "main_population", "concrete_share", "rho", "p0_2024"]
    assert R.toggle_sector(five, data) == five + ["ai_per_10k"]            # only one place left
    assert R.toggle_sector([], []) == []


def test_apply_event_reads_both_selection_names():
    sel, changed = R.apply_event([], {"dot": [{"card_id": "rho"}], "name": []}, DOC)
    assert sel == ["rho"] and changed is True
    sel, changed = R.apply_event(sel, {"dot": [], "name": [{"page_id": "data"}]}, DOC)
    assert sel == ["rho", "ai_per_10k", "rd_coverage", "rd_ratio"] and changed is True
    assert R.apply_event(sel, {"dot": [], "name": []}, DOC) == (sel, False) and R.apply_event(sel, None, DOC) == (sel, False)
    assert R.fake_verify(["rho", "sentences_total"], DOC) == {"rho": "no_recipe", "sentences_total": "match"}


def test_a_click_on_a_page_name_toggles_the_whole_sector_and_sets_the_change_flag():
    sel, changed = R.apply_event(["rho"], {"name": [{"page_id": "data"}]}, DOC)
    assert sel == ["rho", "ai_per_10k", "rd_coverage", "rd_ratio"] and changed
    sel, changed = R.apply_event(sel, {"name": [{"page_id": "data"}]}, DOC)
    assert sel == ["rho"] and changed                                          # all three were selected: the sector is removed
    sel, changed = R.apply_event(["sentences_total", "main_population", "concrete_share", "rho", "p0_2024"], {"name": [{"page_id": "data"}]}, DOC)
    assert len(sel) == 6 and sel[-1] == "ai_per_10k"                           # up to the limit only


def test_badge_data_for_the_four_results_uses_amber_and_blue_only():
    rows = R.badge_rows({"sentences_total": "match", "rho": "no_recipe", "p0_2024": "differs", "qa_run2": "error", "unknown": "match", "ask_twice": "bogus"}, DOC)
    by = {r["card_id"]: r for r in rows}
    assert set(by) == {"sentences_total", "rho", "p0_2024", "qa_run2"}           # unknown ids and unknown results are dropped
    assert by["sentences_total"]["symbol"] == "\u2713" and by["rho"]["symbol"] == "-" and by["p0_2024"]["symbol"] == "!" and by["qa_run2"]["symbol"] == "?"
    assert by["p0_2024"]["fill"] == "#E9C46A" and by["p0_2024"]["mark"] == "#7A5200"
    pos = {p["id"]: p for p in POS}
    for cid, r in by.items():
        assert abs(r["x"] - (pos[cid]["x"] + R.BADGE_OFFSET)) < 1e-9 and abs(r["y"] - (pos[cid]["y"] + R.BADGE_OFFSET)) < 1e-9
    for fill, mark in ((v[1], v[2]) for v in R.BADGE_STYLES.values()):
        for colour in (fill, mark):
            r_, g_, b_ = (int(colour[i:i + 2], 16) for i in (1, 3, 5))
            assert not (g_ > r_ + 40 and g_ > b_ + 40) and not (r_ > g_ + 90 and r_ > b_ + 90), colour       # neither green nor red
    assert R.badge_rows({}, DOC) == [] and R.badge_rows(None, DOC) == []


def test_beams_exist_only_for_selected_ids_and_start_at_the_centre():
    assert R.beam_rows([], DOC) == []
    rows = R.beam_rows(["rho", "sentences_total", "nonsense"], DOC)
    assert [r["card_id"] for r in rows] == ["sentences_total", "rho"]            # file order, unknown ids ignored
    pos = {p["id"]: p for p in POS}
    for r in rows:
        assert (r["x0"], r["y0"]) == (0.0, 0.0) and (r["x"], r["y"]) == (pos[r["card_id"]]["x"], pos[r["card_id"]]["y"])


def test_the_radar_default_size_is_440_and_the_dots_are_glass_spheres():
    import inspect
    sys.path.insert(0, "app")
    import charts as C
    assert inspect.signature(C.radar_chart).parameters["size"].default == 440
    spec = C.radar_chart(["rho"], {"rho": "match"}).to_dict()
    assert spec["width"] == 440 and spec["height"] == 440
    marks = set()
    gradients = []
    for layer in spec["layer"]:
        m = layer["mark"]
        marks.add(m["type"] if isinstance(m, dict) else m)
        if isinstance(m, dict) and isinstance(m.get("fill"), dict) and m["fill"].get("gradient") == "radial":
            stops = [(st["offset"], st["color"]) for st in m["fill"]["stops"]]
            gradients.append((stops, m["stroke"], m["strokeWidth"]))
    assert marks <= {"circle", "line", "rule", "text", "point"}, marks              # no icons or images; the point mark is only the small highlight
    assert len(gradients) == 2                                                      # one layer of unselected and one of selected dots
    assert ([(0, "#FFFFFF"), (1, "#D3E5F1")], "#4F8CB0", 1.6) in gradients and ([(0, "#6AA6CC"), (1, "#1F5F86")], "#17476A", 1.6) in gradients
    points = [l["mark"] for l in spec["layer"] if isinstance(l["mark"], dict) and l["mark"]["type"] == "point"]
    assert len(points) == 2 and all(p["color"] == "#FFFFFF" and p["xOffset"] < 0 and p["yOffset"] < 0 for p in points)
    assert sorted(p["opacity"] for p in points) == [0.35, 0.8]
    text = str(spec).lower().replace("recomputed", "").replace("registered", "")
    assert not re.search(r"red|green|#d62728|#2ca02c", text)
    nosel = C.radar_chart([], None).to_dict()                                       # nothing selected: no selected-dot layers
    assert sum(1 for l in nosel["layer"] if isinstance(l["mark"], dict) and isinstance(l["mark"].get("fill"), dict)) == 1


def test_the_module_is_ascii_without_streamlit_or_network_code():
    for path in ("app/radar.py", "app/radar_probe.py", "app/dock_probe.py"):
        assert open(path, encoding="utf-8").read().isascii(), path
    src = open("app/radar.py", encoding="utf-8").read()
    assert not re.search(r"^\s*(import|from)\s+(streamlit|requests|urllib|socket|pymongo)", src, re.M)


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
    print(f"{len(tests)} tests passed")
