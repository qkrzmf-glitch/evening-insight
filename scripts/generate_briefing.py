import datetime
import json
import os
from pathlib import Path
from typing import Any, Dict, List
import urllib.parse
import feedparser
from google import genai
from google.genai import types

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
DATA_PATH = DATA_DIR / "briefing_data.json"

RSS_FEEDS = {
    "finance": (
        "https://news.google.com/rss/search?q="
        + urllib.parse.quote("금리 OR 환율 OR 증시 OR 부동산 금융")
        + "&hl=ko&gl=KR&ceid=KR:ko"
    ),
    "politics": (
        "https://news.google.com/rss/search?q="
        + urllib.parse.quote("국회 OR 정부 정책 OR 법안 통과")
        + "&hl=ko&gl=KR&ceid=KR:ko"
    ),
    "society": (
        "https://news.google.com/rss/search?q="
        + urllib.parse.quote("사회 이슈 OR 고용 복지 OR 인구 교육")
        + "&hl=ko&gl=KR&ceid=KR:ko"
    ),
}


def fetch_headlines(limit_per_category: int = 6) -> Dict[str, List[Dict[str, str]]]:
  collected: Dict[str, List[Dict[str, str]]] = {}
  for category, url in RSS_FEEDS.items():
    feed = feedparser.parse(url)
    items = []
    for entry in feed.entries[:limit_per_category]:
      items.append({
          "title": entry.get("title", "").strip(),
          "link": entry.get("link", "").strip(),
          "published": entry.get("published", "").strip(),
      })
    collected[category] = items
  return collected


def load_existing_data() -> Dict[str, Any]:
  if DATA_PATH.exists():
    with open(DATA_PATH, "r", encoding="utf-8") as f:
      return json.load(f)
  return {"history": []}


def build_prompt(
    today_str: str,
    headlines: Dict[str, List[Dict[str, str]]],
    recent_history: List[Dict[str, Any]],
) -> str:
  return f"""
당신은 저녁 시간에 스마트폰으로 사회·정치·금융 이슈와 배경지식을 공부할 수 있도록 돕는 큐레이터입니다.
기준 날짜: {today_str}

[오늘 수집된 분야별 뉴스 헤드라인]
{json.dumps(headlines, ensure_ascii=False, indent=2)}

[최근 누적 브리핑 기록 (1주일/1개월 흐름 정리 참고용)]
{json.dumps(recent_history[-30:], ensure_ascii=False, indent=2)}

위 자료를 바탕으로 '1d'(1일), '1w'(1주일), '1m'(1개월) 탭별 브리핑 데이터를 생성하세요.
반드시 아래 JSON 스키마만 출력하고 마크다운 코드블록(```)이나 군더더기 설명은 넣지 마세요.

{{
  "updated_at": "{today_str} 19:00 KST",
  "periods": {{
    "1d": {{
      "label": "1일 브리핑",
      "cards": [
        {{
          "id": "1d-fin-1",
          "category": "finance",
          "categoryLabel": "금융",
          "badge": "오늘의 핵심",
          "title": "카드 제목",
          "summary": ["핵심 요약 1문장", "핵심 요약 2문장", "핵심 요약 3문장"],
          "insight": "오늘 저녁 기억할 한 줄 인사이트",
          "visual": {{
            "type": "metric_trend",
            "headline": "지표 요약 문구",
            "points": [
              {{"label": "D-4", "value": 100}},
              {{"label": "D-3", "value": 102}},
              {{"label": "D-2", "value": 99}},
              {{"label": "D-1", "value": 101}},
              {{"label": "오늘", "value": 103}}
            ],
            "unit": "pt"
          }},
          "deepDive": {{
            "cause": "사건이 발생한 배경과 원인",
            "process": "현재 진행 상황과 핵심 쟁점",
            "impact": "가계·기업·시장에 미치는 파급 효과",
            "resources": [
              {{"title": "참고 키워드 또는 기관명", "note": "공부할 포인트"}}
            ]
          }},
          "terms": [
            {{
              "term": "핵심 용어",
              "simple": "일상 비유로 푼 쉬운 설명",
              "detail": "실제 뉴스 맥락에서의 정확한 의미"
            }}
          ]
        }}
      ],
      "quiz": [
        {{
          "question": "오늘 이슈 기반 OX 또는 객관식 문제",
          "options": ["O (맞다)", "X (아니다)"],
          "answerIndex": 0,
          "explanation": "정답 해설"
        }}
      ]
    }},
    "1w": {{
      "label": "1주일 흐름",
      "cards": [],
      "quiz": []
    }},
    "1m": {{
      "label": "1개월 총정리",
      "cards": [],
      "quiz": []
    }}
  }}
}}

규칙:
1. '1d' 카드 3개(finance, politics, society 각 1개), '1w' 카드 3개, '1m' 카드 3개를 작성하세요.
2. '1w'와 '1m'의 visual.points는 최근 1주일·1개월 추세를 보여주는 4~6개 데이터 포인트로 구성하세요.
3. 각 기간별 quiz는 2문항씩 작성하세요.
4. 사실에 기반해 작성하되, 정확한 실시간 수치 확보가 어려운 지표는 과장하지 말고 보도된 맥락과 경향 중심으로 서술하세요.
"""


def generate_briefing() -> None:
  api_key = os.environ.get("GEMINI_API_KEY")
  if not api_key:
    raise RuntimeError("환경변수 GEMINI_API_KEY가 설정되지 않았습니다.")

  client = genai.Client(api_key=api_key)
  today_str = datetime.datetime.now(
      datetime.timezone(datetime.timedelta(hours=9))
  ).strftime("%Y-%m-%d")

  existing = load_existing_data()
  headlines = fetch_headlines(limit_per_category=6)
  prompt = build_prompt(today_str, headlines, existing.get("history", []))

  response = client.models.generate_content(
      model="gemini-3.8-flash",
      contents=prompt,
      config=types.GenerateContentConfig(
          response_mime_type="application/json",
          temperature=0.3,
      ),
  )

  parsed = json.loads(response.text)

  # 일간 히스토리 누적 (최대 45일치 보관하여 1주/1개월 맥락 유지)
  history = existing.get("history", [])
  history.append({
      "date": today_str,
      "1d_titles": [c.get("title") for c in parsed["periods"]["1d"]["cards"]],
      "1d_insights": [
          c.get("insight") for c in parsed["periods"]["1d"]["cards"]
      ],
  })
  parsed["history"] = history[-45:]

  DATA_DIR.mkdir(parents=True, exist_ok=True)
  with open(DATA_PATH, "w", encoding="utf-8") as f:
    json.dump(parsed, f, ensure_ascii=False, indent=2)

  print(f"[{today_str}] briefing_data.json 업데이트 완료")


if __name__ == "__main__":
  generate_briefing()
