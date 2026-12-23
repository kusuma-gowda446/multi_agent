"""Unit and integrity tests for PubMed grounding client and KB PubMed citations.

Owner: Deepa (Knowledge and numbers) & Kusuma (Control, screen and measurement).
"""

import json
from pathlib import Path

import httpx

from src.reasoning.kb import KB
from src.reasoning.pubmed import PubMedArticle, PubMedClient, parse_pubmed_xml

ROOT = Path(__file__).resolve().parents[2]

SAMPLE_EFETCH_XML = """<?xml version="1.0" encoding="UTF-8"?>
<PubmedArticleSet>
  <PubmedArticle>
    <MedlineCitation>
      <PMID>99990001</PMID>
      <Article>
        <Journal>
          <ISOAbbreviation>N Engl J Med</ISOAbbreviation>
          <JournalIssue>
            <PubDate><Year>2024</Year></PubDate>
          </JournalIssue>
        </Journal>
        <ArticleTitle>Chikungunya fever and acute arthralgia.</ArticleTitle>
        <Abstract>
          <AbstractText>Chikungunya virus causes acute fever and severe polyarthralgia. Rash occurs in approximately half of patients.</AbstractText>
        </Abstract>
        <AuthorList>
          <Author><LastName>Rao</LastName><Initials>A</Initials></Author>
          <Author><LastName>Nair</LastName><Initials>S</Initials></Author>
        </AuthorList>
      </Article>
    </MedlineCitation>
    <PubmedData>
      <ArticleIdList>
        <ArticleId IdType="doi">10.1000/test.2024</ArticleId>
      </ArticleIdList>
      <ReferenceList>
        <Reference>
          <ArticleIdList>
            <ArticleId IdType="doi">10.1000/wrong.ref.doi</ArticleId>
          </ArticleIdList>
        </Reference>
      </ReferenceList>
    </PubmedData>
  </PubmedArticle>
</PubmedArticleSet>
"""


def test_parse_pubmed_xml_extracts_article_doi_not_reference_doi():
    articles = parse_pubmed_xml(SAMPLE_EFETCH_XML)
    assert len(articles) == 1
    art = articles[0]
    assert art.pmid == "99990001"
    assert art.doi == "10.1000/test.2024"
    assert art.authors == "Rao A et al."
    assert art.journal == "N Engl J Med"
    assert art.year == "2024"
    assert art.url == "https://pubmed.ncbi.nlm.nih.gov/99990001/"
    assert "acute fever and severe polyarthralgia" in art.abstract


def test_pubmed_client_live_mock_transport_and_quote_verification(tmp_path):
    def handler(request: httpx.Request) -> httpx.Response:
        if "esearch.fcgi" in str(request.url):
            return httpx.Response(
                200,
                json={"esearchresult": {"idlist": ["99990001"]}},
            )
        if "efetch.fcgi" in str(request.url):
            return httpx.Response(200, text=SAMPLE_EFETCH_XML)
        return httpx.Response(404)

    http = httpx.Client(transport=httpx.MockTransport(handler))
    cache_file = tmp_path / "pubmed_cache.json"
    client = PubMedClient(cache_path=cache_file, online=True, http_client=http)

    results = client.search_for_claim("Chikungunya", "arthralgia")
    assert len(results) == 1
    art = results[0]
    assert art.pmid == "99990001"
    assert client.verify_quote(
        art, "Chikungunya virus causes acute fever and severe polyarthralgia."
    )
    assert not client.verify_quote(art, "Invented sentence not present in abstract.")

    sent = client.best_grounded_sentence(art, ["polyarthralgia"])
    assert sent is not None and client.verify_quote(art, sent)

    client.save_cache()
    assert (
        json.loads(cache_file.read_text(encoding="utf-8"))["articles"]["99990001"]["doi"]
        == "10.1000/test.2024"
    )


def test_pubmed_client_graceful_degradation_on_http_error():
    def failing_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("network disabled", request=request)

    http = httpx.Client(transport=httpx.MockTransport(failing_handler))
    client = PubMedClient(
        cache_path=ROOT / "corpus" / "pubmed_cache.json", online=True, http_client=http
    )

    # Cached article still works even when network fails
    cached = client.get_article("36796983")
    assert cached is not None
    assert cached.pmid == "36796983"

    # Uncached live lookup degrades gracefully to empty list / None without raising
    assert client.get_article("00000000") is None
    assert client.search("zzznotfounddisease123") == []


def test_all_kb_likelihood_ratios_are_truth_grounded_in_pubmed_cache():
    kb = KB.load(str(ROOT / "kb"))
    pm = PubMedClient(cache_path=ROOT / "corpus" / "pubmed_cache.json", online=False)

    entries = kb.likelihood_ratios()
    assert len(entries) > 0
    for entry in entries:
        src = entry.source
        assert src.pmid, f"{entry.id} must have a verified PubMed PMID"
        assert src.pubmed_url == f"https://pubmed.ncbi.nlm.nih.gov/{src.pmid}/"
        assert src.abstract_quote, f"{entry.id} must carry a verbatim abstract_quote"
        art: PubMedArticle | None = pm.get_article(src.pmid)
        assert art is not None, f"{entry.id} PMID {src.pmid} missing from corpus/pubmed_cache.json"
        assert pm.verify_quote(
            art, src.abstract_quote
        ), f"{entry.id} abstract_quote failed verbatim span_check against PMID {src.pmid}"


def test_pubmed_cooldown_on_timeout_and_corpus_token_matching():
    from src.reasoning.corpus import GuidelineCorpus

    calls = 0

    def timeout_handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        raise httpx.ConnectTimeout("timed out", request=request)

    http = httpx.Client(transport=httpx.MockTransport(timeout_handler))
    client = PubMedClient(
        cache_path=ROOT / "corpus" / "pubmed_cache.json", online=True, http_client=http
    )
    # First uncached lookup hits timeout and triggers cooldown
    assert client.search("zzznotfoundxyz123") == []
    assert calls == 1
    # Subsequent uncached lookups during cooldown skip network and degrade immediately
    assert client.search_for_claim("Dengue", "Fever")
    assert calls == 1

    corpus = GuidelineCorpus.load(str(ROOT / "corpus" / "fever_guidelines.yaml"))
    assert corpus.find_relevant_chunks("Dengue fever")
    assert corpus.find_relevant_chunks("Malaria (P. falciparum)")
