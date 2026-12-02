"""Render the TikTok donation journey as high-resolution UX mock-ups.

Renders every page a participant sees in the TikTok Data Portability flow from
the real Django templates, with realistic example values, screenshots each
page with headless Chrome at 2x device scale, and assembles the screenshots
into one PDF: one screen per page with a short explanation. The TikTok
authorization screen is TikTok's own page: pass an unmodified screenshot of it
with ``--tiktok-auth-image``, or it appears as a marked placeholder.

Usage (from the repository root, in the project environment):

    python applications/tiktok/render_mocks.py --host portability.example.org

Output goes to ``applications/tiktok/build/`` (not committed): the HTML,
the PNG screenshots and ``tiktok_mockups.pdf``.
"""
import argparse
import html
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
import uuid
from datetime import datetime, timedelta
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OUT = Path(__file__).resolve().parent / "build"
DEFAULT_CHROME = "google-chrome"

#: CSS width of the browser window; the site's content column is 800px.
VIEWPORT_WIDTH = 1000
#: Device scale factor of the screenshots (2 gives 2000px wide images).
SCALE = 2
#: Height cap for long pages (legal texts, the 50-row data preview), which are
#: shown from the top only so that they stay legible on an A4 page.
LONG_PAGE_HEIGHT = 1400

#: Example account and data values. Realistic in form, clearly not a real user.
ACCOUNT_NAME = "testdata.user"
WATCH_HISTORY_ROWS = 1284
VIDEO_TITLES = [
    "Test data video",
    "Morning run along the seaside",
    "Three-ingredient pancakes",
    "Study with me: 25 minute focus session",
    "Autumn colours in Nuuksio",
    "How to fold a fitted sheet",
    "Cat discovers the snow for the first time",
    "Street food tour, part 2",
    "Beginner guitar chords in 60 seconds",
    "Desk setup tour 2026",
    "Sauna etiquette explained",
    "Quick pasta for busy weeknights",
    "Learning to skate at 30",
    "Library hidden study spots",
    "Sunset timelapse from the ferry",
]
CREATORS = [
    "cookingwithmia", "nordic.trails", "studytok.daily", "petsofhelsinki",
    "guitar.basics", "citybites", "deskgoals", "lifehacks.fi",
]


def setup_django(host):
    """Configure Django for template rendering only (no database access)."""
    sys.path.insert(0, str(REPO_ROOT))
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "portability_server.settings")
    os.environ.setdefault("SECRET_KEY", "mock-rendering-only")
    os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")
    os.environ["ALLOWED_HOSTS"] = host
    import django
    django.setup()


def watch_history(rng):
    """Example watch history rows, newest first.

    Columns follow the fields TikTok documents for Watch History (Date,
    Video landing page link, Post title).
    """
    rows = []
    moment = datetime(2026, 11, 18, 21, 40, 12)
    for _ in range(WATCH_HISTORY_ROWS):
        video_id = rng.randrange(7_300_000_000_000_000_000, 7_499_999_999_999_999_999)
        rows.append({
            "date": moment.strftime("%Y-%m-%d %H:%M:%S"),
            "video_link": f"https://www.tiktok.com/@{rng.choice(CREATORS)}/video/{video_id}",
            "post_title": rng.choice(VIDEO_TITLES),
        })
        moment -= timedelta(seconds=rng.randrange(15, 5400))
    rows[3]["post_title"] = "Test data video"
    return rows


