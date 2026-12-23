"""The compiled app in a browser.

This is the one test that loads the committed build: the other tests stand pages of their own in for it, so only
this one notices a build that does not start, cannot reach its server, or cannot play what it reads. It is a smoke
test, and stays one test. How the view behaves is not tested here.
"""

from pathlib import Path

from conftest import tone
from playwright.sync_api import expect, sync_playwright
import pytest

from audio_production import lib
from audio_production.schemas import AUDIO_FOLDER

pytestmark = pytest.mark.browser


def test_the_compiled_app_opens_in_a_browser_lists_the_workspace_s_audio_and_plays_a_file(tmp_path: Path) -> None:
    # Longer than one part of a read, so the view puts parts together.
    tone(tmp_path / AUDIO_FOLDER / "steps" / "step.wav", seconds=60)
    app_server = lib.app_server(tmp_path)
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(channel="chrome")
            page = browser.new_page()
            page.goto(app_server.open().url)
            # The host page frames the sandbox proxy, on another origin, and that frames the view.
            view = page.frame_locator("iframe").frame_locator("iframe")
            view.get_by_role("treeitem", name="step.wav").click()
            view.get_by_role("button", name="Play step.wav").click()

            expect(view.get_by_role("button", name="Pause step.wav")).to_be_visible()
            browser.close()
    finally:
        app_server.close()
