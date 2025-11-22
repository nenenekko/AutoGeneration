import os
import time
import json
import sqlite3
from datetime import datetime
from pathlib import Path

from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload
from google.oauth2.credentials import Credentials

from openai import OpenAI
from dotenv import load_dotenv

load_dotenv()


# ==========
# 設定
# ==========

DB_PATH = "video_logs.db"
VIDEO_OUTPUT_DIR = Path("generated_videos")
VIDEO_OUTPUT_DIR.mkdir(exist_ok=True)

OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
OPENAI_MODEL_STRATEGY = "gpt-4.1"
OPENAI_MODEL_SCRIPT = "gpt-4.1-mini"

YOUTUBE_CHANNEL_ID = os.getenv("YOUTUBE_CHANNEL_ID")
YOUTUBE_CREDENTIALS_FILE = "youtube_token.json"


# ==========
# ユーティリティ
# ==========

def get_db_connection():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS videos (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            youtube_video_id TEXT UNIQUE,
            title TEXT,
            description TEXT,
            tags TEXT,
            prompt TEXT,
            script TEXT,
            created_at TEXT,
            views INTEGER DEFAULT 0,
            impressions INTEGER DEFAULT 0,
            click_through_rate REAL DEFAULT 0.0
        )
        """
    )
    conn.commit()
    conn.close()


def load_youtube_credentials():
    creds = Credentials.from_authorized_user_file(
        YOUTUBE_CREDENTIALS_FILE,
        scopes=[
            "https://www.googleapis.com/auth/youtube.upload",
            "https://www.googleapis.com/auth/yt-analytics.readonly",
        ],
    )
    return creds


def get_youtube_clients():
    creds = load_youtube_credentials()
    youtube = build("youtube", "v3", credentials=creds)
    yt_analytics = build("youtubeAnalytics", "v2", credentials=creds)
    return youtube, yt_analytics


def get_openai_client():
    return OpenAI(api_key=OPENAI_API_KEY)


# ==========
# ① 方針・台本生成
# ==========

def summarize_past_stats_for_prompt(conn) -> str:
    cur = conn.cursor()
    cur.execute(
        "SELECT title, views, impressions, click_through_rate "
        "FROM videos ORDER BY created_at DESC LIMIT 20"
    )
    rows = cur.fetchall()

    if not rows:
        return "まだ投稿がありません。ゼロからスタートです。"

    lines = []
    for r in rows:
        lines.append(
            f"- タイトル: {r['title']} / 再生回数: {r['views']} / "
            f"インプレッション: {r['impressions']} / CTR: {r['click_through_rate']}"
        )
    return "\n".join(lines)


def build_strategy_prompt(past_stats_summary: str) -> str:
    return f"""
あなたはYouTubeショート専門のAIプロデューサーです。

前提:
- 10秒程度のショート動画
- テーマは「AI×SNS副業」や「自動化」「おもしろAI活用事例」などを想定
- チャンネルの目的は「視聴維持率の高いショートを量産し、登録者を増やすこと」

これまでの動画の実績サマリー:
{past_stats_summary}

タスク:
1. 今後10本分くらいの方向性を考えて、どんな切り口の動画が伸びそうかを箇条書きで3〜5個に整理してください。
2. 今日投稿する「次の1本」の動画コンセプトを、1つだけ明確に決めてください。
3. その1本の動画の
   - タイトル案
   - YouTubeショート用の説明文（ハッシュタグ含む）
   - 想定ターゲット
   - 口頭でしゃべる台本（約10秒、セリフ形式）

をJSONで出力してください。

