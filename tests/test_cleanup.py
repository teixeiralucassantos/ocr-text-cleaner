import pytest

from ocr_cleaner.cleanup import (
    clean_text,
    dehyphenate,
    find_repeated_margins,
    fix_spacing,
    is_noise_line,
    normalize_unicode,
    repair_digits,
    repair_letters,
    strip_repeated_margins,
)


class TestUnicode:
    def test_ligatures_expand(self):
        assert normalize_unicode("of\ufb01ce") == "office"

    def test_curly_quotes_straighten(self):
        assert normalize_unicode("\u201chi\u201d") == '"hi"'

    def test_soft_hyphen_removed(self):
        assert normalize_unicode("co\u00adoperate") == "cooperate"

    def test_zero_width_removed(self):
        assert normalize_unicode("a\u200bb") == "ab"


class TestDigitRepair:
    def test_fixes_numeric_run(self):
        assert repair_digits("Total 1O0,OO") == "Total 100,00"

    def test_leaves_words_untouched(self):
        # "Oil" and "Ilha" are words, not damaged numbers.
        assert repair_digits("Oil Ilha Sol") == "Oil Ilha Sol"

    def test_pure_letter_run_is_not_forced_to_digits(self):
        assert repair_digits("OOO") == "OOO"


class TestLetterRepair:
    def test_fixes_digit_inside_a_word(self):
        assert repair_letters("the rep0rt") == "the report"

    def test_leaves_real_identifiers_alone(self):
        assert repair_letters("model A4 year 2024") == "model A4 year 2024"


class TestDehyphenation:
    def test_rejoins_a_wrapped_word(self):
        assert dehyphenate("quarterly re-\nport") == "quarterly report"

    def test_keeps_a_real_compound(self):
        # A capitalised continuation is a compound, not a wrap.
        assert dehyphenate("Anglo-\nSaxon") == "Anglo-\nSaxon"

    def test_keeps_hyphen_inside_a_line(self):
        assert dehyphenate("well-known fact") == "well-known fact"


class TestSpacing:
    def test_collapses_runs(self):
        assert fix_spacing("a    b") == "a b"

    def test_removes_space_before_punctuation(self):
        assert fix_spacing("end .") == "end."

    def test_removes_space_after_opening_bracket(self):
        assert fix_spacing("( inside )") == "(inside)"

    def test_inserts_missing_space_after_comma(self):
        assert fix_spacing("a,b") == "a, b"

    def test_collapses_blank_line_runs(self):
        assert fix_spacing("a\n\n\n\n\nb") == "a\n\nb"


class TestNoiseLines:
    @pytest.mark.parametrize("line", ["Page 3", "Page 3 of 12", "pagina 4", "-- 7 --",
                                      "-------", "• • • • •", "12"])
    def test_detects_noise(self, line):
        assert is_noise_line(line)

    @pytest.mark.parametrize("line", ["Chapter 3", "Total 1200", "a", ""])
    def test_keeps_real_content(self, line):
        assert not is_noise_line(line)


class TestRepeatedMargins:
    pages = [
        ["ACME Corporation", "Chapter one body", "Page 1"],
        ["ACME Corporation", "Chapter two body", "Page 2"],
        ["ACME Corporation", "Chapter three body", "Page 3"],
    ]

    def test_finds_header_and_numbered_footer(self):
        repeated = find_repeated_margins(self.pages)
        assert "ACME Corporation" in repeated
        assert "Page #" in repeated      # digits masked so folios collapse

    def test_single_page_has_no_repetition(self):
        assert find_repeated_margins([self.pages[0]]) == set()

    def test_strip_keeps_the_body(self):
        cleaned = strip_repeated_margins(self.pages)
        assert cleaned[0] == ["Chapter one body"]

    def test_unique_lines_survive(self):
        pages = [["Unique A", "body"], ["Unique B", "body two"]]
        cleaned = strip_repeated_margins(pages)
        assert "Unique A" in cleaned[0]


class TestCleanText:
    def test_full_pipeline(self):
        raw = "The  quarterly  re-\nport shows 1O0 units .\nPage 2\n\n\n\nEnd"
        assert clean_text(raw) == "The quarterly report shows 100 units.\n\nEnd"

    def test_empty_input(self):
        assert clean_text("") == ""

    def test_stages_can_be_disabled(self):
        assert "re-" in clean_text("re-\nport", hyphenation=False, spacing=False)

    def test_letter_repair_is_opt_in(self):
        # Off by default: it can damage product codes.
        assert clean_text("rep0rt") == "rep0rt"
        assert clean_text("rep0rt", letters=True) == "report"
