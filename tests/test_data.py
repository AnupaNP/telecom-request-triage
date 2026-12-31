from prepare_data import clean, deduplicate, duplicate_key, sample


def row(text, label="BILLING", intent="invoices"):
    return {"text": text, "label": label, "intent": intent}


def test_placeholders_are_removed():
    assert clean("is {{CURRENT_PROVIDER}} better ?") == "is better ?"


def test_same_words_in_another_order_count_as_duplicates():
    assert duplicate_key("Pay my bill, please") == duplicate_key("please pay my BILL")
    rows, conflicts = deduplicate([row("pay my bill"), row("bill my pay"), row("see my bill")])
    assert len(rows) == 2 and conflicts == 0


def test_text_with_two_different_labels_is_dropped():
    rows, conflicts = deduplicate([row("help me"), row("help me", "CONTACT"), row("other")])
    assert [r["text"] for r in rows] == ["other"] and conflicts == 1


def test_sample_is_balanced_over_intents_and_repeatable():
    rows = [row(f"{i} {intent}", intent=intent) for intent in ("a", "b") for i in range(50)]
    picked = sample(rows, 20)
    assert sum(r["intent"] == "a" for r in picked) == 10
    assert picked == sample(rows, 20)


def test_training_packs_a_model_that_evaluation_can_read(tmp_path, monkeypatch):
    """TrainModel runs as a processing job, so train.py must make model.tar.gz itself."""
    import evaluate
    import train
    from make_synthetic_sample import write

    data, archive = tmp_path / "requests.csv", tmp_path / "output" / "model.tar.gz"
    write(data)
    monkeypatch.setenv("TRIAGE_DATA_PATH", str(data))
    monkeypatch.setenv("TRIAGE_MODEL_DIR", str(tmp_path / "model"))
    monkeypatch.setenv("TRIAGE_MODEL_ARCHIVE", str(archive))
    monkeypatch.setenv("TRIAGE_MODEL_VERSION", "v9")
    train.main()
    model, version = evaluate.read_archive(archive)
    assert version == "v9"
    assert model.predict(["cancel my plan"])[0] == "SUBSCRIPTION"
