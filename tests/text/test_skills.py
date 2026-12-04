from trawl.text.skills import SkillMatcher


def test_default_vocabulary():
    match = SkillMatcher()
    found = match(
        "Site Engineer", "Proficient in Auto-CAD, Primavera and MS Excel. QA/QC experience."
    )
    assert found == ("AutoCAD", "Primavera P6", "QA/QC", "Excel")


def test_whole_words_only():
    match = SkillMatcher({"SAP": ["sap"], "Go": ["golang"]})
    assert match("We are a sapling startup using golang") == ("Go",)


def test_custom_vocabulary_and_empty_input():
    match = SkillMatcher({"Rust": []})
    assert match(None, "") == ()
    assert match("rust and RUST") == ("Rust",)
