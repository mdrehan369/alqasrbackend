import itertools
from datetime import datetime, timedelta, timezone

from sqlalchemy import update

from app.db.models.product import Product
from app.utils.constants import RECOMMENDED_PRODUCTS_LIMIT

CLIENT_PRODUCT_URL = "/api/v1/products/"
ADMIN_PRODUCT_URL = "/api/v1/admin/products/"
ADMIN_CATEGORY_URL = "/api/v1/admin/categories/"
ADMIN_IMAGE_URL = "/api/v1/admin/images/"
PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32

_seq = itertools.count()


async def _create_category(client, name=None):
    name = name or f"Client Category {next(_seq)}"
    response = await client.post(ADMIN_CATEGORY_URL, json={"name": name})
    assert response.status_code == 201, response.text
    return response.json()["data"]


async def _upload_image(client):
    response = await client.post(
        ADMIN_IMAGE_URL, files=[("files", ("client.png", PNG_BYTES, "image/png"))]
    )
    assert response.status_code == 201, response.text
    return response.json()["data"][0]["id"]


def _variant(size, price, stock, product_type="aatr", compare_price=None):
    return {
        "size": size,
        "unit": "cm",
        "price": price,
        "compare_price": price + 50 if compare_price is None else compare_price,
        "stock": stock,
        "product_type": product_type,
    }


def _variants(prices, product_type="aatr", stock=5):
    return [
        _variant(3 + position, price, stock, product_type)
        for position, price in enumerate(prices)
    ]


async def _create_product(
    client,
    category_id,
    title,
    *,
    product_type="aatr",
    variants=None,
    is_active=True,
):
    image_id = await _upload_image(client)
    payload = {
        "title": title,
        "ingredients": "Oud, Musk",
        "details": "A long lasting fragrance crafted for everyday wear.",
        "is_active": is_active,
        "category_id": category_id,
        "variants": variants or [_variant(3, 100, 5, product_type)],
        "images": [{"image_id": image_id, "is_primary": True}],
    }
    response = await client.post(ADMIN_PRODUCT_URL, json=payload)
    assert response.status_code == 201, response.text
    return response.json()["data"]


async def _set_created_at(db_session, product_id, created_at):
    await db_session.execute(
        update(Product).where(Product.id == product_id).values(created_at=created_at)
    )
    await db_session.commit()


async def test_list_client_products_empty(unauth_client):
    response = await unauth_client.get(CLIENT_PRODUCT_URL)

    assert response.status_code == 200
    body = response.json()
    assert body["success"] is True
    assert body["data"]["items"] == []
    assert body["data"]["pagination"] == {
        "page": 1,
        "limit": 10,
        "total": 0,
        "total_pages": 0,
        "has_next": False,
        "has_prev": False,
    }


async def test_list_client_products_excludes_inactive(
    client, unauth_client, fake_imagekit
):
    category = await _create_category(client)
    await _create_product(client, category["id"], "Active Attar")
    await _create_product(
        client, category["id"], "Inactive Attar", is_active=False
    )

    response = await unauth_client.get(CLIENT_PRODUCT_URL)

    assert response.status_code == 200
    titles = [item["title"] for item in response.json()["data"]["items"]]
    assert titles == ["Active Attar"]


async def test_list_client_products_excludes_out_of_stock(
    client, unauth_client, fake_imagekit
):
    category = await _create_category(client)
    await _create_product(
        client, category["id"], "Sold Out Attar", variants=[_variant(3, 100, 0)]
    )
    await _create_product(
        client, category["id"], "In Stock Attar", variants=[_variant(3, 100, 5)]
    )

    response = await unauth_client.get(CLIENT_PRODUCT_URL)

    assert response.status_code == 200
    titles = [item["title"] for item in response.json()["data"]["items"]]
    assert titles == ["In Stock Attar"]


