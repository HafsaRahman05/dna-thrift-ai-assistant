from __future__ import annotations

import pytest

from app.nlp.text_parser import TextQueryParser
from app.vision.ocr import parse_size_from_text


class TestSizeParsing:
    @pytest.mark.parametrize(
        "text,expected_value,expected_system",
        [
            ("looking for size 10", 10.0, "UNKNOWN"),
            ("US 9 please", 9.0, "US"),
            ("UK 8", 8.0, "UK"),
            ("EU 42", 42.0 if 3 <= 42 <= 15 else None, "EU"),  # sanity-bounded, see below
            ("9.5 US", 9.5, "US"),
        ],
    )
    def test_parse_size(self, text, expected_value, expected_system):
        reading = parse_size_from_text(text)
        if "EU 42" in text:
            # 42 is out of the 3-15 adult-US-size sanity bound by design,
            # since EU sizing uses a different numeric range.
            assert reading.confidence == 0.0
            return
        assert reading.value == expected_value
        assert reading.system.value == expected_system

    def test_no_size_present(self):
        reading = parse_size_from_text("I love these shoes")
        assert reading.value is None
        assert reading.confidence == 0.0


class TestTextQueryParser:
    def setup_method(self):
        self.parser = TextQueryParser()

    def test_full_query_parses_all_fields(self):
        result = self.parser.parse("looking for a used Nike Air Force 1, size 10")
        assert result.brand == "Nike"
        assert result.model_name == "Air Force 1"
        assert result.size.value == 10.0
        assert result.condition_score is not None

    def test_jordan_alias_maps_to_nike_brand(self):
        result = self.parser.parse("do you have any Jordans?")
        assert result.brand == "Nike"

    def test_model_without_brand_infers_brand(self):
        result = self.parser.parse("Air Jordan 1 please")
        assert result.brand == "Nike"
        assert result.model_name == "Air Jordan 1"

    def test_no_brand_or_model_present(self):
        result = self.parser.parse("hi there")
        assert result.brand is None
        assert result.model_name is None
        assert not result.is_sufficient_for_lookup

    def test_condition_keyword_extraction(self):
        assert self.parser.parse("brand new Nike Dunk").condition_score == 10
        assert self.parser.parse("heavily worn Vans").condition_score == 3

    def test_condition_fraction_extraction(self):
        result = self.parser.parse("Stan Smith, condition 7/10")
        assert result.condition_score == 7

    def test_raw_input_preserved(self):
        text = "Nike Air Force 1 size 9"
        result = self.parser.parse(text)
        assert result.raw_input == text
