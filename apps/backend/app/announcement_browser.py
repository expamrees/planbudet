"""Read a reviewed announcement as a rendered page, without site-side actions."""
from dataclasses import dataclass
import re
from urllib.parse import unquote, urldefrag

from playwright.sync_api import Error as BrowserError, sync_playwright

from app.editorial_excerpt import announcement_title_key


@dataclass
class AnnouncementView:
    html: str
    visible_description: str = ""
    detail_links: tuple[str, ...] = ()
    related_present: bool = False


def view_announcement(url: str, html: str, title: str, *, load_resource=None) -> AnnouncementView:
    """Render the fetched document in isolation; the collector fetches discovered links."""
    expected = announcement_title_key(title)
    document_url = urldefrag(url)[0]
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(executable_path="/usr/bin/chromium", timeout=8000,
                                                 args=["--renderer-process-limit=1"])
            context = browser.new_context(viewport={"width": 1280, "height": 900}, service_workers="block")
            page = context.new_page()
            page.set_default_timeout(900)
            served = False

            def intercept(route):
                nonlocal served
                if not served and route.request.resource_type == "document" and unquote(route.request.url) == unquote(document_url):
                    served = True
                    route.fulfill(status=200, content_type="text/html; charset=utf-8", body=html, headers={
                        "Content-Security-Policy": (
                            "default-src 'none'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; "
                            "img-src data:; connect-src 'self'; form-action 'none'; frame-src 'none'"
                        ),
                    })
                elif (load_resource and route.request.method == "GET"
                      and route.request.resource_type in {"script", "stylesheet", "fetch", "xhr"}):
                    resource = load_resource(route.request.url)
                    if resource is None:
                        route.abort()
                    else:
                        body, content_type = resource
                        route.fulfill(status=200, body=body, content_type=content_type)
                else:
                    route.abort()

            page.route("**/*", intercept)
            page.goto(url, wait_until="domcontentloaded", timeout=8000)
            page.evaluate("""async () => {
                const height = document.scrollingElement?.scrollHeight ?? 0;
                for (let y = 0; y < height && y < 9600; y += 900) {
                    window.scrollTo(0, y);
                    await new Promise(resolve => requestAnimationFrame(resolve));
                }
                window.scrollTo(0, height);
            }""")
            page.wait_for_timeout(2000)

            def capture_html():
                page.locator("dialog, [role=dialog]").evaluate_all(r"""(nodes, expected) => {
                    const key = text => text.toLowerCase().replaceAll('ё', 'е')
                      .replace(/\s+\(?\d{1,2}\+\)?\s*$/, '').replace(/[^\p{L}\p{N}]+/gu, ' ').trim();
                    for (const node of nodes) {
                      if (!node.getClientRects().length || getComputedStyle(node).visibility !== 'visible') continue;
                      const headings = node.querySelectorAll('h1,h2,h3,h4,[role=heading]');
                      const labels = [node.getAttribute('aria-label') || '', ...[...headings].map(h => h.innerText)];
                      if (labels.some(label => key(label) === expected)) node.dataset.announcementVisible = '';
                    }
                }""", expected)
                return page.content()

            headings = page.get_by_role("heading", level=1).all()
            heading_matches = len(headings) == 1 and announcement_title_key(headings[0].inner_text()) == expected
            if heading_matches:
                label = re.compile(r"^(?:О спектакле|О выставке|Описание|Программа|Ход программы|Творческая группа|Действующие лица|В ролях|Подробнее)$", re.I)
                controls = page.locator("details:not([open]) > summary, [role=tab], main button[type=button]")
                opened = False
                for control in controls.filter(has_text=label).all()[:3]:
                    if control.is_visible():
                        try:
                            control.click(timeout=700)
                            opened = True
                        except BrowserError:
                            continue
                if opened:
                    page.wait_for_timeout(2000)
                section = page.get_by_role("heading", name=label).first
                if section.is_visible():
                    try:
                        section.scroll_into_view_if_needed(timeout=900)
                    except BrowserError:
                        pass
                visible = page.evaluate(r"""() => {
                    const heading = [...document.querySelectorAll('h1')].find(el => el.getClientRects().length);
                    const scope = heading?.closest('main,article,[role=main]');
                    if (!scope) return '';
                    return [...scope.querySelectorAll('p, [itemprop=description], [role=tabpanel], details[open]')]
                      .filter(el => el.getClientRects().length && !el.closest('nav, footer, form, aside') &&
                        !el.querySelector('p,[itemprop=description],[role=tabpanel],details[open]'))
                      .map(el => el.innerText.trim()).filter(Boolean).join('\n');
                }""")
                related = page.get_by_role("heading", name=re.compile(
                    r"^(?:Другие спектакли|Другие события|Похожие события|Рекомендуем|Афиша|Новости и пресса)$", re.I,
                )).count() > 0
                return AnnouncementView(capture_html(), visible, related_present=related)
            links = page.get_by_role("link").evaluate_all("""links => links
                .filter(el => el.getClientRects().length)
                .map(el => [el.innerText || el.getAttribute('aria-label') || '', el.href])""")
            # Exact labels avoid selecting a similarly named production or event.
            matching = tuple(dict.fromkeys(href for label, href in links if announcement_title_key(label) == expected))
            return AnnouncementView(capture_html(), detail_links=matching)
    except (BrowserError, OSError):
        return AnnouncementView(html)
