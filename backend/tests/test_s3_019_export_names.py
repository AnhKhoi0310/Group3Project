# Sprint 3: S3-019 meaningful export file names.
# Search a story ID (for example S3-016) to find its tests. Map: docs/testing.md
"""S3-019: CSV export filenames use the owned analysis name."""

from test_ingestion_api import bearer, make_target

pytest_plugins = ("test_ingestion_api",)


# S3-019: the CSV file name comes from the analysis name
def test_csv_export_uses_slugified_analysis_name(client):
    target = make_target(client, "token-a", "Blue Bottle — Mint Plaza")
    response = client.get(
        f"/api/targets/{target['id']}/reviews/export",
        headers=bearer("token-a"),
    )
    assert response.status_code == 200
    assert response.headers["content-disposition"] == (
        'attachment; filename="blue-bottle-mint-plaza-reviews.csv"'
    )


# S3-019: a name with no usable letters falls back to analysis-<id>
def test_csv_export_uses_target_id_fallback_for_non_ascii_name(client):
    target = make_target(client, "token-a", "東京")
    response = client.get(
        f"/api/targets/{target['id']}/reviews/export",
        headers=bearer("token-a"),
    )
    assert response.status_code == 200
    assert response.headers["content-disposition"] == (
        f'attachment; filename="analysis-{target["id"]}-reviews.csv"'
    )


# S3-019: another user's export reveals no file name
def test_csv_export_filename_does_not_disclose_foreign_target(client):
    target = make_target(client, "token-a", "Private Cafe")
    response = client.get(
        f"/api/targets/{target['id']}/reviews/export",
        headers=bearer("token-b"),
    )
    assert response.status_code == 404
    assert "private-cafe" not in response.headers.get("content-disposition", "")
