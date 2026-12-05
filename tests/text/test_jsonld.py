from trawl.text import jsonld

PAGE = """
<html><head>
<script type="application/ld+json">{"@context": "https://schema.org", "@type": "Organization", "name": "Acme"}</script>
<script type="application/ld+json">
{"@context": "https://schema.org", "@graph": [
  {"@type": "WebPage", "name": "Careers"},
  {"@type": ["JobPosting"], "title": "Site Engineer", "identifier": {"@type": "PropertyValue", "value": "SE-7"},
   "hiringOrganization": {"@type": "Organization", "name": "Acme Infra", "sameAs": "https://acme.example"},
   "jobLocation": [{"@type": "Place", "address": {"addressLocality": "Pune", "addressRegion": "MH", "addressCountry": "IN"}},
                   {"@type": "Place", "address": "Mumbai"}],
   "baseSalary": {"@type": "MonetaryAmount", "currency": "INR",
                  "value": {"@type": "QuantitativeValue", "minValue": 50000, "maxValue": 70000, "unitText": "MONTH"}},
  },
]}
</script>
<script type="application/ld+json">not json at all</script>
</head></html>
"""


def test_finds_postings_in_graphs_and_tolerates_trailing_commas():
    (posting,) = jsonld.job_postings(PAGE)
    assert posting["title"] == "Site Engineer"
    assert jsonld.identifier(posting) == "SE-7"
    assert jsonld.locations(posting) == ("Pune, MH", "Mumbai")
    assert jsonld.country(posting) == "IN"
    salary = jsonld.salary(posting)
    assert (salary.min, salary.max, salary.currency, salary.period) == (
        50000,
        70000,
        "INR",
        "month",
    )


def test_salary_variants():
    assert (
        jsonld.salary({"baseSalary": {"currency": "USD", "value": 120000, "unitText": "YEAR"}}).max
        == 120000
    )
    assert jsonld.salary({"baseSalary": "₹6-9 Lacs P.A."}).min == 600000
    assert jsonld.salary({}).empty


def test_no_postings():
    assert jsonld.job_postings("<html><body>Hi</body></html>") == []
