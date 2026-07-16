from datetime import datetime, timezone
from unittest.mock import patch

import pytest

from ingestion.core.raw_store import DiskPressureError, RawStore
from ingestion.core.source import RawRecord


@pytest.mark.phase2
@pytest.mark.ec("EC-E-14")
def test_ev_p2_12_disk_space(tmp_path):
    store = RawStore(base_dir=tmp_path / "raw")

    with patch("shutil.disk_usage") as mock_disk:
        mock_disk.return_value = (100, 95, 5)  # 5% free -- below the 10% floor
        assert store.check_disk_space() < 0.10

        record = RawRecord(
            source_name="test_source", url="http://test/1",
            fetched_at=datetime.now(timezone.utc), status_code=200,
            headers={}, body="<html></html>",
        )
        with pytest.raises(DiskPressureError, match="Disk space"):
            store.save(record)

    # No file was written -- the halt is pre-write, not post-write cleanup.
    assert not any((tmp_path / "raw").rglob("*.json.gz"))

    with patch("shutil.disk_usage") as mock_disk:
        mock_disk.return_value = (100, 20, 80)  # 80% free -- healthy
        store.save(record)  # should not raise
    assert any((tmp_path / "raw").rglob("*.json.gz"))


@pytest.mark.phase2
@pytest.mark.ec("EC-E-14")
def test_ev_p2_12_rotation_prunes_to_n_versions(tmp_path):
    store = RawStore(base_dir=tmp_path / "raw")
    url = "http://test/rotating-page"

    for day in range(1, 8):  # 7 daily fetches of the same URL
        record = RawRecord(
            source_name="test_source", url=url,
            fetched_at=datetime(2026, 7, day, tzinfo=timezone.utc),
            status_code=200, headers={}, body=f"<html>day {day}</html>",
        )
        store.save(record)

    assert len(list((tmp_path / "raw" / "test_source").rglob("*.json.gz"))) == 7

    removed = store.rotate("test_source", keep_last_n=5)
    assert removed == 2
    assert len(list((tmp_path / "raw" / "test_source").rglob("*.json.gz"))) == 5

    # The most recent snapshot must survive rotation.
    latest = store.load("test_source", url, datetime(2026, 7, 7, tzinfo=timezone.utc))
    assert latest is not None
    assert "day 7" in latest.body


@pytest.mark.phase2
@pytest.mark.ec("EC-E-13")
def test_ev_p2_11_bot_interstitial():
    from ingestion.core.interstitial import BotInterstitialError, check_not_interstitial

    # A Cloudflare-style JS challenge page: 200 status, a substantial body,
    # but none of the expected content markers -- must be classified as a
    # fetch-failure, not silently accepted as "zero records today."
    interstitial_html = "<html><body>" + ("Checking your browser before accessing... " * 30) + "</body></html>"
    with pytest.raises(BotInterstitialError):
        check_not_interstitial(interstitial_html, found_expected_marker=False, source_name="rtdc")

    # A real page with the expected marker present must pass clean.
    check_not_interstitial(interstitial_html, found_expected_marker=True, source_name="rtdc")

    # A short/empty body (genuinely no content, not a challenge page) is not
    # this guard's concern -- it doesn't meet the "substantial body" bar.
    check_not_interstitial("<html></html>", found_expected_marker=False, source_name="rtdc")


@pytest.mark.phase2
@pytest.mark.ec("EC-E-13")
def test_ev_p2_11_rtdc_parse_raises_on_interstitial():
    from datetime import datetime, timezone

    from ingestion.core.interstitial import BotInterstitialError
    from ingestion.core.source import RawRecord
    from ingestion.sources.rtdc import RTDCSource

    source = RTDCSource()
    interstitial_body = "<html><body>" + ("Please enable JavaScript and cookies to continue. " * 30) + "</body></html>"
    raw = RawRecord(
        source_name="rtdc",
        url="https://www.tourism.rajasthan.gov.in/content/rajasthan-tourism/en/tourist-destinations/jaipur.html",
        fetched_at=datetime.now(timezone.utc),
        status_code=200,
        headers={},
        body=interstitial_body,
    )
    with pytest.raises(BotInterstitialError):
        source.parse(raw)
