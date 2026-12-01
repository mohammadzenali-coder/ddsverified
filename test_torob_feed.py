import datetime
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "tools"))

import generate_torob_feed as t

OUT = t.OUT_PATH


@pytest.fixture(autouse=True)
def isolated_feed(tmp_path, monkeypatch):
    """Exercise date preservation only against a private feed and registry."""
    monkeypatch.setattr(t, "OUT_DIR", str(tmp_path))
    monkeypatch.setattr(t, "OUT_PATH", str(tmp_path / "products.json"))
    monkeypatch.setattr(t, "ADDED_PATH", str(tmp_path / "added.json"))
    monkeypatch.setattr(sys.modules[__name__], "OUT", t.OUT_PATH)
    t.main()


def _load(name="products.json"):
    return json.load(open(os.path.join(t.OUT_DIR, name), encoding="utf-8"))


def test_generator_run_produces_file():
    t.main()
    assert os.path.exists(OUT)


def test_count_matches_source_and_uniques_unique():
    d = _load()
    src = t.load_data()["products"]
    # campaign bundles are excluded from the marketplace feed by design
    src = [p for p in src if not p.get("bundle")]
    assert len(d) == len(src) >= 50
    assert len(d) == 50  # indexed catalog size
    uniques = [p["page_unique"] for p in d]
    assert len(uniques) == len(set(uniques)), "duplicate page_unique in feed"


def test_required_fields_types_and_limits():
    d = _load()
    req = {"page_unique", "page_url", "title", "current_price", "availability",
           "category_name", "image_links", "spec", "date_added", "date_updated"}
    for p in d:
        missing = req - set(p)
        assert not missing, f"{p.get('page_unique')}: missing {missing}"
        assert isinstance(p["current_price"], int) and p["current_price"] > 0
        assert isinstance(p["availability"], bool)
        assert isinstance(p["spec"], dict) and p["spec"], "spec must be a non-empty dict"
        assert p["image_links"], "image_links required (first = main image)"
        for img in p["image_links"]:
            assert img.startswith("https://ddsverified.ir/images/") and len(img) <= 1000
        assert p["page_url"].startswith("https://ddsverified.ir/product/") and len(p["page_url"]) <= 1500
        assert len(p["title"]) <= 500 and len(p["page_unique"]) <= 200
        for f in ("date_added", "date_updated"):
            dt = datetime.datetime.fromisoformat(p[f])
            assert dt.tzinfo is not None, f"{f} must be timezone-aware ISO 8601"


def test_urls_point_to_existing_product_pages_and_no_orphans():
    d = _load()
    pdir = os.path.join(t.SITE_ROOT, "product")
    on_disk = {e for e in os.listdir(pdir) if os.path.isdir(os.path.join(pdir, e))}
    feed_slugs = set()
    for p in d:
        slug = p["page_url"].rsplit("/product/", 1)[1].strip("/")
        feed_slugs.add(slug)
        assert os.path.exists(os.path.join(pdir, slug, "index.html")), f"missing page for {slug}"
    assert on_disk == feed_slugs


