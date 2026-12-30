"""Guard against accidental matches across repeated labels and nested controls."""

import os

import pytest
from crawlumo import bridge, scan

URL = "https://guide.example/"


def audit(rows, tree, **kwargs):
    def get(url):
        return dict(
            status=200,
            headers={},
            text="User-agent: *" if url.endswith("txt") else "<h1>Guide</h1>",
        )

    dom = dict(items=rows, total=len(rows), url=URL, stable=True)
    dom.update(kwargs)
    return bridge.compare_views(scan.page(URL, get), "neo", dom, tree)


def links(labels):
    return [["link", x, ""] for x in labels], "\n".join(f'- link "{x}"' for x in labels)


def test_context_is_unique_and_does_not_assume_order():
    rows, _ = links(["A", "Docs", "B", "X", "Docs", "Y"])
    _, tree = links(["X", "Docs", "Y", "A", "Docs", "B"])
    result = audit(rows, tree)
    assert result["counts"] == {"matched": 4, "context_match": 2}
    assert [v["agent_index"] for v in result["evidence"] if "agent_index" in v] == [
        4,
        1,
    ]
    assert audit(rows, tree, stable=False)["counts"]["ambiguous"] == 2
    assert audit(rows, "# cut: more\n" + tree)["counts"]["ambiguous"] == 2
    assert audit(rows, tree + '\n- link "Docs"')["counts"]["ambiguous"] == 2
    assert audit(rows, tree, total=7, cut=True)["counts"]["ambiguous"] == 2


@pytest.mark.parametrize(
    "labels",
    [
        ["A", "Docs", "B"] * 2,
        ["A", "Docs", "Docs", "B"],
        ["A", "Docs", "", "B", "Docs", ""],
    ],
)
def test_indistinguishable_or_empty_neighbors(labels):
    result = audit(*links(labels))
    assert all(
        r["status"] == "ambiguous" for r in result["evidence"] if r["label"] == "Docs"
    )


def test_unique_landmarks_and_boundaries():
    rows = [
        ["link", "Docs", "", "", zone, False] for zone in ("navigation", "contentinfo")
    ]
    tree = '- contentinfo:\n  - link "Docs"\n- navigation:\n  - link "Docs"'
    r = audit(rows, tree)
    assert [x["agent_index"] for x in r["evidence"]] == [1, 0]
    assert audit(rows, '- navigation:\n  - link "Docs"\n  - link "Docs"')["counts"] == {
        "ambiguous": 2
    }
    assert audit(rows, '- navigation:\n  - text: Next\n- link "Docs"\n- link "Docs"')[
        "counts"
    ] == {"ambiguous": 2}


def test_heading_does_not_borrow_name_or_claim_unrelated_control():
    rows = [
        ["link", "FAQ", ""],
        ["heading", "FAQ", "", "link", "main", False],
        ["link", "FAQ", ""],
    ]
    tree = '- link "FAQ"\n- heading [level=2]:\n  - link "FAQ"'
    r = audit(rows, tree)
    assert r["evidence"][1]["status"] == "nested_control"
    assert r["evidence"][1]["agent_matches"] == 0
    assert r["evidence"][2]["parent_role"] == "heading"
    assert r["comparison"]["status"] == "limited"
    assert audit(rows, tree.replace("  - link", "- link"))["counts"]["ambiguous"] == 2


def test_explicit_label_wins_without_double_assignment():
    rows = [["button", "Open", "Open menu", "", "", True], ["button", "Open", ""]]
    r = audit(rows, '- button "Open menu"\n- button "Open"')
    assert r["evidence"][0]["status"] == "alternate_name"
    assert audit(rows, '- button "Open"')["evidence"][0]["status"] == "not_matched"


def test_compound_heading_requires_exact_role_and_full_name():
    h = "Install Link to this section: Install"
    rows = [["heading", "Install", h]]
    assert audit(rows, f'- heading "{h}"')["counts"] == {"alternate_name": 1}
    assert audit(rows, f'- link "{h}"')["counts"] == {"not_matched": 1}