async def test_list_client_products_aggregates_in_stock_variants(
    client, unauth_client, fake_imagekit
):
    category = await _create_category(client)
    variants = [
        _variant(3, 100, 5, compare_price=150),
        _variant(6, 200, 0, compare_price=250),
        _variant(9, 300, 2, compare_price=350),
    ]
    await _create_product(
        client, category["id"], "Mixed Stock Attar", variants=variants
    )

    response = await unauth_client.get(CLIENT_PRODUCT_URL)

    assert response.status_code == 200
    item = response.json()["data"]["items"][0]
    assert item["min_price"] == 100
    assert item["max_price"] == 300
    assert item["compare_price"] == 350
    assert item["total_stock"] == 7
    assert item["variant_count"] == 2


async def test_list_client_products_response_shape(
    client, unauth_client, fake_imagekit
):
    category = await _create_category(client, "Attars")
    product = await _create_product(client, category["id"], "Shape Attar")

    response = await unauth_client.get(CLIENT_PRODUCT_URL)

    assert response.status_code == 200
    item = response.json()["data"]["items"][0]
    assert item["id"] == product["id"]
    assert item["title"] == "Shape Attar"
    assert item["slug"] == product["slug"]
    assert item["category"] == "Attars"
    assert item["ingredients"] == "Oud, Musk"
    assert len(item["short_detail"]) <= 20
    assert "A long lasting fragrance crafted for everyday wear.".startswith(
        item["short_detail"]
    )
    assert item["image_id"] == product["images"][0]["image"]["id"]
    assert item["image_url"].startswith("https://")
    assert item["created_at"] is not None


async def test_list_client_products_supports_fractional_prices(
    client, unauth_client, fake_imagekit
):
    category = await _create_category(client)
    await _create_product(
        client,
        category["id"],
        "Fractional Perfume",
        product_type="perfume",
        variants=_variants([1696.5, 2900.0], product_type="perfume"),
    )

    response = await unauth_client.get(CLIENT_PRODUCT_URL)

    assert response.status_code == 200
    item = response.json()["data"]["items"][0]
    assert item["min_price"] == 1696.5
    assert item["max_price"] == 2900.0


async def test_list_client_products_pagination(client, unauth_client, fake_imagekit):
    category = await _create_category(client)
    for title in ("Alpha", "Beta", "Gamma"):
        await _create_product(client, category["id"], f"{title} Attar")

    first = await unauth_client.get(
        CLIENT_PRODUCT_URL, params={"page": 1, "limit": 2}
    )
    assert first.status_code == 200
    pagination = first.json()["data"]["pagination"]
    assert pagination == {
        "page": 1,
        "limit": 2,
        "total": 3,
        "total_pages": 2,
        "has_next": True,
        "has_prev": False,
    }

    second = await unauth_client.get(
        CLIENT_PRODUCT_URL, params={"page": 2, "limit": 2}
    )
    assert second.status_code == 200
    second_pagination = second.json()["data"]["pagination"]
    assert second_pagination["has_next"] is False
    assert second_pagination["has_prev"] is True
    assert len(second.json()["data"]["items"]) == 1


async def test_list_client_products_rejects_invalid_pagination(
    unauth_client,
):
    for params in ({"page": 0}, {"limit": 0}, {"limit": 101}):
        response = await unauth_client.get(CLIENT_PRODUCT_URL, params=params)
        assert response.status_code == 422


async def test_list_client_products_search_is_case_insensitive_substring(
    client, unauth_client, fake_imagekit
):
    category = await _create_category(client)
    for title in ("Alpha Attar", "Alpine Attar", "Beta Attar"):
        await _create_product(client, category["id"], title)

    response = await unauth_client.get(CLIENT_PRODUCT_URL, params={"search": "AL"})

    assert response.status_code == 200
    titles = {item["title"] for item in response.json()["data"]["items"]}
    assert titles == {"Alpha Attar", "Alpine Attar"}


