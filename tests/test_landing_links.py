"""The sign-in page's top links: the intro, the workflow, the user
guidelines and Help — all open without signing in."""


def test_the_sign_in_page_has_the_top_links(client):
    page = client.get("/").get_data(as_text=True)
    top = page[page.index('class="login-top"'):]
    top = top[:top.index("</nav>")]
    assert "Watch intro" in top and "data-intro-open" in top
    assert 'href="/workflow"' in top and "help/manual.pdf" in top and 'href="/help"' in top
    assert "User Guidelines" in top and "Workflow" in top and "Help" in top


def test_the_workflow_and_help_open_without_a_login(client):
    r = client.get("/workflow")
    assert r.status_code == 200 and "How a submission moves" in r.get_data(as_text=True)
    assert "Back to sign in" in r.get_data(as_text=True)
    assert client.get("/help").status_code == 200
    assert client.get("/static/help/manual.pdf").status_code == 200
