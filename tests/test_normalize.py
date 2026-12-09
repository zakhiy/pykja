from pykja.normalize import (
    build_project,
    build_task,
    normalize_description,
    normalize_due_date,
)


HTML_DESCRIPTION = (
    "<p>Everything needed for the website relaunch. Tasks move to Done once they "
    "are live on the staging server.</p><ul><li><p><strong>Design:</strong> Final "
    "mockups for the landing and pricing pages.</p></li><li><p><strong>Content:"
    "</strong> Copy for the launch announcement and the updated help pages.</p>"
    "</li><li><p><strong>Testing &amp; QA:</strong> Browser checks and a last "
    "pass over every form.</p></li></ul><p></p>"
)

MARKDOWNISH_DESCRIPTION = (
    "Everything needed for the website relaunch. Tasks move to Done once they are "
    "live on the staging server.\n\n"
    "- Design: Final mockups for the landing and pricing pages.\n"
    "- Content: Copy for the launch announcement and the updated help pages.\n"
    "- Testing & QA: Browser checks and a last pass over every form."
)


class TestPriorityFieldDistinction:
    def test_priority_zero_is_empty_string(self):
        task = build_task({"id": 1, "title": "Test", "priority": 0})
        assert task["priority"] == ""

    def test_priority_one_is_low(self):
        task = build_task({"id": 1, "title": "Test", "priority": 1})
        assert task["priority"] == "low"

    def test_priority_missing_is_empty_string(self):
        task = build_task({"id": 1, "title": "Test"})
        assert task["priority"] == ""

    def test_priority_various_values(self):
        task_0 = build_task({"id": 1, "title": "Test", "priority": 0})
        task_1 = build_task({"id": 2, "title": "Test", "priority": 1})
        task_2 = build_task({"id": 3, "title": "Test", "priority": 2})
        task_3 = build_task({"id": 4, "title": "Test", "priority": 3})
        task_4 = build_task({"id": 5, "title": "Test", "priority": 4})
        task_5 = build_task({"id": 6, "title": "Test", "priority": 5})

        assert task_0["priority"] == ""
        assert task_1["priority"] == "low"
        assert task_2["priority"] == "medium"
        assert task_3["priority"] == "high"
        assert task_4["priority"] == "urgent"
        assert task_5["priority"] == "DO NOW"


class TestDueDateFieldDistinction:
    def test_due_date_missing_is_none(self):
        task = build_task({"id": 1, "title": "Test"})
        assert task["due_date"] is None

    def test_due_date_sentinel_is_none(self):
        task = build_task(
            {"id": 1, "title": "Test", "due_date": "0001-01-01T00:00:00Z"}
        )
        assert task["due_date"] is None

    def test_due_date_actual_is_preserved(self):
        task = build_task(
            {"id": 1, "title": "Test", "due_date": "2026-04-01T00:00:00Z"}
        )
        assert task["due_date"] == "2026-04-01T00:00:00Z"

    def test_normalize_due_date_returns_none_for_none(self):
        assert normalize_due_date(None) is None

    def test_normalize_due_date_returns_none_for_sentinel(self):
        assert normalize_due_date("0001-01-01T00:00:00Z") is None

    def test_normalize_due_date_returns_date_for_actual_date(self):
        assert normalize_due_date("2026-12-25T00:00:00Z") == "2026-12-25T00:00:00Z"


class TestPercentDoneFieldDistinction:
    def test_percent_done_missing_is_none(self):
        task = build_task({"id": 1, "title": "Test"})
        assert task["percent_done"] is None

    def test_percent_done_zero_is_zero(self):
        task = build_task({"id": 1, "title": "Test", "percent_done": 0})
        assert task["percent_done"] == 0

    def test_percent_done_fifty_is_fifty(self):
        task = build_task({"id": 1, "title": "Test", "percent_done": 0.5})
        assert task["percent_done"] == 0.5

    def test_percent_done_hundred_is_hundred(self):
        task = build_task({"id": 1, "title": "Test", "percent_done": 1.0})
        assert task["percent_done"] == 1.0

    def test_percent_done_explicit_none_is_none(self):
        task = build_task({"id": 1, "title": "Test", "percent_done": None})
        assert task["percent_done"] is None


class TestOtherFieldsDistinction:
    def test_title_empty_string_is_preserved(self):
        task = build_task({"id": 1, "title": ""})
        assert task["title"] == ""

    def test_title_missing_defaults_to_untitled(self):
        task = build_task({"id": 1})
        assert task["title"] == "Untitled"

    def test_identifier_empty_string_is_preserved(self):
        task = build_task({"id": 1, "title": "Test", "identifier": ""})
        assert task["identifier"] == ""

    def test_identifier_missing_defaults_to_empty(self):
        task = build_task({"id": 1, "title": "Test"})
        assert task["identifier"] == ""

    def test_labels_empty_list_is_preserved(self):
        task = build_task({"id": 1, "title": "Test", "labels": []})
        assert task["labels"] == []

    def test_labels_missing_defaults_to_empty(self):
        task = build_task({"id": 1, "title": "Test"})
        assert task["labels"] == []

    def test_labels_normalize_to_original_case(self):
        task = build_task({"id": 1, "title": "Test", "labels": [{"title": "BUG"}]})
        assert task["labels"] == ["BUG"]

    def test_done_true_is_true(self):
        task = build_task({"id": 1, "title": "Test", "done": True})
        assert task["done"] is True

    def test_done_false_is_false(self):
        task = build_task({"id": 1, "title": "Test", "done": False})
        assert task["done"] is False

    def test_done_missing_defaults_to_false(self):
        task = build_task({"id": 1, "title": "Test"})
        assert task["done"] is False

    def test_related_tasks_empty_dict_is_preserved(self):
        task = build_task({"id": 1, "title": "Test", "related_tasks": {}})
        assert task["related_tasks"] == {}

    def test_related_tasks_missing_defaults_to_empty(self):
        task = build_task({"id": 1, "title": "Test"})
        assert task["related_tasks"] == {}


class TestDescriptionNormalization:
    def test_normalize_description_strips_html_to_markdownish_text(self):
        assert normalize_description(HTML_DESCRIPTION) == MARKDOWNISH_DESCRIPTION

    def test_build_task_normalizes_html_description(self):
        task = build_task({"id": 1, "title": "Test", "description": HTML_DESCRIPTION})
        assert task["description"] == MARKDOWNISH_DESCRIPTION

    def test_build_task_can_preserve_raw_html_description(self):
        task = build_task(
            {"id": 1, "title": "Test", "description": HTML_DESCRIPTION},
            normalize_html_description=False,
        )
        assert task["description"] == HTML_DESCRIPTION

    def test_build_project_normalizes_html_description(self):
        project = build_project(
            {"id": 1, "title": "Test", "description": HTML_DESCRIPTION},
            [],
        )
        assert project["description"] == MARKDOWNISH_DESCRIPTION


def test_normalize_description_keeps_escaped_markup_as_text():
    assert normalize_description("<p>Use &lt;div&gt; for the card</p>") == "Use <div> for the card"


def test_build_task_reduces_related_tasks():
    task = build_task(
        {
            "id": 1,
            "title": "Parent",
            "related_tasks": {
                "subtask": [{"id": 2, "title": "Child", "done": True, "labels": None}]
            },
        }
    )
    assert task["related_tasks"] == {"subtask": [{"id": 2, "title": "Child", "done": True}]}


def test_build_task_related_tasks_null_is_empty():
    assert build_task({"id": 1, "title": "Test", "related_tasks": None})["related_tasks"] == {}