async def test_list_client_products_filters_by_category(
    client, unauth_client, fake_imagekit
):
    attars = await _create_category(client, "Attars")
    perfumes = await _create_category(client, "Perfumes")
    await _create_product(client, attars["id"], "Attar One")
    await _create_product(
        client,
        perfumes["id"],
        "Perfume One",
        product_type="perfume",
        variants=_variants([100], product_type="perfume"),
    )

    single = await unauth_client.get(
        CLIENT_PRODUCT_URL, params={"category_ids": [attars["id"]]}
    )
    assert single.status_code == 200
    assert [i["title"] for i in single.json()["data"]["items"]] == ["Attar One"]

    both = await unauth_client.get(
        CLIENT_PRODUCT_URL,
        params={"category_ids": [attars["id"], perfumes["id"]]},
    )
    assert both.status_code == 200
    assert {i["title"] for i in both.json()["data"]["items"]} == {
        "Attar One",
        "Perfume One",
    }


async def test_list_client_products_filters_by_product_type(
    client, unauth_client, fake_imagekit
):
    category = await _create_category(client)
    await _create_product(client, category["id"], "Attar One")
    await _create_product(
        client,
        category["id"],
        "Perfume One",
        product_type="perfume",
        variants=_variants([100], product_type="perfume"),
    )

    attars = await unauth_client.get(
        CLIENT_PRODUCT_URL, params={"product_types": "aatr"}
    )
    assert attars.status_code == 200
    assert [i["title"] for i in attars.json()["data"]["items"]] == ["Attar One"]

    perfumes = await unauth_client.get(
        CLIENT_PRODUCT_URL, params={"product_types": "perfume"}
    )
    assert perfumes.status_code == 200
    assert [i["title"] for i in perfumes.json()["data"]["items"]] == [
        "Perfume One"
    ]

    default = await unauth_client.get(CLIENT_PRODUCT_URL)
    assert default.status_code == 200
    assert {i["title"] for i in default.json()["data"]["items"]} == {
        "Attar One",
        "Perfume One",
    }


async def test_list_client_products_sorts_by_created_at(
    client, unauth_client, db_session, fake_imagekit
):
    category = await _create_category(client)
    oldest = await _create_product(client, category["id"], "Oldest Attar")
    middle = await _create_product(client, category["id"], "Middle Attar")
    newest = await _create_product(client, category["id"], "Newest Attar")

    now = datetime.now(timezone.utc)
    await _set_created_at(db_session, oldest["id"], now - timedelta(days=2))
    await _set_created_at(db_session, middle["id"], now - timedelta(days=1))
    await _set_created_at(db_session, newest["id"], now)

    asc = await unauth_client.get(
        CLIENT_PRODUCT_URL, params={"sort_order": "asc"}
    )
    assert asc.status_code == 200
    assert [i["title"] for i in asc.json()["data"]["items"]] == [
        "Oldest Attar",
        "Middle Attar",
        "Newest Attar",
    ]

    desc = await unauth_client.get(
        CLIENT_PRODUCT_URL, params={"sort_order": "desc"}
    )
    assert desc.status_code == 200
    assert [i["title"] for i in desc.json()["data"]["items"]] == [
        "Newest Attar",
        "Middle Attar",
        "Oldest Attar",
    ]


async def test_list_client_products_sorts_by_min_price(
    client, unauth_client, fake_imagekit
):
    category = await _create_category(client)
    await _create_product(
        client, category["id"], "Pricey Attar", variants=_variants([300])
    )
    await _create_product(
        client, category["id"], "Cheap Attar", variants=_variants([100])
    )
    await _create_product(
        client, category["id"], "Mid Attar", variants=_variants([200])
    )

    asc = await unauth_client.get(
        CLIENT_PRODUCT_URL, params={"sort_by": "min_price", "sort_order": "asc"}
    )
    assert asc.status_code == 200
    assert [i["title"] for i in asc.json()["data"]["items"]] == [
        "Cheap Attar",
        "Mid Attar",
        "Pricey Attar",
    ]

    desc = await unauth_client.get(
        CLIENT_PRODUCT_URL, params={"sort_by": "min_price", "sort_order": "desc"}
    )
    assert desc.status_code == 200
    assert [i["title"] for i in desc.json()["data"]["items"]] == [
        "Pricey Attar",
        "Mid Attar",
        "Cheap Attar",
    ]


