import pytest

from trawl.text.html import clean_inline, html_to_text, unescape_markup


def test_plain_html():
    assert html_to_text("<p>Build <b>bridges</b>.</p><p>Travel</p>") == "Build bridges.\nTravel"


def test_entity_escaped_html_is_decoded_before_stripping():
    escaped = "&lt;p&gt;Coordinate &amp;amp; review&lt;/p&gt;&lt;ul&gt;&lt;li&gt;BIM&lt;/li&gt;&lt;/ul&gt;"
    assert html_to_text(escaped) == "Coordinate & review\n\n- BIM"


def test_double_escaped_html():
    assert html_to_text("&amp;lt;p&amp;gt;Hi&amp;lt;/p&amp;gt;") == "Hi"


def test_text_that_merely_mentions_entities_is_left_alone():
    assert unescape_markup("R&amp;D budget") == "R&amp;D budget"


def test_scripts_are_removed_and_blank_lines_collapsed():
    assert html_to_text("<p>a</p><script>x()</script><br><br><br><br><p>b</p>") == "a\n\nb"


@pytest.mark.parametrize("value", [None, "", "   ", "<p> </p>"])
def test_empty_inputs(value):
    assert html_to_text(value) is None


def test_clean_inline():
    assert clean_inline("  Site&nbsp;Engineer \n (Civil) ") == "Site Engineer (Civil)"
    assert clean_inline("   ") is None


def test_list_items_are_not_separated_by_blank_lines():
    assert html_to_text("<ul><li>a</li><li>b</li></ul>") == "- a\n- b"


def test_button_labels_are_not_content():
    markup = '<div><p>Pour slabs.</p><button class="show-more-less-html__button">Show more</button></div>'
    assert html_to_text(markup) == "Pour slabs."
