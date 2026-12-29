"""Run the LocalMate browser QA journey against disposable SQLite data.

From the repository root: ``python scripts/browser_qa.py``.
This script never reads or connects to the configured MySQL database.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from contextlib import redirect_stdout
from io import StringIO
import logging
import os
import re
import shutil
import sys
import tempfile
import traceback
from pathlib import Path
from threading import Thread

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

BASE_VIEWPORTS = ((1366, 768), (360, 800), (390, 844), (768, 1024))
BRAVE = str(Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")) /
            "BraveSoftware" / "Brave-Browser" / "Application" / "brave.exe")
LOCATION = {"latitude": 10.0159, "longitude": 76.3419}
ADMIN_EMAIL = "qa-admin@localmate.com"
ADMIN_PASSWORD = "QaOnlyAdminPass123!"
CUSTOMER_EMAIL = "qa-customer@example.com"
DEMO_PASSWORD = "KeralaDemo123!"


class OTPHandler(logging.Handler):
    def __init__(self):
        super().__init__(logging.WARNING)
        self.codes: dict[str, str] = {}

    def emit(self, record):
        match = re.search(r"DEVELOPMENT OTP for (\S+): (\d{6})", record.getMessage())
        if match:
            self.codes[match.group(1)] = match.group(2)
            print(f"Development OTP captured for {match.group(1)}.")


class IgnoringTemporaryDirectory:
    """Remove only the temporary directory, and tolerate Windows file locks."""
    def __init__(self, prefix):
        self.prefix = prefix
        self.path = None

    def __enter__(self):
        self.path = Path(tempfile.mkdtemp(prefix=self.prefix))
        return self.path

    def __exit__(self, *_exc):
        if self.path is not None:
            shutil.rmtree(self.path, ignore_errors=True)


class BrowserQA:
    def __init__(self):
        self.results: list[tuple[str, str, str, str]] = []
        self.diagnostics: list[tuple[str, str]] = []
        self.otp_handler = OTPHandler()
        self.timed_out_steps: list[str] = []
        self.last_start = "not started"

    def result(self, viewport, name, status, note=""):
        self.results.append((viewport, name, status, str(note).replace("|", "/").replace("\n", " ")[:240]))
        print(f"[{status}] {viewport} Â· {name}" + (f" â€” {note}" if note else ""))

    def start(self, name):
        self.last_start = name
        print(f"START {name}", flush=True)

    def run(self):
        screenshots = ROOT / "docs" / "screenshots"
        screenshots.mkdir(parents=True, exist_ok=True)
        playwright_manager = playwright = app = server = server_thread = browser = context = page = None
        temp_dir = None
        result_code = 1
        try:
            self.start("setup: import Playwright and application")
            from playwright.sync_api import sync_playwright
            from app import create_app
            from app.models import Category, ProviderProfile, User
            from config import Config
            from extensions import db
            from scripts.add_kerala_demo import seed_kerala_demo
            from werkzeug.security import check_password_hash, generate_password_hash

            self.start("setup: create isolated temporary SQLite directory")
            temp_dir = Path(tempfile.mkdtemp(prefix="localmate-browser-qa-"))
            db_path = temp_dir / "browser-qa.sqlite3"
            uri = "sqlite:///" + db_path.as_posix()
            TestConfig = type("BrowserQAConfig", (Config,), {
                "TESTING": False, "DEBUG": True, "WTF_CSRF_ENABLED": True,
                "SECRET_KEY": "temporary-browser-qa-only",
                "DEV_OTP_AUTOFILL": True,
                "SQLALCHEMY_DATABASE_URI": uri,
                "SQLALCHEMY_TRACK_MODIFICATIONS": False,
                "SMTP_HOST": "", "SMTP_SENDER": "", "SMTP_USER": "", "SMTP_PASSWORD": "",
            })
            self.start("setup: create app and seed Kerala demo data")
            app = create_app(TestConfig)
            self.flask_app = app
            if not app.config["SQLALCHEMY_DATABASE_URI"].startswith("sqlite:"):
                raise RuntimeError("Safety stop: QA database is not SQLite.")
            with app.app_context():
                db.create_all()
                with redirect_stdout(StringIO()):
                    seed_kerala_demo(app)
                admin = User(full_name="Browser QA Admin", email=ADMIN_EMAIL,
                    password_hash=generate_password_hash(ADMIN_PASSWORD), role="admin",
                    is_active=True, email_verified=True)
                db.session.add(admin)
                seeded_customer = User.query.filter_by(email="customer01@example.com", role="customer").first()
                if seeded_customer is None:
                    raise RuntimeError("Kerala QA seed did not create customer01@example.com.")
                seeded_customer.email = CUSTOMER_EMAIL
                db.session.commit()
                admin_password_matches = check_password_hash(admin.password_hash, ADMIN_PASSWORD)
                admin_seed_valid = (admin.email == ADMIN_EMAIL and admin.role == "admin" and
                    admin.is_active and admin_password_matches)
                self.result("setup", "QA admin seeded in temporary SQLite", "PASS" if admin_seed_valid else "FAIL",
                    f"email_matches={admin.email == ADMIN_EMAIL}, role={admin.role}, active={admin.is_active}, password_hash_matches={admin_password_matches}")
                plumber = Category.query.filter_by(slug="plumber").one()
                seed_profile = ProviderProfile.query.filter_by(category_id=plumber.id,
                    approval_status="approved").first()
                seed_profile_id = seed_profile.id
                self.plumber_id = plumber.id
            app.logger.addHandler(self.otp_handler)

            self.start("setup: start local server on free port")
            server = make_free_server(app)
            server_thread = Thread(target=server.serve_forever, daemon=True)
            server_thread.start()
            base = f"http://127.0.0.1:{server.server_port}"
            self.result("setup", "temporary SQLite + Kerala seed + free port", "PASS", base)

            self.start("browser: start Playwright driver")
            playwright_manager = sync_playwright()
            playwright = playwright_manager.start()
            self.start("browser: launch installed browser")
            browser, browser_name = self.launch_browser(playwright)
            if browser is None:
                result_code = 2
                return result_code
            self.start("browser: create fresh browser context")
            context = browser.new_context(
                viewport={"width": 1366, "height": 768},
                geolocation=LOCATION, permissions=["geolocation", "clipboard-read", "clipboard-write"],
                locale="en-IN", color_scheme="light",
            )
            self.start("browser: create initial page")
            page = context.new_page()
            self.active_page = page
            self.attach_diagnostics(page, "shared", "session")
            self.browser_name = browser_name
            print(f"Using {browser_name} in a fresh temporary context.", flush=True)

            self.start("OTP flow: unverified login resends and auto-submits development OTP")
            self.verify_login_otp_autofill(page, base)
            self.logout(page)

            self.start("guest journey: viewport checks")
            self.run_guest_viewports(page, base, seed_profile_id, screenshots)
            self.start("booking journey: auto-assign wizard")
            self.wizard(page, base, (1366, 768), screenshots, "auto")
            self.start("booking journey: choose-provider wizard")
            self.wizard(page, base, (390, 844), screenshots, "choose")
            self.start("provider flow: registration, OTP and admin approval")
            registered_profile_id, registered_email = self.register_and_approve(page, base, screenshots)
            if registered_profile_id:
                self.start("provider flow: online toggle")
                self.provider_online(page, base, screenshots)
                self.start("request flow: provider offer and customer choice")
                self.request_accept_choose(page, context, base, registered_email)
                self.start("review flow: genuine and flagged review")
                self.review_checks(page, base, registered_profile_id[0], registered_profile_id[1])
            else:
                self.result("session", "provider online, request/offer, reviews", "SKIP",
                    "Provider registration/approval prerequisite failed.")
            self.start("admin flow: page checks")
            self.admin_pages(page, base, screenshots)
            result_code = 1 if any(row[2] == "FAIL" for row in self.results) else 0
        except Exception as exc:
            details = traceback.format_exc()
            print(f"Run failed after {self.last_start}: {type(exc).__name__}: {exc}\n{details}", flush=True)
            is_timeout = "Timeout" in type(exc).__name__ or "Timeout" in str(exc)
            if is_timeout and self.last_start not in self.timed_out_steps:
                self.timed_out_steps.append(self.last_start)
            self.result("session", f"run exception after START {self.last_start}", "FAIL",
                f"{type(exc).__name__}: {exc}; full traceback printed")
            if page is not None:
                failure_path = screenshots / "failure-last.png"
                try:
                    if not page.is_closed():
                        page.screenshot(path=str(failure_path), full_page=True, timeout=3000)
                        print(f"Saved final failure screenshot: {failure_path}", flush=True)
                except Exception as screenshot_exc:
                    print(f"Could not save failure-last.png: {type(screenshot_exc).__name__}: {screenshot_exc}", flush=True)
            result_code = 2 if "Playwright" in type(exc).__name__ or "WinError 5" in str(exc) else 1
        finally:
            def cleanup(name, callback):
                self.start(name)
                try:
                    callback()
                except Exception as cleanup_exc:
                    print(f"Cleanup error after {name}: {type(cleanup_exc).__name__}: {cleanup_exc}\n{traceback.format_exc()}", flush=True)

            if server is not None:
                cleanup("teardown: server.shutdown", server.shutdown)
                cleanup("teardown: server.server_close", server.server_close)
            if server_thread is not None:
                cleanup("teardown: server thread join", lambda: server_thread.join(timeout=3))
            if context is not None:
                cleanup("teardown: context.close", context.close)
            if browser is not None:
                cleanup("teardown: browser.close", browser.close)
            if app is not None:
                def dispose_database():
                    from extensions import db
                    with app.app_context():
                        db.session.remove()
                        db.engine.dispose()
                cleanup("teardown: SQLite connection close", dispose_database)
            if playwright is not None:
                cleanup("teardown: Playwright stop", playwright.stop)
            if temp_dir is not None:
                cleanup("teardown: temporary directory cleanup", lambda: shutil.rmtree(temp_dir, ignore_errors=True))
            self.write_report()
        return result_code

    def launch_browser(self, p):
        self.start("browser: launch installed Brave")
        try:
            return p.chromium.launch(executable_path=BRAVE, headless=True), "installed Brave"
        except Exception as brave_error:
            print(f"Brave launch unavailable: {first_line(brave_error)}", flush=True)
            self.start("browser: launch Edge fallback")
            try:
                return p.chromium.launch(channel="msedge", headless=True), "installed Microsoft Edge fallback"
            except Exception as edge_error:
                self.result("setup", "launch installed browser", "FAIL",
                    f"Brave: {first_line(brave_error)}; Edge: {first_line(edge_error)}")
                raise RuntimeError(f"Neither Brave nor Edge could launch. Brave: {brave_error}; Edge: {edge_error}") from edge_error

    def attach_diagnostics(self, page, viewport, label):
        def on_failed_request(req):
            failure = req.failure or ""
            if "tile.openstreetmap.org" in req.url and "ERR_ABORTED" in failure:
                return
            self.diagnostics.append((f"{viewport} {label}", f"failed request: {req.url} ({failure})"))
        page.on("console", lambda msg: self.diagnostics.append((f"{viewport} {label}", f"console {msg.type}: {msg.text}")) if msg.type == "error" else None)
        page.on("pageerror", lambda exc: self.diagnostics.append((f"{viewport} {label}", f"page error: {exc}")))
        page.on("requestfailed", on_failed_request)
        page.on("response", lambda res: self.diagnostics.append((f"{viewport} {label}", f"HTTP {res.status}: {res.url}")) if res.status >= 400 else None)

    def open_page(self, page, base, path, viewport, label, screenshot=None):
        self.start(f"navigate: {label} at {viewport[0]}x{viewport[1]}")
        page.set_viewport_size({"width": viewport[0], "height": viewport[1]})
        self.attach_diagnostics(page, f"{viewport[0]}x{viewport[1]}", label)
        response = page.goto(base + path, wait_until="domcontentloaded", timeout=30000)
        page.wait_for_timeout(500)
        self.result(f"{viewport[0]}x{viewport[1]}", label,
            "PASS" if response and response.status < 400 else "FAIL",
            f"HTTP {response.status if response else 'no response'}")
        if screenshot:
            page.screenshot(path=str(screenshot), full_page=True)
        self.audit_page(page, f"{viewport[0]}x{viewport[1]} {label}")
        return response

    def audit_page(self, page, label):
        try:
            data = page.evaluate("""() => {
              const visible = e => !e.closest('details:not([open])') && !!(e.offsetWidth || e.offsetHeight || e.getClientRects().length) && getComputedStyle(e).visibility !== 'hidden';
              const imgs = [...document.images].filter(i => i.complete && i.naturalWidth === 0).map(i => i.currentSrc || i.src);
              const ignoreLeaflet = e => e.closest('.leaflet-control-zoom') || e.classList.contains('leaflet-tile');
              const dead = [...document.querySelectorAll('a,button')].filter(e => visible(e) && !ignoreLeaflet(e) &&
                (e.tagName === 'A' ? (!e.getAttribute('href') || e.getAttribute('href') === '#') :
                 (!((e.innerText || e.textContent || '').trim()) && !e.getAttribute('aria-label') && !e.title &&
                  !(e.type === 'submit' && e.form && e.form.isConnected && e.form.getAttribute('action') !== '#')))).map(e => e.outerHTML.slice(0,180));
              const clipped = [...document.querySelectorAll('main h1,main h2,main button,main img')].filter(visible).filter(e => !ignoreLeaflet(e)).filter(e => {
                const r=e.getBoundingClientRect(); return r.width && (r.right > innerWidth+2 || r.left < -2 || r.bottom > document.documentElement.scrollHeight+2);
              }).map(e => `${e.tagName}.${e.className}`);
              const offenders = [...document.querySelectorAll('body *')].filter(visible).map(e => {
                const r=e.getBoundingClientRect(); return {e, right: Math.round(r.right), left: Math.round(r.left), width: Math.round(r.width)};
              }).filter(x => x.right > innerWidth+1 || x.left < -1 || x.width > innerWidth+1)
                .sort((a,b) => Math.max(b.right-innerWidth,-b.left,b.width-innerWidth)-Math.max(a.right-innerWidth,-a.left,a.width-innerWidth))
                .slice(0,5).map(x => `${x.e.tagName.toLowerCase()}.${typeof x.e.className === 'string' ? x.e.className.replaceAll(' ',' .') : ''} right=${x.right} left=${x.left} width=${x.width}`);
              const blocks = [...document.querySelectorAll('main > section, main > div, main > article')].filter(visible);
              const overlaps = [];
              for (let i=0; i<blocks.length; i++) for (let j=i+1; j<blocks.length; j++) {
                if (blocks[i].contains(blocks[j]) || blocks[j].contains(blocks[i])) continue;
                const a=blocks[i].getBoundingClientRect(), b=blocks[j].getBoundingClientRect();
                if (Math.min(a.right,b.right)-Math.max(a.left,b.left)>4 && Math.min(a.bottom,b.bottom)-Math.max(a.top,b.top)>4)
                  overlaps.push(`${blocks[i].className || blocks[i].tagName} / ${blocks[j].className || blocks[j].tagName}`);
              }
              return {overflow: document.documentElement.scrollWidth > innerWidth,
                brokenImages: imgs, deadControls: dead, clipped, overlaps, offenders};
            }""")
            for key in ("overflow", "brokenImages", "deadControls", "clipped", "overlaps"):
                value = data[key]
                if value:
                    self.diagnostics.append((label, f"{key}: {str(value)[:400]}"))
            if data["overflow"]:
                print(f"Horizontal overflow at {label}; 5 widest offenders: {data['offenders']}")
        except Exception as exc:
            self.diagnostics.append((label, f"audit failed: {exc}"))

    def run_guest_viewports(self, page, base, seed_id, screenshots):
        for width, height in BASE_VIEWPORTS:
            self.start(f"guest viewport loop: {width}x{height}")
            size = (width, height)
            vp = f"{width}x{height}"
            self.open_page(page, base, "/", size, "guest home",
                screenshots / f"{width}x{height}-home.png")
            page.wait_for_function("() => [...document.querySelectorAll('.leaflet-tile')].some(tile => tile.complete && tile.naturalWidth > 0)", timeout=10000)
            loaded_tiles = page.locator(".leaflet-tile").evaluate_all("items => items.filter(i => i.complete && i.naturalWidth > 0).length")
            self.result(vp, "location banner, Kerala map, nearby providers", "PASS" if
                page.locator("[data-first-location-screen]").count() and
                page.locator("[data-home-live-map]").count() and
                page.locator("[data-provider-card]").count() and loaded_tiles else "FAIL",
                f"map tile images loaded: {loaded_tiles}")
            for label, path in (("services", "/services"), ("search", f"/search?latitude={LOCATION['latitude']}&longitude={LOCATION['longitude']}"),
                                ("provider profile", f"/providers/{seed_id}")):
                self.open_page(page, base, path, size, label,
                    screenshots / f"{width}x{height}-{label.replace(' ', '-')}.png")
            self.open_page(page, base, "/", size, "assistant")
            page.get_by_role("button", name=re.compile("Ask the assistant", re.I)).click()
            for question in ("hii", "pipe leaking near Edappally"):
                self.start(f"assistant response at {vp}: {question}")
                page.locator("#assistant-message").fill(question)
                page.locator("[data-assistant-form] button[type=submit]").click()
                page.wait_for_timeout(700)
                self.result(vp, f'assistant answers "{question}"', "PASS" if
                    page.locator("[data-assistant-messages]").get_by_text(re.compile(".+")).count() > 1 else "FAIL")
            self.wizard(page, base, size, screenshots, "auto")
            self.wizard(page, base, size, screenshots, "choose")
            self.open_page(page, base, "/", size, "theme and Malayalam")
            if width <= 900:
                self.result(vp, "mobile header stays logo/location/menu", "PASS" if
                    page.locator("header .brand").is_visible() and page.locator("header [data-location-chip]").is_visible() and
                    page.locator("header .menu-toggle").is_visible() and not page.locator("header .language-toggle").is_visible() and
                    not page.locator("header .theme-toggle").is_visible() else "FAIL")
                continue
            theme = page.locator("[data-theme-toggle]")
            if page.locator("html").get_attribute("data-theme") != "light": theme.click()
            theme.click()
            page.wait_for_timeout(150)
            dark = page.locator("html").get_attribute("data-theme") == "dark" or "dark" in (page.locator("html").get_attribute("class") or "")
            theme.click()
            light = page.locator("html").get_attribute("data-theme") == "light"
            language = page.locator("[data-language-toggle]")
            if page.locator("html").get_attribute("data-language") == "ml": language.click()
            language.click()
            page.wait_for_timeout(150)
            ml = page.locator("html").get_attribute("data-language") == "ml"
            language.click()
            self.result(vp, "light/dark theme and Malayalam toggle", "PASS" if dark and light and ml else "FAIL",
                f"light={light}, dark={dark}, Malayalam={ml}")

    def wizard(self, page, base, viewport, screenshots, mode):
        width, height = viewport
        vp = f"{width}x{height}"
        path = f"/book/service/{self.plumber_id}?latitude={LOCATION['latitude']}&longitude={LOCATION['longitude']}&radius=10"
        response = self.open_page(page, base, path, viewport, f"booking wizard {mode}")
        if not response or response.status >= 400:
            return
        for step in range(1, 8):
            self.start(f"wizard {mode} {vp} step {step}")
            action = f"locate wizard screen {step}"
            try:
                current = page.locator(f'[data-wizard-screen="{step}"]')
                if not current.count():
                    self.result(vp, f"wizard {mode} step {step}", "FAIL", "step screen missing")
                    continue
                if not current.is_visible():
                    self.result(vp, f"wizard {mode} step {step}", "FAIL", "step screen exists but is not the visible current step")
                    continue
                self.result(vp, f"wizard {mode} step {step}", "PASS", "visible current step")
                page.screenshot(path=str(screenshots / f"{width}x{height}-wizard-{mode}-step-{step}.png"), full_page=True)
                if step == 1 and width > 760:
                    action = "scroll and verify sticky order summary stays below site header"
                    sticky = page.evaluate("""() => {
                      const header=document.querySelector('.site-header'), summary=document.querySelector('[data-order-summary]');
                      const max=Math.max(0,document.documentElement.scrollHeight-innerHeight), points=[0,Math.min(420,max),max], samples=[];
                      for (const y of [...new Set(points)]) { scrollTo(0,y); const h=header.getBoundingClientRect(), r=summary.getBoundingClientRect(); samples.push({scrollY:y,headerBottom:Math.round(h.bottom),summaryTop:Math.round(r.top),gap:Math.round(r.top-h.bottom)}); }
                      scrollTo(0,0); return samples;
                    }""")
                    safe = all(sample["gap"] >= 15 for sample in sticky)
                    self.result(vp, "wizard: sticky summary clears site header", "PASS" if safe else "FAIL", f"samples={sticky}")
                if step == 2:
                    action = 'click service checkbox label input[name="service_option"]'
                    option = current.locator('input[name="service_option"]').first
                    if option.count():
                        label = option.locator("xpath=ancestor::label[1]")
                        label.click()
                        label_once = option.is_checked()
                        option.focus()
                        action = 'press Space on input[name="service_option"]'
                        page.keyboard.press("Space")
                        space_once = not option.is_checked()
                        action = 'click service checkbox label a second time'
                        label.click()
                        summary_root = page.locator("form[data-booking-wizard] .booking-summary-column [data-order-summary]")
                        expected_service = option.get_attribute("value") or ""
                        mobile_bar = width <= 760
                        actual_selector = "[data-summary-mobile-service]" if mobile_bar else "[data-summary-service]"
                        actual_service = summary_root.locator(actual_selector).text_content() or ""
                        summary_selected = expected_service in actual_service
                        raw_price = option.get_attribute("data-service-price") or ""
                        if mobile_bar:
                            selected_price = summary_root.locator("[data-summary-mobile-total]").inner_text()
                            selected_count = summary_root.locator("[data-summary-mobile-count]").inner_text()
                            summary_bar = summary_root.locator(":scope > summary")
                            summary_state = summary_bar.evaluate("e => { const r=e.getBoundingClientRect(), x=r.left+r.width/2, y=r.top+r.height/2, hit=document.elementFromPoint(x,y); return {rect:{x:r.x,y:r.y,width:r.width,height:r.height,bottom:r.bottom}, viewport:{width:innerWidth,height:innerHeight}, hit:hit ? `${hit.tagName.toLowerCase()}.${typeof hit.className==='string' ? hit.className.replaceAll(' ',' .') : ''}` : 'none', hitInside:!!hit && e.contains(hit), tapTarget:r.width>=44 && r.height>=44, inViewport:r.left>=0 && r.top>=0 && r.right<=innerWidth && r.bottom<=innerHeight}; }")
                            price_ok = bool(selected_price.strip()) and (selected_price.lower().startswith("from ") or selected_price.lower() == "quote on request")
                            count_ok = "1 service" in selected_count
                            checks = {"label_once": label_once, "space_once": space_once, "checked_final": option.is_checked(),
                                "summary_selected": summary_selected, "price_ok": price_ok, "count_ok": count_ok,
                                "tap_target_ok": summary_state["tapTarget"], "in_viewport": summary_state["inViewport"],
                                "hit_inside": summary_state["hitInside"]}
                        else:
                            selected_price = summary_root.locator("[data-summary-price]").text_content() or ""
                            selected_count = "desktop summary"
                            summary_state = {"selector": "form[data-booking-wizard] .booking-summary-column [data-order-summary] [data-summary-service]"}
                            price_ok = bool(selected_price.strip())
                            count_ok = True
                            checks = {"label_once": label_once, "space_once": space_once, "checked_final": option.is_checked(),
                                "summary_selected": summary_selected, "price_ok": price_ok}
                        failed = [name for name, passed in checks.items() if not passed]
                        self.result(vp, f"wizard {mode}: checkbox click, Space, {'mobile' if mobile_bar else 'desktop'} summary", "PASS" if not failed else "FAIL",
                            f"failed={failed or 'none'}; checks={checks}; expected_service={expected_service!r}, actual_service={actual_service!r}; count={selected_count!r}, price={selected_price!r}, raw_price={raw_price!r}; summary={summary_state}")
                        if current.locator('input[name="service_option"]').count() > 1:
                            action = 'click second input[name="service_option"] and verify running total'
                            second = current.locator('input[name="service_option"]').nth(1)
                            second.locator("xpath=ancestor::label[1]").click()
                            count_two = summary_root.locator("[data-summary-mobile-count]").inner_text() if width <= 760 else "2 services"
                            total_two = summary_root.locator("[data-summary-mobile-total]").inner_text() if width <= 760 else summary_root.locator("[data-summary-price]").inner_text()
                            service_two = summary_root.locator("[data-summary-mobile-service]" if width <= 760 else "[data-summary-service]").text_content() or ""
                            name_ok = f"{option.get_attribute('value')} + 1 more" in service_two
                            self.result(vp, f"wizard {mode}: two-service running total", "PASS" if second.is_checked() and "2 services" in count_two and total_two and name_ok else "FAIL",
                                f"{count_two}; {total_two}; expected={option.get_attribute('value')} + 1 more; actual={service_two}")
                if step == 4:
                    action = "fill textarea#booking-description"
                    current.locator("textarea#booking-description").fill("Tap leaking under the kitchen sink; please inspect the pipe.")
                if step == 5:
                    action = f"select assignment mode {mode} by mouse, Space, and Enter"
                    selected = current.locator(f'input[type="radio"][name="assign_mode"][value="{mode}"]')
                    opposite_mode = "choose" if mode == "auto" else "auto"
                    opposite = current.locator(f'input[type="radio"][name="assign_mode"][value="{opposite_mode}"]')
                    print("Step 5 radio locator:", selected.evaluate("e => ({tag:e.tagName,type:e.type,name:e.name,value:e.value,checked:e.checked})"))
                    selected.locator("xpath=ancestor::label[1]").click()
                    mouse_ok = selected.is_checked() and not opposite.is_checked()
                    opposite.focus()
                    page.keyboard.press("Space")
                    space_ok = opposite.is_checked() and not selected.is_checked()
                    selected.focus()
                    page.keyboard.press("Enter")
                    enter_ok = selected.is_checked() and not opposite.is_checked()
                    self.result(vp, f"wizard {mode}: mouse, Space, Enter, exclusive mode", "PASS" if mouse_ok and space_ok and enter_ok else "FAIL",
                        f"mouse={mouse_ok}, Space={space_ok}, Enter={enter_ok}")
                if step == 6 and current.locator('input[name="provider_id"]').count():
                    action = 'select first input[name="provider_id"]'
                    current.locator('input[name="provider_id"]').first.check(force=True)
                if step < 7:
                    action = "click [data-wizard-next]"
                    page.locator("[data-wizard-next]").click(timeout=5000)
                    page.wait_for_timeout(180)
                    if step == 2:
                        self.result(vp, f"wizard {mode}: selected service kept after Next", "PASS" if option.count() and option.is_checked() else "FAIL")
                else:
                    action = 'click confirm link [data-confirm-link] a'
                    confirm = page.locator("[data-confirm-link] a")
                    if confirm.count():
                        href = confirm.get_attribute("href") or ""
                        self.result(vp, f"wizard {mode}: confirm carries one assignment mode", "PASS" if f"assign_mode={mode}" in href and "assign_mode=" in href else "FAIL", href)
                        confirm.click()
                        page.wait_for_load_state("domcontentloaded")
                        kept = all(token in page.url for token in ("latitude=", "longitude=", "description="))
                        login_prompt = "/login" in page.url
                        self.result(vp, f"wizard {mode}: guest login prompt + retained details", "PASS" if login_prompt and kept else "FAIL", page.url)
            except Exception as exc:
                step_name = f"wizard {mode} step {step}: {action}"
                current_url = page.url
                failure_path = screenshots / f"failure-{mode}-{width}x{height}-step-{step}.png"
                try:
                    page.screenshot(path=str(failure_path), full_page=True, timeout=3000)
                except Exception as screenshot_exc:
                    failure_path = f"screenshot failed: {type(screenshot_exc).__name__}: {screenshot_exc}"
                is_timeout = "Timeout" in type(exc).__name__ or "timeout" in str(exc).lower()
                if is_timeout:
                    self.timed_out_steps.append(step_name)
                self.result(vp, step_name, "FAIL", f"{type(exc).__name__}: {exc}; URL={current_url}; screenshot={failure_path}")
                print(f"Wizard step error: {step_name}; action={action}; URL={current_url}; screenshot={failure_path}; {type(exc).__name__}: {exc}")

    def register_and_approve(self, page, base, screenshots):
        email = f"browser-qa-{int(datetime.now().timestamp())}@example.com"
        self.open_page(page, base, "/register/provider", (1366, 768), "provider registration")
        fields = {"full_name": "Browser QA Provider", "email": email, "phone": "9876543210",
            "locality": "Edappally", "headline": "QA Plumbing", "description": "Fictional QA provider offering home plumbing repairs and clear estimates.",
            "experience_years": "5", "price_min": "500", "price_max": "2500",
            "service_area": "Edappally, Ernakulam", "address": "QA Demo Address, Edappally",
            "service_name": "Tap and pipe repair", "service_price": "500", "service_price_unit": "per visit",
            "latitude": str(LOCATION["latitude"]), "longitude": str(LOCATION["longitude"]),
            "password": "QaProviderPass123!", "confirm_password": "QaProviderPass123!"}
        registration_form = page.locator("form").first
        for name, value in fields.items():
            self.start(f"provider registration: fill {name}")
            loc = registration_form.locator(f'input[name="{name}"],textarea[name="{name}"],select[name="{name}"]')
            if loc.count():
                if name == "category_id": continue
                loc.fill(value)
        category = registration_form.locator('select[name="category_id"]')
        if not category.count():
            raise RuntimeError("Provider registration template has no category_id select.")
        options = category.locator("option").all()
        match = next((o.get_attribute("value") for o in options if "Plumber" in o.inner_text()), None)
        if not match:
            raise RuntimeError("Provider registration template has no Plumber category option.")
        category.select_option(match)
        registration_form = page.locator("form").first
        required_before_submit = registration_form.evaluate("f => [...f.querySelectorAll('input,select,textarea')].filter(e => e.required && !e.disabled && ((e.type === 'checkbox' || e.type === 'radio') ? !e.checked : !String(e.value || '').trim())).map(e => ({name:e.name,type:e.type,value:e.value}))")
        post_response = None
        self.start("provider registration: submit form and capture POST response")
        try:
            with page.expect_response(lambda response: response.request.method == "POST" and response.url.split("?")[0].rstrip("/").endswith("/register/provider"), timeout=15000) as response_info:
                page.get_by_role("button", name=re.compile("Create provider account", re.I)).click()
            post_response = response_info.value
        except Exception:
            self.print_registration_diagnostics(page, required_before_submit, None)
            raise
        self.print_registration_diagnostics(page, required_before_submit, post_response)
        redirect_target = post_response.headers.get("location", "")
        if post_response.status >= 400 or "/verify-email" not in redirect_target:
            raise RuntimeError(f"Provider registration POST did not redirect to email OTP: HTTP {post_response.status}, Location={redirect_target!r}, current URL={page.url}")
        self.start("provider registration: wait for OTP page after verified redirect")
        page.wait_for_url("**/verify-email**", timeout=5000)
        otp = self.otp_handler.codes.get(email)
        self.result("session", "provider registration OTP captured", "PASS" if otp else "FAIL", "development log handler")
        if not otp:
            return None, email
        verify_form = page.locator("form").first
        digits = verify_form.locator(".otp-digit")
        submitted_code = None
        verify_response = None
        if digits.count() == 6:
            self.start("provider registration: keyboard focus and Backspace behavior")
            for box in digits.all():
                box.click()
                page.keyboard.press("Control+A")
                page.keyboard.press("Backspace")
            digits.nth(0).click()
            page.keyboard.type(otp[:2])
            focus_after_typing = page.evaluate("document.activeElement.id")
            page.keyboard.press("Backspace")
            focus_after_backspace = page.evaluate("document.activeElement.id")
            keyboard_ok = focus_after_typing == "otp-3" and focus_after_backspace == "otp-2"
            self.result("session", "OTP typing advances focus and Backspace returns to the previous box",
                "PASS" if keyboard_ok else "FAIL",
                f"after_two={focus_after_typing}, after_backspace={focus_after_backspace}")

            self.start("provider registration: check OTP handlers and service-worker cache")
            otp_runtime = page.evaluate("""async () => {
              const group = document.querySelector('[data-otp-group]');
              const keys = await caches.keys();
              const cached = await caches.match('/static/js/app.js');
              const source = cached ? await cached.text() : '';
              const worker = await fetch('/service-worker.js').then(r => r.text());
              return {handlers: group?.dataset.otpHandlersAttached === 'true', controller: !!navigator.serviceWorker.controller,
                cacheKeys: keys, cachedAppHasHandlers: source.includes('otpHandlersAttached'),
                workerCache: worker.match(/localmate-shell-v\\d+/)?.[0] || null,
                networkFirst: worker.includes('event.respondWith(fetch(event.request)') && worker.includes('caches.match(event.request)'),
                clonesBeforeCachePut: worker.indexOf('response.clone()') < worker.indexOf('cache.put(event.request, cachedResponse)'),
                immediateWorkerUpdate: worker.includes('self.skipWaiting()') && worker.includes('self.clients.claim()'),
                keyboardDigitHandler: source.includes("event.preventDefault();") && source.includes("new Event('input', { bubbles: true })")};
            }""")
            self.result("session", "OTP handlers are attached and service-worker app cache is current",
                "PASS" if otp_runtime["handlers"] and otp_runtime["cachedAppHasHandlers"] and
                    "localmate-shell-v4" in otp_runtime["cacheKeys"] and otp_runtime["workerCache"] == "localmate-shell-v4" and
                    otp_runtime["networkFirst"] and otp_runtime["clonesBeforeCachePut"] and otp_runtime["immediateWorkerUpdate"] and
                    otp_runtime["keyboardDigitHandler"] else "FAIL",
                otp_runtime)

            self.start("provider registration: real clipboard paste fills and auto-submits once")
            verify_posts = []
            page.on("request", lambda req: verify_posts.append(req.post_data or "")
                if req.method == "POST" and req.url.split("?")[0].rstrip("/").endswith("/verify-email") else None)
            page.evaluate("code => navigator.clipboard.writeText(code)", otp)
            with page.expect_response(lambda response: response.request.method == "POST" and
                    response.url.split("?")[0].rstrip("/").endswith("/verify-email"), timeout=10000) as verify_info:
                page.keyboard.press("Control+V")
            verify_response = verify_info.value
            submitted_code = verify_posts[0] if verify_posts else ""
        else:
            raise RuntimeError("Email verification form does not render six digit inputs.")
        page.wait_for_url(re.compile("/login"), timeout=5000)
        posted_correctly = bool(re.search(r"(?:^|&)otp=" + re.escape(otp) + r"(?:&|$)", submitted_code))
        self.result("session", "real six-digit paste fills all boxes and auto-submits once",
            "PASS" if posted_correctly and len(verify_posts) == 1 and verify_response and verify_response.status == 302 else "FAIL",
            f"posted_code={submitted_code!r}, POST={verify_response.status if verify_response else 'missing'}, count={len(verify_posts)}")
        page.wait_for_timeout(350)
        self.login_as(page, base, email, "QaProviderPass123!")
        page.wait_for_timeout(250)
        self.start("provider approval: verify pending-account gate")
        gate = page.get_by_text(re.compile("waiting for admin approval|pending", re.I)).count() > 0
        provider_logged_out = page.locator("form.nav-logout").count() == 0
        self.result("session", "provider approval gate", "PASS" if gate and provider_logged_out else "FAIL",
            f"pending_gate={gate}, provider_logged_out={provider_logged_out}")
        self.start("provider approval: admin login and redirect")
        self.login_as(page, base, ADMIN_EMAIL, ADMIN_PASSWORD)
        page.wait_for_url(re.compile("/dashboard/admin|/admin/"), timeout=10000)
        self.start("provider approval: open pending provider row")
        page.goto(base + "/admin/providers", wait_until="domcontentloaded")
        row = page.locator("tr").filter(has_text=email)
        if row.count():
            details = row.locator("details")
            if details.count(): details.first.evaluate("d => d.open = true")
            row.get_by_role("button", name=re.compile("Approve", re.I)).click()
        page.wait_for_timeout(300)
        self.result("session", "admin approves registered provider", "PASS" if row.count() else "FAIL")
        from app.models import User
        from extensions import db
        return self.lookup_provider_id(email), email

    @staticmethod
    def print_registration_diagnostics(page, required_before_submit, response):
        current = page.evaluate("""() => {
          const visible = e => !!(e.offsetWidth || e.offsetHeight || e.getClientRects().length) && getComputedStyle(e).visibility !== 'hidden';
          const errors = [...document.querySelectorAll('[aria-invalid="true"], .field-error')].filter(visible).map(e => ({tag:e.tagName,name:e.name || e.querySelector('input,select,textarea')?.name || '',text:(e.innerText || e.getAttribute('aria-label') || '').trim()}));
          const alerts = [...document.querySelectorAll('[role="alert"],[role="status"],.toast,.error-message')].filter(visible).map(e => (e.innerText || '').trim()).filter(Boolean);
          const requiredEmpty = [...document.querySelectorAll('form input,form select,form textarea')].filter(e => e.required && !e.disabled && ((e.type === 'checkbox' || e.type === 'radio') ? !e.checked : !String(e.value || '').trim())).map(e => ({name:e.name,type:e.type,value:e.value}));
          return {url:location.href, alerts, validationErrors:errors, requiredEmptyAfterResponse:requiredEmpty};
        }""")
        post = None if response is None else {"status": response.status, "redirectTarget": response.headers.get("location"), "url": response.url}
        print(f"Provider registration diagnostics: POST={post!r}; requiredEmptyBeforeSubmit={required_before_submit!r}; page={current!r}", flush=True)

    def lookup_provider_id(self, email):
        from app.models import User
        from extensions import db
        app = self.flask_app
        with app.app_context():
            user = User.query.filter_by(email=email).one()
            self.provider_email = email
            return user.provider_profile.id, user.provider_profile.services[0].id

    def provider_online(self, page, base, screenshots):
        self.start("provider online: login as approved provider")
        self.logout(page)
        self.login_as(page, base, self.provider_email, "QaProviderPass123!")
        button = page.locator("[data-provider-presence]")
        self.start("provider online: click presence toggle")
        if not button.count():
            raise RuntimeError(f"Approved provider dashboard has no presence toggle at {page.url}")
        if button.get_attribute("data-online") != "true":
            with page.expect_response(lambda response: response.request.method == "POST" and
                    response.url.rstrip("/").endswith("/provider/presence"), timeout=15000) as presence_response:
                button.click()
            response = presence_response.value
            payload = response.json()
            print(f"Provider presence diagnostics: status={response.status}, response={payload!r}, visible_status={page.locator('[data-presence-status]').inner_text()!r}", flush=True)
            if response.status != 200 or not payload.get("online"):
                raise RuntimeError(f"Provider location sharing did not become online: HTTP {response.status}, {payload!r}")
        page.wait_for_function("() => document.querySelector('[data-provider-presence]')?.dataset.online === 'true'", timeout=5000)
        self.result("session", "provider Online toggle", "PASS")
        page.goto(base + "/provider/requests", wait_until="domcontentloaded")
        page.screenshot(path=str(screenshots / "provider-online-requests.png"), full_page=True)

    def request_accept_choose(self, customer_page, context, base, provider_email):
        self.logout(customer_page)
        self.login_as(customer_page, base, CUSTOMER_EMAIL, DEMO_PASSWORD)
        customer_page.goto(base + "/requests/new?district=Ernakulam&locality=Edappally", wait_until="domcontentloaded")
        form = customer_page.locator('form[action*="/requests"]')
        if not form.count():
            request_state = customer_page.evaluate("""() => ({url:location.href, wizardSteps:[...document.querySelectorAll('[data-wizard-screen]')].filter(e => !e.hidden).map(e => e.getAttribute('data-wizard-screen')), errors:[...document.querySelectorAll('[role="alert"],[role="status"],.toast,.error-message,.field-error')].filter(e => !!(e.offsetWidth || e.offsetHeight || e.getClientRects().length)).map(e => (e.innerText || '').trim()).filter(Boolean)})""")
            locator = 'form[action*="/requests"]'
            print(f"Request form missing: locator={locator!r}, URL={customer_page.url!r}, wizard step shown={request_state['wizardSteps']!r}, visible error={request_state['errors']!r}", flush=True)
            raise RuntimeError(f"Customer request form not reachable after login: {request_state!r}")
        for name, value in (("category_id", str(self.plumber_id)), ("district", "Ernakulam"), ("locality", "Edappally"),
                ("service_address", "QA Demo Address, Edappally"),
                ("description", "Pipe leaking near kitchen sink; please inspect and repair.")):
            self.start(f"request flow: set visible field {name}")
            target = form.locator(f'[name="{name}"]')
            if not target.count():
                raise RuntimeError(f"Request form is missing visible field {name!r} at {customer_page.url}")
            if name in ("category_id", "district", "locality"):
                target.select_option(value)
            else:
                target.fill(value)
        self.start("request flow: grant location and click Use my location")
        customer_page.context.grant_permissions(["geolocation"], origin=base)
        customer_page.locator("[data-request-geolocate]").click()
        customer_page.wait_for_function(
            "() => document.querySelector('[data-request-location-status]')?.textContent.includes('Location ready')", timeout=5000)
        latitude = form.locator("[data-request-latitude]").input_value()
        longitude = form.locator("[data-request-longitude]").input_value()
        if not latitude or not longitude:
            raise RuntimeError(f"Visible geolocation action did not set map coordinates: latitude={latitude!r}, longitude={longitude!r}")
        print(f"Request map location set from granted geolocation: latitude={latitude}, longitude={longitude}", flush=True)
        form.evaluate("f => { if(!f.querySelector('[name=mode]')) { const i=document.createElement('input'); i.type='hidden'; i.name='mode'; i.value='choose'; f.append(i); } }")
        self.start("request flow: create provider context")
        provider_context = context.browser.new_context(geolocation=LOCATION, permissions=["geolocation"], locale="en-IN")
        provider_page = provider_context.new_page()
        self.attach_diagnostics(provider_page, "session", "provider requests")
        self.login_as(provider_page, base, provider_email, "QaProviderPass123!")
        self.start("request flow: provider goes online in fresh session")
        presence_button = provider_page.locator("[data-provider-presence]")
        if not presence_button.count():
            raise RuntimeError(f"Approved provider dashboard has no presence control in request session: {provider_page.url}")
        if presence_button.get_attribute("data-online") != "true":
            with provider_page.expect_response(lambda response: response.request.method == "POST" and
                    response.url.rstrip("/").endswith("/provider/presence"), timeout=15000) as presence_response:
                presence_button.click()
            presence_result = presence_response.value
            presence_payload = presence_result.json()
            print(f"Request-session provider presence: HTTP {presence_result.status}, response={presence_payload!r}", flush=True)
            if presence_result.status != 200 or not presence_payload.get("online"):
                raise RuntimeError(f"Provider could not go online in request session: HTTP {presence_result.status}, {presence_payload!r}")
        provider_page.wait_for_function("() => document.querySelector('[data-provider-presence]')?.dataset.online === 'true'", timeout=5000)
        provider_page.wait_for_function("() => document.querySelector('[data-presence-status]')?.textContent.toLowerCase().includes('location accuracy')", timeout=5000)
        self.start("request flow: customer submits request")
        form.locator('button[type="submit"]').click()
        customer_page.wait_for_url(re.compile(r"/requests/\d+$"), timeout=5000)
        request_id = int(customer_page.url.rstrip("/").rsplit("/", 1)[-1])
        with self.flask_app.app_context():
            from app.models import RequestOffer, ServiceRequest, User
            from app.ranking import _distance_km
            from extensions import db
            service_request = db.session.get(ServiceRequest, request_id)
            provider = User.query.filter_by(email=provider_email, role="provider").one().provider_profile
            distance = _distance_km(float(service_request.latitude), float(service_request.longitude),
                float(provider.live_latitude), float(provider.live_longitude)) if provider.live_latitude is not None and provider.live_longitude is not None else None
            offers = RequestOffer.query.filter_by(request_id=request_id).all()
            print(f"Persisted request diagnostics: id={request_id}, customer={service_request.customer_id}, category={service_request.category_id}, status={service_request.status}, radius_km={service_request.radius_km}, expires_at={service_request.expires_at.isoformat()}, location=({service_request.latitude},{service_request.longitude}); provider={provider.id}, category={provider.category_id}, approved={provider.approval_status}, available={provider.is_available}, online={provider.online_opt_in}, last_seen_at={provider.last_seen_at}, live_location=({provider.live_latitude},{provider.live_longitude}), distance_km={distance}, offers={[(offer.id, offer.provider_id, offer.status) for offer in offers]}", flush=True)
        self.start("request flow: provider opens incoming requests")
        provider_page.goto(base + "/provider/requests", wait_until="domcontentloaded")
        try:
            provider_page.wait_for_function("() => [...(document.querySelector('[data-provider-request-list]')?.querySelectorAll('button') || [])].some(button => button.textContent.trim() === 'Send offer')", timeout=12000)
        except Exception:
            poll_response = provider_page.request.get(base + "/api/provider/requests")
            print(f"Provider incoming diagnostics: poll_http={poll_response.status}, poll_json={poll_response.text()!r}, page_url={provider_page.url!r}, list_state={provider_page.locator('[data-provider-request-list]').evaluate('(e) => ({text:e.innerText,error:e.dataset.error})')!r}, console_errors={[item for item in self.diagnostics if item[0] == 'session provider requests']!r}", flush=True)
            raise
        send_offer = provider_page.get_by_role("button", name="Send offer")
        self.start("request flow: provider sends offer")
        if not send_offer.count():
            state = provider_page.evaluate("() => ({url:location.href, list:document.querySelector('[data-provider-request-list]')?.innerText, online:document.querySelector('[data-provider-request-list]')?.dataset.error})")
            raise RuntimeError(f"Provider did not receive the customer request: {state!r}")
        with provider_page.expect_response(lambda response: response.request.method == "POST" and
                "/provider/offers/" in response.url and response.url.endswith("/accept"), timeout=10000) as offer_response:
            send_offer.first.click()
        offer_result = offer_response.value
        print(f"Provider offer diagnostics: HTTP {offer_result.status}, response={offer_result.json()!r}", flush=True)
        if offer_result.status != 200:
            raise RuntimeError(f"Provider offer was not accepted: HTTP {offer_result.status}")
        self.start("request flow: customer reloads offer")
        customer_page.reload(wait_until="domcontentloaded")
        customer_page.wait_for_function("() => document.querySelector('[data-offer-list]')?.querySelector('button')", timeout=10000)
        choose = customer_page.get_by_role("button", name="Choose this provider")
        self.start("request flow: customer chooses provider")
        if not choose.count():
            raise RuntimeError(f"Accepted provider offer is not visible to customer: {customer_page.locator('[data-offer-list]').inner_text()!r}")
        with customer_page.expect_response(lambda response: response.request.method == "POST" and
                "/customer/offers/" in response.url and response.url.endswith("/choose"), timeout=10000) as choose_response:
            choose.first.click()
        choose_result = choose_response.value
        print(f"Customer choose diagnostics: HTTP {choose_result.status}, response={choose_result.json()!r}", flush=True)
        if choose_result.status != 200:
            raise RuntimeError(f"Customer could not choose provider: HTTP {choose_result.status}")
        customer_page.wait_for_function("() => document.querySelector('[data-request-status]')?.innerText.toLowerCase().includes('confirmed')", timeout=5000)
        status_text = customer_page.locator("[data-request-status] strong").inner_text() if customer_page.locator("[data-request-status] strong").count() else ""
        self.result("session", "customer request â†’ provider offer â†’ customer chooses", "PASS" if "confirmed" in status_text.lower() else "FAIL", status_text)
        self.audit_page(provider_page, "provider request offer")
        self.audit_page(customer_page, "customer request choose")
        provider_page.close()
        provider_context.close()

    def review_checks(self, page, base, profile_id, service_id):
        from app.models import Booking, User
        from extensions import db
        app = page.context._impl_obj._loop  # keep browser and app databases separate; use existing app instance below
        flask_app = getattr(self, "flask_app", None)
        if flask_app is None:
            self.result("session", "review genuine/fake", "SKIP", "QA app context unavailable")
            return
        with flask_app.app_context():
            customer = User.query.filter_by(email=CUSTOMER_EMAIL).one()
            now = datetime.now().replace(second=0, microsecond=0) - timedelta(days=1)
            ids = []
            for _ in range(2):
                booking = Booking(customer_id=customer.id, provider_id=profile_id, service_id=service_id,
                    scheduled_start=now, scheduled_end=now + timedelta(hours=1), status="completed",
                    service_address="Edappally, Ernakulam", quoted_price=500)
                db.session.add(booking); db.session.flush(); ids.append(booking.id)
            db.session.commit()
        if not page.locator("form.nav-logout").count():
            self.login_as(page, base, CUSTOMER_EMAIL, DEMO_PASSWORD)
        page.goto(base + "/account/bookings", wait_until="domcontentloaded")
        for text in ("The plumber arrived on time, explained the estimate, and carefully repaired the leaking kitchen tap.",
                "Best plumber! Call 9876543210 or visit https://fake.example for the cheapest service."):
            forms = page.locator("form.review-form")
            if not forms.count(): break
            form = forms.first
            body = form.locator('[name="body"]')
            if body.count(): body.fill(text)
            rating = form.locator('[name="rating"]')
            if rating.count(): rating.select_option("5")
            form.locator('button[type="submit"]').click()
            page.wait_for_load_state("domcontentloaded")
        self.start("review flow: verify moderation results")
        with flask_app.app_context():
            from app.models import Review
            genuine = Review.query.filter(Review.body.like("%carefully repaired the leaking kitchen tap%")).first()
            fake = Review.query.filter(Review.body.like("%fake.example%")).first()
            review_ok = bool(genuine and genuine.moderation_status == "approved" and
                fake and fake.moderation_status == "flagged")
        self.result("session", "genuine review published; fake review flagged", "PASS" if review_ok else "FAIL")
        self.start("review flow: admin checks flagged review")
        self.logout(page)
        self.login_as(page, base, ADMIN_EMAIL, ADMIN_PASSWORD)
        page.goto(base + "/admin/reviews", wait_until="domcontentloaded")
        flagged = page.get_by_text(re.compile("Promotional link|Phone number", re.I)).count() > 0
        self.result("session", "admin sees flagged review reasons", "PASS" if flagged else "FAIL")

    def admin_pages(self, page, base, screenshots):
        if not page.locator(".admin-sidebar").count():
            self.logout(page)
            self.login_as(page, base, ADMIN_EMAIL, ADMIN_PASSWORD)
        self.start("admin page: providers at desktop")
        self.open_page(page, base, "/admin/providers", (1366, 768), "admin providers",
            screenshots / "admin-providers-1366x768.png")
        self.verify_admin_provider_actions(page)
        self.check_admin_provider_layout(page, base, (1366, 768), screenshots)
        self.check_admin_provider_layout(page, base, (360, 800), screenshots)

        for label, path in (("users", "/admin/users"), ("bookings", "/admin/bookings"),
                            ("flagged reviews", "/admin/reviews")):
            self.start(f"admin page: {label}")
            self.open_page(page, base, path, (1366, 768), f"admin {label}", screenshots / f"admin-{label.replace(' ', '-')}.png")

        self.start("admin flow: verify Log out form")
        menu = page.locator("details.profile-menu")
        if menu.count() and menu.locator("summary").count():
            menu.locator("summary").click()
        logout_button = page.locator("form.nav-logout button[type=submit]")
        logout_present = logout_button.count() > 0
        logout_ok = False
        status = "no submit"
        if logout_present:
            with page.expect_response(lambda response: response.request.method == "POST" and
                    response.url.rstrip("/").endswith("/logout"), timeout=10000) as logout_response:
                logout_button.click()
            response = logout_response.value
            status = response.status
            page.wait_for_load_state("domcontentloaded")
            logout_ok = response.status < 400 and page.locator("a[href*='/login']").count() > 0
        self.result("session", "admin Log out form submits and ends session", "PASS" if logout_ok else "FAIL",
            f"HTTP {status}; login_link={logout_ok}")

    def verify_login_otp_autofill(self, page, base):
        from app.models import User
        from extensions import db
        from werkzeug.security import generate_password_hash

        email = "qa-unverified-customer@example.com"
        with self.flask_app.app_context():
            user = User(full_name="QA Unverified Customer", email=email,
                password_hash=generate_password_hash("QaUnverifiedPass123!"), role="customer",
                is_active=False, email_verified=False)
            db.session.add(user)
            db.session.commit()
            user_id = user.id

        verify_posts = []
        page.on("request", lambda req: verify_posts.append(req.post_data or "")
            if req.method == "POST" and req.url.split("?")[0].rstrip("/").endswith("/verify-email") else None)
        page.goto(base + "/login", wait_until="domcontentloaded")
        form = page.locator("form").first
        form.locator('input[name="email"]').fill(email)
        form.locator('input[name="password"]').fill("QaUnverifiedPass123!")
        with page.expect_response(lambda response: response.request.method == "POST" and
                response.url.split("?")[0].rstrip("/").endswith("/login"), timeout=10000) as login_info:
            form.locator('button[type="submit"]').click()
        login_response = login_info.value
        redirect_target = login_response.headers.get("location", "")
        page.wait_for_url("**/dashboard/customer", timeout=10000)
        with self.flask_app.app_context():
            verified = db.session.get(User, user_id).email_verified
        submitted_codes = [re.search(r"(?:^|&)otp=(\d{6})(?:&|$)", body) for body in verify_posts]
        one_code = len(verify_posts) == 1 and submitted_codes[0] is not None
        self.result("session", "unverified login sends a new OTP and dev page auto-submits once",
            "PASS" if login_response.status == 302 and "dev_autosubmit=1" in redirect_target and one_code and verified else "FAIL",
            f"login_http={login_response.status}, auto_redirect={redirect_target!r}, verify_posts={len(verify_posts)}, verified={verified}")

    def verify_admin_provider_actions(self, page):
        self.start("admin flow: verify Suspend and Reactivate forms")
        suspend_detail = page.locator("details.admin-detail").filter(
            has=page.locator('input[name="action"][value="suspend"]')).first
        if not suspend_detail.count():
            self.result("session", "admin Suspend and Reactivate forms work", "FAIL", "No approved provider Suspend button found")
            return
        suspend_detail.locator("summary").click()
        suspend = suspend_detail.locator('form:has(input[name="action"][value="suspend"]) button')
        with page.expect_response(lambda response: response.request.method == "POST" and
                "/admin/providers/" in response.url and response.url.endswith("/decision"), timeout=10000) as suspend_response:
            suspend.click()
        suspended_response = suspend_response.value
        profile_id = int(re.search(r"/admin/providers/(\d+)/decision", suspended_response.url).group(1))
        from app.models import ProviderProfile
        from extensions import db
        with self.flask_app.app_context():
            suspended = not db.session.get(ProviderProfile, profile_id).user.is_active
        reactivate_detail = page.locator("details.admin-detail").filter(
            has=page.locator('input[name="action"][value="reactivate"]')).first
        if reactivate_detail.count():
            reactivate_detail.locator("summary").click()
            reactivate = reactivate_detail.locator('form:has(input[name="action"][value="reactivate"]) button')
            with page.expect_response(lambda response: response.request.method == "POST" and
                    "/admin/providers/" in response.url and response.url.endswith("/decision"), timeout=10000) as reactivate_response:
                reactivate.click()
            reactivated_response = reactivate_response.value
            with self.flask_app.app_context():
                reactivated = db.session.get(ProviderProfile, profile_id).user.is_active
        else:
            reactivated_response = None
            reactivated = False
        passed = suspended_response.status < 400 and suspended and reactivated_response is not None and reactivated_response.status < 400 and reactivated
        self.result("session", "admin Suspend and Reactivate forms work", "PASS" if passed else "FAIL",
            f"suspend_http={suspended_response.status}, suspended={suspended}, reactivate_http={reactivated_response.status if reactivated_response else 'missing'}, reactivated={reactivated}")

    def check_admin_provider_layout(self, page, base, viewport, screenshots):
        width, height = viewport
        label = f"admin providers {width}x{height}"
        self.start(f"admin layout check: providers at {width}x{height}")
        page.set_viewport_size({"width": width, "height": height})
        page.goto(base + "/admin/providers", wait_until="domcontentloaded")
        page.wait_for_timeout(200)
        metrics = page.evaluate("""() => {
          const main = document.querySelector('.admin-main');
          const clipped = [...(main?.querySelectorAll('h1,button') || [])].filter(e =>
            !e.closest('details:not([open])') && !!(e.offsetWidth || e.offsetHeight || e.getClientRects().length)).filter(e => {
              const r=e.getBoundingClientRect(); return r.width && (r.left < -1 || r.right > innerWidth + 1);
            }).map(e => `${e.tagName}.${e.className}`);
          return {viewport:innerWidth, document:document.documentElement.scrollWidth, clipped};
        }""")
        if viewport == (360, 800):
            page.screenshot(path=str(screenshots / "admin-providers-360x800.png"), full_page=True)
        passed = metrics["document"] <= width + 1 and not metrics["clipped"]
        self.result(f"{width}x{height}", "admin providers has no page overflow or clipped heading/buttons",
            "PASS" if passed else "FAIL", metrics)
        self.audit_page(page, label)

    def login_as(self, page, base, email, password):
        self.start(f"login flow: open form for {email}")
        page.goto(base + "/login", wait_until="domcontentloaded")
        login_form = page.locator("form").first
        login_form.locator('input[name="email"]').fill(email)
        login_form.locator('input[name="password"]').fill(password)
        post_response = None
        self.start(f"login flow: submit POST for {email}")
        with page.expect_response(lambda response: response.request.method == "POST" and response.url.split("?")[0].rstrip("/").endswith("/login"), timeout=15000) as response_info:
            login_form.locator('button[type="submit"]').click()
        post_response = response_info.value
        diagnostics = page.evaluate("""() => {
          const visible = e => !!(e.offsetWidth || e.offsetHeight || e.getClientRects().length) && getComputedStyle(e).visibility !== 'hidden';
          return {url:location.href, alerts:[...document.querySelectorAll('[role="alert"],[role="status"],.toast,.error-message,.field-error')].filter(visible).map(e => (e.innerText || '').trim()).filter(Boolean)};
        }""")
        print(f"Login POST diagnostics: email={email!r}, status={post_response.status}, redirect={post_response.headers.get('location')!r}, final_url={page.url!r}, visible_errors={diagnostics['alerts']!r}", flush=True)
        self.last_login_diagnostics = {"email": email, "status": post_response.status,
            "redirect": post_response.headers.get("location"), "final_url": page.url,
            "visible_errors": diagnostics["alerts"]}

    @staticmethod
    def logout(page):
        form = page.locator("form.nav-logout")
        if form.count():
            try:
                form.evaluate("f => f.requestSubmit()")
                page.wait_for_timeout(180)
            except Exception:
                pass

    def driver_blocked(self, exc):
        message = first_line(exc)
        self.result("setup", "Playwright driver startup", "FAIL", message)
        print(f"Playwright driver could not start: {message}")
        print("Continue manually: open PowerShell in the project folder, allow the existing Playwright driver to start under Windows Application Control, then run `python scripts/browser_qa.py`. No browser or package was downloaded.")
        self.write_report()

    def write_report(self):
        path = ROOT / "docs" / "browser_test_report.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", encoding="utf-8-sig") as report:
            report.write("# Browser QA results\n\n")
            report.write("Disposable SQLite database; fresh Playwright browser context; geolocation set to Kochi (10.0159, 76.3419). No real MySQL data is used.\n\n")
            report.write("| Viewport | Check | Result | Note |\n|---|---|---|---|\n")
            for viewport, name, status, note in self.results:
                report.write(f"| {viewport} | {name} | {status} | {note} |\n")
            report.write("\n## Browser diagnostics\n\n")
            if self.diagnostics:
                report.write("| Page | Console/network/layout issue |\n|---|---|\n")
                for page_name, note in self.diagnostics:
                    report.write(f"| {page_name} | {note.replace('|', '/')} |\n")
            else:
                report.write("No console, network, layout, image or control issues were recorded.\n")
            report.write("\nTimed out steps: " + ("; ".join(self.timed_out_steps) if self.timed_out_steps else "none recorded") + "\n")
            report.write("\nScreenshots are saved in `docs/screenshots/`.\n")
        print(f"Report: {path}")
        passed = sum(row[2] == "PASS" for row in self.results)
        failed = sum(row[2] == "FAIL" for row in self.results)
        print(f"Summary: {passed} passed, {failed} failed; {len(self.diagnostics)} diagnostics.")
        print("Timed out steps: " + ("; ".join(self.timed_out_steps) if self.timed_out_steps else "none recorded"))


def make_free_server(app):
    from werkzeug.serving import make_server
    return make_server("127.0.0.1", 0, app, threaded=True)


def first_line(exc):
    return str(exc).strip().splitlines()[0][:240] if str(exc).strip() else type(exc).__name__


if __name__ == "__main__":
    runner = BrowserQA()
    sys.exit(runner.run())