def test_known_product_content():
    d = {p["page_unique"]: p for p in _load()}
    # ENDO-Z TI is represented as Torob's destination identity only in the
    # Torob feed; the source/site product remains unchanged.
    ez = d["endo-zti"]
    assert ez["current_price"] == next(p["price"] for p in t.load_data()["products"] if p["model"] == "ENDO-Z TI")
    assert ez["title"] == "فرز اندو اکسس- زد- Safe End - 151Z"
    assert ez["spec"]["مدل"] == "151Z"
    assert ez["spec"]["نوع"] == "Safe End"
    assert ez["spec"]["کاربرد"] == "Endo Access"
    assert ez["spec"]["قطر (میلی‌متر)"] == "1.6"
    assert ez["spec"]["طول (میلی‌متر)"] == "11"
    assert ez["subtitle"] == ""
    assert "بسته‌بندی" not in ez["spec"]
    assert ez["availability"] is True
    assert ez["image_links"] == ["https://ddsverified.ir/images/endo-z-ti.webp"]
    assert ez["short_desc"] == "مدل 151Z، Safe End، قطر 1.6 میلی‌متر، طول 11 میلی‌متر"
    expected_titles = {
        "sf-20c": "فرز فیشور الماسه | Fissure Burs",
        "sf-21c": "فرز الماسی فیشور متوسط آزدنت دور سبز",
        "so-21c": "فرز تیپر تورپدو Torpedo متوسط الماسی دور سبز کد 298",
        "tc-21ef": "فرز الماسه دندانپزشکی مدل توربین needle دور زرد",
        "tc-26ef": "فرز الماسه پرداخت (5 عددی) - Needle FG 858",
        "tf-56c": "فرز تیپر فلت اند الماسه | Taper Flat End Burs",
        "fo-21ef": "فرز الماسه دندانپزشکی مدل توربین فلیم flame دور زرد",
        "fo-34ef": "فرز تخم مرغی الماسی دور",
        "fo-41ef": "فرز الماسه دندانپزشکی مدل توربین فلیم flame دور زرد",
        "sf-41": "835 فرز فیشور کوتاه تراش توربین - 010",
        "tr-13c": "فرز تیپر روند اند الماسه | Taper Round End Burs",
    }
    assert {slug: d[slug]["title"] for slug in expected_titles} == expected_titles
    # TC-21EF: pack sale, yellow grit, size + ISO in spec
    y = d["tc-21ef"]
    src = next(p for p in t.load_data()["products"] if p["model"] == "TC-21EF")
    assert y["current_price"] == t.feed_price(src, t.load_data())
    assert y["spec"]["بسته‌بندی"] == "بسته ۵ عددی"
    assert y["spec"]["دور (گریت)"] == "زرد"
    assert y["spec"]["قطر"] == "014"  # matches site spec-table label (قطر)
    assert "806 314 165 504 014" in y["spec"]["کد ISO"]  # actual source ISO (grit 504)
    assert y["guarantee"] == t.DEFAULT_GUARANTEE
    assert y["product_group_id"] == "needle-burs"
    # trust attributes present on every product (owner-approved copy)
    for p in _load():
        assert p["spec"]["گواهی کیفی"] == "CE , TÜV Rheinland , ISO"
        assert p["spec"]["کشور ساخت"] == "چین"
        assert p["spec"]["توضیحات"] == t.CLINICAL_NOTE
        assert len(p["spec"]["توضیحات"]) <= 200  # fits spec value column
    # pointed_cylinder uses owner-confirmed chamfer naming
    assert "شمفر" in d["cp-12c"]["category_name"]


def test_feed_price_matches_packaging():
    # Feed price = item as sold: pack line (multiplier≠1) is per-bur × 5;
    # single-sale products (multiplier=1) keep their own price, never ×5.
    data = t.load_data()
    by_unique = {p["page_unique"]: p for p in _load()}
    for src in data["products"]:
        if src.get("bundle"):
            continue  # campaign bundle is not listed in the marketplace feed
        fp = by_unique[t.anchor_id(src["model"])]
        per_bur = int(src.get("price") or data["price_per_bur"])
        expected = per_bur if src.get("multiplier") == 1 else per_bur * data["burs_per_pack"]
        assert fp["current_price"] == expected, src["model"]
    # ENDO-Z TI (multiplier=1, price override) must never be multiplied
    assert by_unique[t.anchor_id("ENDO-Z TI")]["current_price"] == next(
        p["price"] for p in data["products"] if p["model"] == "ENDO-Z TI")
    # EX-11S (multiplier=1, black grit override) stays at its per-bur sticker
    assert by_unique[t.anchor_id("EX-11S")]["current_price"] == next(
        p["price"] for p in data["products"] if p["model"] == "EX-11S")


def test_dates_stable_across_runs():
    t.main()
    first = _load()
    t.main()
    second = _load()
    assert first == second, "regeneration must be idempotent (no date churn)"


def test_date_updated_bumps_only_for_changed_products(monkeypatch):
    t.main()
    before = {p["page_unique"]: p for p in _load()}
    data = json.loads(json.dumps(t.load_data()))
    # Give a listed product a price override (bundles are excluded from the feed).
    next(p for p in data["products"] if not p.get("bundle"))["price"] = 123456
    monkeypatch.setattr(t, "load_data", lambda: data)
    t.main()
    after = {p["page_unique"]: p for p in _load()}
    changed = {u for u in after if after[u] != before[u]}
    assert len(changed) == 1, f"exactly one product should bump, got {changed}"
    u = changed.pop()
    assert datetime.datetime.fromisoformat(after[u]["date_updated"]) > datetime.datetime.fromisoformat(before[u]["date_updated"])
    assert after[u]["date_added"] == before[u]["date_added"], "date_added must never change"
    # every other product kept its exact date_updated
    for other in before:
        if other != u:
            assert after[other]["date_updated"] == before[other]["date_updated"]


