from pathlib import Path
from playwright.sync_api import sync_playwright
import atexit

_playwright = None
_browser = None
_page = None

def playwright_exit_handler():
	global _playwright, _browser, _page
	try:
		print("Closing Playwright...")
	except Exception as e:
		pass
	try:
		if _page is not None:
			_page.close()
		if _browser is not None:
			_browser.close()
		if _playwright is not None:
			_playwright.stop()
	except Exception as e:
		pass

def get_playwright_page():
	global _playwright, _browser, _page
	if _page is None:
		user_data_dir = Path(__file__).parent.parent.parent / "User Data"
		user_data_dir.mkdir(exist_ok=True)
		_playwright = sync_playwright().start()
		_browser = _playwright.chromium.launch_persistent_context(
			user_data_dir,
			channel='chromium',
			headless=False,
			devtools=False)
		_page = _browser.pages[0] if _browser.pages else _browser.new_page()
		atexit.register(playwright_exit_handler)
	return _page