def build_pages(host):
    """Render each screen of the journey; returns a list of page dicts.

    Each dict has ``slug``, ``title``, ``explanation`` and either ``html``
    (rendered page) or ``placeholder`` (screen not served by this app).
    """
    from django.core.paginator import Paginator
    from django.template.loader import render_to_string
    from django.test import RequestFactory
    from django.urls import reverse
    from django.utils import timezone

    from donations.models import TikTokDonation

    rng = random.Random(20261120)
    donation_token = str(uuid.UUID(int=rng.getrandbits(128), version=4))
    participant_token = str(uuid.UUID(int=rng.getrandbits(128), version=4))
    created = timezone.make_aware(datetime(2026, 11, 18, 21, 52, 3))
    factory = RequestFactory()

    def request(path, participant=False):
        req = factory.get(path, secure=True, HTTP_HOST=host)
        req.session = {"donation_token": donation_token, "donation_pk": 1}
        if participant:
            req.session["participant_token"] = participant_token
        return req

    def donation(status, accepted):
        return TikTokDonation(
            pk=1, source_type="tiktok_portability", status=status,
            created_at=created,
            terms_accepted_at=created + timedelta(minutes=1) if accepted else None,
        )

    def page(template, path, context, participant=False):
        return render_to_string(
            f"donations/{template}.html", context, request(path, participant))

    participant_url = f"https://{host}" + reverse(
        "participant-entry", kwargs={"token": participant_token})
    rows = watch_history(rng)
    preview_page = Paginator(rows, 50).get_page(1)

    return [
        {
            "slug": "01_connection",
            "title": "1. TikTok connection page",
            "explanation": (
                "The participant opens the personal donation link sent by the "
                "research team. The page names the data source (TikTok) and the "
                "purpose (academic research). \"Authorize Data Access\" starts "
                "the connection; \"Revoke Donation\" is available from the start."
            ),
            "html": page("landing", "/donate/", {
                "donation": donation("pending", accepted=False),
            }),
        },
        {
            "slug": "02_connecting",
            "title": "2. Connecting to TikTok",
            "explanation": (
                "Before leaving for TikTok, the participant sees what agreeing "
                "means: the data is used for research only, stored encrypted, "
                "can be revoked at any time, and their identity is not shared. "
                "The Terms of Service and Privacy Policy are linked. \"Accept and "
                "Connect to TikTok\" proceeds to TikTok; \"Back\" returns without "
                "connecting."
            ),
            "html": page("terms_tiktok", "/donate/terms/", {
                "donation": donation("pending", accepted=False),
            }),
        },
        {
            "slug": "03_tiktok_authorization",
            "title": "3. Confirmation of connection (TikTok authorization)",
            "explanation": (
                "The participant is redirected to TikTok's own login and "
                "authorization page, which lists the requested data and is "
                "provided by TikTok. The participant logs in and approves, or "
                "cancels and returns to this service."
            ),
            "placeholder": (
                "TikTok login and authorization page<br>"
                "(provided by TikTok, shown here in its place in the journey)"
            ),
        },
        {
            "slug": "04_connected",
            "title": "4. Connected: data transfer in progress",
            "explanation": (
                "After approval TikTok returns the participant to this service. "
                "The page confirms the connected TikTok account (shown only to "
                "the participant, for verification) and that the data is being "
                "transferred and processed."
            ),
            "html": page("landing", "/donate/", {
                "donation": donation("processing", accepted=True),
                "donation_account_name": ACCOUNT_NAME,
            }),
        },
        {
            "slug": "05_processed",
            "title": "5. Final result: donation complete",
            "explanation": (
                "When processing finishes, \"View Your Data\" appears. The "
                "participant can also create a participant link that collects "
                "all of their donations in one place."
            ),
            "html": page("landing", "/donate/", {
                "donation": donation("processed", accepted=True),
                "donation_account_name": ACCOUNT_NAME,
                "participant_link_url": participant_url,
                "session_participant_token": participant_token,
            }, participant=True),
        },
        {
            "slug": "06_data_preview",
            "title": "6. Final result: the donated data",
            "explanation": (
                "The participant can review exactly what was received, page by "
                "page and filtered by date, before the research team uses it. "
                "Example rows from the Watch History of the Activity data; the "
                "top of the first page of 50 rows is shown."
            ),
            "html": page("data_preview", "/donate/data/", {
                "donation": donation("processed", accepted=True),
                "data_types": ["watch_history"],
                "selected_type": "watch_history",
                "start_date": "",
                "end_date": "",
                "rows": preview_page,
                "columns": list(rows[0].keys()),
                "total_count": len(rows),
                "page_obj": preview_page,
            }, participant=True),
            "max_height": LONG_PAGE_HEIGHT,
        },
        {
            "slug": "07_participant_home",
            "title": "7. All donations of a participant",
            "explanation": (
                "Opening the participant link shows every donation the "
                "participant has made, with its status and links to view it."
            ),
            "html": page("participant_home", "/participant/", {
                "participant": None,
                "raw_participant_token": participant_token,
                "donations": [donation("processed", accepted=True)],
            }, participant=True),
        },
        {
            "slug": "08_revoke_confirm",
            "title": "8. Deletion: confirmation step",
            "explanation": (
                "\"Revoke Donation\" (pages 1, 4 and 5) leads here. The participant "
                "confirms that the donated data is to be permanently deleted, or "
                "cancels."
            ),
            "html": page("revoke_confirm", "/donate/revoke/", {
                "donation": donation("processed", accepted=True),
            }, participant=True),
        },
        {
            "slug": "09_revoked",
            "title": "9. Deletion: completed",
            "explanation": (
                "The donated data is deleted from this service and the TikTok "
                "authorization is revoked through TikTok's API."
            ),
            "html": page("revoked", "/donate/revoke/", {
                "revoke_error": None,
                "source_type": "tiktok_portability",
            }),
        },
        {
            "slug": "10_terms_of_service",
            "title": "Linked: Terms of Service",
            "explanation": (
                "Linked from every page footer and from page 2. Shown from the "
                f"top; the full text is at https://{host}/terms/."
            ),
            "html": page("terms_of_service", "/terms/", {}),
            "max_height": LONG_PAGE_HEIGHT,
        },
        {
            "slug": "11_privacy_policy",
            "title": "Linked: Privacy Policy",
            "explanation": (
                "Linked from every page footer and from page 2. It explains what "
                "is collected, why, how long it is kept, and how participants "
                "delete their data. Shown from the top; the full text is at "
                f"https://{host}/privacy/."
            ),
            "html": page("privacy_notice", "/privacy/", {}),
            "max_height": LONG_PAGE_HEIGHT,
        },
    ]