JSONのフォーマットは次のとおり:
{{
  "concepts": [
    "〜〜〜",
    "〜〜〜"
  ],
  "video": {{
    "title": "〜〜〜",
    "description": "〜〜〜",
    "target_audience": "〜〜〜",
    "script": "セリフ1\\nセリフ2\\n..."
  }}
}}
    """.strip()


def generate_strategy_and_script():
    client = get_openai_client()
    conn = get_db_connection()
    past_stats_summary = summarize_past_stats_for_prompt(conn)
    conn.close()

    prompt = build_strategy_prompt(past_stats_summary)

    resp = client.chat.completions.create(
        model=OPENAI_MODEL_STRATEGY,
        messages=[
            {"role": "system", "content": "You are an expert YouTube short-form content strategist."},
            {"role": "user", "content": prompt},
        ],
        response_format={"type": "json_object"},
        temperature=0.8,
    )

    content = resp.choices[0].message.content
    data = json.loads(content)
    return data


# ==========
# Sora 2 用プロンプト変換
# ==========

def build_sora_prompt_from_script(script_text: str) -> str:
    return (
        "10秒の縦型YouTubeショート動画。"
        "テーマはAI×SNS副業。"
        "明るくポップな色合いで、スマホ画面・SNSアイコン・通知バッジなどのモーショングラフィックスが動き回る。"
        "テンポの良いカメラワークで、画面内に大きな日本語テロップが次々と表示される。"
        "テロップの内容のイメージは次のセリフ。\n"
        f"{script_text}\n"
        "シンプルで視認性の高いデザイン。ホワイトバック、アクセントカラーは水色と黄色。"
    )


# ==========
# ③ Sora 2 API で動画生成
# ==========

def generate_video_with_sora(script_text: str, seconds: int = 8, size: str = "1280x720") -> Path:
    client = get_openai_client()

    prompt = build_sora_prompt_from_script(script_text)

    video = client.videos.create(
        model="sora-2",
        prompt=prompt,
        seconds=str(seconds),
        size=size,
    )

    print("Sora 2: video generation started")
    print("  id:", video.id)
    print("  status:", video.status)

    progress = getattr(video, "progress", 0) or 0
    bar_length = 30

    while video.status in ("in_progress", "queued"):
        video = client.videos.retrieve(video.id)
        progress = getattr(video, "progress", 0) or 0

        filled_length = int((progress / 100) * bar_length)
        bar = "=" * filled_length + "-" * (bar_length - filled_length)
        status_text = "Queued" if video.status == "queued" else "Processing"

        print(f"\rSora 2: {status_text} [{bar}] {progress:.1f}%", end="", flush=True)

        time.sleep(5)

    print()

    if video.status == "failed":
        msg = getattr(getattr(video, "error", None), "message", "Video generation failed")
        raise RuntimeError(f"Sora 2 video generation failed: {msg}")

    print("Sora 2: video generation completed")

    content = client.videos.download_content(video.id, variant="video")

    output_path = VIDEO_OUTPUT_DIR / f"sora2_{int(time.time())}.mp4"
    content.write_to_file(str(output_path))

    print("Sora 2: video saved to", output_path)

    return output_path


# ==========
# ④ YouTube アップロード
# ==========

def upload_to_youtube(video_path: Path, title: str, description: str, tags=None, category_id="22", privacy_status="public"):
    youtube, _ = get_youtube_clients()

    body = {
        "snippet": {
            "title": title,
            "description": description,
            "tags": tags or [],
            "categoryId": category_id,
        },
        "status": {
            "privacyStatus": privacy_status,
            "selfDeclaredMadeForKids": False,
        },
    }

    media = MediaFileUpload(str(video_path), chunksize=-1, resumable=True)

    request = youtube.videos().insert(
        part="snippet,status",
        body=body,
        media_body=media,
    )

    response = None
    while response is None:
        _, response = request.next_chunk()

    youtube_video_id = response["id"]
    return youtube_video_id


# ==========
# ⑤ YouTube Analytics から数値更新
# ==========

def update_video_stats_from_youtube():
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("SELECT id, youtube_video_id, created_at FROM videos")
    rows = cur.fetchall()

    if not rows:
        conn.close()
        return

    youtube, yt_analytics = get_youtube_clients()

    for row in rows:
        video_id = row["youtube_video_id"]
        if not video_id:
            continue

        start_date = row["created_at"][:10]
        end_date = datetime.utcnow().strftime("%Y-%m-%d")

        report = yt_analytics.reports().query(
            ids="channel==MINE",
            startDate=start_date,
            endDate=end_date,
            metrics="views,impressions,viewsPerImpression",
            dimensions="video",
            filters=f"video=={video_id}",
        ).execute()

        rows_report = report.get("rows")
        if not rows_report:
            continue

        _, views, impressions, views_per_impression = rows_report[0]
        ctr = views_per_impression

        cur.execute(
            """
            UPDATE videos
            SET views = ?, impressions = ?, click_through_rate = ?
            WHERE youtube_video_id = ?
            """,
            (views, impressions, ctr, video_id),
        )

    conn.commit()
    conn.close()


# ==========
# 1サイクル実行
# ==========

def run_one_cycle():
    init_db()

    update_video_stats_from_youtube()

    strategy_data = generate_strategy_and_script()
    video_info = strategy_data["video"]

    title = video_info["title"]
    description = video_info["description"]
    script = video_info["script"]

    video_path = generate_video_with_sora(script)

    youtube_video_id = upload_to_youtube(
        video_path=video_path,
        title=title,
        description=description,
        tags=["AI", "副業", "SNS", "自動化"],
        category_id="24",
        privacy_status="public",
    )

    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute(
        """
        INSERT OR IGNORE INTO videos
        (youtube_video_id, title, description, tags, prompt, script, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            youtube_video_id,
            title,
            description,
            ",".join(["AI", "副業", "SNS", "自動化"]),
            json.dumps(strategy_data, ensure_ascii=False),
            script,
            datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ"),
        ),
    )
    conn.commit()
    conn.close()

    print("Uploaded video:", youtube_video_id)


if __name__ == "__main__":
    run_one_cycle()