"""Real-browser checks for the behaviours the command line cannot reach.

Four of them:

  click-to-seek   `video.currentTime = x` only works once the browser has loaded
                  enough of the file to know its duration. That is a browser
                  behaviour, not a code path, so only a browser can prove it.
  downloads       "Download clip" builds a blob from a POST response and clicks a
                  synthetic anchor; "Export moments (CSV)" is a cross-origin link
                  that downloads only because the server sends Content-Disposition.
                  Neither can be exercised by calling the API.
  call audit      Clicking a cell in the audit grid has to seek a call recording,
                  which means the player element is REPLACED (<video> becomes
                  <audio>) rather than re-sourced. A listener attached to the old
                  element dies with it, so this is the case that proves the
                  pending-seek effect runs against the element React mounted.
  layout          Whether the portrait video is cropped or overflows sideways.

Run it with both servers already up:
    .venv\\Scripts\\python.exe tests\\browser_test.py

Uses channel="chrome" rather than Playwright's bundled Chromium on purpose.
The bundled build omits proprietary codecs, so an H.264/AAC mp4 never reaches
readyState >= 1 in it and every seek silently does nothing. Real Chrome decodes it.
"""

from __future__ import annotations

import csv
import io
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

import av
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
# The browser needs a real local file to play, and the query has to be one whose
# results are in THAT file - a search covers the whole library, but only the file
# picked in this session can be seeked. Pairs are tried in order; the first whose
# video is actually on disk wins, so the test still runs on a machine that has the
# sample but not the datasets, or the other way round.
CANDIDATES: list[tuple[str, Path]] = [
    # The NASA interview comes first: it is the footage the README screenshots
    # should show, and the one a reader can get hold of themselves.
    (
        "how does the instrument bounce light off the surface to measure it",
        ROOT / "datasets" / "nasa" / "OSIRIS-REx_Interview_Tim_Haltigin.mp4",
    ),
    # Fallback for a machine that has the sample but not the datasets.
    (
        "how did you stop users being billed more than once",
        ROOT / "sample" / "sample.mp4",
    ),
]
SHOTS = ROOT / "docs" / "screenshots"
FRONTEND = "http://localhost:3000"
BACKEND = "http://127.0.0.1:8000"
SEEK_TOLERANCE = 1.0  # seconds
CLIP_PADDING = 2.0  # what the UI asks /clip for, per result
DURATION_TOLERANCE = 0.5  # seconds, clip length vs what was requested
DOWNLOADS = ROOT / "backend" / "data" / "clips"  # gitignored

DESKTOP = {"width": 1280, "height": 800}
MOBILE = {"width": 390, "height": 844}


CALL_AUDIO = ROOT / "datasets" / "synthetic_calls" / "audio"


def api_audit() -> dict | None:
    """The audit the UI will render, or None when no calls are indexed."""
    request = urllib.request.Request(
        f"{BACKEND}/audit",
        data=json.dumps({"checklist": "bfsi_call_audit"}).encode(),
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=120) as response:
            return json.loads(response.read())
    except urllib.error.HTTPError as error:
        # 409 is the documented "no calls indexed" answer, not a failure.
        if error.code == 409:
            return None
        raise