async def test_list_client_products_sorts_by_max_price(
    client, unauth_client, fake_imagekit
):
    category = await _create_category(client)
    await _create_product(
        client, category["id"], "Max 300 Attar", variants=_variants([100, 300])
    )
    await _create_product(
        client, category["id"], "Max 200 Attar", variants=_variants([150, 200])
    )
    await _create_product(
        client, category["id"], "Max 400 Attar", variants=_variants([120, 400])
    )

    asc = await unauth_client.get(
        CLIENT_PRODUCT_URL, params={"sort_by": "max_price", "sort_order": "asc"}
    )
    assert asc.status_code == 200
    assert [i["title"] for i in asc.json()["data"]["items"]] == [
        "Max 200 Attar",
        "Max 300 Attar",
        "Max 400 Attar",
    ]

    desc = await unauth_client.get(
        CLIENT_PRODUCT_URL, params={"sort_by": "max_price", "sort_order": "desc"}
    )
    assert desc.status_code == 200
    assert [i["title"] for i in desc.json()["data"]["items"]] == [
        "Max 400 Attar",
        "Max 300 Attar",
        "Max 200 Attar",
    ]


async def test_list_client_products_rejects_invalid_sort_params(unauth_client):
    for params in ({"sort_by": "price"}, {"sort_order": "up"}):
        response = await unauth_client.get(CLIENT_PRODUCT_URL, params=params)
        assert response.status_code == 422


async def test_list_client_products_is_publicly_accessible(
    client, unauth_client, fake_imagekit
):
    category = await _create_category(client)
    await _create_product(client, category["id"], "Public Attar")

    response = await unauth_client.get(CLIENT_PRODUCT_URL)

    assert response.status_code == 200
    assert response.request.headers.get("authorization") is None
    assert [i["title"] for i in response.json()["data"]["items"]] == [
        "Public Attar"
    ]


async def test_get_client_product_by_id_returns_full_payload(
    client, unauth_client, fake_imagekit
):
    category = await _create_category(client)
    product = await _create_product(
        client,
        category["id"],
        "Detail Attar",
        variants=[_variant(3, 100, 5), _variant(6, 200, 5)],
    )

    response = await unauth_client.get(f"{CLIENT_PRODUCT_URL}{product['id']}")

    assert response.status_code == 200
    data = response.json()["data"]
    assert data["id"] == product["id"]
    assert data["title"] == "Detail Attar"
    assert data["slug"] == product["slug"]
    assert data["category"]["id"] == category["id"]
    assert len(data["variants"]) == 2
    assert len(data["images"]) == 1
    assert data["images"][0]["is_primary"] is True


async def test_get_client_product_by_id_inactive_returns_404(
    client, unauth_client, fake_imagekit
):
    category = await _create_category(client)
    product = await _create_product(
        client, category["id"], "Inactive Attar", is_active=False
    )

    response = await unauth_client.get(f"{CLIENT_PRODUCT_URL}{product['id']}")

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "RESOURCE NOT FOUND"


async def test_get_client_product_by_id_missing_returns_404(unauth_client):
    response = await unauth_client.get(f"{CLIENT_PRODUCT_URL}999")

    assert response.status_code == 404


async def test_get_client_product_by_slug_returns_product(
    client, unauth_client, fake_imagekit
):
    category = await _create_category(client)
    product = await _create_product(client, category["id"], "Slug Attar")

    response = await unauth_client.get(
        f"{CLIENT_PRODUCT_URL}slug/{product['slug']}"
    )

    assert response.status_code == 200
    assert response.json()["data"]["id"] == product["id"]


async def test_get_client_product_by_slug_inactive_returns_404(
    client, unauth_client, fake_imagekit
):
    category = await _create_category(client)
    product = await _create_product(
        client, category["id"], "Inactive Slug Attar", is_active=False
    )

    response = await unauth_client.get(
        f"{CLIENT_PRODUCT_URL}slug/{product['slug']}"
    )

    assert response.status_code == 404


async def test_get_client_product_by_slug_missing_returns_404(unauth_client):
    response = await unauth_client.get(
        f"{CLIENT_PRODUCT_URL}slug/doesnotexist12345"
    )

    assert response.status_code == 404