def test_invalid_context_rejected():
    with pytest.raises(ValueError):
        audit([["link", "Page", "", "", "url", False]], '- link "Page"')


@pytest.mark.skipif(
    not os.environ.get("CRAWLUMO_BROWSER"), reason="optional Chromium probe"
)
def test_context_from_rendered_page():
    from playwright.sync_api import sync_playwright

    with sync_playwright() as api, api.chromium.launch() as browser:
        page = browser.new_page()
        page.set_content("""
        <nav><a href="/" role="button" aria-labelledby="name">Read</a></nav>
        <span id="name">Read guide</span>
        <main><h2>Setup<a aria-label="Link to Setup" href="#setup"></a></h2>
        <h3><a href="#a">Docs</a><a style="visibility:hidden" href="#b">Hide</a></h3>
        <button aria-labelledby="secret">Publish</button><span hidden id="secret">Hidden label</span><div aria-hidden="true"><a href="/">Clone</a></div></main>
        """)
        items = page.evaluate(bridge.PROBE.replace("__OFFSET__", "0"))["items"]
        assert items[0] == [
            "button",
            "Read",
            "Read guide",
            "",
            "navigation",
            True,
            False,
        ]
        assert items[1][2] == "Setup Link to Setup"
        assert items[2][3] == "link"
        assert "Hidden label" not in str(items)
        assert items[-1][-1] is True


def test_filtered_alias_is_not_returned_without_snapshot_proof():
    rows = [["button", "Open", "Unconfirmed name", "", "", True]]
    row = audit(rows, '- button "Open"')["evidence"][0]
    assert row["status"] == "not_matched" and row["alternate_name"] is None


def test_devtools_specialized_link_under_named_heading():
    stats = {}
    text = """uid=1_0 heading "Guide" level="2"
  uid=1_1 doc-backlink "Guide" url="https://guide.example/#section"
uid=1_2 doc-note "Unrelated"
uid=1_3 button "doc-backlink"
"""
    rows, _ = bridge.parse_ax(text, "devtools", stats=stats)
    assert rows == [["heading", "Guide"], ["link", "Guide"], ["button", "doc-backlink"]]
    assert stats["heading_children"] == {1: 0}
    assert stats["specialized_links"] == {"doc-backlink": 1}


@pytest.mark.parametrize("label,alias", [("Docs", ""), ("", "Docs")])
def test_aria_hidden_copy_does_not_consume_accessible_match(label, alias):
    rows = [
        ["link", label, alias, "", "main", bool(alias), marked]
        for marked in [True, False]
    ]
    result = audit(rows, '- link "Docs"')
    assert result["evidence"][0]["status"] == "aria_hidden"
    assert result["evidence"][1]["status"] == ("alternate_name" if alias else "matched")
    assert result["comparison"]["aria_hidden"] == 1
    assert result["comparison"]["unresolved"] == 1
    assert result["comparison"]["status"] == "limited"
    assert (
        audit(rows, '- link "Docs"\n- link "Docs"')["evidence"][1]["status"]
        == "ambiguous"
    )


def test_equal_button_labels_need_distinct_heading_evidence():
    rows = [
        ["heading", "Setup", ""],
        ["button", "Copy", ""],
        ["heading", "Build", ""],
        ["button", "Copy", ""],
    ]
    tree = '- heading "Build"\n- button "Copy"\n- heading "Setup"\n- button "Copy"'
    r = audit(rows, tree)
    assert [row.get("agent_index") for row in r["evidence"][1::2]] == [3, 1]
    assert r["evidence"][1]["preceding_heading"] == 0
    assert all(
        row["status"] == "ambiguous"
        for row in audit(rows, tree.replace("Setup", "Build"))["evidence"][1::2]
    )
    assert audit(rows, tree, stable=False)["counts"]["ambiguous"] == 2


