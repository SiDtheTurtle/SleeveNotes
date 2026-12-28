import pytest

pytest.importorskip("playwright.async_api")
from playwright.async_api import expect

RAW_ARTIST = "RAYE (3), Absolutely (5), Amma"
CLEAN_ARTIST = "RAYE, Absolutely, Amma"
FORM_SCROLL = "document.querySelector('#modal-form .modal').scrollTop"

RECORD = {"discogs_id": "r38394123", "artist": RAW_ARTIST, "title": "Test Album"}


async def fetch_release(page, wishlist_match=None):
    """Open Add Record and fetch a mocked Discogs release."""
    release = {
        **RECORD, "label": "Test Label", "cat_no": "T1", "year": 2025, "format": "Vinyl",
        "cover_file": "", "valuation": 0, "wishlist_match": wishlist_match,
    }
    await page.route("**/api/discogs/r38394123", lambda route: route.fulfill(json=release))
    await page.evaluate("openAdd()")
    await page.fill("#f-discogs-id", "r38394123")
    await page.click("#fetch-btn")
    await expect(page.locator("#discogs-preview")).to_be_visible()


async def test_multi_artist_numbers_hidden(page, api):
    prompts = []

    async def dismiss(dialog):
        prompts.append(dialog.message)
        await dialog.dismiss()

    page.on("dialog", dismiss)
    await page.goto("/")
    await fetch_release(page, {"id": 1, "artist": RAW_ARTIST, "title": "Wanted", "notes": ""})
    await expect(page.locator(".discogs-preview-artist")).to_have_text(CLEAN_ARTIST)
    await expect(page.locator("#discogs-preview strong")).to_have_text(f"{CLEAN_ARTIST} — Wanted")
    await expect(page.locator("#f-artist")).to_have_value(RAW_ARTIST)

    await page.click("#save-btn")
    await expect(page.locator(f'td[title="{CLEAN_ARTIST}"]')).to_have_text(CLEAN_ARTIST)
    await expect(page.locator("#save-btn")).to_have_text("Save")
    assert prompts == [f'"{CLEAN_ARTIST} — Wanted" is on your wishlist. Mark as fulfilled?']
    assert api.get("/api/records").json()[0]["artist"] == RAW_ARTIST


async def test_artist_numbers_shown_when_setting_off(page, api):
    api.put("/api/settings/clean_artists", json={"value": "false"}).raise_for_status()
    api.post("/api/records", json=RECORD).raise_for_status()
    await page.goto("/")
    await expect(page.locator(f'td[title="{RAW_ARTIST}"]')).to_have_text(RAW_ARTIST)


async def test_form_reopens_at_top(page):
    await page.goto("/")
    await fetch_release(page)
    await page.locator("#save-btn").scroll_into_view_if_needed()
    assert await page.evaluate(FORM_SCROLL) > 0
    await page.click("#save-btn")
    await page.wait_for_function("records.length === 1")

    await page.evaluate("openAdd()")
    assert await page.evaluate(FORM_SCROLL) == 0

    await page.locator("#save-btn").scroll_into_view_if_needed()
    assert await page.evaluate(FORM_SCROLL) > 0
    await page.evaluate("closeModal('modal-form'); openEdit(records[0].id)")
    assert await page.evaluate(FORM_SCROLL) == 0
