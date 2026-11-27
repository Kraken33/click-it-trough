import json
import logging
import os
import re
from typing import Any, Dict, List, Optional, Tuple
import requests

logger = logging.getLogger(__name__)


class NicheExpander:
    """
    Mines historical OCR text from high-engagement video interactions
    and leverages OpenAI or formatted LLM prompts to discover new
    TikTok search seeds and OCR target keywords.
    """

    def __init__(
        self,
        api_key: Optional[str] = None,
        model: str = "gpt-4o-mini",
        base_url: str = "https://api.openai.com/v1",
    ):
        self.api_key = api_key or os.environ.get("OPENAI_API_KEY", "")
        self.model = model
        self.base_url = base_url.rstrip("/")

    @staticmethod
    def normalize_term(term: str) -> str:
        """Normalizes keyword or hashtag for comparison."""
        return re.sub(r"[^a-z0-9]", "", term.lower().strip())

    def format_interactions_for_context(
        self,
        interactions: List[Dict[str, Any]],
        max_items: int = 100,
    ) -> List[Dict[str, Any]]:
        """
        Cleans and summarizes raw video interaction records into compact,
        high-signal entries for the LLM prompt.
        """
        curated = []
        seen_captions = set()

        for item in interactions:
            caption = (item.get("caption") or "").strip()
            # Clean up excessive whitespace/newlines
            clean_caption = re.sub(r"\s+", " ", caption).strip()
            if not clean_caption or len(clean_caption) < 4:
                continue

            # Deduplicate near-identical captions
            norm_caption = clean_caption.lower()
            if norm_caption in seen_captions:
                continue
            seen_captions.add(norm_caption)

            signals = []
            if item.get("action_liked"):
                signals.append("LIKED")
            if item.get("action_favorited"):
                signals.append("FAVORITED")
            if item.get("action_followed"):
                signals.append("FOLLOWED_CREATOR")
            if item.get("is_niche"):
                signals.append("MATCHED_EXISTING_NICHE")

            dwell = round(float(item.get("dwell_time_seconds") or 0.0), 1)
            curated.append({
                "caption": clean_caption[:350],
                "signals": signals if signals else ["WATCHED"],
                "dwell_seconds": dwell,
                "matched_keywords": item.get("matched_keywords") or [],
            })

            if len(curated) >= max_items:
                break

        return curated

    def build_llm_prompt(
        self,
        interactions: List[Dict[str, Any]],
        current_seeds: List[str],
        current_keywords: List[str],
        platform: str = "tiktok",
    ) -> str:
        """
        Builds a comprehensive LLM prompt containing the account's existing
        targeting profile, high-signal OCR video captions, and strict instructions
        for outputting new candidate search seeds and target keywords.
        """
        from ..platforms.registry import get_platform_profile

        profile = get_platform_profile(platform)
        platform_label = "Instagram Reels" if profile.platform_id == "instagram" else profile.display_name
        search_surface = (
            "Instagram Explore / Reels search bar"
            if profile.platform_id == "instagram"
            else "YouTube Shorts search bar"
            if profile.platform_id == "youtube"
            else "Threads search bar"
            if profile.platform_id == "threads"
            else "TikTok search bar"
        )
        feed_name = profile.feed_label

        curated = self.format_interactions_for_context(interactions)

        current_seeds_str = ", ".join(current_seeds) if current_seeds else "None"
        current_kws_str = ", ".join(current_keywords) if current_keywords else "None"

        prompt_lines = [
            f"# {platform_label} Niche Expansion & Tag Generation Brief",
            "",
            "## Current Account Profile & Targeting",
            f"- **Active Target Keywords (OCR detection)**: {current_kws_str}",
            f"- **Active Search Seeds (Recommendation warmup)**: {current_seeds_str}",
            "",
            "## Historical High-Engagement OCR Video Captions",
            "Below is a curated sample of text captured via on-screen OCR from videos where this account had positive engagement (likes, high dwell time, or creator follows):",
            "",
        ]

        if not curated:
            prompt_lines.append("*(No interaction captions available yet. Suggest general sub-niche tags based on current profile.)*")
        else:
            for idx, item in enumerate(curated, start=1):
                sigs = " | ".join(item["signals"])
                matched = f" (Matched: {', '.join(item['matched_keywords'])})" if item["matched_keywords"] else ""
                prompt_lines.append(f"{idx}. [{sigs} | {item['dwell_seconds']}s]{matched}")
                prompt_lines.append(f"   \"{item['caption']}\"")
                prompt_lines.append("")

        prompt_lines.extend([
            "## Task Instructions",
            "1. Analyze the themes, product names, creator slang, hashtags, and sub-genres present in the captions above.",
            f"2. Identify high-value keywords and related sub-niches that will help expand and refine this account's {platform_label} {feed_name} algorithm vectors.",
            "3. Generate new candidate tags in TWO distinct categories:",
            f"   - **search_seeds**: Broader queries or trending hashtags to enter in the {search_surface} to discover new niche clusters (e.g. 'escootertuning', 'vescbuild', 'pevracing').",
            "   - **target_keywords**: Atomic keywords, brands, parts, or hashtags to match against video captions via OCR (e.g. 'minimotors', 'segway', 'bafang', 'hall-sensor').",
            "4. DO NOT suggest terms already in the active list.",
            "5. Return ONLY a valid JSON object matching the schema below.",
            "",
            "## Required JSON Schema",
            "```json",
            "{",
            '  "search_seeds": [',
            f'    {{"term": "example_seed", "reason": "Why this search primes {feed_name} effectively"}}',
            "  ],",
            '  "target_keywords": [',
            '    {"keyword": "example_kw", "reason": "Why this OCR tag identifies relevant content"}',
            "  ]",
            "}",
            "```",
        ])

        return "\n".join(prompt_lines)

    def deduplicate_suggestions(
        self,
        suggestions: Dict[str, Any],
        current_seeds: List[str],
        current_keywords: List[str],
    ) -> Dict[str, Any]:
        """
        Removes any suggestions that already exist in the account's active configuration.
        """
        existing_seed_norms = {self.normalize_term(s) for s in current_seeds}
        existing_kw_norms = {self.normalize_term(k) for k in current_keywords}

        deduped_seeds = []
        seen_seeds = set()
        for item in suggestions.get("search_seeds", []):
            term = item.get("term", "").strip()
            norm = self.normalize_term(term)
            if not norm or norm in existing_seed_norms or norm in seen_seeds:
                continue
            seen_seeds.add(norm)
            deduped_seeds.append(item)

        deduped_kws = []
        seen_kws = set()
        for item in suggestions.get("target_keywords", []):
            kw = item.get("keyword", "").strip()
            norm = self.normalize_term(kw)
            if not norm or norm in existing_kw_norms or norm in seen_kws:
                continue
            seen_kws.add(norm)
            deduped_kws.append(item)

        return {
            "search_seeds": deduped_seeds,
            "target_keywords": deduped_kws,
        }

    def generate_with_openai(
        self,
        interactions: List[Dict[str, Any]],
        current_seeds: List[str],
        current_keywords: List[str],
        api_key: Optional[str] = None,
        model: Optional[str] = None,
        platform: str = "tiktok",
    ) -> Dict[str, Any]:
        """
        Calls the OpenAI Chat Completions API with the curated dataset prompt
        and returns parsed, deduplicated tag suggestions.
        """
        from ..platforms.registry import get_platform_profile

        key = api_key or self.api_key
        if not key:
            raise ValueError(
                "OpenAI API key is missing. Please set OPENAI_API_KEY environment variable or provide it in the request."
            )

        profile = get_platform_profile(platform)
        chosen_model = model or self.model
        prompt = self.build_llm_prompt(interactions, current_seeds, current_keywords, platform=profile.platform_id)

        payload = {
            "model": chosen_model,
            "messages": [
                {
                    "role": "system",
                    "content": f"You are an expert {profile.display_name} algorithm strategist specializing in algorithmic warming and niche content targeting.",
                },
                {"role": "user", "content": prompt},
            ],
            "response_format": {"type": "json_object"},
            "temperature": 0.7,
        }

        headers = {
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
        }

        endpoint = f"{self.base_url}/chat/completions"
        response = requests.post(endpoint, json=payload, headers=headers, timeout=45.0)

        if response.status_code != 200:
            err_msg = response.text
            try:
                err_json = response.json()
                err_msg = err_json.get("error", {}).get("message", err_msg)
            except Exception:
                pass
            raise RuntimeError(f"OpenAI API error ({response.status_code}): {err_msg}")

        data = response.json()
        raw_content = data["choices"][0]["message"]["content"]
        parsed = json.loads(raw_content)

        return self.deduplicate_suggestions(parsed, current_seeds, current_keywords)
