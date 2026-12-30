def replay(url, html):
    """Run inline scripts in a fresh context with network requests disabled."""
    from playwright.sync_api import sync_playwright

    with sync_playwright() as api:
        with api.chromium.launch() as browser:
            context = browser.new_context(
                service_workers="block", accept_downloads=False
            )
            context.set_offline(True)
            context.route_web_socket("**/*", lambda ws: ws.close())
            context.route("**/*", lambda route: route.abort())
            tab = context.new_page()
            tab.set_default_timeout(5000)
            errors = []
            tab.on("pageerror", lambda _: errors.append(True))
            tab.route(
                url,
                lambda route: route.fulfill(
                    status=200, content_type="text/html; charset=utf-8", body=html
                ),
                times=1,
            )
            tab.goto(url, wait_until="domcontentloaded")
            tab.wait_for_timeout(250)
            if errors:
                raise ValueError("script execution failed")
            tab.evaluate("""() => {
          for(const option of document.querySelectorAll('option')) option.toggleAttribute('selected',option.selected)
          for (const node of document.body.querySelectorAll('*:not(script):not(meta):not(link)')) {
            const style=getComputedStyle(node)
            if(style.display==='none'||style.visibility==='hidden'||style.opacity==='0') node.hidden=true
          }
        }""")
            if tab.url.split("#")[0].rstrip("/") != url.rstrip("/"):
                raise ValueError("navigation changed")
            return tab.content()
