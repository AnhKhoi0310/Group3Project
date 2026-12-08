from app.services.qa import _build_user_prompt
from app.services.website_context import _TextExtractor, _public_https_url


def test_website_text_extractor_omits_scripts_and_navigation():
    parser = _TextExtractor()
    parser.feed(
        "<html><nav>menu</nav><main><h1>About us</h1>"
        "<p>Fresh local food.</p><script>ignore me</script></main></html>"
    )

    assert "About us" in " ".join(parser.parts)
    assert "Fresh local food." in " ".join(parser.parts)
    assert "menu" not in " ".join(parser.parts)
    assert "ignore me" not in " ".join(parser.parts)


def test_website_url_rejects_non_https_and_private_addresses():
    assert _public_https_url("http://example.com") is None
    assert _public_https_url("https://127.0.0.1") is None
    assert _public_https_url("https://localhost") is None


def test_website_url_accepts_public_https_host(monkeypatch):
    monkeypatch.setattr(
        "app.services.website_context.socket.getaddrinfo",
        lambda *args, **kwargs: [(None, None, None, None, ("93.184.216.34", 443))],
    )

    assert _public_https_url("https://example.com/about") == "https://example.com/about"


def test_qa_prompt_includes_website_context_only_when_supplied():
    review = type(
        "ReviewStub",
        (),
        {
            "id": 1,
            "rating": 5,
            "text": "Great service",
            "reviewer_name": "A reviewer",
            "review_date": "2026-01-01",
            "source_platform": "google_maps",
        },
    )()

    review_only = _build_user_prompt("What is good?", [review])
    with_website = _build_user_prompt(
        "What is good?", [review], "Our restaurant serves fresh pasta."
    )

    assert "Business website context" not in review_only
    assert "Our restaurant serves fresh pasta." in with_website
