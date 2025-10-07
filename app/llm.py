import base64
import google.generativeai as genai
from .config import settings

PROMPT = (
    "You will receive a single textbook page as an image.\n"
    "Create exactly 10 multiple-choice questions based ONLY on the visible text on that page.\n\n"
    "Rules:\n"
    "- Each question has 4 options labeled A, B, C, D.\n"
    "- Exactly ONE option is correct.\n"
    "- Provide a short explanation for the correct answer.\n"
    "- Difficulty distribution: 4 easy, 3 medium, 3 hard.\n"
    "- LANGUAGE: All generated content (question prompts, option texts, explanations) must be in Bangla (Bengali script). Do not transliterate; write in native Bangla.\n"
    "- Keep option labels exactly A, B, C, D (Latin letters). Keep \"difficulty\" values exactly one of 'easy', 'medium', 'hard' (English) as per schema.\n"
    "- Output JSON strictly following the schema below.\n"
    "- Return ONLY JSON. No markdown.\n\n"
    "JSON schema:\n"
    "{\n  \"pageId\": \"<string supplied by caller>\",\n  \"questions\": [\n    { \"numberOnPage\": 1, \"prompt\": \"string\", \"difficulty\": \"easy|medium|hard\",\n"
    "      \"options\": [\n        {\"label\":\"A\",\"text\":\"string\",\"isCorrect\":false},\n        {\"label\":\"B\",\"text\":\"string\",\"isCorrect\":false},\n        {\"label\":\"C\",\"text\":\"string\",\"isCorrect\":false},\n        {\"label\":\"D\",\"text\":\"string\",\"isCorrect\":true}\n      ],\n      \"explanation\": \"string\"\n    }\n    // ... 2..10\n  ]\n}\n"
)

def call_gemini(page_id: str, image_bytes: bytes) -> dict:
    if not settings.gemini_api_key:
        raise RuntimeError("GEMINI_API_KEY not configured")
    genai.configure(api_key=settings.gemini_api_key)
    model = genai.GenerativeModel(settings.gemini_model)

    img_b64 = base64.b64encode(image_bytes).decode()
    # Gemini multimodal: pass inline image
    content = [
        {"role": "user", "parts": [
            {"text": PROMPT.replace("<string supplied by caller>", page_id)},
            {"inline_data": {"mime_type": "image/png", "data": img_b64}},
        ]}
    ]
    resp = model.generate_content(content)
    # Extract plain text which should be JSON
    text = resp.text if hasattr(resp, 'text') else (resp.candidates[0].content.parts[0].text)
    import orjson
    try:
        return orjson.loads(text)
    except Exception:
        # Try to strip markdown code fences if present
        cleaned = text.strip()
        if cleaned.startswith("```"):
            cleaned = cleaned.lstrip("`")  # remove leading backticks
            # If it starts with a language tag like json\n
            if cleaned.lower().startswith("json"):
                cleaned = cleaned[4:]
            # Remove trailing backticks if any
            if cleaned.endswith("```"):
                cleaned = cleaned[:-3]
        cleaned = cleaned.strip()
        return orjson.loads(cleaned)
