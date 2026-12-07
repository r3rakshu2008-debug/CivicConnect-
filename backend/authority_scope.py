import re


def normalize_location(value):
    return " ".join(str(value or "").casefold().split())


def parse_jurisdiction_cities(value):
    return [
        city for city in (
            normalize_location(item)
            for item in re.split(r"[;,\n]", str(value or ""))
        )
        if city
    ]


def complaint_in_authority_jurisdiction(complaint, application):
    country = normalize_location(application.get("country"))
    complaint_country = normalize_location(complaint.get("country"))
    city = normalize_location(complaint.get("city"))
    cities = application.get("jurisdiction_cities") or parse_jurisdiction_cities(
        application.get("geographic_jurisdiction")
    )
    normalized_cities = {normalize_location(value) for value in cities}
    return bool(country and complaint_country == country and city and city in normalized_cities)
