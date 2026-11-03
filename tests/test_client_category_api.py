import itertools

from app.utils.constants import HTTP_RESPONSE_MESSAGES

CLIENT_CATEGORY_URL = "/api/v1/categories/"
ADMIN_CATEGORY_URL = "/api/v1/admin/categories/"
ADMIN_PRODUCT_URL = "/api/v1/admin/products/"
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


async def _create_product(client, category_id, title, *, is_active=True):
    image_id = await _upload_image(client)
    payload = {
        "title": title,
        "ingredients": "Oud, Musk",
        "details": "A long lasting fragrance crafted for everyday wear.",
        "is_active": is_active,
        "category_id": category_id,
        "variants": [
            {
                "size": 3,
                "unit": "cm",
                "price": 100,
                "compare_price": 150,
                "stock": 5,
                "product_type": "aatr",
            }
        ],
        "images": [{"image_id": image_id, "is_primary": True}],
    }
    response = await client.post(ADMIN_PRODUCT_URL, json=payload)
    assert response.status_code == 201, response.text
    return response.json()["data"]


async def test_list_client_categories_empty(unauth_client):
    response = await unauth_client.get(CLIENT_CATEGORY_URL)

    assert response.status_code == 200
    body = response.json()
    assert body["success"] is True
    assert body["message"] == HTTP_RESPONSE_MESSAGES.SUCCESS.value
    assert body["data"] == []


async def test_client_category_product_count_is_zero_for_empty_category(
    client, unauth_client, fake_imagekit
):
    await _create_category(client, "Empty Attars")

    response = await unauth_client.get(CLIENT_CATEGORY_URL)

    assert response.status_code == 200
    categories = response.json()["data"]
    assert len(categories) == 1
    assert categories[0]["name"] == "Empty Attars"
    assert categories[0]["product_count"] == 0


async def test_client_category_counts_active_products(
    client, unauth_client, fake_imagekit
):
    attars = await _create_category(client, "Attars")
    perfumes = await _create_category(client, "Perfumes")
    await _create_product(client, attars["id"], "Attar One")
    await _create_product(client, attars["id"], "Attar Two")
    await _create_product(client, perfumes["id"], "Perfume One")

    response = await unauth_client.get(CLIENT_CATEGORY_URL)

    assert response.status_code == 200
    counts = {c["name"]: c["product_count"] for c in response.json()["data"]}
    assert counts == {"Attars": 2, "Perfumes": 1}


async def test_client_category_excludes_inactive_products_from_count(
    client, unauth_client, fake_imagekit
):
    category = await _create_category(client, "Attars")
    await _create_product(client, category["id"], "Active Attar")
    await _create_product(client, category["id"], "Inactive Attar", is_active=False)

    response = await unauth_client.get(CLIENT_CATEGORY_URL)

    assert response.status_code == 200
    assert response.json()["data"][0]["product_count"] == 1


async def test_client_category_counts_active_out_of_stock_products(
    client, unauth_client, fake_imagekit
):
    category = await _create_category(client, "Attars")
    image_id = await _upload_image(client)
    payload = {
        "title": "Sold Out Attar",
        "ingredients": "Oud",
        "details": "Currently out of stock but still listed.",
        "is_active": True,
        "category_id": category["id"],
        "variants": [
            {
                "size": 3,
                "unit": "cm",
                "price": 100,
                "compare_price": 150,
                "stock": 0,
                "product_type": "aatr",
            }
        ],
        "images": [{"image_id": image_id, "is_primary": True}],
    }
    created = await client.post(ADMIN_PRODUCT_URL, json=payload)
    assert created.status_code == 201, created.text

    response = await unauth_client.get(CLIENT_CATEGORY_URL)

    assert response.status_code == 200
    assert response.json()["data"][0]["product_count"] == 1


async def test_client_category_response_shape(
    client, unauth_client, fake_imagekit
):
    category = await _create_category(client, "Attars")

    response = await unauth_client.get(CLIENT_CATEGORY_URL)

    assert response.status_code == 200
    item = response.json()["data"][0]
    assert item["id"] == category["id"]
    assert item["name"] == "Attars"
    assert item["created_at"] is not None
    assert item["product_count"] == 0


async def test_client_categories_are_publicly_accessible(
    client, unauth_client, fake_imagekit
):
    await _create_category(client, "Public Attars")

    response = await unauth_client.get(CLIENT_CATEGORY_URL)

    assert response.status_code == 200
    assert response.request.headers.get("authorization") is None
    assert [c["name"] for c in response.json()["data"]] == ["Public Attars"]