def localize_static(page_html):
    """Point absolute /static/ URLs at the copy of static files next to the HTML."""
    return page_html.replace('"/static/', '"static/')


def chrome(chrome_bin, profile, *args):
    """Run headless Chrome with a throwaway profile; returns stdout."""
    result = subprocess.run(
        [chrome_bin, "--headless=new", "--disable-gpu", "--no-first-run",
         "--hide-scrollbars", f"--user-data-dir={profile}", *args],
        check=True, capture_output=True, text=True,
    )
    return result.stdout


def page_height(chrome_bin, profile, html_path):
    """Measure a page in a scratch copy with an added script.

    Returns (page height, window chrome height): the CSS height of the page,
    and how much taller the window is than its viewport.
    """
    measure = html_path.with_name(html_path.stem + ".measure.html")
    script = ("<script>document.title='H'+document.documentElement.scrollHeight"
              "+'U'+(window.outerHeight-window.innerHeight)</script>")
    measure.write_text(html_path.read_text().replace("</body>", script + "</body>"))
    dom = chrome(chrome_bin, profile, f"--window-size={VIEWPORT_WIDTH},800",
                 "--dump-dom", measure.as_uri())
    measure.unlink()
    match = re.search(r"<title>H(\d+)U(\d+)</title>", dom)
    if not match:
        raise RuntimeError(f"Could not measure {html_path.name}")
    return int(match.group(1)), int(match.group(2))


def screenshot(chrome_bin, profile, html_path, png_path, max_height=None):
    """Capture the full page (or its top ``max_height`` px) at SCALE."""
    height, window_chrome = page_height(chrome_bin, profile, html_path)
    if max_height:
        height = min(height, max_height)
    chrome(chrome_bin, profile, f"--window-size={VIEWPORT_WIDTH},{height + window_chrome}",
           f"--force-device-scale-factor={SCALE}", f"--screenshot={png_path}",
           html_path.as_uri())