def api_videos() -> list[dict]:
    with urllib.request.urlopen(f"{BACKEND}/videos", timeout=30) as response:
        return json.loads(response.read())["videos"]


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
    # The video has to be BOTH on disk (so the browser can play it) and in the
    # library (so the search returns moments from it). A file that is present but
    # unindexed would make every result come from some other video.
    indexed = {v["filename"] for v in api_videos()}
    print(f"library: {sorted(indexed)}")
    chosen_pair = next(
        ((q, v) for q, v in CANDIDATES if v.exists() and v.name in indexed), None
    )
    if chosen_pair is None:
        print("FAIL: no candidate video is both on disk and indexed:")
        for _, v in CANDIDATES:
            print(f"  {v.name}: on disk={v.exists()}, indexed={v.name in indexed}")
        return 1
    query, video = chosen_pair
    print(f"using {video.name} ({video.stat().st_size / 1e6:.1f} MB)")
    SHOTS.mkdir(parents=True, exist_ok=True)

    expected = api_search(query)
    print(f"backend returned {len(expected)} results for: {query!r}")
    for r in expected:
        print(f"  rank {r['rank']}  {r['filename']}  "
              f"start={r['start']:.2f}s  end={r['end']:.2f}s")
    if not expected:
        print("FAIL: backend returned no results; is the index populated?")
        return 1
    if not any(r["filename"] == video.name for r in expected):
        print(f"FAIL: no result for this query comes from {video.name}, "
              f"so click-to-seek cannot be checked")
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

        # --- load the video the way a user does ---
        # Through the visible button and the file chooser it opens, not by writing
        # to the hidden <input> directly: Playwright will not act on an element
        # that is display:none, and this is the path a real user takes anyway.
        with page.expect_file_chooser() as chooser_info:
            page.get_by_role("button", name="Choose a video").click()
        chooser_info.value.set_files(str(video))
        page.wait_for_selector("video", timeout=15000)
        page.wait_for_function(
            "() => { const v = document.querySelector('video'); return v && v.readyState >= 1; }",
            timeout=30000,
        )
        state = video_state(page)
        print(f"video loaded: readyState={state['readyState']} "
              f"duration={state['duration']:.2f}s "
              f"{state['videoWidth']}x{state['videoHeight']}")
        if not state["videoWidth"] or not state["duration"]:
            failures.append("the browser never reported dimensions or duration")

        # Selecting a file either skips the upload (same name and byte count already
        # in the library - it only needed an object URL to play with) or kicks off a
        # real POST /upload, which re-transcribes the whole video and takes minutes.
        # Both end with search enabled, so wait for that and then report which ran.
        print("waiting for the backend to be ready (search box disabled)...")
        page.wait_for_selector("input[type=search]:not([disabled])", timeout=900000)
        status_text = page.locator("p, div").filter(
            has_text="Indexed"
        ).first.text_content() if page.locator("p, div").filter(
            has_text="Indexed"
        ).count() else None
        banner = page.evaluate(
            """() => {
                const el = [...document.querySelectorAll('p,div')]
                    .find(e => /Indexed|already indexed|failed|Transcribing/.test(e.textContent || '')
                               && e.children.length === 0);
                return el ? el.textContent.trim() : null;
            }"""
        )
        print(f"backend status shown in UI: {banner or status_text!r}")
        skipped_upload = bool(banner and "already indexed" in banner)
        print(f"upload path: {'SKIPPED (already indexed)' if skipped_upload else 'uploaded and transcribed'}")

        # Re-read expected timings AFTER indexing: the upload rebuilds the index, so
        # the pre-upload numbers may no longer describe what the UI will be given.
        expected = api_search(query)
        print(f"backend results for {query!r} after indexing:")
        for r in expected:
            print(f"  rank {r['rank']}  start={r['start']:.2f}s  end={r['end']:.2f}s")
        if not expected:
            failures.append("backend returned no results after upload")

        # --- search ---
        page.fill("input[type=search]", query)
        page.click("button[type=submit]")
        page.wait_for_selector("[data-testid=result]", timeout=60000)
        results = page.locator("[data-testid=result]")
        count = results.count()
        print(f"UI rendered {count} results")
        if count == 0:
            failures.append("UI rendered no results")

        # --- click each result and verify the playhead moved ---
        # A search covers the whole library, but only the file picked in this
        # session has an object URL, so only its results can seek. The rest should
        # say which file to choose - that is the behaviour, not a failure.
        print("\nclick-to-seek:")
        seeked = 0
        for i in range(min(count, len(expected))):
            result = expected[i]
            if result["filename"] != video.name:
                print(f"  result {i + 1}: in {result['filename']}, not loaded "
                      f"-> expect a prompt, not a seek")
                results.nth(i).click()
                # The UI shows a friendly title rather than the filename, so the
                # prompt is found by its test id instead of by matching text.
                prompt = (
                    page.locator("li")
                    .filter(has=page.locator("[data-testid=result]"))
                    .nth(i)
                    .locator("[data-testid=needs-file]")
                )
                if prompt.count() == 0:
                    failures.append(
                        f"result {i + 1} is unplayable but the UI offered no prompt"
                    )
                continue

            target = result["start"]
            results.nth(i).click()
            page.wait_for_function(
                f"() => {{ const v = document.querySelector('video');"
                f" return v && Math.abs(v.currentTime - {target}) < 5; }}",
                timeout=10000,
            )
            actual = video_state(page)["currentTime"]
            delta = abs(actual - target)
            ok = delta <= SEEK_TOLERANCE
            seeked += 1
            print(f"  result {i + 1}: expected {target:7.2f}s  "
                  f"actual currentTime {actual:7.2f}s  delta {delta:.3f}s  "
                  f"{'PASS' if ok else 'FAIL'}")
            if not ok:
                failures.append(
                    f"result {i + 1}: currentTime {actual:.2f}s is {delta:.2f}s "
                    f"from expected {target:.2f}s"
                )
        print(f"  seek checked on {seeked} of {count} results")
        if seeked == 0:
            failures.append("no result was playable, so no seek was checked")

        # --- download clip ---
        # Only videos whose original file the server still has can be cut, so pick
        # the first such result. Preference goes to the small sample video when it
        # qualifies: the NASA interviews are 1080p59 and re-encoding 36s of one
        # takes the better part of a minute.
        print("\ndownload clip:")
        clippable = {v["video_id"] for v in api_videos() if v["has_source"]}
        print(f"  videos the server can clip: {sorted(clippable)}")
        order = sorted(
            (i for i, r in enumerate(expected) if r["video_id"] in clippable),
            key=lambda i: (expected[i]["filename"] != video.name, i),
        )

        if not order:
            print("  SKIPPED: no result comes from a video the server can clip")
            failures.append("no clippable result to test the clip download with")
        else:
            target_index = order[0]
            chosen = expected[target_index]
            want = (chosen["end"] + CLIP_PADDING) - max(0.0, chosen["start"] - CLIP_PADDING)
            print(f"  result {target_index + 1} of {chosen['filename']}: "
                  f"{chosen['start']:.2f}-{chosen['end']:.2f}s "
                  f"+ {CLIP_PADDING}s padding each side -> expect ~{want:.2f}s")

            card = (
                page.locator("li")
                .filter(has=page.locator("[data-testid=result]"))
                .nth(target_index)
            )
            clip_button = card.locator("[data-testid=download-clip]")
            if clip_button.count() == 0:
                failures.append("no Download clip control on the chosen result")
            else:
                # Cutting is CPU-bound and synchronous on the server; allow for a
                # re-encode of a 1080p clip.
                with page.expect_download(timeout=240000) as download_info:
                    clip_button.click()
                download = download_info.value
                saved = DOWNLOADS / f"browsertest_{download.suggested_filename}"
                download.save_as(str(saved))
                size_mb = saved.stat().st_size / 1e6
                with av.open(str(saved)) as container:
                    got = (container.duration or 0) / av.time_base
                    has_audio = bool(container.streams.audio)
                    frames = (
                        sum(1 for _ in container.decode(video=0))
                        if container.streams.video
                        else 0
                    )
                drift = abs(got - want)
                ok = drift <= DURATION_TOLERANCE and frames > 0 and has_audio
                print(f"  downloaded {download.suggested_filename} ({size_mb:.2f} MB)")
                print(f"  duration {got:.2f}s vs requested {want:.2f}s -> drift {drift:.3f}s")
                print(f"  decodes: {frames} video frames, audio present: {has_audio} "
                      f"-> {'PASS' if ok else 'FAIL'}")
                if not ok:
                    failures.append(
                        f"clip download: {got:.2f}s vs {want:.2f}s requested, "
                        f"{frames} frames, audio={has_audio}"
                    )
                saved.unlink()

        # --- export moments (CSV) ---
        # The link points at the backend, so Chrome ignores its `download`
        # attribute (cross-origin). It downloads anyway because the server sends
        # Content-Disposition: attachment - which is the thing worth checking.
        print("\nexport moments (CSV):")
        export_link = page.locator("[data-testid=export-csv]")
        if export_link.count() == 0:
            failures.append("no Export moments (CSV) control above the results")
        else:
            with page.expect_download(timeout=60000) as csv_info:
                export_link.click()
            csv_download = csv_info.value
            body = csv_download.path().read_bytes().decode("utf-8")
            rows = list(csv.reader(io.StringIO(body, newline="")))
            header = rows[0] if rows else []
            expected_header = [
                "filename", "video_id", "start_seconds", "end_seconds", "score", "text"
            ]
            ok = header == expected_header and len(rows) > 1
            print(f"  downloaded {csv_download.suggested_filename} ({len(body)} bytes)")
            print(f"  header: {header}")
            print(f"  data rows: {len(rows) - 1} -> {'PASS' if ok else 'FAIL'}")
            if rows[1:]:
                first = rows[1]
                print(f"  first row: {first[0]} {first[2]}-{first[3]}s score {first[4]}")
            if not ok:
                failures.append(f"CSV export: header {header}, {len(rows) - 1} data rows")

        # --- call audit tab ---
        #
        # The point of this check is the element swap. Everything above drove a
        # <video>; an audit cell points at a .wav, which mounts <audio> instead.
        # If the pending seek were attached to the element on screen at click
        # time, it would be attached to a <video> that is about to be unmounted
        # and the jump would silently never happen.
        print("\ncall audit:")
        audit = api_audit()
        if audit is None:
            print("  SKIPPED: no calls are indexed")
        else:
            page.locator("[data-testid=segment-audit]").click()
            page.wait_for_selector("[data-testid=audit-cell]", timeout=60000)

            cells = page.locator("[data-testid=audit-cell]").count()
            expected_cells = sum(
                1
                for item in audit["items"]
                for video in audit["videos"]
                if item["moments"].get(video["video_id"])
            )
            print(
                f"  grid: {len(audit['items'])} items x {len(audit['videos'])} calls, "
                f"{cells} clickable cells (API says {expected_cells})"
            )
            if cells != expected_cells:
                failures.append(
                    f"audit grid: {cells} cells on screen, {expected_cells} from the API"
                )

            # Click the single strongest cell whose call is actually on disk, so
            # the test drives the same thing a reader would try first.
            best = None
            for item in audit["items"]:
                for video in audit["videos"]:
                    moment = item["moments"].get(video["video_id"])
                    if not moment:
                        continue
                    if not (CALL_AUDIO / video["filename"]).exists():
                        continue
                    if best is None or moment["score"] > best[2]["score"]:
                        best = (item, video, moment)

            if best is None:
                print(f"  SKIPPED seek: no call audio on disk under {CALL_AUDIO}")
            else:
                item, video, moment = best
                call_file = CALL_AUDIO / video["filename"]
                print(
                    f"  strongest cell: {item['label']!r} in {video['filename']} "
                    f"at {moment['start']:.2f}s, score {moment['score']:.2f}"
                )

                # Before the file is loaded the cell cannot play anything, and the
                # UI is supposed to say which file to choose rather than do nothing.
                row = page.locator("tr").filter(has_text=item["label"])
                column = audit["videos"].index(video)
                cell = row.locator("[data-testid=audit-cell]").nth(column)
                cell.click()
                page.wait_for_timeout(400)
                # Matched on the note's own video id, not on its text. The note
                # names the call by its friendly title, which lib/titles.ts
                # decides, and a stale note from the seek loop above would make a
                # text match pass without proving anything.
                prompted = page.locator(
                    "[data-testid=playback-note]"
                    f"[data-video-id='{video['video_id']}']"
                ).count()
                print(f"  prompt names this call before it is loaded: {bool(prompted)}")
                if not prompted:
                    failures.append(
                        "audit: clicking a cell for an unloaded call said nothing"
                    )

                # Load the call through the picker in the library header, the way
                # a user would, then click the same cell again.
                with page.expect_file_chooser() as chooser_info:
                    page.get_by_role("button", name="Add video").click()
                chooser_info.value.set_files(str(call_file))
                page.wait_for_selector("audio", timeout=30000)
                page.wait_for_function(
                    "() => { const a = document.querySelector('audio');"
                    " return a && a.readyState >= 1; }",
                    timeout=30000,
                )

                cell.click()
                page.wait_for_timeout(1200)
                actual = page.evaluate(
                    "() => { const a = document.querySelector('audio');"
                    " return a ? a.currentTime : null; }"
                )
                has_video_element = page.locator("video").count()
                delta = abs((actual or 0) - moment["start"])
                ok = actual is not None and delta <= SEEK_TOLERANCE
                print(
                    f"  audio element mounted: True, video element gone: "
                    f"{has_video_element == 0}"
                )
                print(
                    f"  seek: expected {moment['start']:.2f}s, actual {actual}s, "
                    f"delta {delta:.3f}s -> {'PASS' if ok else 'FAIL'}"
                )
                if not ok:
                    failures.append(
                        f"audit cell seek: wanted {moment['start']:.2f}s, got {actual}s"
                    )

                page.evaluate("() => window.scrollTo(0, 0)")
                page.wait_for_timeout(300)
                # full_page here, unlike the two layout shots below: the grid is
                # six rows deep and the point of the picture is the whole grid,
                # whereas those two are measuring what fits in a viewport.
                page.screenshot(path=str(SHOTS / "audit-1280x800.png"), full_page=True)

            # Back to the search view for the layout checks and the README
            # screenshots. The player is shared between views and is currently
            # showing the call, so a result has to be clicked to put the video
            # back on screen - switching tabs alone would leave an <audio>
            # element, and the layout check measures a <video>.
            page.locator("[data-testid=segment-search]").click()
            page.wait_for_timeout(300)
            if best is not None:
                page.locator("[data-testid=result]").first.click()
                page.wait_for_selector("video", timeout=30000)
                page.wait_for_function(
                    "() => { const v = document.querySelector('video');"
                    " return v && v.readyState >= 1; }",
                    timeout=30000,
                )

        # --- layout at both sizes ---
        # Back to the top first: the clicks above scrolled the page, and a
        # screenshot of a half-scrolled page is no use in the README.
        page.evaluate("() => window.scrollTo(0, 0)")
        page.wait_for_timeout(300)

        print("\nlayout, desktop 1280x800:")
        if not layout_report(page, "desktop"):
            failures.append("desktop layout: video cropped, overflowing or distorted")
        page.screenshot(path=str(SHOTS / "desktop-1280x800.png"), full_page=False)

        print("\nlayout, mobile 390x844:")
        page.set_viewport_size(MOBILE)
        page.evaluate("() => window.scrollTo(0, 0)")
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
