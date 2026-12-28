import io
import sqlite3
import zipfile
from unittest.mock import MagicMock

import pytest

import app as app_module
from tests.conftest import SAMPLE_RECORD

RELEASE = {
    "artists": [{"name": "Test Artist"}],
    "title": "Test Album",
    "labels": [],
    "formats": [],
    "identifiers": [
        {"type": "Barcode", "value": "6 02577 60367 9", "description": "Text"},
        {"type": "Barcode", "value": "0602577603679", "description": "Scanned"},
        {"type": "Barcode", "value": "5056167103424"},
        {"type": "Barcode", "value": "none"},
        {"type": "Matrix / Runout", "value": "12345678"},
    ],
}


@pytest.fixture
def discogs_release(mock_discogs, mock_download_images):
    async def respond(client, url, **kwargs):
        mock = MagicMock(status_code=200)
        mock.json.return_value = {} if "marketplace/stats" in url else RELEASE
        return mock
    mock_discogs[0].side_effect = respond


def save_barcode(discogs_id, barcode):
    with sqlite3.connect(app_module.DB_PATH) as conn:
        conn.execute("INSERT INTO barcodes VALUES (?, ?)", (discogs_id, barcode))


async def add(client, discogs_id="r99999999"):
    r = await client.post("/api/records", json={**SAMPLE_RECORD, "discogs_id": discogs_id})
    return r.json()["id"]


async def barcodes(client):
    return [r["barcodes"] for r in (await client.get("/api/records")).json()]


@pytest.mark.parametrize("raw, expected", [
    ("602577603679", "602577603679"),
    ("6 02577 60367 9", "602577603679"),
    ("6-02577-60367-9", "602577603679"),
    ("0602577603679", "602577603679"),
    ("5056167103424", "5056167103424"),
    ("012345678905", "012345678905"),
    ("none", ""),
    (None, ""),
])
def test_normalise_barcode(raw, expected):
    assert app_module.normalise_barcode(raw) == expected


async def test_fetch_saves_barcodes(client, discogs_release):
    await client.get("/api/discogs/r99999999")
    await add(client)
    assert await barcodes(client) == [["5056167103424", "602577603679"]]


async def test_refresh_replaces_barcodes(client, discogs_release):
    record_id = await add(client)
    save_barcode("r99999999", "11111111")
    r = await client.post(f"/api/records/{record_id}/refresh")
    assert r.status_code == 200
    assert await barcodes(client) == [["5056167103424", "602577603679"]]


async def test_sync_refresh_saves_barcodes(client, discogs_release):
    record_id = await add(client)
    await app_module._refresh_from_discogs(None, {}, record_id, "r99999999")
    assert await barcodes(client) == [["5056167103424", "602577603679"]]


async def test_records_can_share_a_barcode(client):
    for discogs_id in ("r1", "r2"):
        await add(client, discogs_id)
        save_barcode(discogs_id, "602577603679")
    assert await barcodes(client) == [["602577603679"], ["602577603679"]]


async def test_record_without_barcodes(client):
    await add(client)
    assert await barcodes(client) == [[]]


@pytest.mark.parametrize("endpoint", ["format", "factory-reset"])
async def test_reset_clears_barcodes(client, endpoint):
    save_barcode("r1", "602577603679")
    assert (await client.post(f"/api/admin/{endpoint}")).status_code == 200
    with sqlite3.connect(app_module.DB_PATH) as conn:
        assert conn.execute("SELECT COUNT(*) FROM barcodes").fetchone()[0] == 0


@pytest.mark.parametrize("endpoint", ["db", "all"])
async def test_restoring_backup_without_barcodes_table(client, endpoint):
    await add(client)
    with sqlite3.connect(app_module.DB_PATH) as conn:
        conn.execute("DROP TABLE barcodes")
        sql = "\n".join(conn.iterdump())
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("backup.sql", sql)
    r = await client.post(f"/api/import/{endpoint}", files={"file": ("backup.zip", buf.getvalue())})
    assert r.status_code == 200
    assert await barcodes(client) == [[]]