def document_html(pages, host):
    """The PDF source: a cover page, then one screen per page."""
    sections = []
    for page in pages:
        if "png" in page:
            figure = f'<img src="{page["png"]}" alt="{html.escape(page["title"])}">'
        else:
            figure = f'<div class="placeholder">{page["placeholder"]}</div>'
        sections.append(
            f'<section><h2>{html.escape(page["title"])}</h2>'
            f'<p>{html.escape(page["explanation"])}</p>{figure}</section>'
        )
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>TikTok data donation: UX mock-ups</title>
<style>
@page {{ size: A4; margin: 14mm; }}
body {{ font-family: sans-serif; color: #222; margin: 0; }}
section {{ break-before: page; }}
h1 {{ font-size: 22pt; margin-top: 30mm; }}
h2 {{ font-size: 15pt; margin: 0 0 3mm; }}
p {{ font-size: 10.5pt; line-height: 1.4; margin: 0 0 5mm; }}
img {{ display: block; max-width: 100%; max-height: 225mm; margin: 0 auto;
       border: 1px solid #bbb; }}
.placeholder {{ height: 150mm; border: 2px dashed #888; display: flex;
               align-items: center; justify-content: center; text-align: center;
               font-size: 14pt; color: #555; line-height: 1.6; }}
li {{ font-size: 10.5pt; line-height: 1.5; }}
</style></head><body>
<h1>TikTok data donation: UX mock-ups</h1>
<p>End-to-end journey of a research participant donating TikTok data through
the Data Portability API at https://{html.escape(host)}/. Each page shows one
screen as served by the application, rendered from its templates with example
data. Screens 1&ndash;4 correspond to the required screens: TikTok connection
page, Connecting to TikTok, Confirmation of connection, and Final output;
screens 5&ndash;9 continue the journey through viewing and deleting the data.</p>
<ol>{''.join(f'<li>{html.escape(p["title"])}</li>' for p in pages)}</ol>
{''.join(sections)}
</body></html>"""


def main():
    """Render all pages, screenshot them and build the PDF."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--host", default="portability.example.org",
                        help="Public host name shown in links (default: %(default)s)")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT,
                        help="Output directory (default: %(default)s)")
    parser.add_argument("--chrome", default=DEFAULT_CHROME,
                        help="Chrome binary (default: %(default)s)")
    parser.add_argument("--tiktok-auth-image", type=Path,
                        help="Unmodified screenshot of TikTok's authorization "
                             "page for screen 3; a placeholder is shown without it")
    args = parser.parse_args()

    setup_django(args.host)
    pages = build_pages(args.host)

    out = args.out
    out.mkdir(parents=True, exist_ok=True)
    shutil.copytree(REPO_ROOT / "static", out / "static", dirs_exist_ok=True)
    with tempfile.TemporaryDirectory() as profile:
        for page in pages:
            if "placeholder" in page and args.tiktok_auth_image:
                target = out / f'{page["slug"]}{args.tiktok_auth_image.suffix}'
                shutil.copyfile(args.tiktok_auth_image, target)
                page["png"] = target.name
            if "html" not in page:
                continue
            html_path = out / f'{page["slug"]}.html'
            html_path.write_text(localize_static(page["html"]))
            png_path = out / f'{page["slug"]}.png'
            screenshot(args.chrome, profile, html_path, png_path, page.get("max_height"))
            page["png"] = png_path.name
            print(f"rendered {png_path.name}")

        doc = out / "tiktok_mockups.html"
        doc.write_text(document_html(pages, args.host))
        pdf = out / "tiktok_mockups.pdf"
        chrome(args.chrome, profile, "--no-pdf-header-footer",
               f"--print-to-pdf={pdf}", doc.as_uri())
    print(f"wrote {pdf}")


if __name__ == "__main__":
    main()
