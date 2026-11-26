"""A tiny product catalogue so the search page has something real to show."""

PRODUCTS = [
    {"id": i, "name": n, "price": p, "emoji": e}
    for i, (n, p, e) in enumerate(
        [
            ("Trail running shoes", 89, "👟"), ("Waterproof jacket", 129, "🧥"),
            ("Insulated bottle", 25, "🧴"), ("Headlamp", 35, "🔦"),
            ("Hiking backpack 30L", 99, "🎒"), ("Merino socks", 18, "🧦"),
            ("Camping stove", 59, "🔥"), ("Sleeping bag", 149, "🛌"),
            ("Trekking poles", 65, "🥢"), ("Sunglasses", 45, "🕶️"),
            ("Rain cover", 22, "☔"), ("Camp mug", 12, "☕"),
        ]
    )
]


def search(query: str) -> list[dict]:
    q = query.strip().lower()
    hits = [p for p in PRODUCTS if q in p["name"].lower()] if q else []
    return hits or PRODUCTS[:6]
