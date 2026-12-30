import pytest

from crawlumo.navigation import navigation_layout


def sample():
    return dict(
        httpErrors=0,
        ready=True,
        blocked=False,
        height=844,
        missingStyles=0,
        brokenImages=0,
        metrics=dict(
            width=390,
            scroll=500,
            bodyWidth=500,
            clip=False,
            meta=1,
            flexible=True,
            locked=False,
            controls=2,
            tiny=1,
            example=[1, 12, 12],
            paragraphs=1,
            small=0,
            fontExample=None,
            characters=100,
            headings=1,
            noindex=False,
        ),
    )


def test_live_geometry_survives_resource_errors():
    result = navigation_layout(sample() | {"httpErrors": 2})
    assert result["layout_state"] == "measured"
    assert result["http_errors"] == 2
    assert result["reasons"] == ["resource_http_errors"]
    assert "fingerprints" not in result["layout"]
    assert result["viewport"] == [390, 844]


@pytest.mark.parametrize(
    "change, reason",
    [
        ({"blocked": True}, "possible_error_page"),
        ({"ready": False}, "loading"),
        ({"missingStyles": 1}, "missing_styles"),
        ({"brokenImages": 1}, "broken_images"),
    ],
)
def test_uncertain_surface(change, reason):
    result = navigation_layout(sample() | change)
    assert result["layout_state"] == "uncertain"
    assert result["reasons"] == [reason]


def test_media_only_page():
    data = sample()
    data["metrics"]["characters"] = 0
    assert navigation_layout(data)["reasons"] == ["empty_text"]
    result = navigation_layout(data, media_only=True)
    assert not result["reasons"]
    assert any(
        row["evidence"].get("media_with_heading") for row in result["layout"]["checks"]
    )


def test_empty_viewport():
    assert navigation_layout(sample() | {"height": 0}) is None
