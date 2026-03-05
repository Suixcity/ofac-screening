"""In-memory fuzzy matcher for OFAC entity names.

Builds an inverted index of preprocessed names → entity references and uses
rapidfuzz with multiple scorers for robust name matching.
"""

import re
import logging

from rapidfuzz import fuzz, process

from app.models import MatchDetail

logger = logging.getLogger(__name__)


class OFACMatcher:
    def __init__(self) -> None:
        self._names: list[str] = []
        self._name_to_entries: dict[str, list[dict]] = {}
        self._entities: dict[str, dict] = {}

    @property
    def entity_count(self) -> int:
        return len(self._entities)

    @property
    def name_count(self) -> int:
        return len(self._names)

    # ------------------------------------------------------------------
    # Index building
    # ------------------------------------------------------------------

    def load(self, entities: list[dict]) -> None:
        """Build the in-memory search index from a list of entity dicts."""
        self._name_to_entries = {}
        self._entities = {}
        unique_names: set[str] = set()

        for entity in entities:
            eid = str(entity["entity_id"])
            self._entities[eid] = entity

            for name in entity.get("names", []):
                norm = self._preprocess(name)
                if not norm:
                    continue
                unique_names.add(norm)
                self._name_to_entries.setdefault(norm, []).append(
                    {"entity_id": eid, "original_name": name}
                )

        self._names = list(unique_names)
        logger.info(
            "Index built: %d entities, %d unique names",
            self.entity_count,
            self.name_count,
        )

    # ------------------------------------------------------------------
    # Search
    # ------------------------------------------------------------------

    def search(
        self,
        name: str,
        threshold: float = 0.85,
        limit: int = 5,
    ) -> list[MatchDetail]:
        """Return the best-matching entities above *threshold*."""
        if not self._names:
            return []

        query = self._preprocess(name)
        if not query:
            return []

        cutoff = threshold * 100
        seen: dict[str, MatchDetail] = {}

        query_len = len(query)

        for scorer in (fuzz.WRatio, fuzz.token_sort_ratio, fuzz.token_set_ratio):
            hits = process.extract(
                query,
                self._names,
                scorer=scorer,
                limit=limit * 3,
                score_cutoff=cutoff,
            )
            for matched_norm, score, _idx in hits:
                norm_score = round(score / 100.0, 4)

                # Penalise when candidate length is very different from query.
                # Prevents short acronyms (e.g. "MIT") from inflating against
                # longer names (e.g. "John Smith") via substring matching.
                cand_len = len(matched_norm)
                len_ratio = min(query_len, cand_len) / max(query_len, cand_len)
                if len_ratio < 0.5:
                    norm_score = round(norm_score * len_ratio * 2, 4)

                if norm_score < threshold:
                    continue

                for entry in self._name_to_entries.get(matched_norm, []):
                    eid = entry["entity_id"]
                    if eid not in seen or seen[eid].score < norm_score:
                        ent = self._entities[eid]
                        seen[eid] = MatchDetail(
                            entity_id=eid,
                            matched_name=entry["original_name"],
                            primary_name=ent.get("primary_name", ""),
                            score=norm_score,
                            entity_type=ent.get("entity_type", "Unknown"),
                            programs=ent.get("programs", []),
                            lists=ent.get("lists", []),
                        )

        results = sorted(seen.values(), key=lambda m: m.score, reverse=True)
        return results[:limit]

    # ------------------------------------------------------------------
    # Preprocessing
    # ------------------------------------------------------------------

    @staticmethod
    def _preprocess(name: str) -> str:
        name = name.lower().strip()
        name = re.sub(r"[^\w\s\-]", "", name)
        return re.sub(r"\s+", " ", name).strip()
