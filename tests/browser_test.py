"""Real-browser check of the one behaviour unit tests cannot cover: does clicking
a search result actually move the video playhead?

Everything else in this project can be verified from the command line. Seeking
cannot: `video.currentTime = x` only works once the browser has loaded enough of
the file to know its duration, and that is a browser behaviour, not a code path.

Run it with both servers already up:
    .venv\\Scripts\\python.exe tests\\browser_test.py

Uses channel="chrome" rather than Playwright's bundled Chromium on purpose.
The bundled build omits proprietary codecs, so an H.264/AAC mp4 never reaches
readyState >= 1 in it and every seek silently does nothing. Real Chrome decodes it.
"""

from __future__ import annotations

import json
import sys
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
VIDEO = ROOT / "sample" / "sample.mp4"
SHOTS = ROOT / "docs" / "screenshots"
FRONTEND = "http://localhost:3000"
BACKEND = "http://127.0.0.1:8000"
QUERY = "how did you stop users being billed more than once"
SEEK_TOLERANCE = 1.0  # seconds

DESKTOP = {"width": 1280, "height": 800}
MOBILE = {"width": 390, "height": 844}


def api_search(query: str) -> list[dict]:
    """Ask the backend directly, so expected start times are exact rather than
    re-parsed from the 'm:ss' the UI displays (which floors the real value)."""
    request = urllib.request.Request(
        f"{BACKEND}/search",
        data=json.dumps({"query": query}).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=60) as response:
        return json.loads(response.read())["results"]


def video_state(page) -> dict:
    return page.evaluate(
        """() => {
            const v = document.querySelector('video');
            if (!v) return null;
            return {
                readyState: v.readyState,
                duration: v.duration,
                currentTime: v.currentTime,
                videoWidth: v.videoWidth,
                videoHeight: v.videoHeight,
            };
        }"""
    )


def layout_report(page, label: str) -> bool:
    """Check the portrait video is fully on screen and nothing overflows sideways."""
    info = page.evaluate(
        """() => {
            const v = document.querySelector('video');
            const r = v.getBoundingClientRect();
            return {
                box: {x: r.x, y: r.y, w: r.width, h: r.height},
                viewport: {w: window.innerWidth, h: window.innerHeight},
                scrollW: document.documentElement.scrollWidth,
                clientW: document.documentElement.clientWidth,
                intrinsic: {w: v.videoWidth, h: v.videoHeight},
            };
        }"""
    )
    box, vp = info["box"], info["viewport"]
    horizontal_overflow = info["scrollW"] > info["clientW"] + 1
    within_width = box["x"] >= -1 and box["x"] + box["w"] <= vp["w"] + 1
    # The element may legitimately sit below the fold; what must not happen is the
    # element being WIDER or TALLER than the viewport, which means it is cropped.
    fits_viewport = box["w"] <= vp["w"] + 1 and box["h"] <= vp["h"] + 1

    rendered_ratio = box["w"] / box["h"] if box["h"] else 0
    intrinsic_ratio = (
        info["intrinsic"]["w"] / info["intrinsic"]["h"] if info["intrinsic"]["h"] else 0
    )
    ratio_ok = abs(rendered_ratio - intrinsic_ratio) < 0.02

    print(f"  [{label}] viewport {vp['w']}x{vp['h']}")
    print(f"  [{label}] video box x={box['x']:.0f} y={box['y']:.0f} "
          f"{box['w']:.0f}x{box['h']:.0f}")
    print(f"  [{label}] intrinsic {info['intrinsic']['w']}x{info['intrinsic']['h']} "
          f"ratio {intrinsic_ratio:.3f} vs rendered {rendered_ratio:.3f} "
          f"-> aspect preserved: {ratio_ok}")
    print(f"  [{label}] fits inside viewport: {fits_viewport}")
    print(f"  [{label}] within horizontal bounds: {within_width}")
    print(f"  [{label}] page scrolls sideways: {horizontal_overflow} "
          f"(scrollWidth {info['scrollW']} vs clientWidth {info['clientW']})")
    return fits_viewport and within_width and not horizontal_overflow and ratio_ok