def test_date_added_ordering_matches_registry():
    t.main()
    added = json.load(open(t.ADDED_PATH, encoding="utf-8"))
    d = _load()
    assert {p["page_unique"]: p["date_added"] for p in d} == {t.anchor_id(m): v for m, v in added.items()}
    ts = [datetime.datetime.fromisoformat(p["date_added"]) for p in d]
    assert ts == sorted(ts), "date_added must be non-decreasing (deterministic date_added_desc)"


def test_discount_old_price_respects_packaging_and_identity():
    data = t.load_data().copy()
    data.update(price_per_bur=215650, old_price_per_bur=227000)
    default = next(p for p in data["products"] if not p.get("price") and not p.get("bundle"))
    override = next(p for p in data["products"] if p["model"] == "TC-21EF").copy()
    override.update(price=221350, old_price=233000)
    endo = next(p for p in data["products"] if p["model"] == "ENDO-Z TI").copy()
    endo.update(price=1500000, old_price=1580000)
    assert (t.build_product(default, data)["current_price"],
            t.build_product(default, data)["old_price"]) == (1078250, 1135000)
    assert (t.build_product(override, data)["current_price"],
            t.build_product(override, data)["old_price"]) == (1106750, 1165000)
    product = t.build_product(endo, data)
    assert (product["current_price"], product["old_price"]) == (1500000, 1580000)
    assert product["page_unique"] == "endo-zti" and product["spec"]["مدل"] == "151Z"
    assert product["title"] == "فرز اندو اکسس- زد- Safe End - 151Z"
    assert "old_price" not in t.build_product({**override, "price": 233000}, data)
    assert "old_price" not in t.build_product(default, {
        **data, "old_price_per_bur": None})


def test_previous_price_only_bumps_changed_product_timestamp_in_temp(tmp_path, monkeypatch):
    monkeypatch.setattr(t, "ADDED_PATH", str(tmp_path / "added.json"))
    monkeypatch.setattr(t, "OUT_DIR", str(tmp_path))
    monkeypatch.setattr(t, "OUT_PATH", str(tmp_path / "products.json"))
    data = t.load_data().copy()
    data.update(price_per_bur=215650, old_price_per_bur=227000)
    data["products"] = [p.copy() for p in data["products"] if not p.get("bundle")][:2]
    monkeypatch.setattr(t, "load_data", lambda: data)
    t.main()
    before = {p["page_unique"]: p for p in json.load(open(t.OUT_PATH, encoding="utf-8"))}
    t.main()
    assert before == {p["page_unique"]: p for p in json.load(open(t.OUT_PATH, encoding="utf-8"))}
    changed = data["products"][0]
    changed["old_price"] = changed["price"] + 100000
    t.main()
    after = {p["page_unique"]: p for p in json.load(open(t.OUT_PATH, encoding="utf-8"))}
    slug = t.anchor_id(changed["model"])
    assert set(after) == set(before)
    assert after[slug]["old_price"] == changed["old_price"] * (1 if changed.get("multiplier") == 1 else 5)
    assert after[slug]["current_price"] == before[slug]["current_price"]
    assert after[slug]["date_added"] == before[slug]["date_added"]
    assert datetime.datetime.fromisoformat(after[slug]["date_updated"]) > datetime.datetime.fromisoformat(before[slug]["date_updated"])
    for other in set(after) - {slug}:
        assert after[other] == before[other]


def test_registry_prunes_removed_models(tmp_path, monkeypatch):
    # run against throwaway copies so the real registry/feed are never touched
    monkeypatch.setattr(t, "ADDED_PATH", str(tmp_path / "added.json"))
    monkeypatch.setattr(t, "OUT_PATH", str(tmp_path / "products.json"))
    data = json.loads(json.dumps(t.load_data()))
    data["products"] = [p for p in data["products"] if not p.get("bundle")][:3]
    monkeypatch.setattr(t, "load_data", lambda: data)
    t.main()
    added = json.load(open(t.ADDED_PATH, encoding="utf-8"))
    assert set(added) == {p["model"] for p in data["products"]}
    feed = json.load(open(t.OUT_PATH, encoding="utf-8"))
    assert len(feed) == 3
