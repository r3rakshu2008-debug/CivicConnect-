from math import radians, sin, cos, asin, sqrt
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity


class DuplicateDetector:
    def __init__(self, store, threshold=0.55):
        self.store = store
        self.threshold = threshold

    def find(self, text, category, location):
        existing = self.store.list_complaints()
        if not existing:
            return []
        candidates = [text] + [
            f"{row['title']} {row['description']}" for row in existing
        ]
        vectorizer = TfidfVectorizer(stop_words="english")
        matrix = vectorizer.fit_transform(candidates)
        scores = cosine_similarity(matrix[0:1], matrix[1:]).flatten()
        matches = []
        for row, score in zip(existing, scores):
            category_match = row["category"] == category
            distance = self._distance(location, row)
            combined = float(score) + (0.12 if category_match else 0)
            if combined >= self.threshold and distance <= 5000:
                matches.append({
                    "complaint_id": row["complaint_id"],
                    "title": row["title"],
                    "location": row["city"],
                    "status": row["status"],
                    "similarity": round(combined, 3),
                })
        matches.sort(key=lambda item: item["similarity"], reverse=True)
        return matches[:5]

    def _distance(self, left, right):
        lat1 = left.get("public_latitude")
        lon1 = left.get("public_longitude")
        lat2 = right.get("public_latitude")
        lon2 = right.get("public_longitude")
        if None in (lat1, lon1, lat2, lon2):
            if str(left.get("city", "")).lower() == str(right.get("city", "")).lower():
                return 0
            return 1000
        lat1, lon1, lat2, lon2 = map(radians, (float(lat1), float(lon1), float(lat2), float(lon2)))
        dlat = lat2 - lat1
        dlon = lon2 - lon1
        a = sin(dlat / 2) ** 2 + cos(lat1) * cos(lat2) * sin(dlon / 2) ** 2
        return 6371000 * 2 * asin(sqrt(a))