def test_hidden_duplicates_do_not_hide_tab_stops():
    rows = [
        ["link", "Buy", "", "", "main", False, hidden] for hidden in (True, True, False)
    ]
    r = audit(rows, '- link "Buy"', hiddenLinks=[[0, True, False], [1, True, True]])
    assert r["comparison"]["unresolved"] == 2
    assert r["comparison"]["review_reasons"] == {
        "hidden_duplicate": 1,
        "hidden_tab_stop": 1,
    }
    partial = audit(rows, '- link "Buy"', stable=False, hiddenLinks=[[0, True, False]])
    assert partial["comparison"]["review_reasons"] == {"hidden_control": 2}
    with pytest.raises(ValueError):
        audit(rows, '- link "Buy"', hiddenLinks=[[2, True, False]])


def test_counter_is_evidence_only():
    r = audit([["link", "people are online", ""]], '- link "2 4 3 people are online"')
    assert r["evidence"][0]["status"] == "not_matched"
    assert r["comparison"]["review_reasons"] == {"numeric_prefix": 1}
    assert r["comparison"]["unresolved"] == 1


def test_flattened_child_is_not_a_heading_match():
    rows = [
        ["heading", "Details", "", "button", "main", False],
        ["button", "Details", ""],
    ]
    r = audit(rows, '- heading [level=2]\n- button "Details"')
    assert r["comparison"]["review_reasons"] == {"control_label_observed": 1}
    assert r["evidence"][0]["matched_control_index"] == 1
    assert r["comparison"]["unresolved"] == 1


@pytest.mark.skipif(
    not os.environ.get("CRAWLUMO_BROWSER"), reason="optional Chromium probe"
)
def test_graphic_names_and_local_destination_checks():
    from playwright.sync_api import sync_playwright

    with sync_playwright() as api, api.chromium.launch() as browser:
        page = browser.new_page()
        page.set_content("""
        <button style="opacity:0">Invisible</button><a href="/outside"><svg width="12" height="12"><title>Source</title></svg> (new tab)</a>
        <button><svg aria-label="Copy" width="12" height="12"></svg></button>
        <button><svg aria-hidden="true" aria-label="Decorative"></svg></button>
        <a href="/map">Places<canvas role="img" aria-label="World map"></canvas></a>
        <a href="/private-destination">Docs</a>
        <div aria-hidden="true">
          <a tabindex="-1" href="/private-destination">Docs</a><a href="/other">Docs</a>
        </div>""")
        data = page.evaluate(bridge.PROBE.replace("__OFFSET__", "0"))
        assert data["transparentButtons"] == 1
        assert data["items"][0][2].strip() == "Source (new tab)"
        assert data["items"][1][2].strip() == "Copy"
        assert data["items"][2][2] == ""
        assert data["items"][3][2] == "Places World map"
        assert data["hiddenLinks"] == [[5, True, False], [6, False, True]]
        assert "private-destination" not in str(data)


def test_named_image_is_not_a_button_name():
    rows = [["button", "", "Copy"]]
    tree = '- button [ref=e1]:\n  - img "Copy" [ref=e2]'
    r = audit(rows, tree)
    assert r["comparison"]["review_reasons"] == {"named_graphic": 1}
    assert r["counts"] == {"no_visible_text": 1}
    assert audit(rows, tree.replace("  - img", "- img"))["comparison"][
        "review_reasons"
    ] == {"missing_text": 1}


def test_filtered_alternate_prevents_wrong_role_advice():
    alias = "This name is too long to export. " * 5
    r = audit([["link", "Map", alias]], '- heading "Map"')
    assert r["comparison"]["review_reasons"] == {"filtered_alternate": 1}
    assert alias not in str(r)
    assert r["comparison"]["unresolved"] == 1


def test_clipped_space_is_not_a_complete_label():
    name = "word " * 23 + "short"
    assert len(name) == 120
    r = audit([["link", "Map", name + " "]], f'- link "{name}"')
    assert r["comparison"]["review_reasons"] == {"filtered_alternate": 1}
    r = audit([["link", name + " ", ""]], f'- link "{name}"')
    assert r["counts"] == {"excluded": 1}


