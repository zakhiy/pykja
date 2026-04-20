from datetime import datetime, timedelta, timezone
from pykja.render import _due_date_label


def test_due_date_label_empty():
    assert _due_date_label("") == "[dim]-[/dim]"
    assert _due_date_label(None) == "[dim]-[/dim]"


def test_due_date_label_invalid():
    assert _due_date_label("invalid-date") == "[dim]-[/dim]"


def test_due_date_label_deltas():
    now = datetime.now(timezone.utc)
    
    # Overdue
    overdue = (now - timedelta(days=2)).isoformat()
    assert _due_date_label(overdue) == "[red]overdue[/red]"
    
    # Today
    today = (now + timedelta(hours=2)).isoformat()
    assert _due_date_label(today) == "[yellow]today[/yellow]"
    
    # Tomorrow
    tomorrow = (now + timedelta(hours=26)).isoformat()
    assert _due_date_label(tomorrow) == "[yellow]tomorrow[/yellow]"
    
    # Next few days (e.g. 3 days from now)
    three_days = (now + timedelta(days=3, hours=2)).isoformat()
    assert _due_date_label(three_days) == "[dim]3d[/dim]"
    
    # Weeks (e.g. 14 days from now is 2 weeks)
    two_weeks = (now + timedelta(days=15)).isoformat()
    assert _due_date_label(two_weeks) == "[dim]2w[/dim]"

    # Months (e.g. 40 days from now shows Month Date format)
    far_future = (now + timedelta(days=40))
    expected = far_future.strftime("%b %d")
    assert _due_date_label(far_future.isoformat()) == expected