async def test_get_client_product_by_slug_rejects_short_slug(unauth_client):
    response = await unauth_client.get(f"{CLIENT_PRODUCT_URL}slug/short")

    assert response.status_code == 422


async def test_client_recommendations_filter_and_exclude_self(
    client, unauth_client, fake_imagekit
):
    category = await _create_category(client, "Attars")
    other_category = await _create_category(client, "Perfumes")
    source = await _create_product(
        client, category["id"], "Source Attar", variants=[_variant(3, 100, 5)]
    )
    await _create_product(
        client, category["id"], "Match Attar", variants=[_variant(6, 120, 5)]
    )
    await _create_product(
        client, category["id"], "Expensive Attar", variants=[_variant(6, 200, 5)]
    )
    await _create_product(
        client,
        other_category["id"],
        "Other Category Attar",
        variants=[_variant(6, 100, 5)],
    )
    await _create_product(
        client,
        category["id"],
        "Perfume In Category",
        product_type="perfume",
        variants=[_variant(6, 100, 5, product_type="perfume")],
    )
    await _create_product(
        client,
        category["id"],
        "Inactive Attar",
        variants=[_variant(6, 100, 5)],
        is_active=False,
    )
    await _create_product(
        client,
        category["id"],
        "Sold Out Attar",
        variants=[_variant(6, 100, 0)],
    )

    response = await unauth_client.get(
        f"{CLIENT_PRODUCT_URL}{source['id']}/variants/"
        f"{source['variants'][0]['id']}/recommendations"
    )

    assert response.status_code == 200
    assert [item["title"] for item in response.json()["data"]] == ["Match Attar"]


async def test_client_recommendations_are_limited(
    client, unauth_client, fake_imagekit
):
    category = await _create_category(client)
    source = await _create_product(
        client, category["id"], "Source Attar", variants=[_variant(3, 100, 5)]
    )
    for index in range(RECOMMENDED_PRODUCTS_LIMIT + 1):
        await _create_product(
            client,
            category["id"],
            f"Candidate {index}",
            variants=[_variant(6, 100, 5)],
        )

    response = await unauth_client.get(
        f"{CLIENT_PRODUCT_URL}{source['id']}/variants/"
        f"{source['variants'][0]['id']}/recommendations"
    )

    assert response.status_code == 200
    assert len(response.json()["data"]) == RECOMMENDED_PRODUCTS_LIMIT


async def test_client_recommendations_empty_when_no_match(
    client, unauth_client, fake_imagekit
):
    category = await _create_category(client)
    source = await _create_product(
        client, category["id"], "Lonely Attar", variants=[_variant(3, 100, 5)]
    )

    response = await unauth_client.get(
        f"{CLIENT_PRODUCT_URL}{source['id']}/variants/"
        f"{source['variants'][0]['id']}/recommendations"
    )

    assert response.status_code == 200
    assert response.json()["data"] == []


async def test_client_recommendations_missing_product_returns_404(unauth_client):
    response = await unauth_client.get(
        f"{CLIENT_PRODUCT_URL}999/variants/1/recommendations"
    )

    assert response.status_code == 404
    assert response.json()["error"]["message"] == "Product not found"


async def test_client_recommendations_missing_variant_returns_404(
    client, unauth_client, fake_imagekit
):
    category = await _create_category(client)
    product = await _create_product(client, category["id"], "Source Attar")

    response = await unauth_client.get(
        f"{CLIENT_PRODUCT_URL}{product['id']}/variants/999/recommendations"
    )

    assert response.status_code == 404
    assert response.json()["error"]["message"] == "Product variant not found"


async def test_client_recommendations_foreign_variant_returns_404(
    client, unauth_client, fake_imagekit
):
    category = await _create_category(client)
    product_a = await _create_product(client, category["id"], "Product A")
    product_b = await _create_product(client, category["id"], "Product B")

    response = await unauth_client.get(
        f"{CLIENT_PRODUCT_URL}{product_a['id']}/variants/"
        f"{product_b['variants'][0]['id']}/recommendations"
    )

    assert response.status_code == 404
    assert response.json()["error"]["message"] == "Product variant not found"