def test_repeated_buttons_follow_references_even_when_order_changes():
    rows = [["heading", "Examples", ""], ["button", "Copy", ""], ["button", "Copy", ""]]
    tree = '- heading "Examples"\n- button "Copy" [ref=e2]\n- button "Copy" [ref=e1]'
    bounds = {"1": [5, 10, 20, 30], "2": [5, 80, 20, 30]}
    refs = {"e1": bounds["1"], "e2": bounds["2"]}
    r = audit(rows, tree, buttonBoxes=bounds, _refBoxes=refs)
    first, second = r["evidence"][1:]
    assert [first["agent_index"], second["agent_index"]] == [2, 1]
    assert r["comparison"]["reference_box_matches"] == 2
    assert first["button_location"] == dict(
        preceding_heading="Examples", heading_index=0, occurrence=1, total=2
    )
    assert second["button_location"]["occurrence"] == 2
    assert "buttonBoxes" not in str(r) and "_refBoxes" not in str(r)


@pytest.mark.parametrize(
    "case",
    [
        "same_dom",
        "same_agent",
        "changed",
        "malformed",
        "unstable",
        "truncated",
        "duplicate_ref",
        "wrong_name",
        "wrong_viewport",
    ],
)
def test_reject_unreliable_bounds(case):
    rows = [["button", "Copy", ""], ["button", "Copy", ""]]
    tree = '- button "Copy" [ref=e1]\n- button "Copy" [ref=e2]'
    boxes = {"0": [2, 5, 10, 20], "1": [2, 45, 10, 20]}
    refs = {"e1": boxes["0"], "e2": boxes["1"]}
    extra = {}
    if case == "same_dom":
        boxes["0"] = boxes["1"]
    if case == "same_agent":
        refs["e1"] = refs["e2"]
    if case == "changed":
        refs = {"e1": [2, 6, 10, 20], "e2": [2, 46, 10, 20]}
    if case == "malformed":
        refs = {"e1": [True, 5, 10, 20], "e2": [{}, 45, 10, 20]}
    if case == "unstable":
        extra["stable"] = False
    if case == "truncated":
        tree = "# cut: truncated\n" + tree
    if case == "duplicate_ref":
        tree = tree.replace("e2", "e1")
    if case == "wrong_name":
        tree = tree.replace("Copy", "Paste")
    if case == "wrong_viewport":
        page = scan.page(
            URL,
            lambda url: dict(
                status=200,
                headers={},
                text="User-agent: *" if url.endswith("txt") else "<main>Test</main>",
            ),
        )
        dom = dict(
            items=rows,
            total=2,
            stable=True,
            url=URL,
            viewport=[600, 800],
            buttonBoxes=boxes,
            _refBoxes=refs,
        )
        result = bridge.compare_views(page, "neo", dom, tree, requested=(1280, 720))
    else:
        result = audit(rows, tree, buttonBoxes=boxes, _refBoxes=refs, **extra)
    assert result["comparison"]["reference_box_matches"] == 0
    assert result["comparison"]["unresolved"] == 2


def test_conflicting_heading_and_reference_do_not_claim_identity():
    rows = [
        ["heading", "One", ""],
        ["button", "Copy", ""],
        ["heading", "Two", ""],
        ["button", "Copy", ""],
    ]
    tree = '- heading "One"\n- button "Copy" [ref=e1]\n- heading "Two"\n- button "Copy" [ref=e2]'
    boxes = {"1": [2, 5, 10, 20], "3": [2, 45, 10, 20]}
    result = audit(
        rows, tree, buttonBoxes=boxes, _refBoxes={"e1": boxes["3"], "e2": boxes["1"]}
    )
    assert result["counts"]["ambiguous"] == 2
    assert all(x["context_conflict"] for x in result["evidence"][1::2])


def test_inline_button_name_preserves_its_own_ref():
    rows = [["button", "", "Like"], ["button", "", "Like"]]
    tree = "- button [ref=e5]: Like\n- button [ref=e9]: Like"
    bounds = {"0": [5, 70, 20, 30], "1": [5, 10, 20, 30]}
    r = audit(
        rows, tree, buttonBoxes=bounds, _refBoxes={"e9": bounds["0"], "e5": bounds["1"]}
    )
    assert [v["agent_index"] for v in r["evidence"]] == [1, 0]
    assert r["agent"]["text_labels"] == 2


