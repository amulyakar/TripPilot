from agentflow.travel.evidence import MAX_SOURCES_PER_TASK, SourceBook, stated_failure


def test_numbers_are_task_id_times_100_plus_i():
    book = SourceBook(2)
    assert book.add("https://a.example/1", "A") == 201
    assert book.add("https://a.example/2", "B") == 202
    assert [s.source_number for s in book.sources] == [201, 202]


def test_the_same_page_and_title_is_one_source():
    book = SourceBook(2)
    first = book.add("https://a.example/1", "Google Flights: DEL to GOI")
    assert book.add("https://a.example/1", "Google Flights: DEL to GOI") == first
    assert len(book.sources) == 1


def test_two_venues_sharing_a_link_are_not_cited_under_each_others_name():
    book = SourceBook(4)
    beach = book.add("https://map.example/x", "Map: Calangute Beach")
    cafe = book.add("https://map.example/x", "Map: Britto's")
    assert beach != cafe
    assert [s.title for s in book.sources] == ["Map: Calangute Beach", "Map: Britto's"]


def test_only_browsable_links_become_sources():
    book = SourceBook(1)
    assert book.add("", "x") is None
    assert book.add("ftp://x", "x") is None
    assert book.add("javascript:alert(1)", "x") is None
    assert book.sources == []


def test_a_task_cannot_run_past_its_hundred_numbers():
    book = SourceBook(3)
    for i in range(MAX_SOURCES_PER_TASK):
        assert book.add(f"https://a.example/{i}", "t") is not None
    assert book.add("https://a.example/overflow", "t") is None
    assert book.sources[-1].source_number == 399


def test_stated_failure_strips_the_executors_retry_wrapper():
    text = stated_failure("Hotel search", ["failed after 2 attempt(s): Hotel search failed: LiteAPI returned 503"])
    assert text == "Hotel search failed: LiteAPI returned 503"


def test_stated_failure_adds_the_label_only_when_the_reason_lacks_it():
    assert stated_failure("Hotel search", ["LiteAPI returned 503"]) == "Hotel search failed: LiteAPI returned 503"
    assert stated_failure("Hotel search", []) == "Hotel search failed: no further detail"
    assert stated_failure("Flight search", ["Flight search is unavailable (no API key)."]).startswith("Flight search is unavailable")