def main() -> int:
    if not VIDEO.exists():
        print(f"FAIL: no video at {VIDEO}")
        return 1
    SHOTS.mkdir(parents=True, exist_ok=True)

    expected = api_search(QUERY)
    print(f"backend returned {len(expected)} results for: {QUERY!r}")
    for r in expected:
        print(f"  rank {r['rank']}  start={r['start']:.2f}s  end={r['end']:.2f}s")
    if not expected:
        print("FAIL: backend returned no results; is the index populated?")
        return 1

    failures: list[str] = []

    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True)
        page = browser.new_page(viewport=DESKTOP)
        errors: list[str] = []
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: errors.append(str(e)))

        page.goto(FRONTEND, wait_until="networkidle")
        print(f"\nloaded {FRONTEND}, title={page.title()!r}")

        # --- load the video through the real file input ---
        page.set_input_files("input[type=file]", str(VIDEO))
        page.wait_for_selector("video", timeout=15000)
        page.wait_for_function(
            "() => { const v = document.querySelector('video'); return v && v.readyState >= 1; }",
            timeout=30000,
        )
        state = video_state(page)
        print(f"video loaded: readyState={state['readyState']} "
              f"duration={state['duration']:.2f}s "
              f"{state['videoWidth']}x{state['videoHeight']}")
        if state["videoWidth"] != 720 or state["videoHeight"] != 1280:
            failures.append(
                f"expected 720x1280 portrait, got {state['videoWidth']}x{state['videoHeight']}"
            )

        # Selecting a file kicks off a real POST /upload, and the UI disables search
        # until that finishes. There is no cache on that path, so the backend
        # re-transcribes the whole video: this legitimately takes minutes.
        print("waiting for backend indexing to finish (search box disabled)...")
        page.wait_for_selector("input[type=search]:not([disabled])", timeout=900000)
        status_text = page.locator("p, div").filter(
            has_text="Indexed"
        ).first.text_content() if page.locator("p, div").filter(
            has_text="Indexed"
        ).count() else None
        banner = page.evaluate(
            """() => {
                const el = [...document.querySelectorAll('p,div')]
                    .find(e => /Indexed|failed|Transcribing/.test(e.textContent || '')
                               && e.children.length === 0);
                return el ? el.textContent.trim() : null;
            }"""
        )
        print(f"backend status shown in UI: {banner or status_text!r}")

        # Re-read expected timings AFTER indexing: the upload rebuilds the index, so
        # the pre-upload numbers may no longer describe what the UI will be given.
        expected = api_search(QUERY)
        print(f"post-upload backend results for {QUERY!r}:")
        for r in expected:
            print(f"  rank {r['rank']}  start={r['start']:.2f}s  end={r['end']:.2f}s")
        if not expected:
            failures.append("backend returned no results after upload")

        # --- search ---
        page.fill("input[type=search]", QUERY)
        page.click("button[type=submit]")
        page.wait_for_selector("ul li button", timeout=60000)
        count = page.locator("ul li button").count()
        print(f"UI rendered {count} results")
        if count == 0:
            failures.append("UI rendered no results")

        # --- click each result and verify the playhead moved ---
        print("\nclick-to-seek:")
        for i in range(min(count, len(expected))):
            target = expected[i]["start"]
            page.locator("ul li button").nth(i).click()
            page.wait_for_function(
                f"() => {{ const v = document.querySelector('video');"
                f" return v && Math.abs(v.currentTime - {target}) < 5; }}",
                timeout=10000,
            )
            actual = video_state(page)["currentTime"]
            delta = abs(actual - target)
            ok = delta <= SEEK_TOLERANCE
            print(f"  result {i + 1}: expected {target:7.2f}s  "
                  f"actual currentTime {actual:7.2f}s  delta {delta:.3f}s  "
                  f"{'PASS' if ok else 'FAIL'}")
            if not ok:
                failures.append(
                    f"result {i + 1}: currentTime {actual:.2f}s is {delta:.2f}s "
                    f"from expected {target:.2f}s"
                )

        # --- layout at both sizes ---
        print("\nlayout, desktop 1280x800:")
        if not layout_report(page, "desktop"):
            failures.append("desktop layout: video cropped, overflowing or distorted")
        page.screenshot(path=str(SHOTS / "desktop-1280x800.png"), full_page=False)

        print("\nlayout, mobile 390x844:")
        page.set_viewport_size(MOBILE)
        page.wait_for_timeout(600)  # let the responsive grid settle
        if not layout_report(page, "mobile"):
            failures.append("mobile layout: video cropped, overflowing or distorted")
        page.screenshot(path=str(SHOTS / "mobile-390x844.png"), full_page=False)

        if errors:
            print(f"\nbrowser console errors ({len(errors)}):")
            for e in errors[:10]:
                print(f"  {e}")
            failures.append(f"{len(errors)} browser console error(s)")

        browser.close()

    print(f"\nscreenshots -> {SHOTS}")
    if failures:
        print(f"\nFAILED ({len(failures)}):")
        for f in failures:
            print(f"  - {f}")
        return 1
    print("\nALL CHECKS PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