@pytest.mark.parametrize("role", ["heading", "link", "tab"])
def test_repeated_elements_with_reordered_references(role):
    rows = [[role, "Guide", ""]] * 2
    boxes = {"0": [0, 20, 80, 30], "1": [0, 70, 80, 30]}
    tree = f'- {role} "Guide" [ref=e1]\n- {role} "Guide" [ref=e2]'
    r = audit(
        rows, tree, buttonBoxes=boxes, _refBoxes={"e1": boxes["1"], "e2": boxes["0"]}
    )
    assert [x["agent_index"] for x in r["evidence"]] == [1, 0]
    assert not r["comparison"]["ambiguous"]
    assert all("button_location" not in x for x in r["evidence"])


def test_unequal_group_only_locates_the_element_with_evidence():
    rows = [["link", "Docs", ""]] * 2
    boxes = {"0": [0, 20, 80, 30], "1": [0, 70, 80, 30]}
    r = audit(
        rows, '- link "Docs" [ref=e1]', buttonBoxes=boxes, _refBoxes={"e1": boxes["1"]}
    )
    assert r["evidence"][1]["group_size_differs"]
    assert r["evidence"][0]["status"] == "ambiguous"
    assert r["comparison"]["unresolved_by_role"] == {"link": 1}
    assert r["comparison"]["unresolved_controls"] == 1


@pytest.mark.parametrize(
    "prefix,ok",
    [("\ue003 ", True), ("Buy ", False), ("1 ", False), ("\ue001 New ", False)],
)
def test_icon_prefix_needs_full_label_and_unique_geometry(prefix, ok):
    box = [4, 5, 60, 40]
    tree = f'- link "{prefix}Docs" [ref=e1]'
    rows = [["link", "Docs", ""]]
    r = audit(rows, tree, buttonBoxes={"0": box}, _refBoxes={"e1": box})
    assert bool(r["evidence"][0].get("icon_affix")) is ok
    assert audit(rows, tree)["comparison"]["unresolved"] == 1


def test_unnamed_devtools_heading_level_is_not_a_parse_failure():
    stats = {}
    rows, _ = bridge.parse_ax('uid=1_1 heading level="3"', "devtools", stats=stats)
    assert rows == [["heading", ""]] and stats["invalid"] == 0


def test_anchor_fragment_in_heading():
    rows = [["heading", "Colors #", ""], ["link", "#", ""]]
    r = audit(rows, '- heading [level=3]:\n  - text: Colors\n  - link "#" [ref=e1]')
    assert r["counts"] == {"matched": 2}


@pytest.mark.parametrize("second,expected", [(2, 2), (3, 0), (None, 0)])
def test_heading_levels_need_complete_unique_evidence(second, expected):
    rows = [["heading", "Images", ""]] * 2
    tree = '- heading [level=2]: Images\n- heading "Images" [level=3]'
    r = audit(rows, tree, headingLevels={"0": 3, "1": second})
    assert r["counts"].get("context_match", 0) == expected
    if expected:
        assert [x["heading_level"] for x in r["evidence"]] == [3, 2]
        assert [x["agent_index"] for x in r["evidence"]] == [1, 0]


def test_control_text_paragraphs_and_suffix():
    rows = [["button", "root Root element", ""], ["link", "Elements", ""]]
    tree = '- button [ref=e2]:\n  - paragraph [ref=e3]: root\n  - paragraph [ref=e4]: Root element\n- link "Elements \ue013" [ref=e5]'
    box = [0, 24, 30, 22]
    r = audit(rows, tree, elementBoxes={"1": box}, _refBoxes={"e5": box})
    assert r["evidence"][0]["status"] == "matched"
    assert r["evidence"][1]["icon_affix"] == "suffix"


@pytest.mark.parametrize(
    "name,status",
    [
        ("\u200b \u200b Send", "context_match"),
        ("SEND SEND", "not_matched"),
        ("S\u200bend", "not_matched"),
    ],
)
def test_browser_name_variation_requires_bounds(name, status):
    box = [0, 26, 40, 40]
    tree = f'- button "{name}" [ref=e1]'
    r = audit(
        [["button", "Send", ""]], tree, elementBoxes={"0": box}, _refBoxes={"e1": box}
    )
    row = r["evidence"][0]
    assert row["status"] == status
    if name == "SEND SEND":
        assert row["review_reason"] == "duplicated_name" and row["observed_index"] == 0
        assert r["comparison"]["unresolved"] == 1
    if status == "context_match":
        assert row["zero_width_prefix"]
    assert audit([["button", "Send", ""]], tree)["comparison"]["unresolved"] == 1


@pytest.mark.parametrize(
    "stable,disabled,tab,action",
    [
        (True, False, True, "check_keyboard_name"),
        (False, False, True, "inspect_control"),
        (True, True, False, "recheck_enabled_state"),
        (True, False, False, "inspect_control"),
    ],
)
def test_unlabelled_controls_are_reviewed_not_passed(stable, disabled, tab, action):
    box = [1, 2, 30, 30]
    r = audit(
        [["button", "", ""]],
        "- button [ref=e3]",
        stable=stable,
        controlState={"0": [tab, disabled, True]},
        elementBoxes={"0": box},
        _refBoxes={"e3": box},
    )
    assert r["comparison"]["review_actions"] == {action: 1}
    assert r["comparison"]["unresolved"] == 1
    assert r["evidence"][0]["status"] == "no_visible_text"
    assert ("observed_index" in r["evidence"][0]) == stable


def test_filtered_name_is_not_an_unnamed_keyboard_stop():
    box = [1, 2, 30, 30]
    r = audit(
        [["button", "", ""]],
        '- button "secret: example" [ref=e3]',
        controlState={"0": [True, False, False]},
        elementBoxes={"0": box},
        _refBoxes={"e3": box},
    )
    assert r["comparison"]["review_actions"] == {"inspect_control": 1}
    assert "snapshot_name_present" not in r["evidence"][0]
    assert "secret: example" not in str(r)


def test_glyph_is_identity_evidence_but_not_an_action_description():
    box = [2, 5, 40, 25]
    r = audit(
        [["link", "", ""]],
        '- link "\uf002" [ref=e1]',
        controlState={"0": [True, False, True]},
        elementBoxes={"0": box},
        _refBoxes={"e1": box},
    )
    assert r["comparison"]["review_actions"] == {"check_spoken_name": 1}
    assert r["comparison"]["unresolved"] == 1
    assert r["evidence"][0]["icon_font_only"]


def test_title_is_only_an_alias_when_the_heading_has_its_own_name():
    rows = [
        ["heading", "Demo", "Demo Comment", "link", "main", False],
        ["link", "Demo", ""],
        ["button", "", "Comment"],
    ]
    tree = '- heading [level=2]:\n  - link "Demo"\n  - button "Comment"'
    assert audit(rows, tree)["evidence"][0]["status"] == "nested_control"
    heading = audit(rows, tree.replace("heading ", 'heading "Demo Comment" '))[
        "evidence"
    ][0]
    assert (
        heading["status"] == "alternate_name"
        and heading["alternate_name"] == "Demo Comment"
    )


@pytest.mark.parametrize(
    "label,observed,expected",
    [
        ("Templates :: Discount", "Templates : : Discount", "context_match"),
        ("Start 12:30", "Start 12: 30", "not_matched"),
        ("A::B", "A: :B", "not_matched"),
        ("A :: B", "A : B", "not_matched"),
        ("Save", "\u200b Save \u200b Save", "not_matched"),
    ],
)
def test_only_standalone_separator_spacing_can_match(label, observed, expected):
    box = [3, 5, 90, 40]
    r = audit(
        [["button", label, ""]],
        f'- button "{observed}" [ref=e1]',
        elementBoxes={"0": box},
        _refBoxes={"e1": box},
    )
    row = r["evidence"][0]
    assert row["status"] == expected
    if expected == "context_match":
        assert row["separator_spacing"] and row["observed_name"] == observed
    if label == "Save":
        assert row["review_action"] == "check_spoken_name"
