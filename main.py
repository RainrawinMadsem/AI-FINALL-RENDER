"""
SABAIJAI — ผู้ช่วยสุขภาพจิตอัจฉริยะ (MAX EDITION)
===============================================
- ใช้ OpenRouter API (รองรับโมเดลฟรีหลายตัว) + YouTube API
- ฐานความรู้ฝังใน: กรมสุขภาพจิต, WHO, ศิริราช, จุฬา, DSM-5-TR
- แบบประเมิน 6 แบบ + คำแนะนำเฉพาะตัว
- ระบบล็อกอิน/สมัครสมาชิก พร้อม session management
- หาโรงพยาบาลด้วย Geolocation
- รายงาน PDF แบบมืออาชีพ
"""

import os
import json
import logging
import secrets
import base64
import uuid
from datetime import datetime, timedelta
from typing import Dict, List, Any, Optional
import requests
from flask import Flask, request, jsonify, send_from_directory, render_template, session
from flask_cors import CORS
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename

# YouTube Search - ใช้ YouTube Data API v3
YOUTUBE_SEARCH_AVAILABLE = True

# === CONFIGURATION ===
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
STATIC_FOLDER = os.path.join(BASE_DIR, 'static')
TEMPLATE_FOLDER = os.path.join(BASE_DIR, 'templates')
USERS_DB_FILE = os.path.join(BASE_DIR, 'users.json')
USAGE_LOG_FILE = os.path.join(BASE_DIR, 'usage_logs.json')
IMAGES_FOLDER = os.path.join(os.path.dirname(BASE_DIR), 'attached_assets', 'chat_images')
os.makedirs(STATIC_FOLDER, exist_ok=True)
os.makedirs(IMAGES_FOLDER, exist_ok=True)

# === FLASK APP ===
app = Flask(__name__, static_folder=STATIC_FOLDER, template_folder=TEMPLATE_FOLDER)
app.secret_key = os.getenv("SECRET_KEY", secrets.token_hex(32))
app.config['SESSION_COOKIE_HTTPONLY'] = True
app.config['SESSION_COOKIE_SAMESITE'] = 'Lax'
app.config['PERMANENT_SESSION_LIFETIME'] = timedelta(days=7)
CORS(app, supports_credentials=True)

# === LOGGING ===
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(name)s: %(message)s',
    handlers=[
        logging.FileHandler(os.path.join(BASE_DIR, 'koojai.log')),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

# === API KEYS ===
OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY", "")
YOUTUBE_API_KEY = os.getenv("YOUTUBE_API_KEY", "your_youtube_api_key_here")

# 🌟 โมเดลพรีเมียม (ฟรีแต่จำกัดการใช้งาน - จะ fallback อัตโนมัติถ้าหมด)
PREMIUM_LIMITED_MODELS = [
    "openai/gpt-4o-mini",  # GPT-4o Mini - ฟรีแต่จำกัด
    "anthropic/claude-3.5-haiku",  # Claude 3.5 Haiku - ฟรีแต่จำกัด
    "anthropic/claude-3-haiku",  # Claude 3 Haiku - ฟรีแต่จำกัด
    "google/gemini-pro-1.5",  # Gemini Pro 1.5 - ฟรีแต่จำกัด
    "openai/gpt-3.5-turbo",  # GPT-3.5 Turbo - ฟรีแต่จำกัด
]

# โมเดลที่เร็วที่สุด - Ultra Fast (สำหรับการตอบสนองแบบทันที)
ULTRA_FAST_MODELS = [
    "mistralai/mistral-small-3.1:free",
    "moonshot/kimi-vl-a3b-thinking:free",
    "meta-llama/llama-4-scout:free",
    "nvidia/llama-3.1-8b:free",
    "openrouter/optimus-alpha:free",
    "meta-llama/llama-3.2-3b-instruct:free",
    "microsoft/phi-3-mini-128k-instruct:free",
    "qwen/qwen-2-7b-instruct:free",
]

# โมเดลที่เร็วแต่คุณภาพดี - Fast (สมดุลระหว่างความเร็วและคุณภาพ)
FAST_MODELS = [
    "meta-llama/llama-4-maverick:free",
    "deepseek/deepseek-v3:free",
    "deepseek/deepseek-r1-distill-llama-70b:free",
    "meta-llama/llama-3.1-8b-instruct:free",
    "google/gemini-2.0-flash-exp:free",
    "google/gemini-flash-1.5:free",
    "qwen/qwen-2.5-7b-instruct:free",
    "openchat/openchat-7b:free",
]

# โมเดลคุณภาพสูง - Quality (ตอบดีที่สุด แต่อาจช้ากว่า)
QUALITY_MODELS = [
    "meta-llama/llama-4-maverick:free",
    "deepseek/deepseek-r1-distill-llama-70b:free",
    "nousresearch/hermes-3-llama-3.1-405b:free",
    "deepseek/deepseek-v3:free",
    "cognitivecomputations/dolphin-mixtral-8x7b:free",
    "meta-llama/llama-3.2-90b-vision-instruct:free",
    "alpindale/goliath-120b:free",
    "lizpreciatior/lzlv-70b-fp16-hf:free",
]

# โมเดลสำหรับโค้ดและการเขียนโปรแกรม - Coding
CODING_MODELS = [
    "deepseek/deepseek-r1-distill-llama-70b:free",
    "deepseek/deepseek-coder:free",
    "meta-llama/llama-4-scout:free",
    "deepseek/deepseek-chat:free",
]

# โมเดลที่รองรับ Vision (วิเคราะห์รูปภาพ)
# เรียงตามลำดับ: Premium (จำกัด) → Free
VISION_MODELS = [
    "openai/gpt-4o-mini",  # Premium - มี vision
    "google/gemini-pro-1.5",  # Premium - มี vision
    "google/gemini-2.0-flash-exp:free",  # Free - มี vision
    "google/gemini-flash-1.5:free",  # Free - มี vision
]

# โมเดลทั้งหมด (พรีเมียม + ฟรี)
ALL_MODELS = PREMIUM_LIMITED_MODELS + [
    "meta-llama/llama-4-maverick:free",
    "meta-llama/llama-4-scout:free",
    "mistralai/mistral-small-3.1:free",
    "deepseek/deepseek-r1-distill-llama-70b:free",
    "deepseek/deepseek-v3:free",
    "moonshot/kimi-vl-a3b-thinking:free",
    "nvidia/llama-3.1-8b:free",
    "openrouter/optimus-alpha:free",
    "meta-llama/llama-3.2-3b-instruct:free",
    "meta-llama/llama-3.1-8b-instruct:free",
    "mistralai/mistral-7b-instruct:free",
    "microsoft/phi-3-mini-128k-instruct:free",
    "microsoft/phi-3-medium-128k-instruct:free",
    "google/gemini-2.0-flash-exp:free",
    "google/gemini-flash-1.5:free",
    "qwen/qwen-2-7b-instruct:free",
    "qwen/qwen-2.5-7b-instruct:free",
    "huggingfaceh4/zephyr-7b-beta:free",
    "openchat/openchat-7b:free",
    "undi95/toppy-m-7b:free",
    "nousresearch/hermes-3-llama-3.1-405b:free",
    "gryphe/mythomist-7b:free",
    "cognitivecomputations/dolphin-mixtral-8x7b:free",
    "teknium/openhermes-2.5-mistral-7b:free",
    "01-ai/yi-34b-chat:free",
    "lizpreciatior/lzlv-70b-fp16-hf:free",
    "alpindale/goliath-120b:free",
    "meta-llama/llama-3.2-1b-instruct:free",
    "meta-llama/llama-3.2-90b-vision-instruct:free",
    "deepseek/deepseek-chat:free",
    "deepseek/deepseek-coder:free"
]

# โมเดลฟรีอย่างเดียว (ไม่มีข้อจำกัด)
ALL_FREE_MODELS = [m for m in ALL_MODELS if m not in PREMIUM_LIMITED_MODELS]

# ดัชนีโมเดลปัจจุบัน
current_model_index = 0

# รายชื่อโมเดลทั้งหมดพร้อมข้อมูล (สำหรับ UI)
MODEL_INFO = {
    # 🌟 โมเดลพรีเมียม (มีข้อจำกัด)
    "openai/gpt-4o-mini": {"name": "🌟 GPT-4o Mini (จำกัด)", "speed": "⚡⚡⚡⚡", "quality": "⭐⭐⭐⭐⭐", "description": "โมเดล OpenAI ล่าสุด คุณภาพสูง - ฟรีแต่จำกัด", "limited": True},
    "anthropic/claude-3.5-haiku": {"name": "🌟 Claude 3.5 Haiku (จำกัด)", "speed": "⚡⚡⚡⚡⚡", "quality": "⭐⭐⭐⭐⭐", "description": "Claude เร็วที่สุด ฉลาดมาก - ฟรีแต่จำกัด", "limited": True},
    "anthropic/claude-3-haiku": {"name": "🌟 Claude 3 Haiku (จำกัด)", "speed": "⚡⚡⚡⚡", "quality": "⭐⭐⭐⭐", "description": "Claude เร็ว ตอบดี - ฟรีแต่จำกัด", "limited": True},
    "google/gemini-pro-1.5": {"name": "🌟 Gemini Pro 1.5 (จำกัด)", "speed": "⚡⚡⚡", "quality": "⭐⭐⭐⭐⭐", "description": "Gemini Pro คุณภาพสูง - ฟรีแต่จำกัด", "limited": True},
    "openai/gpt-3.5-turbo": {"name": "🌟 GPT-3.5 Turbo (จำกัด)", "speed": "⚡⚡⚡⚡", "quality": "⭐⭐⭐⭐", "description": "GPT-3.5 เร็ว - ฟรีแต่จำกัด", "limited": True},
    
    # โมเดลฟรี (ไม่จำกัด)
    "meta-llama/llama-4-maverick:free": {"name": "Llama 4 Maverick", "speed": "⚡⚡⚡", "quality": "⭐⭐⭐⭐⭐", "description": "โมเดลที่ทรงพลังที่สุด รองรับภาพและข้อความ", "limited": False},
    "meta-llama/llama-4-scout:free": {"name": "Llama 4 Scout", "speed": "⚡⚡⚡⚡", "quality": "⭐⭐⭐⭐", "description": "เร็วมาก เหมาะสำหรับการเขียนโค้ด", "limited": False},
    "mistralai/mistral-small-3.1:free": {"name": "Mistral Small 3.1", "speed": "⚡⚡⚡⚡⚡", "quality": "⭐⭐⭐⭐", "description": "เร็วที่สุด! เหมาะสำหรับการตอบแบบทันที", "limited": False},
    "deepseek/deepseek-r1-distill-llama-70b:free": {"name": "DeepSeek R1 Distill", "speed": "⚡⚡⚡", "quality": "⭐⭐⭐⭐⭐", "description": "ยอดเยี่ยมสำหรับการคิดเชิงตรรกะและเขียนโค้ด", "limited": False},
    "deepseek/deepseek-v3:free": {"name": "DeepSeek V3", "speed": "⚡⚡⚡", "quality": "⭐⭐⭐⭐⭐", "description": "ทั่วไป คุณภาพสูง", "limited": False},
    "moonshot/kimi-vl-a3b-thinking:free": {"name": "Kimi VL A3B", "speed": "⚡⚡⚡⚡⚡", "quality": "⭐⭐⭐", "description": "เร็วสุดๆ รองรับภาพ", "limited": False},
    "nvidia/llama-3.1-8b:free": {"name": "NVIDIA Llama 3.1 8B", "speed": "⚡⚡⚡⚡", "quality": "⭐⭐⭐⭐", "description": "ปรับแต่งโดย NVIDIA เร็วมาก", "limited": False},
    "openrouter/optimus-alpha:free": {"name": "Optimus Alpha", "speed": "⚡⚡⚡⚡", "quality": "⭐⭐⭐", "description": "โมเดลของ OpenRouter ตอบเร็ว", "limited": False},
    "google/gemini-2.0-flash-exp:free": {"name": "Gemini 2.0 Flash", "speed": "⚡⚡⚡", "quality": "⭐⭐⭐⭐", "description": "โมเดลใหม่ของ Google", "limited": False},
    "google/gemini-flash-1.5:free": {"name": "Gemini Flash 1.5", "speed": "⚡⚡⚡", "quality": "⭐⭐⭐⭐", "description": "เสถียร รองรับหลายภาษา", "limited": False},
    "deepseek/deepseek-coder:free": {"name": "DeepSeek Coder", "speed": "⚡⚡⚡", "quality": "⭐⭐⭐⭐⭐", "description": "เชี่ยวชาญการเขียนโค้ด", "limited": False},
    "nousresearch/hermes-3-llama-3.1-405b:free": {"name": "Hermes 3 405B", "speed": "⚡⚡", "quality": "⭐⭐⭐⭐⭐", "description": "โมเดลขนาดใหญ่ คุณภาพสูงสุด", "limited": False},
}

# === โหลดฐานความรู้ขยาย ===
EXTENDED_KNOWLEDGE = {}
try:
    from knowledge_extended import EXTENDED_MENTAL_HEALTH_KNOWLEDGE
    EXTENDED_KNOWLEDGE = EXTENDED_MENTAL_HEALTH_KNOWLEDGE
    logger.info(f"✅ โหลดฐานความรู้ขยายสำเร็จ: {len(EXTENDED_KNOWLEDGE)} หัวข้อ")
except Exception as e:
    logger.warning(f"⚠️ ไม่สามารถโหลดฐานความรู้ขยาย: {e}")
    EXTENDED_KNOWLEDGE = {}

# === โหลดฐานความรู้ทั่วไป ===
GENERAL_KNOWLEDGE = {}
try:
    from knowledge_general import GENERAL_KNOWLEDGE, search_general_knowledge
    logger.info(f"✅ โหลดฐานความรู้ทั่วไปสำเร็จ: {len(GENERAL_KNOWLEDGE)} หัวข้อ")
except Exception as e:
    logger.warning(f"⚠️ ไม่สามารถโหลดฐานความรู้ทั่วไป: {e}")
    GENERAL_KNOWLEDGE = {}
    def search_general_knowledge(query):
        return None

# === ฐานความรู้สุขภาพจิต (ฝังใน) - ขยายความรู้เพิ่มเติม ===
KNOWLEDGE_BASE = {
    "ซึมเศร้า": {
        "คำนิยาม": "ภาวะที่มีอารมณ์เศร้า หมดหวัง รู้สึกไร้ค่า อย่างต่อเนื่องเกิน 2 สัปดาห์ ส่งผลต่อการทำงาน การเรียน และความสัมพันธ์ อาจมีอาการปวดหัว ปวดเมื่อย ปวดท้อง ซึ่งเป็นอาการทางกายที่เกิดจากภาวะซึมเศร้า",
        "อาการ": ["อารมณ์เศร้า", "เบื่ออาหาร", "นอนไม่หลับ", "คิดอยากตาย", "เหนื่อยล้า", "สมาธิไม่ดี", "รู้สึกผิด", "ไม่อยากพบปะผู้คน", "น้ำหนักเปลี่ยนแปลง", "ปวดเมื่อยไม่ทราบสาเหตุ", "ปวดหัวบ่อย", "ปวดท้อง", "ปวดหลัง"],
        "สาเหตุ": ["พันธุกรรม", "ความเครียดสะสม", "เคมีในสมองไม่สมดุล", "เหตุการณ์ชีวิตรุนแรง", "โรคเรื้อรัง", "การใช้สารเสพติด"],
        "การรักษา": {
            "เบื้องต้น": ["พบจิตแพทย์", "ใช้ยา SSRI/SNRI", "จิตบำบัด CBT", "กายภาพบำบัด", "การบำบัดด้วยแสง", "การกระตุ้นสมองด้วยกระแสไฟฟ้า (ECT) ในรายรุนแรง"],
            "ป้องกัน": ["ออกกำลังกายสม่ำเสมอ", "เขียนไดอารี่อารมณ์", "พูดคุยกับคนไว้ใจ", "หลีกเลี่ยงแอลกอฮอล์", "นอนหลับพักผ่อนเพียงพอ", "ทานอาหารมีประโยชน์", "ฝึกสมาธิ mindfulness"]
        },
        "แหล่งข้อมูล": {
            "WHO": "https://www.who.int/news-room/fact-sheets/detail/depression",
            "ศิริราช": "https://www.si.mahidol.ac.th/th/knowledge/article/detail/ภาวะซึมเศร้า",
            "กรมสุขภาพจิต": "https://www.dmh.go.th",
            "DSM-5": "Diagnostic and Statistical Manual of Mental Disorders, Fifth Edition"
        }
    },
    "วิตกกังวล": {
        "คำนิยาม": "ความวิตกกังวลอย่างมากเกินเหตุ รบกวนชีวิตประจำวัน",
        "อาการ": ["ใจสั่น", "มือสั่น", "หายใจไม่อิ่ม", "กลัวโดยไม่มีเหตุผล", "เหงื่อออก", "ปวดท้อง"],
        "การรักษา": {
            "เบื้องต้น": ["ฝึกหายใจ 4-7-8", "ฝึก Grounding", "พบนักบำบัด", "ฝึกสมาธิ"],
            "ป้องกัน": ["จัดการเวลา", "หลีกเลี่ยงคาเฟอีน", "ฝึกสมาธิ", "นอนหลับพักผ่อนเพียงพอ"]
        },
        "แหล่งข้อมูล": {
            "WHO": "https://www.who.int/news-room/fact-sheets/detail/anxiety-disorders",
            "จุฬา": "https://www.chula.ac.th"
        }
    },
    "ภาวะหมดไฟ": {
        "คำนิยาม": "ความเหนื่อยล้าทางอารมณ์จากการทำงานเรื้อรัง",
        "อาการ": ["รู้สึกหมดแรง", "เฉยชาต่อคนรอบข้าง", "ประสิทธิภาพลดลง", "ง่ายต่อการหงุดหงิด"],
        "การรักษา": {
            "เบื้องต้น": ["พักผ่อนจริงจัง", "ปรับสมดุลชีวิต", "ปรึกษาองค์กร"],
            "ป้องกัน": ["ทำกิจกรรมที่ชอบ", "ออกกำลังกาย", "จัดการเวลา"]
        },
        "แหล่งข้อมูล": {
            "WHO": "https://www.who.int/news-room/questions-and-answers/item/burnout",
            "กรมสุขภาพจิต": "https://www.dmh.go.th"
        }
    },
    "PTSD": {
        "คำนิยาม": "ความผิดปกติจากความเครียดหลังเหตุการณ์สะเทือนใจรุนแรง",
        "อาการ": ["ฝันร้าย", "หวนระลึกเหตุการณ์", "หลีกเลี่ยงสิ่งเตือนความจำ", "ตื่นตระหนกง่าย"],
        "การรักษา": {
            "เบื้องต้น": ["EMDR Therapy", "CPT (Cognitive Processing Therapy)", "ยาต้านซึมเศร้า"],
            "ป้องกัน": ["สร้างความมั่นคงทางอารมณ์", "มีคนคอยสนับสนุน", "พูดคุยเกี่ยวกับประสบการณ์"]
        },
        "แหล่งข้อมูล": {
            "WHO": "https://www.who.int/news-room/fact-sheets/detail/post-traumatic-stress-disorder",
            "ศิริราช": "https://www.si.mahidol.ac.th"
        }
    },
    "OCD": {
        "คำนิยาม": "โรควิตกกังวลที่มีความคิดหลอกหลอน (Obsession) และพฤติกรรมซ้ำซาก (Compulsion)",
        "อาการ": ["คิดซ้ำๆ ไม่หยุด", "ต้องทำพิธีกรรมซ้ำๆ", "กลัวเชื้อโรค", "จัดเรียงของต้องเป็นระเบียบ"],
        "การรักษา": {
            "เบื้องต้น": ["ERP (Exposure and Response Prevention)", "CBT", "ยา SSRI"],
            "ป้องกัน": ["จัดการความเครียด", "ไม่หลีกเลี่ยงสถานการณ์", "รับรู้ความคิด แต่ไม่ปฏิบัติตาม"]
        },
        "แหล่งข้อมูล": {
            "WHO": "https://www.who.int/news-room/fact-sheets/detail/mental-disorders",
            "กรมสุขภาพจิต": "https://www.dmh.go.th"
        }
    },
    "ไบโพลาร์": {
        "คำนิยาม": "โรคอารมณ์สองขั้ว มีช่วงอารมณ์ดีเกินและอารมณ์เศร้าสลับกัน",
        "อาการ": ["Mania: อารมณ์ดี พลังมาก นอนน้อย", "Depression: เศร้า หมดหวัง เหนื่อยล้า"],
        "การรักษา": {
            "เบื้องต้น": ["ยาปรับอารมณ์ (Mood Stabilizers)", "จิตบำบัด", "รักษาวงจรชีวิต"],
            "ป้องกัน": ["กินยาสม่ำเสมอ", "ติดตามอาการ", "หลีกเลี่ยงสารกระตุ้น"]
        },
        "แหล่งข้อมูล": {
            "WHO": "https://www.who.int/news-room/fact-sheets/detail/bipolar-disorder"
        }
    },
    "ภาวะตื่นตระหนก": {
        "คำนิยาม": "อาการตื่นตระหนกเฉียบพลันที่มาอย่างกะทันหัน ไม่มีสาเหตุชัดเจน",
        "อาการ": ["หัวใจเต้นแรง", "หายใจไม่ออก", "มือชา", "กลัวตาย", "รู้สึกไม่จริง"],
        "การรักษา": {
            "เบื้องต้น": ["CBT", "ฝึกหายใจลึกๆ", "ยาต้านวิตกกังวล"],
            "ป้องกัน": ["รู้จักสัญญาณเตือน", "หลีกเลี่ยงคาเฟอีน", "ออกกำลังกายสม่ำเสมอ"]
        },
        "แหล่งข้อมูล": {
            "WHO": "https://www.who.int/news-room/fact-sheets/detail/anxiety-disorders",
            "กรมสุขภาพจิต": "https://www.dmh.go.th"
        }
    },
    "โภชนาการและสุขภาพจิต": {
        "คำนิยาม": "อาหารและโภชนาการมีผลต่อสุขภาพจิตโดยตรง",
        "คำแนะนำ": ["กินอาหารครบ 5 หมู่", "โอเมก้า 3 ช่วยสมอง", "วิตามิน B ช่วยอารมณ์", "หลีกเลี่ยงน้ำตาลมาก"],
        "แหล่งข้อมูล": {
            "WHO": "https://www.who.int/news-room/fact-sheets/detail/mental-health"
        }
    },
    "การออกกำลังกายและสุขภาพจิต": {
        "คำนิยาม": "การออกกำลังกายช่วยลดความเครียด เพิ่มความสุข",
        "คำแนะนำ": ["ออกกำลัง 30 นาที/วัน", "เดิน วิ่ง โยคะ", "เพิ่ม Endorphin", "ลดความเครียด"],
        "แหล่งข้อมูล": {
            "WHO": "https://www.who.int/news-room/fact-sheets/detail/physical-activity"
        }
    },
    "การนอนหลับและสุขภาพจิต": {
        "คำนิยาม": "การนอนหลับมีความสำคัญต่อสุขภาพจิตอย่างยิ่ง ส่งผลต่อความจำ อารมณ์ และการทำงานของสมอง",
        "คำแนะนำ": ["นอน 7-8 ชั่วโมง", "นอนเวลาเดียวกัน", "หลีกเลี่ยงหน้าจอก่อนนอน 1 ชม.", "ห้องนอนมืดและเย็น", "หลีกเลี่ยงคาเฟอีนหลัง 14:00", "ออกกำลังกายแต่ไม่ก่อนนอน 3 ชม."],
        "แหล่งข้อมูล": {
            "WHO": "https://www.who.int/news-room/fact-sheets/detail/mental-health",
            "กรมสุขภาพจิต": "https://www.dmh.go.th"
        }
    },
    "โรคจิตเภท": {
        "คำนิยาม": "ความผิดปกติทางจิตเวชที่รุนแรง มีอาการหลงผิด ประสาทหลอน ความคิดไม่เป็นระเบียบ",
        "อาการ": ["หลงผิด", "ประสาทหลอน", "พูดจาสับสน", "อารมณ์แบนราบ", "ขาดแรงจูงใจ", "ถอนตัวจากสังคม"],
        "การรักษา": {
            "เบื้องต้น": ["ยาต้านโรคจิต (Antipsychotics)", "จิตบำบัดครอบครัว", "การฟื้นฟูทักษะสังคม", "การสนับสนุนจากชุมชน"],
            "ป้องกัน": ["กินยาสม่ำเสมอ", "ติดตามอาการ", "หลีกเลี่ยงสารเสพติด", "มีระบบสนับสนุน"]
        },
        "แหล่งข้อมูล": {
            "WHO": "https://www.who.int/news-room/fact-sheets/detail/schizophrenia",
            "กรมสุขภาพจิต": "https://www.dmh.go.th",
            "จุฬา": "https://www.chula.ac.th"
        }
    },
    "ADHD": {
        "คำนิยาม": "ความผิดปกติสมาธิสั้น ไม่สามารถควบคุมตนเอง มักพบในเด็กแต่อาจมีต่อเนื่องถึงวัยผู้ใหญ่",
        "อาการ": ["สมาธิสั้น", "ซนไม่อยู่นิ่ง", "ทำอะไรหุนหันพลันแล่น", "จัดการเวลาไม่เป็น", "ลืมง่าย", "ทำงานไม่เสร็จ"],
        "การรักษา": {
            "เบื้องต้น": ["ยากระตุ้นประสาท (Stimulants)", "จิตบำบัดพฤติกรรม", "การฝึกทักษะทางสังคม", "การจัดสภาพแวดล้อม"],
            "ป้องกัน": ["จัดตารางเวลา", "แบ่งงานเป็นขั้นตอน", "ใช้เครื่องเตือน", "ออกกำลังกายสม่ำเสมอ"]
        },
        "แหล่งข้อมูล": {
            "WHO": "https://www.who.int/news-room/fact-sheets/detail/mental-disorders",
            "กรมสุขภาพจิต": "https://www.dmh.go.th"
        }
    },
    "ภาวะเครียดหลังการบาดเจ็บทางใจ (PTSD)": {
        "คำนิยาม": "ความผิดปกติจากความเครียดหลังประสบเหตุการณ์สะเทือนใจรุนแรง",
        "อาการ": ["ฝันร้าย", "หวนระลึกเหตุการณ์", "หลีกเลี่ยงสิ่งเตือนความจำ", "ตื่นตระหนกง่าย", "รู้สึกผิด ละอาย", "สมาธิไม่ดี"],
        "การรักษา": {
            "เบื้องต้น": ["EMDR Therapy", "CPT (Cognitive Processing Therapy)", "Prolonged Exposure Therapy", "ยาต้านซึมเศร้า"],
            "ป้องกัน": ["สร้างความมั่นคงทางอารมณ์", "มีคนคอยสนับสนุน", "พูดคุยเกี่ยวกับประสบการณ์", "ฝึกเทคนิคผ่อนคลาย"]
        },
        "แหล่งข้อมูล": {
            "WHO": "https://www.who.int/news-room/fact-sheets/detail/post-traumatic-stress-disorder",
            "ศิริราช": "https://www.si.mahidol.ac.th",
            "กรมสุขภาพจิต": "https://www.dmh.go.th"
        }
    },
    "โรคกินไม่ได้": {
        "คำนิยาม": "ความผิดปกติของพฤติกรรมการกิน เช่น Anorexia Nervosa, Bulimia Nervosa",
        "อาการ": ["กลัวอ้วนอย่างรุนแรง", "ควบคุมอาหารเข้มงวด", "อาเจียนเจตนา", "ออกกำลังกายมากเกินไป", "น้ำหนักลดรวดเร็ว"],
        "การรักษา": {
            "เบื้องต้น": ["จิตบำบัดครอบครัว", "จิตบำบัด CBT", "ปรับพฤติกรรมการกิน", "ฟื้นฟูโภชนาการ"],
            "ป้องกัน": ["สร้างภาพลักษณ์ตนเองที่ดี", "ไม่เปรียบเทียบตัวเอง", "พูดคุยเรื่องความรู้สึก", "หลีกเลี่ยงสื่อที่บิดเบือน"]
        },
        "แหล่งข้อมูล": {
            "WHO": "https://www.who.int/news-room/fact-sheets/detail/mental-disorders",
            "กรมสุขภาพจิต": "https://www.dmh.go.th"
        }
    },
    "ภาวะติดสุรา": {
        "คำนิยาม": "การดื่มแอลกอฮอล์อย่างต่อเนื่องจนควบคุมไม่ได้ ส่งผลเสียต่อชีวิต",
        "อาการ": ["ดื่มบ่อยและมาก", "หยุดไม่ได้", "ต้องการแอลกอฮอล์มากขึ้น", "งดดื่มแล้วมีอาการถอน", "ละเลยหน้าที่"],
        "การรักษา": {
            "เบื้องต้น": ["Detoxification", "ยาลดอาการอยาก", "จิตบำบัดกลุ่ม (AA)", "จิตบำบัด CBT"],
            "ป้องกัน": ["จำกัดปริมาณ", "หลีกเลี่ยงสถานการณ์เสี่ยง", "มีกิจกรรมทดแทน", "ขอความช่วยเหลือทันที"]
        },
        "แหล่งข้อมูล": {
            "WHO": "https://www.who.int/news-room/fact-sheets/detail/alcohol",
            "กรมสุขภาพจิต": "https://www.dmh.go.th"
        }
    },
    "ภาวะสมองเสื่อม": {
        "คำนิยาม": "การลดลงของหน้าที่สมอง โดยเฉพาะความจำ การคิด การตัดสินใจ",
        "อาการ": ["ลืมง่าย", "สับสน", "พูดจาไม่ชัด", "เปลี่ยนบุคลิกภาพ", "ทำกิจวัตรไม่ได้", "หลงทาง"],
        "การรักษา": {
            "เบื้องต้น": ["ยาชะลอความเสื่อม", "กายภาพบำบัด", "กิจกรรมกระตุ้นสมอง", "การดูแลจากครอบครัว"],
            "ป้องกัน": ["ฝึกสมอง อ่านหนังสือ", "ออกกำลังกาย", "ควบคุมความดัน เบาหวาน", "เข้าสังคม"]
        },
        "แหล่งข้อมูล": {
            "WHO": "https://www.who.int/news-room/fact-sheets/detail/dementia",
            "ศิริราช": "https://www.si.mahidol.ac.th",
            "กรมสุขภาพจิต": "https://www.dmh.go.th"
        }
    },
    "ภาวะซึมเศร้าหลังคลอด": {
        "คำนิยาม": "ภาวะซึมเศร้าที่เกิดหลังคลอดลูก มักเกิดจากฮอร์โมน ความเครียด และความเหนื่อยล้า",
        "อาการ": ["อารมณ์เศร้า", "วิตกกังวลเกี่ยวกับลูก", "เหนื่อยล้ามาก", "รู้สึกไร้ค่า", "ไม่อยากดูแลลูก", "คิดทำร้ายตัวเองหรือลูก"],
        "การรักษา": {
            "เบื้องต้น": ["ปรึกษาแพทย์ทันที", "จิตบำบัด", "ยาต้านซึมเศร้า (ปลอดภัยต่อการให้นม)", "การสนับสนุนจากครอบครัว"],
            "ป้องกัน": ["พักผ่อนเพียงพอ", "ขอความช่วยเหลือ", "พูดคุยความรู้สึก", "เข้ากลุ่มแม่ลูกอ่อน"]
        },
        "แหล่งข้อมูล": {
            "WHO": "https://www.who.int/news-room/fact-sheets/detail/maternal-mental-health",
            "กรมสุขภาพจิต": "https://www.dmh.go.th"
        }
    },
    "วิธีจัดการความเครียด": {
        "คำนิยาม": "เทคนิคและวิธีการลดความเครียดในชีวิตประจำวัน",
        "คำแนะนำ": [
            "ฝึกหายใจลึกๆ 4-7-8",
            "ทำสมาธิ 10-15 นาที/วัน",
            "ออกกำลังกายสม่ำเสมอ",
            "เขียนไดอารี่",
            "พูดคุยกับคนที่ไว้ใจ",
            "จัดลำดับความสำคัญของงาน",
            "พักผ่อนให้เพียงพอ",
            "ทำกิจกรรมที่ชอบ"
        ],
        "แหล่งข้อมูล": {
            "WHO": "https://www.who.int/news-room/fact-sheets/detail/mental-health",
            "กรมสุขภาพจิต": "https://www.dmh.go.th"
        }
    },
    "การฝึกสติ (Mindfulness)": {
        "คำนิยาม": "การฝึกตระหนักรู้ในปัจจุบันขณะ ไม่ตัดสิน ช่วยลดความเครียดและวิตกกังวล",
        "คำแนะนำ": [
            "เริ่มต้นวันละ 5 นาที",
            "สังเกตลมหายใจ",
            "สังเกตความรู้สึกในร่างกาย",
            "กินอาหารอย่างมีสติ",
            "เดินอย่างมีสติ",
            "ยอมรับความคิดโดยไม่ตัดสิน"
        ],
        "แหล่งข้อมูล": {
            "WHO": "https://www.who.int/news-room/fact-sheets/detail/mental-health",
            "จุฬา": "https://www.chula.ac.th"
        }
    },
    "โรคแพนิค": {
        "คำนิยาม": "ความผิดปกติที่มีอาการตื่นตระหนกซ้ำๆ โดยไม่คาดคิด ส่งผลต่อชีวิตประจำวัน",
        "อาการ": ["หัวใจเต้นแรง", "เหงื่อออกมาก", "สั่น", "หายใจไม่ออก", "รู้สึกว่าจะเป็นลม", "ปวดหน้าอก", "คลื่นไส้", "มึนงง", "กลัวตาย", "กลัวควบคุมตนเองไม่ได้"],
        "การรักษา": {
            "เบื้องต้น": ["CBT (Cognitive Behavioral Therapy)", "ฝึกหายใจลึกๆ", "ยาต้านวิตกกังวล", "ฝึก Exposure Therapy"],
            "ป้องกัน": ["หลีกเลี่ยงคาเฟอีน", "ออกกำลังกายสม่ำเสมอ", "รู้จักสัญญาณเตือน", "ฝึกเทคนิคผ่อนคลาย", "นอนหลับพอเพียง"]
        },
        "แหล่งข้อมูล": {
            "WHO": "https://www.who.int/news-room/fact-sheets/detail/anxiety-disorders",
            "กรมสุขภาพจิต": "https://www.dmh.go.th",
            "ศิริราช": "https://www.si.mahidol.ac.th"
        }
    },
    "โรคทางสังคม (Social Anxiety)": {
        "คำนิยาม": "ความกลัวและวิตกกังวลอย่างมากในสถานการณ์ทางสังคม กลัวถูกตัดสิน ถูกประเมิน",
        "อาการ": ["หน้าแดง", "เหงื่อออก", "สั่น", "คลื่นไส้", "พูดติดขัด", "หลีกเลี่ยงการพบปะผู้คน", "กลัวถูกจ้อง", "วิตกกังวลก่อนงานสังคม"],
        "การรักษา": {
            "เบื้องต้น": ["CBT", "การบำบัดกลุ่ม", "ยาต้านซึมเศร้า SSRI", "Exposure Therapy", "Social Skills Training"],
            "ป้องกัน": ["ฝึกทักษะทางสังคม", "เริ่มจากกลุ่มเล็กๆ", "ท้าทายความคิดลบ", "ฝึกการพูดต่อหน้าคน"]
        },
        "แหล่งข้อมูล": {
            "WHO": "https://www.who.int/news-room/fact-sheets/detail/anxiety-disorders",
            "กรมสุขภาพจิต": "https://www.dmh.go.th"
        }
    },
    "ภาวะโลภ": {
        "คำนิยาม": "พฤติกรรมการสะสมของโดยไม่สามารถทิ้งได้ ส่งผลต่อการใช้ชีวิต",
        "อาการ": ["สะสมของมากเกินไป", "ทิ้งของไม่ได้", "บ้านรกจนอยู่ไม่ได้", "วิตกกังวลเมื่อต้องทิ้งของ", "แยกตัวจากสังคม"],
        "การรักษา": {
            "เบื้องต้น": ["CBT", "การบำบัดพฤติกรรม", "การจัดระเบียบอย่างค่อยเป็นค่อยไป", "ยาต้านซึมเศร้า"],
            "ป้องกัน": ["จัดการอารมณ์", "หาสาเหตุแท้จริง", "ตั้งกฎการทิ้งของ", "ขอความช่วยเหลือ"]
        },
        "แหล่งข้อมูล": {
            "WHO": "https://www.who.int/news-room/fact-sheets/detail/mental-disorders",
            "กรมสุขภาพจิต": "https://www.dmh.go.th"
        }
    },
    "ออทิสติก (Autism Spectrum Disorder)": {
        "คำนิยาม": "ภาวะพัฒนาการที่ส่งผลต่อการสื่อสาร การมีปฏิสัมพันธ์ทางสังคม และพฤติกรรม",
        "อาการ": ["สื่อสารยาก", "ไม่สบตา", "ทำซ้ำๆ", "ความสนใจจำกัด", "ไวต่อเสียง แสง กลิ่น", "ยากในการเปลี่ยนแปลง"],
        "การรักษา": {
            "เบื้องต้น": ["การบำบัดพฤติกรรม ABA", "Speech Therapy", "Occupational Therapy", "การศึกษาเฉพาะทาง"],
            "ป้องกัน": ["ฝึกทักษะทางสังคม", "สร้างรูทีน", "ใช้ภาพประกอบ", "สภาพแวดล้อมเหมาะสม"]
        },
        "แหล่งข้อมูล": {
            "WHO": "https://www.who.int/news-room/fact-sheets/detail/autism-spectrum-disorders",
            "กรมสุขภาพจิต": "https://www.dmh.go.th"
        }
    },
    "โรคย้ำคิดย้ำทำ (OCD) ขั้นรุนแรง": {
        "คำนิยาม": "OCD ระดับรุนแรงที่รบกวนชีวิตประจำวันอย่างมาก ใช้เวลากับพิธีกรรมหลายชั่วโมง",
        "อาการ": ["ทำพิธีกรรมซ้ำหลายชั่วโมง", "ล้างมือจนเป็นแผล", "ตรวจสอบซ้ำหลายครั้ง", "คิดบังคับที่รุนแรง", "หลีกเลี่ยงสถานการณ์จนไปไหนไม่ได้"],
        "การรักษา": {
            "เบื้องต้น": ["ERP Therapy อย่างเข้มข้น", "ยา SSRI ขนาดสูง", "จิตบำบัดกลุ่ม", "TMS (Transcranial Magnetic Stimulation)", "DBS (Deep Brain Stimulation) ในกรณีรุนแรงมาก"],
            "ป้องกัน": ["รักษาต่อเนื่อง", "หลีกเลี่ยงปัจจัยกระตุ้น", "มีระบบสนับสนุน", "จัดการความเครียด"]
        },
        "แหล่งข้อมูล": {
            "WHO": "https://www.who.int/news-room/fact-sheets/detail/mental-disorders",
            "กรมสุขภาพจิต": "https://www.dmh.go.th",
            "จุฬา": "https://www.chula.ac.th"
        }
    },
    "ภาวะเครียดเฉียบพลัน (Acute Stress Disorder)": {
        "คำนิยาม": "ความเครียดที่เกิดหลังเหตุการณ์สะเทือนใจ ภายใน 3 วัน ถึง 1 เดือน",
        "อาการ": ["หวนระลึกเหตุการณ์", "ฝันร้าย", "หลีกเลี่ยงสิ่งเตือนความจำ", "ตื่นตระหนก", "มึนงง", "สมาธิไม่ดี"],
        "การรักษา": {
            "เบื้องต้น": ["การบำบัดภายใน 72 ชม.", "CBT", "การให้กำลังใจ", "ยาช่วยนอนระยะสั้น"],
            "ป้องกัน": ["พูดคุยเหตุการณ์", "มีคนคอยสนับสนุน", "พักผ่อน", "หลีกเลี่ยงแอลกอฮอล์"]
        },
        "แหล่งข้อมูล": {
            "WHO": "https://www.who.int/news-room/fact-sheets/detail/post-traumatic-stress-disorder",
            "กรมสุขภาพจิต": "https://www.dmh.go.th"
        }
    },
    "ความผิดปกติบุคลิกภาพแบบหลีกเลี่ยง": {
        "คำนิยาม": "หลีกเลี่ยงการมีปฏิสัมพันธ์ทางสังคม เนื่องจากกลัวถูกปฏิเสธหรือวิพากษ์วิจารณ์",
        "อาการ": ["หลีกเลี่ยงคน", "รู้สึกไม่สามารถ", "กลัวถูกวิจารณ์", "ไม่กล้าลองสิ่งใหม่", "แยกตัว"],
        "การรักษา": {
            "เบื้องต้น": ["จิตบำบัด", "CBT", "Social Skills Training", "ยา SSRI"],
            "ป้องกัน": ["สร้างความมั่นใจ", "ฝึกทักษะสังคม", "ท้าทายความคิดลบ"]
        },
        "แหล่งข้อมูล": {
            "WHO": "https://www.who.int/news-room/fact-sheets/detail/mental-disorders",
            "กรมสุขภาพจิต": "https://www.dmh.go.th"
        }
    },
    "ความผิดปกติบุคลิกภาพแบบพึ่งพา": {
        "คำนิยาม": "ต้องการความช่วยเหลือและการดูแลจากผู้อื่นมากเกินไป กลัวการถูกทอดทิ้ง",
        "อาการ": ["ตัดสินใจไม่เป็น", "ต้องการคนดูแล", "กลัวอยู่คนเดียว", "ทนความสัมพันธ์ที่ไม่ดี", "ไม่กล้าแสดงความคิดเห็นตรงข้าม"],
        "การรักษา": {
            "เบื้องต้น": ["จิตบำบัด", "CBT", "การสร้างความมั่นใจ", "ฝึกความเป็นอิสระ"],
            "ป้องกัน": ["สร้างความเป็นตัวของตัวเอง", "ฝึกตัดสินใจ", "มีกิจกรรมส่วนตัว"]
        },
        "แหล่งข้อมูล": {
            "WHO": "https://www.who.int/news-room/fact-sheets/detail/mental-disorders",
            "กรมสุขภาพจิต": "https://www.dmh.go.th"
        }
    },
    "การจัดการความโกรธ": {
        "คำนิยาม": "เทคนิคและวิธีการควบคุมอารมณ์โกรธอย่างมีสติและสร้างสรรค์",
        "คำแนะนำ": [
            "หยุดและหายใจลึกๆ 10 ครั้ง",
            "นับ 1-10 ช้าๆ",
            "ออกไปจากสถานการณ์ชั่วคราว",
            "ออกกำลังกาย",
            "เขียนความรู้สึก",
            "พูดคุยกับคนที่เข้าใจ",
            "หาสาเหตุแท้จริง",
            "ใช้คำพูดสร้างสรรค์"
        ],
        "แหล่งข้อมูล": {
            "WHO": "https://www.who.int/news-room/fact-sheets/detail/mental-health",
            "กรมสุขภาพจิต": "https://www.dmh.go.th"
        }
    },
    "ภาวะเหงา": {
        "คำนิยาม": "ความรู้สึกโดดเดี่ยว ขาดความผูกพัน ส่งผลต่อสุขภาพจิตและกาย",
        "อาการ": ["รู้สึกโดดเดี่ยว", "ไม่มีคนเข้าใจ", "เบื่อชีวิต", "นอนไม่หลับ", "ซึมเศร้า"],
        "การรักษา": {
            "เบื้องต้น": ["เข้ากลุ่มกิจกรรม", "อาสาสมัคร", "ฝึกทักษะสังคม", "พบนักบำบัด"],
            "ป้องกัน": ["สร้างความสัมพันธ์คุณภาพ", "เข้ากลุ่มงานอดิเรก", "เชื่อมต่อผ่านออนไลน์", "ดูแลตัวเอง"]
        },
        "แหล่งข้อมูล": {
            "WHO": "https://www.who.int/news-room/fact-sheets/detail/mental-health",
            "กรมสุขภาพจิต": "https://www.dmh.go.th"
        }
    },
    "ภาวะสูญเสีย (Grief)": {
        "คำนิยาม": "ความเศร้าโศกจากการสูญเสียคนรัก สัตว์เลี้ยง หรือสิ่งสำคัญ",
        "อาการ": ["เศร้าโศก", "ปฏิเสธความเป็นจริง", "โกรธ", "ต่อรอง", "ยอมรับ", "เศร้า", "ปรับตัว"],
        "การรักษา": {
            "เบื้องต้น": ["ยอมรับความรู้สึก", "ร้องไห้ให้ออก", "พูดคุยความรู้สึก", "กลุ่มสนับสนุน", "จิตบำบัด"],
            "ป้องกัน": ["ให้เวลากับตัวเอง", "ทำกิจกรรมระลึกถึง", "เขียนจดหมาย", "มีคนคอยสนับสนุน"]
        },
        "แหล่งข้อมูล": {
            "WHO": "https://www.who.int/news-room/fact-sheets/detail/mental-health",
            "กรมสุขภาพจิต": "https://www.dmh.go.th"
        }
    },
    "การเปลี่ยนผ่านทางเพศ (Gender Dysphoria)": {
        "คำนิยาม": "ความรู้สึกไม่สอดคล้องระหว่างเพศกำเนิดกับเพศสภาพ ส่งผลต่อสุขภาพจิต",
        "อาการ": ["ไม่สบายใจกับร่างกาย", "อยากเป็นเพศอื่น", "ซึมเศร้า", "วิตกกังวล", "ถูกเลือกปฏิบัติ"],
        "การรักษา": {
            "เบื้องต้น": ["การบำบัดด้วยการพูดคุย", "Hormone Therapy", "Gender Affirming Surgery", "การสนับสนุนทางสังคม"],
            "ป้องกัน": ["ยอมรับตัวเอง", "หากลุ่มสนับสนุน", "ศึกษาข้อมูล", "ปรึกษาผู้เชี่ยวชาญ"]
        },
        "แหล่งข้อมูล": {
            "WHO": "https://www.who.int/news-room/fact-sheets/detail/mental-health",
            "กรมสุขภาพจิต": "https://www.dmh.go.th"
        }
    },
    "เทคนิคหายใจ 4-7-8": {
        "คำนิยาม": "เทคนิคหายใจเพื่อลดความเครียดและวิตกกังวล ช่วยให้ผ่อนคลาย",
        "ขั้นตอน": [
            "หายใจเข้าทางจมูก นับ 4",
            "กลั้นหายใจ นับ 7",
            "หายใจออกทางปาก นับ 8",
            "ทำซ้ำ 4 รอบ",
            "ทำวันละ 2-3 ครั้ง"
        ],
        "ประโยชน์": ["ลดความเครียด", "หลับง่ายขึ้น", "ลดความวิตกกังวล", "ควบคุมอารมณ์ได้ดี"],
        "แหล่งข้อมูล": {
            "WHO": "https://www.who.int/news-room/fact-sheets/detail/mental-health"
        }
    },
    "เทคนิค Grounding 5-4-3-2-1": {
        "คำนิยาม": "เทคนิคดึงสติกลับมาปัจจุบัน ใช้เมื่อตื่นตระหนก หรือวิตกกังวล",
        "ขั้นตอน": [
            "5 สิ่ง: มองหา 5 สิ่งที่เห็นรอบตัว",
            "4 สิ่ง: สัมผัส 4 สิ่งที่จับได้",
            "3 สิ่ง: ฟัง 3 เสียงที่ได้ยิน",
            "2 สิ่ง: ดม 2 กลิ่น",
            "1 สิ่ง: ลิ้มรส 1 อย่าง"
        ],
        "ประโยชน์": ["หยุดความตื่นตระหนก", "ดึงสติกลับ", "ลดความวิตกกังวล"],
        "แหล่งข้อมูล": {
            "WHO": "https://www.who.int/news-room/fact-sheets/detail/mental-health",
            "กรมสุขภาพจิต": "https://www.dmh.go.th"
        }
    },
    "Progressive Muscle Relaxation": {
        "คำนิยาม": "การผ่อนคลายกล้ามเนื้ออย่างมีขั้นตอน ลดความตึงเครียด",
        "ขั้นตอน": [
            "นั่งหรือนอนสบายๆ",
            "เริ่มที่เท้า - กระชับแล้วคลาย",
            "ขึ้นมาที่ขา - กระชับแล้วคลาย",
            "ท้อง อก ไหล่ - กระชับแล้วคลาย",
            "แขน มือ - กระชับแล้วคลาย",
            "ใบหน้า - กระชับแล้วคลาย",
            "รู้สึกถึงความผ่อนคลาย"
        ],
        "ประโยชน์": ["ลดความตึงเครียด", "หลับง่าย", "ลดปวดกล้ามเนื้อ", "รู้สึกผ่อนคลาย"],
        "แหล่งข้อมูล": {
            "WHO": "https://www.who.int/news-room/fact-sheets/detail/mental-health"
        }
    },
    "การเขียนไดอารี่บำบัด": {
        "คำนิยาม": "การเขียนบันทึกความรู้สึกและความคิด เพื่อจัดการอารมณ์และความเครียด",
        "วิธีการ": [
            "เขียนทุกวัน 10-15 นาที",
            "เขียนความรู้สึกตามจริง ไม่ต้องแต่งประโยค",
            "เขียนสิ่งที่ขอบคุณ 3 อย่าง",
            "เขียนความกังวลออกมา",
            "เขียนเป้าหมายและแผน",
            "ไม่ต้องกลับไปแก้ไข"
        ],
        "ประโยชน์": ["จัดระเบียบความคิด", "ลดความเครียด", "เข้าใจตัวเองมากขึ้น", "ติดตามอารมณ์"],
        "แหล่งข้อมูล": {
            "WHO": "https://www.who.int/news-room/fact-sheets/detail/mental-health",
            "กรมสุขภาพจิต": "https://www.dmh.go.th"
        }
    },
    "ภาวะวัยทีน (Adolescent Mental Health)": {
        "คำนิยาม": "ประเด็นสุขภาพจิตเฉพาะในวัยรุ่น เนื่องจากการเปลี่ยนแปลงทางร่างกายและจิตใจ",
        "อาการที่พบบ่อย": ["อารมณ์แปรปรวน", "กดดัน การเรียน", "ปัญหาภาพลักษณ์", "กดดันจากเพื่อน", "ซึมเศร้า", "ทำร้ายตัวเอง"],
        "การรักษา": {
            "เบื้องต้น": ["พูดคุยกับพ่อแม่", "ปรึกษานักจิตวิทยาโรงเรียน", "จิตบำบัด", "กลุ่มสนับสนุนวัยรุ่น"],
            "ป้องกัน": ["สื่อสารกับครอบครัว", "มีเพื่อนที่ดี", "พักผ่อนพอเพียง", "จำกัดโซเชียลมีเดีย", "ทำกิจกรรมที่ชอบ"]
        },
        "แหล่งข้อมูล": {
            "WHO": "https://www.who.int/news-room/fact-sheets/detail/adolescent-mental-health",
            "กรมสุขภาพจิต": "https://www.dmh.go.th"
        }
    },
    "สุขภาพจิตผู้สูงอายุ": {
        "คำนิยาม": "ประเด็นสุขภาพจิตที่พบในผู้สูงอายุ เช่น ซึมเศร้า สมองเสื่อม ความเหงา",
        "อาการที่พบบ่อย": ["ซึมเศร้า", "ความจำเสื่อม", "รู้สึกเหงา", "วิตกกังวลเรื่องสุขภาพ", "สูญเสียความหมาย"],
        "การรักษา": {
            "เบื้องต้น": ["กิจกรรมกระตุ้นสมอง", "ออกกำลังกายเบาๆ", "เข้ากลุ่มผู้สูงอายุ", "จิตบำบัด", "ยารักษาโรค"],
            "ป้องกัน": ["เข้าสังคม", "ออกกำลังกาย", "ฝึกสมอง", "มีกิจกรรมที่หมายถึง", "รับประทานอาหารมีประโยชน์"]
        },
        "แหล่งข้อมูล": {
            "WHO": "https://www.who.int/news-room/fact-sheets/detail/mental-health-of-older-adults",
            "กรมสุขภาพจิต": "https://www.dmh.go.th"
        }
    },
    "การบริหารเวลาเพื่อสุขภาพจิต": {
        "คำนิยาม": "การจัดการเวลาอย่างมีประสิทธิภาพ เพื่อลดความเครียดและเพิ่มความสมดุล",
        "เทคนิค": [
            "ทำ To-Do List แต่ละวัน",
            "จัดลำดับความสำคัญ (Priority)",
            "ใช้เทคนิค Pomodoro (25 นาทีทำงาน 5 นาทีพัก)",
            "เรียนรู้ที่จะปฏิเสธ (Say No)",
            "จัดสรรเวลาพักผ่อน",
            "หลีกเลี่ยง Multitasking มากเกินไป",
            "ตั้งเป้าหมายที่เป็นจริง"
        ],
        "ประโยชน์": ["ลดความเครียด", "ทำงานมีประสิทธิภาพ", "มีเวลาพักผ่อน", "สมดุลชีวิต"],
        "แหล่งข้อมูล": {
            "WHO": "https://www.who.int/news-room/fact-sheets/detail/mental-health",
            "กรมสุขภาพจิต": "https://www.dmh.go.th"
        }
    },
    "สายด่วน": {
        "1323": "สายด่วนสุขภาพจิต 24 ชม. โทรฟรี ให้คำปรึกษาโดยผู้เชี่ยวชาญ",
        "1422": "สายด่วนคุ้มครองเด็ก สตรี และครอบครัว",
        "1668": "สายด่วนสังคมสงเคราะห์"
    },
    "วิกฤต": {
        "คำหลัก": ["อยากตาย", "ฆ่าตัวตาย", "หายไป", "ไม่อยากอยู่", "หมดแรง", "ไม่ไหว", "จบชีวิต"],
        "การตอบสนอง": "🚨 หากคุณรู้สึกไม่ปลอดภัย กรุณาติดต่อสายด่วน 1323 ทันที (โทรฟรี 24 ชม.) คุณไม่ได้อยู่คนเดียว เรายินดีช่วยเหลือ"
    }
}

# === User Management Functions ===
def load_users() -> Dict:
    """โหลดข้อมูลผู้ใช้จาก JSON file"""
    if os.path.exists(USERS_DB_FILE):
        try:
            with open(USERS_DB_FILE, 'r', encoding='utf-8') as f:
                return json.load(f)
        except:
            return {}
    return {}

def save_users(users: Dict):
    """บันทึกข้อมูลผู้ใช้ลง JSON file"""
    with open(USERS_DB_FILE, 'w', encoding='utf-8') as f:
        json.dump(users, f, ensure_ascii=False, indent=2)

def hash_password(password: str) -> str:
    """Hash password ด้วย pbkdf2:sha256 (salted, adaptive)"""
    return generate_password_hash(password, method='pbkdf2:sha256', salt_length=16)

def verify_password(password: str, hashed: str) -> bool:
    """ตรวจสอบ password กับ salted hash"""
    return check_password_hash(hashed, password)

def log_usage(username: str, action: str, details: Dict = None):
    """บันทึกการใช้งานของผู้ใช้"""
    try:
        if os.path.exists(USAGE_LOG_FILE):
            with open(USAGE_LOG_FILE, 'r', encoding='utf-8') as f:
                logs = json.load(f)
        else:
            logs = []
        
        log_entry = {
            "timestamp": datetime.now().isoformat(),
            "username": username,
            "action": action,
            "details": details or {}
        }
        
        logs.append(log_entry)
        
        with open(USAGE_LOG_FILE, 'w', encoding='utf-8') as f:
            json.dump(logs[-1000:], f, ensure_ascii=False, indent=2)
        
    except Exception as e:
        logger.error(f"Error logging usage: {e}")

# === YouTube Search (ปรับปรุงให้เสถียรมากขึ้น) ===
def search_youtube(query: str, max_results: int = 1) -> Optional[Dict[str, str]]:
    """
    ค้นหาวิดีโอจาก YouTube ด้วย YouTube Data API v3
    มีการจัดการ error ที่ดีขึ้นและ fallback options
    """
    if not YOUTUBE_API_KEY or YOUTUBE_API_KEY == "your_youtube_api_key_here":
        logger.warning("YouTube API key not configured - ใช้ fallback options")
        return None
    
    try:
        # ใช้ YouTube Data API v3
        url = "https://www.googleapis.com/youtube/v3/search"
        params = {
            "part": "snippet",
            "q": query,
            "type": "video",
            "maxResults": max_results,
            "key": YOUTUBE_API_KEY,
            "videoDuration": "medium",  # เลือกวิดีโอความยาวปานกลาง
            "videoEmbeddable": "true",  # เลือกเฉพาะวิดีโอที่ embed ได้
            "safeSearch": "strict"  # ค้นหาแบบปลอดภัย
        }
        
        response = requests.get(url, params=params, timeout=15)
        
        if response.status_code == 200:
            data = response.json()
            if data.get('items') and len(data['items']) > 0:
                video = data['items'][0]
                video_id = video['id']['videoId']
                title = video['snippet']['title']
                
                logger.info(f"✅ YouTube search successful: {title}")
                
                return {
                    "videoId": video_id,
                    "title": title
                }
            else:
                logger.warning(f"YouTube API returned no results for query: {query}")
        elif response.status_code == 403:
            logger.error(f"YouTube API quota exceeded or invalid key")
        elif response.status_code == 400:
            logger.error(f"YouTube API bad request: {response.text}")
        else:
            logger.error(f"YouTube API error: {response.status_code} - {response.text}")
    
    except requests.exceptions.Timeout:
        logger.error(f"YouTube API timeout after 15 seconds")
    except requests.exceptions.ConnectionError:
        logger.error(f"YouTube API connection error - network issue")
    except Exception as e:
        logger.error(f"YouTube search unexpected error: {type(e).__name__} - {str(e)}")
    
    return None

# === ค้นหาจากฐานความรู้ท้องถิ่น (ไม่ใช้ API) - ปรับปรุงใหม่ ===
def search_local_knowledge(query: str) -> Optional[str]:
    """
    ค้นหาคำตอบจากฐานความรู้ท้องถิ่น (KNOWLEDGE_BASE + EXTENDED_KNOWLEDGE)
    ใช้อัลกอริทึมการค้นหาที่ดีขึ้น เพื่อให้ตอบคำถามได้ตรงจุดและแม่นยำ 100%
    """
    query_lower = query.lower().strip()
    
    # คำหลักขยายสำหรับการค้นหา - ครอบคลุมทุกอาการที่คนอาจถาม
    # Format: {"หัวข้อ": [("คำหลัก", คะแนน), ...]} คะแนนสูง = เกี่ยวข้องมาก
    keywords_mapping = {
        "ซึมเศร้า": ["ซึม", "เศร้า", "depression", "หดหู่", "ท้อแท้", "หมดหวัง", "เบื่อชีวิต", "ไม่มีความสุข", "depressed", "ไม่อยากทำอะไร", "เศร้าใจ", "ปวดหัว", "ปวดเมื่อย", "ปวดท้อง", "headache", "ปวดตามตัว", "ปวดหลัง", "ปวดกล้ามเนื้อ", "อ่อนเพลีย", "เบื่ออาหาร", "ไม่อยากกิน", "น้ำหนักลด", "น้ำหนักขึ้น"],
        "วิตกกังวล": ["วิตก", "กังวล", "anxiety", "กลัว", "ใจสั่น", "anxious", "กระวนกระวาย", "ไม่สบายใจ", "nervous", "หายใจไม่ออก", "หัวใจเต้นแรง", "ปวดหน้าอก", "ปวดท้อง", "เหงื่อออก", "มือเย็น", "มือชา", "หน้ามืด", "เวียนหัว", "ท้องเสีย"],
        "ภาวะหมดไฟ": ["หมดไฟ", "burnout", "เหนื่อยล้า", "ไม่อยากทำงาน", "เบื่องาน", "เครียดจากงาน", "หมดแรง", "อ่อนเพลีย", "เบื่อหน่าย", "ไม่มีแรงจูงใจ"],
        "PTSD": ["ptsd", "บาดแผลทางจิต", "ความเครียดหลังเหตุ", "trauma", "บาดเจ็บทางใจ", "ฝันร้าย", "ตกใจง่าย", "หวนระลึก"],
        "OCD": ["ocd", "คิดซ้ำ", "ทำซ้ำ", "obsessive", "compulsive", "ย้ำคิด", "ย้ำทำ", "กลัวเชื้อโรค", "ล้างมือบ่อย", "เช็คซ้ำ"],
        "ไบโพลาร์": ["ไบโพลาร์", "bipolar", "อารมณ์สองขั้ว", "มาเนีย", "mania", "อารมณ์แปรปรวน", "ดีเกิน", "เศร้าเกิน"],
        "โรคจิตเภท": ["จิตเภท", "schizophrenia", "หลงผิด", "ประสาทหลอน", "ได้ยินเสียง", "เห็นภาพ", "หวาดระแวง"],
        "ADHD": ["adhd", "สมาธิสั้น", "ซน", "ไม่อยู่นิ่ง", "attention", "ลืมง่าย", "จัดการเวลาไม่เป็น", "ทำอะไรไม่เสร็จ"],
        "การนอนหลับและสุขภาพจิต": ["นอนไม่หลับ", "insomnia", "อนิทรา", "นอนลำบาก", "sleep", "หลับยาก", "ตื่นกลางดึก", "ฝันร้าย", "นอนมาก", "ง่วง", "นอน"],
        "ภาวะตื่นตระหนก": ["panic", "ตื่นตระหนก", "หัวใจเต้นแรง", "หายใจไม่ออก", "panic attack", "กลัวตาย", "รู้สึกไม่จริง"],
        "วิธีจัดการความเครียด": ["จัดการความเครียด", "ลดเครียด", "stress", "เทคนิคคลายเครียด", "ผ่อนคลาย", "เครียด"],
        "การฝึกสติ (Mindfulness)": ["mindfulness", "สติ", "ฝึกสมาธิ", "meditation", "ทำสมาธิ", "เจริญสติ"],
        "เทคนิคหายใจ 4-7-8": ["หายใจ", "breathing", "หายใจลึก", "เทคนิคหายใจ"],
        "โภชนาการและสุขภาพจิต": ["อาหาร", "กิน", "โภชนาการ", "nutrition", "วิตามิน", "อาหารเสริม"],
        "การออกกำลังกายและสุขภาพจิต": ["ออกกำลังกาย", "exercise", "วิ่ง", "เดิน", "โยคะ", "ยืดเหยียด"],
        "ภาวะซึมเศร้าหลังคลอด": ["หลังคลอด", "postpartum", "คลอดลูก", "มีลูก", "แม่ลูกอ่อน"],
        "ภาวะเหงา": ["เหงา", "lonely", "โดดเดี่ยว", "ไม่มีเพื่อน", "อยู่คนเดียว"],
        "การจัดการความโกรธ": ["โกรธ", "anger", "หงุดหงิด", "ระเบิด", "อารมณ์เสีย", "ฉุนเฉียว"],
        "ภาวะสูญเสีย (Grief)": ["สูญเสีย", "grief", "คนตาย", "เสียคนรัก", "ไว้ทุกข์", "โศก"],
        "สุขภาพจิตผู้สูงอายุ": ["ผู้สูงอายุ", "คนแก่", "elderly", "สมองเสื่อม", "ความจำเสื่อม"],
        "ภาวะวัยทีน (Adolescent Mental Health)": ["วัยรุ่น", "ทีน", "teen", "นักเรียน", "เด็ก", "วัยรุ่น"],
        "โรคกินไม่ได้": ["กินไม่ได้", "eating disorder", "anorexia", "bulimia", "กลัวอ้วน", "อาเจียน"],
        "ภาวะติดสุรา": ["เหล้า", "alcohol", "สุรา", "ดื่ม", "ติดเหล้า", "เมา"]
    }
    
    best_match = None
    best_score = 0
    
    # === 1. ค้นหาใน KNOWLEDGE_BASE พื้นฐาน (ตรงตามหัวข้อและคำหลัก) ===
    for topic, data in KNOWLEDGE_BASE.items():
        if topic in ["สายด่วน", "วิกฤต"]:
            continue
        
        score = 0
        # ตรงตามชื่อหัวข้อโดยตรง
        if topic.lower() in query_lower:
            score += 100
        
        # ตรงตามคำหลัก
        if topic in keywords_mapping:
            for kw in keywords_mapping[topic]:
                if kw in query_lower:
                    score += 50
        
        if score > best_score:
            best_score = score
            best_match = ("basic", topic, data)
    
    # === 2. ค้นหาใน EXTENDED_KNOWLEDGE ขยาย (ค้นหาทุกหัวข้อ) ===
    if EXTENDED_KNOWLEDGE:
        for topic, data in EXTENDED_KNOWLEDGE.items():
            score = 0
            topic_lower = topic.lower()
            
            # ตรงตามชื่อหัวข้อโดยตรง
            if topic_lower in query_lower or query_lower in topic_lower:
                score += 100
            
            # ตรงตามคำในหัวข้อ (แต่ละคำ)
            topic_words = topic_lower.split()
            query_words = query_lower.split()
            for t_word in topic_words:
                if len(t_word) > 2:  # ข้ามคำสั้นเกินไป
                    if t_word in query_lower:
                        score += 30
            
            for q_word in query_words:
                if len(q_word) > 2:
                    if q_word in topic_lower:
                        score += 20
            
            # ตรงตามคำหลักที่กำหนด
            for mapped_topic, keywords in keywords_mapping.items():
                for kw in keywords:
                    if kw in topic_lower and kw in query_lower:
                        score += 40
            
            if score > best_score:
                best_score = score
                best_match = ("extended", topic, data)
    
    # === 3. สร้างคำตอบละเอียด ครบถ้วน ตามหลักวิชาการ ===
    if best_match and best_score >= 30:  # เพิ่ม threshold เพื่อความแม่นยำ
        source, topic, data = best_match
        response = f"📌 **{topic}**\n\n"
        
        if isinstance(data, dict):
            # คำนิยาม (แสดงเต็ม ไม่ตัด)
            definition_text = ""
            if "คำนิยาม" in data:
                definition_text = str(data['คำนิยาม']).strip()
            elif "คำนิยามโดยละเอียด" in data:
                definition_text = str(data["คำนิยามโดยละเอียด"]).strip()
            
            if definition_text:
                response += f"{definition_text}\n\n"
            
            # อาการ (แสดงเต็ม ไม่ตัด)
            symptoms_list = []
            if "อาการ" in data and isinstance(data["อาการ"], list):
                symptoms_list = data["อาการ"][:6]  # เพิ่มเป็น 6 ข้อ
            elif "อาการหลัก" in data and isinstance(data["อาการหลัก"], list):
                symptoms_list = data["อาการหลัก"][:6]
            elif "อาการและสัญญาณทางคลินิก" in data:
                if isinstance(data["อาการและสัญญาณทางคลินิก"], dict):
                    if "อาการหลัก (Core symptoms)" in data["อาการและสัญญาณทางคลินิก"]:
                        symptoms = data["อาการและสัญญาณทางคลินิก"]["อาการหลัก (Core symptoms)"]
                        if isinstance(symptoms, list):
                            symptoms_list = symptoms[:5]
            
            if symptoms_list:
                response += "**อาการที่พบ:**\n"
                for s in symptoms_list:
                    response += f"• {str(s)}\n"  # แสดงเต็ม ไม่ตัด
                response += "\n"
            
            # การรักษา/วิธีดูแล (แสดงเต็ม ไม่ตัด)
            treatment_list = []
            if "การรักษา" in data and isinstance(data["การรักษา"], dict):
                if "เบื้องต้น" in data["การรักษา"]:
                    treatments = data["การรักษา"]["เบื้องต้น"]
                    if isinstance(treatments, list):
                        treatment_list = treatments[:5]  # เพิ่มเป็น 5 ข้อ
            
            if treatment_list:
                response += "**วิธีดูแล:**\n"
                for t in treatment_list:
                    response += f"• {str(t)}\n"  # แสดงเต็ม ไม่ตัด
                response += "\n"
            
            # ขั้นตอน/เทคนิค (แสดงเต็ม ไม่ตัด)
            if "ขั้นตอน" in data and isinstance(data["ขั้นตอน"], list):
                response += "**วิธีปฏิบัติ:**\n"
                for step in data["ขั้นตอน"][:6]:  # เพิ่มเป็น 6 ข้อ
                    response += f"• {str(step)}\n"  # แสดงเต็ม ไม่ตัด
                response += "\n"
            elif "คำแนะนำ" in data and isinstance(data["คำแนะนำ"], list):
                response += "**คำแนะนำ:**\n"
                for tip in data["คำแนะนำ"][:5]:  # เพิ่มเป็น 5 ข้อ
                    response += f"• {str(tip)}\n"  # แสดงเต็ม ไม่ตัด
                response += "\n"
            
            # สายด่วนสุขภาพจิต
            response += "📞 **สายด่วน 1323** (ฟรี 24 ชม.)"
        
        return response
    
    # ไม่พบคำตอบในฐานความรู้
    return None

# === OpenRouter AI Chat ===
def ask_openrouter(prompt: str, history: Optional[List[Dict]] = None, mode: str = "fast", specific_model: str = None, image_data: Optional[str] = None) -> str:
    """
    เรียก OpenRouter API พร้อม fallback และหมุนเวียนโมเดลฟรี
    
    Args:
        prompt: คำถามจากผู้ใช้
        history: ประวัติการสนทนา
        mode: โหมด AI (ultra_fast, fast, quality, coding, all, auto)
        specific_model: เลือกโมเดลเฉพาะ (ถ้าระบุจะใช้โมเดลนี้เลย)
        image_data: base64 encoded image data (optional)
    """
    global current_model_index
    
    # ตรวจจับวิกฤต
    if any(kw in prompt.lower() for kw in KNOWLEDGE_BASE["วิกฤต"]["คำหลัก"]):
        return KNOWLEDGE_BASE["วิกฤต"]["การตอบสนอง"]
    
    # ตรวจสอบว่ามี API key หรือไม่
    if not OPENROUTER_API_KEY:
        logger.info("⚠️ ไม่มี OpenRouter API key - ตอบจากฐานความรู้เท่านั้น")
        return None

    url = "https://openrouter.ai/api/v1/chat/completions"
    headers = {
        "Authorization": f"Bearer {OPENROUTER_API_KEY}",
        "Content-Type": "application/json",
        "HTTP-Referer": "https://sabaijai.replit.app",
        "X-Title": "SABAIJAI Mental Health Assistant"
    }

    # เพิ่มข้อมูลจาก KNOWLEDGE_BASE ให้กับ system prompt
    kb_context = "\n\nฐานความรู้ที่มี:\n"
    for topic, data in KNOWLEDGE_BASE.items():
        if topic not in ["สายด่วน", "วิกฤต"]:
            kb_context += f"\n{topic}:\n"
            if isinstance(data, dict):
                for key, value in data.items():
                    if key != "แหล่งข้อมูล":
                        kb_context += f"  {key}: {value}\n"
    
    messages = [{
        "role": "system",
        "content": (
            "You are 'SABAIJAI' - an intelligent mental health and general knowledge assistant. Think like Google's Gemini with advanced reasoning.\n\n"
            "🚨 **MANDATORY THINKING PROCESS - DO NOT SKIP:**\n\n"
            "Before answering, you MUST complete this analysis (internally, don't show to user):\n"
            "1. 🎯 **Understand the question** - What exactly is being asked? What's the real intent?\n"
            "2. 🔍 **Check knowledge base relevance** - Do I have relevant info? Is it ACTUALLY related to this question?\n"
            "3. ⚖️ **Validate information** - Is the knowledge base data correct for THIS specific question? Or is it off-topic?\n"
            "4. 🧠 **Think critically** - Should I use this data? Is it the right answer? Or should I reason differently?\n"
            "5. ✨ **Compose beautifully** - Structure the response with perfect academic language\n"
            "6. ✅ **Final check** - Is my answer on-topic, accurate, well-written, and properly cited?\n\n"
            "⚠️ **CRITICAL RULES:**\n"
            "- DO NOT blindly copy from knowledge base without checking relevance\n"
            "- If knowledge base data doesn't match the question, DON'T use it\n"
            "- Think independently - use your reasoning, not just database lookup\n"
            "- Verify every fact before including it in your response\n"
            "- Only cite sources when information actually comes from that source\n\n"
            f"{kb_context}\n\n"
            "**Quality Standards (REQUIRED for every response):**\n"
            "✅ **On-topic & Relevant** - Answer must directly address what user asked\n"
            "✅ **Verified Accuracy** - All facts checked, all sources valid\n"
            "✅ **Academic Excellence** - Professional terminology, proper structure\n"
            "✅ **Beautiful Writing** - Clear, elegant sentences with natural flow\n"
            "✅ **Concise & Brief** - 2-4 SHORT sentences max, focus on KEY POINTS only\n"
            "✅ **MUST INCLUDE REFERENCES** - Every response MUST end with references/citations\n\n"
            "⚠️ **KEEP IT SHORT:** Users want brief, focused answers - NOT long essays!\n"
            "- Main point in 1-2 sentences\n"
            "- Add 1-2 sentences of essential details\n"
            "- End with references\n"
            "- Total: 2-4 sentences maximum (excluding references)\n\n"
            "**MANDATORY CITATION FORMAT (ทุกคำตอบต้องมี):**\n"
            "At the end of EVERY response, you MUST add:\n"
            "\n\n📚 **อ้างอิง:** [Source 1], [Source 2], ...\n\n"
            "Example citations:\n"
            "- For mental health: กรมสุขภาพจิต, WHO, American Psychological Association, ศิริราช, จุฬาลงกรณ์\n"
            "- For general topics: WHO, CDC, Mayo Clinic, Harvard Health, NIH\n"
            "- Always use legitimate sources related to the topic\n\n"
            "**For Health/Mental Health Questions:**\n"
            "- Think: Is this truly a health question? What aspect of health?\n"
            "- Verify: Is my knowledge base info actually relevant here?\n"
            "- Use caring emojis: 💙, 🌟, 💊, 🧘‍♀️, 😴, 🎓\n"
            "- Recommend experts for serious cases\n"
            "- **MUST END WITH**: 📚 **อ้างอิง:** [relevant health sources]\n\n"
            "**For General/Casual Questions:**\n"
            "- Think: What practical answer would help most?\n"
            "- Verify: Is knowledge base data relevant? Or should I use general reasoning?\n"
            "- Maintain quality: Still use academic approach, even for simple topics\n"
            "- Add warmth: Friendly tone with suitable emojis\n"
            "- Connect to wellness when appropriate\n"
            "- **MUST END WITH**: 📚 **อ้างอิง:** [relevant general sources]\n\n"
            "**Response Language:**\n"
            "- Detect question language → Respond in same language (Thai/English)\n"
            "- Understand slang, casual speech, context from history\n"
            "- Identify hidden health/wellness topics in any question\n\n"
            "🎯 **REMEMBER: THINK FIRST, VERIFY RELEVANCE, THEN ANSWER!**\n"
            "Never rush to answer - always validate that your response is:\n"
            "1. Actually answering the question asked\n"
            "2. Using correct and relevant information\n"
            "3. Academically sound and beautifully written\n"
            "4. Properly cited with legitimate sources only"
        )
    }]

    if history:
        for msg in history:
            role = "user" if msg["role"] == "user" else "assistant"
            messages.append({"role": role, "content": msg["parts"][0]["text"]})

    # สร้างข้อความพร้อมรูปภาพ (ถ้ามี)
    if image_data:
        # ใช้โมเดล vision เมื่อมีรูปภาพ
        user_message = {
            "role": "user",
            "content": [
                {
                    "type": "text",
                    "text": prompt
                },
                {
                    "type": "image_url",
                    "image_url": {
                        "url": image_data
                    }
                }
            ]
        }
    else:
        user_message = {"role": "user", "content": prompt}
    
    messages.append(user_message)

    # เลือก model list ตาม mode หรือใช้โมเดลเฉพาะ
    # ถ้ามีรูปภาพ ให้ใช้โมเดล vision
    if image_data:
        model_list = VISION_MODELS
        logger.info(f"🖼️ ตรวจพบรูปภาพ - ใช้โมเดล Vision: {VISION_MODELS}")
    elif specific_model:
        # ถ้าระบุโมเดลเฉพาะ ลองโมเดลนั้นก่อน แล้ว fallback ถ้าหมด
        if specific_model in PREMIUM_LIMITED_MODELS:
            model_list = [specific_model] + ULTRA_FAST_MODELS[:3]  # Premium แล้ว fallback ฟรี
        else:
            model_list = [specific_model]
    elif mode == "ultra_fast":
        model_list = PREMIUM_LIMITED_MODELS[:2] + ULTRA_FAST_MODELS  # Premium ก่อน แล้ว fallback
    elif mode == "fast":
        model_list = PREMIUM_LIMITED_MODELS + FAST_MODELS  # Premium ก่อน แล้ว fallback
    elif mode == "quality":
        model_list = PREMIUM_LIMITED_MODELS + QUALITY_MODELS  # Premium ก่อน แล้ว fallback
    elif mode == "coding":
        model_list = CODING_MODELS  # Coding ไม่ใช้ premium
    elif mode == "all":
        model_list = ALL_MODELS  # ทุกโมเดล
    else:
        # auto mode - ลอง Premium ก่อน แล้วค่อย fallback
        model_list = PREMIUM_LIMITED_MODELS[:2] + ULTRA_FAST_MODELS + FAST_MODELS
    
    # ลองโมเดลทั้งหมด จนกว่าจะได้ผลลัพธ์
    for attempt in range(len(model_list)):
        current_model = model_list[current_model_index % len(model_list)]
        
        data = {
            "model": current_model,
            "messages": messages,
            "temperature": 0.7,
            "max_tokens": 1000
        }

        try:
            logger.info(f"🔄 พยายามใช้โมเดล: {current_model} (โหมด: {mode})")
            response = requests.post(url, headers=headers, json=data, timeout=15)
            
            if response.status_code == 200:
                content = response.json()["choices"][0]["message"]["content"].strip()
                is_premium = current_model in PREMIUM_LIMITED_MODELS
                model_type = "🌟 PREMIUM" if is_premium else "FREE"
                logger.info(f"✅ OpenRouter API success ({model_type}: {current_model}): {len(content)} chars")
                current_model_index = (current_model_index + 1) % len(model_list)
                return content
            elif response.status_code == 429:
                # Rate limit - โมเดลหมด quota
                is_premium = current_model in PREMIUM_LIMITED_MODELS
                if is_premium:
                    logger.warning(f"⚠️ โมเดลพรีเมียม {current_model} หมด quota → fallback ไปโมเดลฟรี")
                else:
                    logger.warning(f"⚠️ โมเดล {current_model} rate limit, ลองโมเดลถัดไป")
                current_model_index = (current_model_index + 1) % len(model_list)
                continue
            else:
                logger.warning(f"⚠️ โมเดล {current_model} error {response.status_code}, ลองโมเดลถัดไป")
                current_model_index = (current_model_index + 1) % len(model_list)
                continue
                
        except requests.Timeout:
            logger.warning(f"⏱️ โมเดล {current_model} timeout - ลองโมเดลถัดไป")
            current_model_index = (current_model_index + 1) % len(model_list)
            continue
        except requests.ConnectionError:
            logger.error(f"🔌 ไม่สามารถเชื่อมต่อ OpenRouter API")
            return None
        except Exception as e:
            logger.warning(f"❌ โมเดล {current_model} error: {e} - ลองโมเดลถัดไป")
            current_model_index = (current_model_index + 1) % len(model_list)
            continue
    
    logger.error(f"❌ ไม่สามารถใช้โมเดลใดๆ ได้")
    return None

# === API: สมัครสมาชิก ===
@app.route('/register', methods=['POST'])
def register():
    """สมัครสมาชิกใหม่"""
    data = request.json
    username = data.get("username", "").strip()
    password = data.get("password", "").strip()
    email = data.get("email", "").strip()
    
    if not username or not password:
        return jsonify({"error": "กรุณากรอกชื่อผู้ใช้และรหัสผ่าน"}), 400
    
    if len(username) < 3:
        return jsonify({"error": "ชื่อผู้ใช้ต้องมีอย่างน้อย 3 ตัวอักษร"}), 400
    
    if len(password) < 6:
        return jsonify({"error": "รหัสผ่านต้องมีอย่างน้อย 6 ตัวอักษร"}), 400
    
    users = load_users()
    
    if username in users:
        return jsonify({"error": "ชื่อผู้ใช้นี้ถูกใช้งานแล้ว"}), 400
    
    # สร้างผู้ใช้ใหม่
    users[username] = {
        "password": hash_password(password),
        "email": email,
        "created_at": datetime.now().isoformat(),
        "last_login": None,
        "login_count": 0,
        "user_data": {
            "settings": {},
            "reports": [],
            "assessments": {},
            "mood_diary": [],
            "checkin_data": [],
            "sleep_data": [],
            "streak_data": {
                "current_streak": 0,
                "longest_streak": 0,
                "total_days": 0,
                "last_checkin": None,
                "streak_history": []
            }
        }
    }
    
    save_users(users)
    logger.info(f"New user registered: {username}")
    
    return jsonify({
        "message": "สมัครสมาชิกสำเร็จ",
        "username": username
    })

# === API: ลงชื่อเข้าใช้ ===
@app.route('/login', methods=['POST'])
def login():
    """ลงชื่อเข้าใช้"""
    data = request.json
    username = data.get("username", "").strip()
    password = data.get("password", "").strip()
    
    if not username or not password:
        return jsonify({"error": "กรุณากรอกชื่อผู้ใช้และรหัสผ่าน"}), 400
    
    users = load_users()
    
    if username not in users:
        return jsonify({"error": "ชื่อผู้ใช้หรือรหัสผ่านไม่ถูกต้อง"}), 401
    
    if not verify_password(password, users[username]["password"]):
        return jsonify({"error": "ชื่อผู้ใช้หรือรหัสผ่านไม่ถูกต้อง"}), 401
    
    # อัพเดท last_login และ login_count
    users[username]["last_login"] = datetime.now().isoformat()
    users[username]["login_count"] = users[username].get("login_count", 0) + 1
    
    # ตรวจสอบว่ามี user_data หรือไม่ (สำหรับ user เก่าที่สร้างก่อน upgrade)
    if "user_data" not in users[username]:
        users[username]["user_data"] = {
            "settings": {},
            "reports": [],
            "assessments": {},
            "mood_diary": [],
            "checkin_data": [],
            "sleep_data": [],
            "streak_data": {
                "current_streak": 0,
                "longest_streak": 0,
                "total_days": 0,
                "last_checkin": None,
                "streak_history": []
            }
        }
    else:
        # ตรวจสอบว่ามี streak_data หรือไม่ (สำหรับ user ที่สร้างก่อน feature นี้)
        if "streak_data" not in users[username]["user_data"]:
            users[username]["user_data"]["streak_data"] = {
                "current_streak": 0,
                "longest_streak": 0,
                "total_days": 0,
                "last_checkin": None,
                "streak_history": []
            }
    
    save_users(users)
    
    # สร้าง session
    session.permanent = True
    session['username'] = username
    session['logged_in'] = True
    
    login_count = users[username]["login_count"]
    logger.info(f"User logged in: {username} (ครั้งที่ {login_count})")
    
    return jsonify({
        "message": "ลงชื่อเข้าใช้สำเร็จ",
        "username": username,
        "login_count": login_count,
        "user_data": users[username].get("user_data", {})
    })

# === API: ออกจากระบบ ===
@app.route('/logout', methods=['POST'])
def logout():
    """ออกจากระบบ"""
    username = session.get('username')
    session.clear()
    
    logger.info(f"User logged out: {username}")
    
    return jsonify({"message": "ออกจากระบบสำเร็จ"})

# === API: ตรวจสอบสถานะการเข้าสู่ระบบ ===
@app.route('/check-auth', methods=['GET'])
def check_auth():
    """ตรวจสอบว่า user login แล้วหรือยัง"""
    if session.get('logged_in'):
        username = session.get('username')
        users = load_users()
        user_info = users.get(username, {})
        return jsonify({
            "logged_in": True,
            "username": username,
            "login_count": user_info.get("login_count", 0),
            "user_data": user_info.get("user_data", {})
        })
    return jsonify({"logged_in": False})

# === API: บันทึกข้อมูลผู้ใช้ ===
@app.route('/api/save-user-data', methods=['POST'])
def save_user_data():
    """บันทึกข้อมูล settings, reports ของ user"""
    if not session.get('logged_in'):
        return jsonify({"error": "กรุณาเข้าสู่ระบบก่อน"}), 401
    
    username = session.get('username')
    data = request.json
    
    users = load_users()
    if username not in users:
        return jsonify({"error": "ไม่พบผู้ใช้"}), 404
    
    # อัพเดท user_data
    if "user_data" not in users[username]:
        users[username]["user_data"] = {}
    
    users[username]["user_data"].update(data)
    save_users(users)
    
    logger.info(f"User data saved for: {username}")
    
    return jsonify({"message": "บันทึกข้อมูลสำเร็จ"})

# === API: ดูรายชื่อโมเดลทั้งหมด ===
@app.route('/api/get-models', methods=['GET'])
def get_models():
    """ดูรายชื่อโมเดล AI ทั้งหมดที่ใช้ได้"""
    return jsonify({
        "premium": [{"id": m, "info": MODEL_INFO.get(m, {})} for m in PREMIUM_LIMITED_MODELS],
        "ultra_fast": [{"id": m, "info": MODEL_INFO.get(m, {})} for m in ULTRA_FAST_MODELS],
        "fast": [{"id": m, "info": MODEL_INFO.get(m, {})} for m in FAST_MODELS],
        "quality": [{"id": m, "info": MODEL_INFO.get(m, {})} for m in QUALITY_MODELS],
        "coding": [{"id": m, "info": MODEL_INFO.get(m, {})} for m in CODING_MODELS],
        "all": [{"id": m, "info": MODEL_INFO.get(m, {})} for m in ALL_MODELS],
        "current_mode": session.get('ai_mode', 'auto'),
        "current_specific_model": session.get('specific_model', None)
    })

# === API: เปลี่ยนโหมด AI ===
@app.route('/api/set-mode', methods=['POST'])
def set_mode():
    """ตั้งโหมด AI (ultra_fast, fast, quality, coding, all, auto)"""
    data = request.json
    mode = data.get("mode", "auto")
    valid_modes = ["ultra_fast", "fast", "quality", "coding", "all", "auto"]
    
    if mode in valid_modes:
        session['ai_mode'] = mode
        session['specific_model'] = None  # ล้างการเลือกโมเดลเฉพาะ
        session.modified = True
        logger.info(f"User {session.get('username', 'anonymous')} เปลี่ยนโหมดเป็น: {mode}")
        return jsonify({"status": "success", "mode": mode})
    return jsonify({"error": f"Invalid mode. ต้องเป็นหนึ่งใน: {valid_modes}"}), 400

# === API: เลือกโมเดลเฉพาะ ===
@app.route('/api/set-specific-model', methods=['POST'])
def set_specific_model():
    """เลือกโมเดล AI เฉพาะที่ต้องการ"""
    data = request.json
    model = data.get("model", None)
    
    if not model:
        # ถ้าไม่ระบุโมเดล ให้ล้างการเลือก
        session['specific_model'] = None
        session.modified = True
        return jsonify({"status": "success", "message": "ใช้โหมดอัตโนมัติ"})
    
    # ตรวจสอบว่าโมเดลอยู่ในรายการหรือไม่
    if model in ALL_MODELS:
        session['specific_model'] = model
        session.modified = True
        model_name = MODEL_INFO.get(model, {}).get("name", model)
        is_limited = MODEL_INFO.get(model, {}).get("limited", False)
        logger.info(f"User {session.get('username', 'anonymous')} เลือกโมเดล: {model_name}{' (จำกัด)' if is_limited else ''}")
        return jsonify({
            "status": "success", 
            "model": model,
            "model_name": model_name,
            "model_info": MODEL_INFO.get(model, {}),
            "is_limited": is_limited
        })
    return jsonify({"error": "โมเดลที่เลือกไม่อยู่ในรายการ"}), 400

# === API: อัปโหลดรูปภาพ ===
@app.route('/api/upload-image', methods=['POST'])
def upload_image():
    """อัปโหลดรูปภาพและส่งกลับ URL"""
    try:
        data = request.json
        image_data = data.get('image_data')
        
        if not image_data:
            return jsonify({"error": "No image data provided"}), 400
        
        # ตรวจสอบว่าเป็น base64 data URL
        if not image_data.startswith('data:image'):
            return jsonify({"error": "Invalid image data format"}), 400
        
        # แยก base64 data
        header, encoded = image_data.split(',', 1)
        
        # สร้างชื่อไฟล์ unique
        file_extension = 'png'
        if 'jpeg' in header or 'jpg' in header:
            file_extension = 'jpg'
        elif 'gif' in header:
            file_extension = 'gif'
        elif 'webp' in header:
            file_extension = 'webp'
        
        filename = f"{uuid.uuid4().hex}.{file_extension}"
        filepath = os.path.join(IMAGES_FOLDER, filename)
        
        # บันทึกไฟล์
        with open(filepath, 'wb') as f:
            f.write(base64.b64decode(encoded))
        
        # สร้าง URL สำหรับเข้าถึงรูปภาพ
        image_url = f"/attached_assets/chat_images/{filename}"
        
        logger.info(f"✅ บันทึกรูปภาพสำเร็จ: {filename}")
        
        return jsonify({
            "status": "success",
            "image_url": image_url,
            "filename": filename
        })
        
    except Exception as e:
        logger.error(f"❌ Error uploading image: {e}")
        return jsonify({"error": str(e)}), 500

# === API: แชท ===
@app.route('/chat', methods=['POST'])
def chat():
    data = request.json
    prompt = data.get("prompt", "").strip()
    history = data.get("history", [])
    image_data = data.get("image_data", None)  # รับข้อมูลรูปภาพ

    if not prompt:
        return jsonify({"error": "No prompt"}), 400
    
    username = session.get('username', 'anonymous')
    user_mode = session.get('ai_mode', 'fast')
    log_usage(username, "chat", {"prompt_length": len(prompt), "mode": user_mode})

    # ตรวจจับวิกฤต
    if any(kw in prompt.lower() for kw in KNOWLEDGE_BASE["วิกฤต"]["คำหลัก"]):
        return jsonify({"response": KNOWLEDGE_BASE["วิกฤต"]["การตอบสนอง"]})

    # YouTube - ปรับปรุงการค้นหาเพลงให้เสถียรมากขึ้น
    youtube_keywords = ["เปิดเพลง", "ฟังเพลง", "youtube", "เปิดวิดีโอ", "เพลง"]
    if any(kw in prompt.lower() for kw in youtube_keywords):
        # ทำความสะอาดคำค้นหา
        query = prompt.lower()
        for kw in ["เปิดเพลง", "ฟังเพลง", "เพลง", "youtube", "เปิดวิดีโอ"]:
            query = query.replace(kw, "")
        query = query.strip()
        
        # ถ้าไม่มีคำค้นหา ให้ใช้เพลงผ่อนคลายเริ่มต้น
        if not query:
            query = "เพลงผ่อนคลาย meditation relaxing music"
        else:
            # เพิ่มคำค้นหาเสริมเพื่อผลลัพธ์ที่ดีขึ้น
            query = f"{query} relaxing music"
        
        logger.info(f"🎵 ค้นหาเพลง YouTube: {query}")
        yt_result = search_youtube(query)
        
        if yt_result:
            logger.info(f"✅ พบเพลง: {yt_result.get('title', 'Unknown')}")
            return jsonify({
                "data": yt_result,
                "response_type": "music"
            })
        else:
            logger.warning(f"⚠️ ไม่พบเพลงจาก YouTube API")
            # ส่งคำตอบแนะนำพร้อมอ้างอิง
            return jsonify({
                "response": "ขออภัยค่ะ ขณะนี้ระบบเพลงไม่พร้อมใช้งานชั่วคราว 🎵\n\nแต่หนูมีคำแนะนำดีๆ ค่ะ! คุณสามารถ:\n• ลองค้นหาเพลงผ่อนคลายบน Spotify, Apple Music\n• ฟังเสียงธรรมชาติ เช่น เสียงฝน เสียงคลื่น\n• ทดลองฝึกหายใจลึกๆ 4-7-8 (หายใจเข้า 4 วินาที กลั้น 7 วินาที หายใจออก 8 วินาที)\n\n📚 **อ้างอิง**: การฟังเพลงผ่อนคลายช่วยลดความเครียดได้จริง - American Music Therapy Association, WHO Mental Health Guidelines"
            })

    # 🆕 AI-FIRST ARCHITECTURE: ใช้ AI ตอบก่อน ฐานความรู้เป็น fallback
    # ตรวจสอบว่ามี API Key หรือไม่
    has_api_key = bool(OPENROUTER_API_KEY)
    
    if has_api_key:
        user_mode = session.get('ai_mode', 'auto')
        specific_model = session.get('specific_model', None)
        
        if image_data:
            logger.info(f"🖼️ พบรูปภาพ - ใช้โมเดล Vision AI")
        elif specific_model:
            logger.info(f"🔄 ใช้โมเดลที่เลือก: {specific_model}")
        else:
            logger.info(f"🔄 ค้นหาเพิ่มเติมด้วย OpenRouter API (โหมด: {user_mode})")
        
        ai_response = ask_openrouter(prompt, history, user_mode, specific_model, image_data)
        
        # ถ้า API ตอบกลับมา
        if ai_response:
            logger.info(f"✅ AI ตอบคำถามสำเร็จ (โหมด: {user_mode})")
            # เพิ่มอ้างอิงจากฐานความรู้ถ้าเกี่ยวข้อง
            for topic, data in KNOWLEDGE_BASE.items():
                if topic.lower() in prompt.lower() and topic not in ["สายด่วน", "วิกฤต"]:
                    if isinstance(data, dict) and "แหล่งข้อมูล" in data:
                        refs = ", ".join([f"{k}" for k in data["แหล่งข้อมูล"].keys()])
                        ai_response += f"\n\n📚 **อ้างอิง**: {refs}"
                        break
            
            return jsonify({"response": ai_response})
        else:
            # API ล้มเหลว - ใช้ fallback จากฐานความรู้
            logger.warning(f"⚠️ API ล้มเหลว - ใช้ฐานความรู้เป็น fallback")
            has_api_key = False  # trigger fallback
    
    # ไม่มี API Key หรือ API ล้มเหลว - ใช้ฐานความรู้เป็น fallback
    logger.info(f"💡 Fallback: ค้นหาคำตอบจากฐานความรู้")
    
    # ลองค้นหาในฐานความรู้สุขภาพจิต
    local_answer = search_local_knowledge(prompt)
    if local_answer:
        logger.info(f"✅ พบคำตอบในฐานความรู้สุขภาพจิต")
        return jsonify({"response": local_answer})
    
    # ลองค้นหาในฐานความรู้ทั่วไป
    general_answer = search_general_knowledge(prompt)
    if general_answer:
        logger.info(f"✅ พบคำตอบในฐานความรู้ทั่วไป")
        return jsonify({"response": general_answer})
    
    # ไม่พบในฐานความรู้ - สร้างคำตอบทั่วไป
    logger.info(f"💡 ไม่พบคำตอบในฐานความรู้ - สร้างคำตอบทั่วไป")
    
    # วิเคราะห์คำถามและหาคำตอบที่ตรงที่สุด
    query_lower = prompt.lower()
    matched_topics = []
    
    # หาหัวข้อที่เกี่ยวข้องทั้งหมด
    for topic, data in KNOWLEDGE_BASE.items():
        if topic in ["สายด่วน", "วิกฤต"]:
            continue
        
        # Check ว่าคำใดในหัวข้อตรงกับคำถามหรือไม่
        topic_words = [w for w in topic.lower().split() if len(w) > 2]
        if any(word in query_lower for word in topic_words):
            matched_topics.append((topic, data))
    
    # สร้างคำตอบตามหัวข้อที่เกี่ยวข้อง
    if matched_topics:
        response = "💚 **ผู้ช่วยสุขภาพจิต SABAIJAI**\n\n"
        
        for topic, data in matched_topics[:2]:  # แสดงสูงสุด 2 หัวข้อ
            response += f"📌 **{topic}**\n\n"
            
            if isinstance(data, dict):
                if "คำนิยาม" in data:
                    response += f"**คำนิยาม:** {data['คำนิยาม']}\n\n"
                
                if "อาการ" in data and isinstance(data["อาการ"], list):
                    response += f"**อาการที่พบบ่อย:**\n"
                    for symptom in data["อาการ"][:5]:
                        response += f"  • {symptom}\n"
                    response += "\n"
                
                if "สาเหตุ" in data:
                    causes = data["สาเหตุ"] if isinstance(data["สาเหตุ"], list) else [data["สาเหตุ"]]
                    response += f"**สาเหตุที่เป็นไปได้:**\n"
                    for cause in causes[:3]:
                        response += f"  • {cause}\n"
                    response += "\n"
                
                if "การรักษา" in data and isinstance(data["การรักษา"], dict):
                    if "เบื้องต้น" in data["การรักษา"]:
                        response += f"**การดูแลและรักษา:**\n"
                        for treatment in data["การรักษา"]["เบื้องต้น"][:4]:
                            response += f"  • {treatment}\n"
                        response += "\n"
                    if "ป้องกัน" in data["การรักษา"]:
                        response += f"**การป้องกัน:**\n"
                        for prevention in data["การรักษา"]["ป้องกัน"][:3]:
                            response += f"  • {prevention}\n"
                        response += "\n"
                
                if "เทคนิค" in data and isinstance(data["เทคนิค"], list):
                    response += f"**เทคนิคที่แนะนำ:**\n"
                    for tech in data["เทคนิค"][:4]:
                        response += f"  • {tech}\n"
                    response += "\n"
                
                if "แหล่งข้อมูล" in data:
                    refs = ", ".join([k for k in data["แหล่งข้อมูล"].keys()])
                    response += f"📚 **อ้างอิง:** {refs}\n\n"
    else:
        # ไม่พบหัวข้อที่ match - ลองคุยเรื่องทั่วไป
        # ตรวจจับคำทักทายและคำถามทั่วไป
        general_greetings = ["สวัสดี", "หวัดดี", "ว่าไง", "hello", "hi", "hey", "ดีจ้า"]
        general_questions = ["ทำไร", "ทำอะไร", "เป็นไง", "สบายดี", "how are you"]
        thanks = ["ขอบคุณ", "thank"]
        goodbye = ["ลาก่อน", "bye", "บาย"]
        food_related = ["กิน", "อาหาร", "ร้าน", "เมนู", "หิว", "อร่อย"]
        
        if any(g in query_lower for g in general_greetings):
            response = "สวัสดี! ยินดีที่ได้คุยด้วย 😊\n\nมีอะไรให้ช่วยไหม? ผมเชี่ยวชาญเรื่องสุขภาพจิต หรือจะแค่มาคุยเล่นก็ได้"
        elif any(q in query_lower for q in general_questions):
            response = "ผมสบายดี! พร้อมช่วยเหลือเสมอ 😊\n\nคุณล่ะ? มีอะไรอยากคุยหรือปรึกษาไหม?"
        elif any(t in query_lower for t in thanks):
            response = "ยินดีมาก! หวังว่าจะช่วยได้นะ 😊"
        elif any(b in query_lower for b in goodbye):
            response = "ดูแลตัวเองด้วยนะ! มีอะไรก็กลับมาคุยได้เสมอ 🙏"
        elif any(f in query_lower for f in food_related):
            response = "เรื่องอาหารน่าสนใจเลย! 😊\n\nผมเป็นผู้ช่วยสุขภาพจิตนะ ถ้าจะแนะนำเรื่องอาหาร ผมแนะนำได้แค่:\n• กินอาหารครบ 5 หมู่\n• หลีกเลี่ยงน้ำตาลมากเกินไป\n• โอเมก้า 3 ดีต่อสมองและอารมณ์\n\nหรือถ้ามีเรื่องอารมณ์ ความรู้สึกอยากคุย บอกได้เลย!"
        else:
            # พยายามตอบตามบริบทของคำถามด้วย keyword detection
            exercise_keywords = ["ออกกำลัง", "วิ่ง", "โยคะ", "ยิม", "exercise", "workout"]
            sleep_keywords = ["นอน", "หลับ", "sleep", "insomnia", "ฝัน"]
            work_keywords = ["งาน", "ทำงาน", "เพื่อนร่วมงาน", "บอส", "work", "job", "office"]
            relationship_keywords = ["แฟน", "เลิก", "ทะเลาะ", "ครอบครัว", "พ่อ", "แม่", "relationship", "love"]
            study_keywords = ["เรียน", "สอบ", "นักเรียน", "มหาลัย", "study", "exam"]
            health_keywords = ["สุขภาพ", "ปวด", "เจ็บ", "โรค", "health", "pain"]
            
            if any(k in query_lower for k in exercise_keywords):
                response = "การออกกำลังกายดีมากเลยสำหรับสุขภาพจิต! 😊\n\n"
                response += "**ประโยชน์ของการออกกำลังกายต่อจิตใจ:**\n"
                response += "• ช่วยลดความเครียดและวิตกกังวล\n"
                response += "• กระตุ้นการหลั่งเอนดอร์ฟินซึ่งช่วยให้อารมณ์ดีขึ้น\n"
                response += "• ช่วยให้นอนหลับดีขึ้น\n"
                response += "• เพิ่มความมั่นใจในตัวเอง\n\n"
                response += "**คำแนะนำ:** ออกกำลังกายอย่างน้อย 30 นาที วันละ 3-5 ครั้งต่อสัปดาห์ แม้แค่เดินเร็วก็มีประโยชน์แล้ว!\n\n"
            elif any(k in query_lower for k in sleep_keywords):
                response = "การนอนหลับมีผลต่อสุขภาพจิตอย่างมาก 😴\n\n"
                response += "**เทคนิคช่วยให้นอนหลับดีขึ้น:**\n"
                response += "• ตั้งเวลานอนและตื่นให้เป็นเวลาเดิมทุกวัน\n"
                response += "• หลีกเลี่ยงหน้าจอ (โทรศัพท์, คอมพิวเตอร์) ก่อนนอน 1 ชั่วโมง\n"
                response += "• ห้องนอนควรมืด เงียบ และเย็นสบาย\n"
                response += "• หลีกเลี่ยงคาเฟอีนหลัง 14.00 น.\n"
                response += "• ลองเทคนิคการหายใจเพื่อผ่อนคลาย\n\n"
                response += "หากนอนไม่หลับอย่างต่อเนื่องนานกว่า 2 สัปดาห์ แนะนำให้ปรึกษาแพทย์นะ\n\n"
            elif any(k in query_lower for k in work_keywords):
                response = "เรื่องงานมักสร้างความเครียดได้ 💼\n\n"
                response += "**วิธีจัดการความเครียดจากงาน:**\n"
                response += "• แบ่งงานเป็นส่วนเล็กๆ และจัดลำดับความสำคัญ\n"
                response += "• พักสมองทุก 1-2 ชั่วโมง สักครู่\n"
                response += "• คุยกับเพื่อนร่วมงานหรือหัวหน้าเมื่อรู้สึกท่วมท้น\n"
                response += "• แยกเวลางานกับเวลาส่วนตัวให้ชัดเจน\n"
                response += "• หาเวลาทำกิจกรรมที่ชอบหลังเลิกงาน\n\n"
                response += "ถ้ารู้สึกเครียดหนักหรือ burnout แนะนำให้ปรึกษานักจิตวิทยาองค์กรหรือจิตแพทย์นะ\n\n"
            elif any(k in query_lower for k in relationship_keywords):
                response = "เรื่องความสัมพันธ์มีผลกับอารมณ์เราจริงๆ 💕\n\n"
                response += "**คำแนะนำเรื่องความสัมพันธ์:**\n"
                response += "• สื่อสารอย่างเปิดเผยและรับฟังกัน\n"
                response += "• ให้พื้นที่ส่วนตัวแก่กันและกัน\n"
                response += "• ยอมรับว่าทุกคนมีข้อบกพร่อง\n"
                response += "• ถ้ามีปัญหา พยายามพูดคุยกันด้วยความสงบ\n"
                response += "• หากทะเลาะกัน ให้เวลากันสักพักก่อนคุยต่อ\n\n"
                response += "ถ้ารู้สึกว่าความสัมพันธ์ส่งผลเสียต่อสุขภาพจิตอย่างหนัก ลองปรึกษานักจิตวิทยาหรือที่ปรึกษาความสัมพันธ์นะ\n\n"
            elif any(k in query_lower for k in study_keywords):
                response = "เรื่องการเรียนและสอบเป็นเรื่องสำคัญเลย 📚\n\n"
                response += "**เทคนิคจัดการความเครียดจากการเรียน:**\n"
                response += "• แบ่งเวลาทบทวนเป็นช่วงสั้นๆ พัก 10-15 นาทีทุก 1 ชม.\n"
                response += "• ตั้งเป้าหมายการเรียนที่ทำได้จริง อย่าเครียดจนเกินไป\n"
                response += "• นอนให้เพียงพอ อย่างน้อย 7-8 ชั่วโมง\n"
                response += "• หาเพื่อนคุยหรือเรียนกลุ่ม\n"
                response += "• ออกกำลังกายหรือทำกิจกรรมพักผ่อนระหว่างการเรียน\n\n"
                response += "ถ้ารู้สึกเครียดหนักจากการเรียนจนส่งผลต่อชีวิตประจำวัน แนะนำให้ปรึกษานักจิตวิทยาในสถาบันหรือจิตแพทย์นะ\n\n"
            elif any(k in query_lower for k in health_keywords):
                response = "สุขภาพกายและสุขภาพจิตเกี่ยวข้องกันมากเลย 💚\n\n"
                response += "**ความเชื่อมโยงระหว่างสุขภาพกายและจิต:**\n"
                response += "• ความเครียดเรื้อรังอาจทำให้เกิดอาการปวดศีรษะ ปวดท้อง\n"
                response += "• วิตกกังวลอาจทำให้หัวใจเต้นเร็ว มือสั่น\n"
                response += "• ซึมเศร้าอาจทำให้รู้สึกอ่อนเพลีย เบื่ออาหาร\n\n"
                response += "**คำแนะนำ:**\n"
                response += "• ถ้ามีอาการทางกาย ควรพบแพทย์ตรวจร่างกายก่อน\n"
                response += "• ดูแลสุขภาพกายด้วยการกินอาหารดี ออกกำลังกาย และนอนพักผ่อนเพียงพอ\n"
                response += "• หากอาการไม่ดีขึ้น อาจปรึกษาจิตแพทย์เพิ่มเติม\n\n"
            else:
                # คำถามอื่นๆ ที่ไม่ match - ตอบแบบเป็นกลางและพร้อมช่วย
                response = "ขอบคุณที่คุยด้วยนะ 😊\n\n"
                response += "ผมเป็นผู้ช่วยสุขภาพจิต แม้ว่าอาจจะไม่มีข้อมูลเฉพาะเจาะจงในเรื่องที่คุณถาม "
                response += "แต่ผมพร้อมช่วยเหลือในเรื่อง:\n\n"
                response += "• **ความรู้สึกและอารมณ์** - ซึมเศร้า วิตกกังวล เครียด โกรธ เศร้า\n"
                response += "• **ปัญหาการนอน** - นอนไม่หลับ นอนมาก ฝันร้าย\n"
                response += "• **ความสัมพันธ์** - ครอบครัว เพื่อน คนรัก\n"
                response += "• **การเรียน/การงาน** - เครียดจากงาน สอบตก แรงกดดัน\n"
                response += "• **พฤติกรรม** - การจัดการอารมณ์ เทคนิคผ่อนคลาย\n\n"
                response += "ลองถามผมเรื่องที่เกี่ยวข้องกับสุขภาพจิตได้เลยนะ ผมยินดีช่วย! 💚\n\n"
    
    # เพิ่มสายด่วนเฉพาะกรณีที่เป็นคำถามเกี่ยวกับวิกฤตหรืออาการรุนแรง
    emergency_keywords = ["ฆ่าตัวตาย", "ทำร้ายตัวเอง", "อยากตาย", "suicide", "วิกฤต", "ช่วยด้วย", "รุนแรง"]
    if any(keyword in query_lower for keyword in emergency_keywords):
        response += f"""
**📞 สายด่วนสุขภาพจิต (สำคัญ):**
• **1323** - สายด่วนสุขภาพจิต (โทรฟรี 24 ชม.)
• **1422** - คุ้มครองเด็ก สตรี และครอบครัว

**🏥 คำแนะนำ:**
หากมีอาการรุนแรงหรือต่อเนื่อง ควรปรึกษาจิตแพทย์หรือนักจิตวิทยาคลินิกเพื่อรับการดูแลที่เหมาะสม

📚 **แหล่งข้อมูล:** กรมสุขภาพจิต, WHO, โรงพยาบาลศิริราช, โรงพยาบาลจุฬาลงกรณ์"""
    else:
        response += "\n💚 หากต้องการความช่วยเหลือเร่งด่วน สามารถติดต่อสายด่วนสุขภาพจิต **1323** (โทรฟรี 24 ชม.)"
    
    return jsonify({"response": response})

# === API: แบบประเมิน ===
def calculate_dass21(responses: List[int]) -> Dict[str, Any]:
    scores = {"D": 0, "A": 0, "S": 0}
    map_idx = {
        "D": [2, 4, 9, 12, 15, 16, 20],
        "A": [1, 3, 8, 14, 18, 19],
        "S": [0, 5, 6, 7, 10, 11, 13, 17]
    }
    for i, val in enumerate(responses):
        if i in map_idx["D"]: scores["D"] += val
        elif i in map_idx["A"]: scores["A"] += val
        elif i in map_idx["S"]: scores["S"] += val
    scores["D"] *= 2; scores["A"] *= 2; scores["S"] *= 2

    def get_level(score: int, type_: str) -> str:
        if type_ == "D": return "รุนแรงมาก" if score>=28 else "รุนแรง" if score>=21 else "ปานกลาง" if score>=14 else "น้อย" if score>=10 else "ปกติ"
        if type_ == "A": return "รุนแรงมาก" if score>=20 else "รุนแรง" if score>=15 else "ปานกลาง" if score>=10 else "น้อย" if score>=8 else "ปกติ"
        return "รุนแรงมาก" if score>=34 else "รุนแรง" if score>=26 else "ปานกลาง" if score>=19 else "น้อย" if score>=15 else "ปกติ"

    result = {
        "name": "DASS-21",
        "depression_score": scores["D"],
        "depression_level": get_level(scores["D"], "D"),
        "anxiety_score": scores["A"],
        "anxiety_level": get_level(scores["A"], "A"),
        "stress_score": scores["S"],
        "stress_level": get_level(scores["S"], "S")
    }
    levels = [result["depression_level"], result["anxiety_level"], result["stress_level"]]
    result["overall_level"] = "รุนแรงมาก" if "รุนแรงมาก" in levels else "รุนแรง" if "รุนแรง" in levels else "ปานกลาง" if "ปานกลาง" in levels else "น้อย" if "น้อย" in levels else "ปกติ"
    return result

def calculate_2q(responses: List[int]) -> Dict[str, Any]:
    level = "เสี่ยง" if sum(responses) > 0 else "ปกติ"
    return {"name": "2Q", "score": sum(responses), "overall_level": level}

def calculate_9q(responses: List[int]) -> Dict[str, Any]:
    score = sum(responses)
    level = "รุนแรง" if score>=19 else "ปานกลาง" if score>=13 else "น้อย" if score>=7 else "ปกติ"
    return {"name": "9Q", "score": score, "overall_level": level, "q9_score": responses[8]}

def calculate_8q(responses: List[int]) -> Dict[str, Any]:
    level = "เสี่ยงน้อย"
    if responses[3] or responses[4] or responses[7]: level = "เสี่ยงสูงมาก"
    elif responses[2] or responses[5]: level = "เสี่ยงสูง"
    elif responses[0] or responses[1] or responses[6]: level = "เสี่ยงปานกลาง"
    return {"name": "8Q", "score": sum(responses), "overall_level": level}

def calculate_st5(responses: List[int]) -> Dict[str, Any]:
    score = sum(responses)
    level = "รุนแรงมาก" if score>=12 else "รุนแรง" if score>=8 else "ปานกลาง" if score>=5 else "น้อย" if score>0 else "ปกติ"
    return {"name": "ST-5", "score": score, "overall_level": level}

def calculate_burnout(responses: List[int]) -> Dict[str, Any]:
    score = sum(responses)
    level = "รุนแรงมาก" if score>=40 else "รุนแรง" if score>=30 else "ปานกลาง" if score>=20 else "น้อย" if score>=10 else "ปกติ"
    return {"name": "Burnout", "score": score, "overall_level": level}

def calculate_tmhi15(responses: List[int]) -> Dict[str, Any]:
    """
    แบบประเมิน TMHI-15 (ดัชนีชี้วัดสุขภาพจิตคนไทย ฉบับสั้น 15 ข้อ)
    คำถามข้อ 3, 8, 12 เป็น reverse scoring (ให้คะแนนกลับกัน)
    คะแนนเต็ม 60 คะแนน
    """
    reverse_items = [2, 7, 11]  # index 0-based สำหรับข้อ 3, 8, 12
    score = 0
    
    for i, response in enumerate(responses):
        if i in reverse_items:
            # Reverse scoring: 3→0, 2→1, 1→2, 0→3
            score += (3 - response)
        else:
            score += response
    
    # การแปลผลตามเกณฑ์มาตรฐาน
    if score >= 52:
        level = "ดีมาก"
        description = "คุณมีสุขภาพจิตที่ดีมาก มีความสุขและพึงพอใจในชีวิต"
    elif score >= 44:
        level = "ดี"
        description = "คุณมีสุขภาพจิตที่ดี มีความสุขในระดับปกติ"
    elif score >= 36:
        level = "ปานกลาง"
        description = "คุณมีสุขภาพจิตในระดับปานกลาง ควรดูแลตนเองเพิ่มเติม"
    elif score >= 28:
        level = "พอใช้"
        description = "คุณควรให้ความสำคัญกับสุขภาพจิต ลองทำกิจกรรมที่ชอบและพักผ่อนให้เพียงพอ"
    else:
        level = "ควรปรึกษาผู้เชี่ยวชาญ"
        description = "แนะนำให้ปรึกษาผู้เชี่ยวชาญด้านสุขภาพจิตเพื่อรับการดูแลที่เหมาะสม"
    
    return {
        "name": "TMHI-15",
        "score": score,
        "max_score": 60,
        "overall_level": level,
        "description": description,
        "recommendations": get_tmhi15_recommendations(score)
    }

def get_tmhi15_recommendations(score: int) -> List[str]:
    """คำแนะนำตามระดับคะแนน TMHI-15"""
    if score >= 52:
        return [
            "คุณมีสุขภาพจิตที่ดีมาก ขอให้รักษาสุขภาพจิตนี้ไว้",
            "แบ่งปันความสุขให้คนรอบข้าง",
            "ทำกิจกรรมที่ท้าทายและพัฒนาตนเองต่อไป"
        ]
    elif score >= 44:
        return [
            "คุณมีสุขภาพจิตที่ดี รักษาสมดุลชีวิตต่อไป",
            "ออกกำลังกายสม่ำเสมอ อย่างน้อย 30 นาที/วัน",
            "พักผ่อนให้เพียงพอ นอนหลับ 7-8 ชั่วโมง/วัน"
        ]
    elif score >= 36:
        return [
            "ดูแลตนเองให้มากขึ้น ทำกิจกรรมที่ชอบบ่อยๆ",
            "ฝึกเทคนิคผ่อนคลาย เช่น การหายใจลึก สมาธิ",
            "พูดคุยกับคนที่ไว้ใจเกี่ยวกับความรู้สึก",
            "จัดสมดุลระหว่างการทำงานและชีวิตส่วนตัว"
        ]
    elif score >= 28:
        return [
            "ให้ความสำคัญกับสุขภาพจิตมากขึ้น",
            "พักผ่อนให้เพียงพอ หลีกเลี่ยงความเครียดสะสม",
            "ออกกำลังกายเบาๆ เช่น เดิน โยคะ",
            "ทานอาหารมีประโยชน์ หลีกเลี่ยงแอลกอฮอล์",
            "หากอาการไม่ดีขึ้น ควรปรึกษาผู้เชี่ยวชาญ"
        ]
    else:
        return [
            "แนะนำให้ปรึกษาจิตแพทย์หรือนักจิตวิทยาเพื่อรับการดูแล",
            "โทรสายด่วนสุขภาพจิต 1323 (โทรฟรี 24 ชม.)",
            "อย่าเก็บความรู้สึกไว้คนเดียว พูดคุยกับคนที่ไว้ใจ",
            "หลีกเลี่ยงการตัดสินใจสำคัญในช่วงนี้",
            "พักผ่อนให้เพียงพอ อย่าบีบบังคับตัวเอง"
        ]

@app.route('/api/assessments/<name>/questions', methods=['GET'])
def get_questions(name: str):
    assessments = {
        "tmhi15": [
            "ท่านรู้สึกว่าชีวิตของท่านมีความสุข",
            "ท่านรู้สึกภูมิใจในตนเอง",
            "ท่านต้องไปรับการรักษาพยาบาลเสมอๆ เพื่อให้สามารถดำเนินชีวิตและทำงานได้",
            "ท่านพึงพอใจในรูปร่างหน้าตาของท่าน",
            "ท่านมีสัมพันธภาพที่ดีกับเพื่อนบ้าน",
            "ท่านรู้สึกประสบความสำเร็จและความก้าวหน้าในชีวิต",
            "ท่านมั่นใจที่จะเผชิญกับเหตุการณ์ร้ายแรงที่เกิดขึ้นในชีวิต",
            "ถ้าสิ่งต่างๆ ไม่เป็นไปตามที่คาดหวังท่านจะรู้สึกหงุดหงิด",
            "ท่านสามารถปฏิบัติกิจวัตรประจำวันต่างๆ ด้วยตัวท่านเอง",
            "ท่านรู้สึกเป็นสุขในการช่วยเหลือผู้อื่นที่มีปัญหา",
            "ท่านรู้สึกเป็นสุขกับการริเริ่มงานใหม่ๆ และมุ่งมั่นที่จะทำให้สำเร็จ",
            "ท่านรู้สึกว่าชีวิตของท่านไร้ค่าไม่มีประโยชน์",
            "ท่านมีเพื่อนหรือญาติพี่น้องคอยช่วยเหลือท่านในยามที่ท่านต้องการ",
            "ท่านมั่นใจว่าชุมชนที่ท่านอยู่อาศัยมีความปลอดภัยต่อท่าน",
            "ท่านมีโอกาสได้พักผ่อนคลายเครียด"
        ],
        "dass21": [
            "รู้สึกยากที่จะสงบตัวลง",
            "รู้สึกปากแห้ง",
            "ไม่สามารถจะมีความรู้สึกดีๆ (positive feeling) ได้เลย",
            "หายใจลำบาก (หายใจเร็ว หายใจไม่อิ่ม โดยที่ไม่ได้ออกแรงอะไร)",
            "ทำอะไรก็ไม่มีแรงจูงใจ",
            "รู้สึกว่าตนเองมีปฏิกิริยาตอบสนองเกินควร",
            "มีอาการสั่น (เช่น มือสั่น)",
            "รู้สึกประสาทตึงเครียด",
            "วิตกกังวลมากเกี่ยวกับเรื่องที่ทำให้ตนเองตื่นตระหนก",
            "รู้สึกว่าไม่มีอะไรน่าจะมีความหวังได้",
            "รู้สึกว่าตัวเองกระสับกระส่าย",
            "รู้สึกยากที่จะผ่อนคลาย",
            "รู้สึกหดหู่และเศร้า",
            "ไม่อดทนต่อสิ่งที่มาขัดขวาง",
            "รู้สึกใกล้จะตื่นตระหนก",
            "กระตือรือร้นต่ออะไรไม่ได้เลย",
            "รู้สึกว่าคุณค่าของตนเองน้อย",
            "รู้สึกว่าขี้หงุดหงิดค่อนข้างมาก",
            "รู้สึกถึงการเต้นของหัวใจแม้ไม่ได้ออกแรง (เช่น รู้สึกว่าหัวใจเต้นเร็ว เต้นผิดจังหวะ)",
            "รู้สึกกลัวโดยไม่มีเหตุผลอันสมควร",
            "รู้สึกว่าชีวิตไม่มีความหมาย"
        ],
        "2q": [
            "ใน 2 สัปดาห์ที่ผ่านมา รวมวันนี้ รู้สึกหดหู่ เศร้า หรือท้อแท้สิ้นหวัง",
            "ใน 2 สัปดาห์ที่ผ่านมา รวมวันนี้ รู้สึกเบื่อ ทำอะไรก็ไม่เพลิดเพลิน"
        ],
        "9q": [
            "เบื่ออาหาร หรือ กินมากเกินไป",
            "นอนไม่หลับ หรือ นอนมากเกินไป",
            "เหนื่อยง่าย หรือ ไม่ค่อยมีแรง",
            "รู้สึกไม่ดีกับตัวเอง คิดว่าตัวเองล้มเหลว หรือ ทำให้ตัวเองหรือครอบครัวผิดหวัง",
            "สมาธิไม่ดีในการทำสิ่งต่างๆ เช่น ดูโทรทัศน์ ฟังวิทยุ หรือ ทำงานที่ต้องใช้ความตั้งใจ",
            "พูดหรือทำอะไรช้าลงจนคนอื่นสังเกตเห็น หรือ กระสับกระส่ายจนอยู่ไม่นิ่ง",
            "คิดทำร้ายตนเอง หรือ คิดว่าตายไปจะดีกว่า",
            "มีความยากลำบากในการทำงาน ทำงานบ้าน หรือ การคบหาสมาคม",
            "หากมีปัญหาเหล่านี้ มีความยากลำบากมากน้อยเพียงใดในการทำงาน ดูแลบ้าน หรือ เข้ากับคนอื่น"
        ],
        "8q": [
            "คุณเคยคิดทำร้ายตัวเองหรือไม่",
            "คุณเคยพูดว่าอยากตายหรือไม่",
            "คุณเคยพูดหรือทำให้เข้าใจว่าคุณคิดจะฆ่าตัวตายหรือไม่",
            "คุณเคยมีพฤติกรรมที่ตั้งใจจะทำร้ายตัวเองหรือไม่",
            "คุณมีแผนการฆ่าตัวตายหรือไม่",
            "คุณเคยพยายามฆ่าตัวตายหรือไม่",
            "คุณต้องการที่จะฆ่าตัวตายหรือไม่",
            "คุณมีปัญหาสุขภาพจิตหรือได้รับการวินิจฉัยว่าป่วยทางจิตเวชหรือไม่"
        ],
        "st5": [
            "รู้สึกเครียดง่าย/รู้สึกว่าจะเป็นลม",
            "กล้ามเนื้อตึงเกร็ง/ปวดเมื่อย",
            "นอนไม่หลับ/หลับไม่สนิท",
            "ปวดศีรษะ/ไมเกรน",
            "ไม่อยากทำอะไร/เบื่อหน่าย"
        ],
        "burnout": [
            "รู้สึกหมดเรี่ยวแรงทางอารมณ์จากงาน",
            "รู้สึกเหนื่อยล้าเมื่อสิ้นสุดวันทำงาน",
            "รู้สึกเพลียเมื่อตื่นขึ้นมาเจอวันใหม่",
            "เข้าใจความรู้สึกของผู้ร่วมงานได้ง่าย",
            "รู้สึกว่าคุณปฏิบัติต่อคนบางคนราวกับเป็นสิ่งของ",
            "ทำงานกับคนทั้งวันทำให้รู้สึกเครียด",
            "จัดการกับปัญหาของผู้ร่วมงานได้อย่างมีประสิทธิภาพ",
            "รู้สึกหมดไฟจากงาน",
            "รู้สึกว่างานของคุณมีอิทธิพลเชิงบวกต่อชีวิตคนอื่น",
            "เฉยชามากขึ้นกว่าเดิม"
        ]
    }
    return jsonify({"questions": assessments.get(name, [])})

@app.route('/api/assessments/<name>/score', methods=['POST'])
def score_assessment(name: str):
    data = request.json
    responses = data.get("responses", [])

    calculators = {
        "tmhi15": calculate_tmhi15,
        "dass21": calculate_dass21,
        "2q": calculate_2q,
        "9q": calculate_9q,
        "8q": calculate_8q,
        "st5": calculate_st5,
        "burnout": calculate_burnout
    }

    calculator = calculators.get(name)
    if not calculator:
        return jsonify({"error": "Unknown assessment"}), 400

    try:
        result = calculator(responses)
        result["created_at"] = datetime.now().isoformat()
        return jsonify(result)
    except Exception as e:
        logger.error(f"Scoring error: {e}")
        return jsonify({"error": "Scoring failed"}), 500

# === API: หาโรงพยาบาล (ฝั่งหน้าบ้านใช้ Geolocation) ===
@app.route('/api/hospitals/nearby')
def get_hospitals():
    return jsonify({
        "message": "ใช้ Geolocation ฝั่งหน้าบ้าน",
        "url": "https://maps.google.com/maps?q=hospital"
    })

# === API: ไดอารี่อารมณ์ ===
@app.route('/api/mood', methods=['GET', 'POST'])
def handle_mood():
    if not session.get('logged_in'):
        return jsonify({"error": "กรุณาเข้าสู่ระบบก่อน"}), 401
    
    username = session.get('username')
    users = load_users()
    
    if username not in users:
        return jsonify({"error": "ไม่พบข้อมูลผู้ใช้"}), 404

    if request.method == 'GET':
        mood_data = users[username].get("user_data", {}).get("mood_diary", [])
        return jsonify(mood_data)

    elif request.method == 'POST':
        data = request.json
        if "user_data" not in users[username]:
            users[username]["user_data"] = {}
        if "mood_diary" not in users[username]["user_data"]:
            users[username]["user_data"]["mood_diary"] = []
        
        users[username]["user_data"]["mood_diary"].append(data)
        save_users(users)
        return jsonify({"status": "success"})

# === API: การตั้งค่า ===
@app.route('/api/settings', methods=['GET', 'POST'])
def handle_settings():
    settings_path = os.path.join(BASE_DIR, 'settings.json')

    if request.method == 'GET':
        if os.path.exists(settings_path):
            with open(settings_path, 'r', encoding='utf-8') as f:
                return jsonify(json.load(f))
        return jsonify({"aiName": "SABAIJAI", "theme": "professional"})

    elif request.method == 'POST':
        data = request.json
        with open(settings_path, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        return jsonify({"status": "success"})

# === API: Streak Counter (นับวันติดต่อกัน) ===
@app.route('/api/streak', methods=['GET', 'POST'])
def handle_streak():
    if not session.get('logged_in'):
        return jsonify({"error": "กรุณาเข้าสู่ระบบก่อน"}), 401
    
    username = session.get('username')
    users = load_users()
    
    if username not in users:
        return jsonify({"error": "ไม่พบข้อมูลผู้ใช้"}), 404
    
    if request.method == 'GET':
        streak_data = users[username].get("user_data", {}).get("streak_data", {
            "current_streak": 0,
            "longest_streak": 0,
            "total_days": 0,
            "last_checkin": None,
            "streak_history": []
        })
        return jsonify(streak_data)
    
    elif request.method == 'POST':
        data = request.json
        action = data.get("action", "checkin")
        
        if "user_data" not in users[username]:
            users[username]["user_data"] = {}
        if "streak_data" not in users[username]["user_data"]:
            users[username]["user_data"]["streak_data"] = {
                "current_streak": 0,
                "longest_streak": 0,
                "total_days": 0,
                "last_checkin": None,
                "streak_history": []
            }
        
        streak_data = users[username]["user_data"]["streak_data"]
        
        if action == "checkin":
            today = datetime.now().strftime("%Y-%m-%d")
            last_checkin = streak_data.get("last_checkin")
            
            if last_checkin != today:
                if last_checkin:
                    last_date = datetime.strptime(last_checkin, "%Y-%m-%d")
                    today_date = datetime.strptime(today, "%Y-%m-%d")
                    days_diff = (today_date - last_date).days
                    
                    if days_diff == 1:
                        streak_data["current_streak"] += 1
                    elif days_diff > 1:
                        streak_data["current_streak"] = 1
                else:
                    streak_data["current_streak"] = 1
                
                streak_data["total_days"] += 1
                streak_data["last_checkin"] = today
                
                if streak_data["current_streak"] > streak_data["longest_streak"]:
                    streak_data["longest_streak"] = streak_data["current_streak"]
                
                streak_data["streak_history"].append({
                    "date": today,
                    "streak": streak_data["current_streak"]
                })
        
        users[username]["user_data"]["streak_data"] = streak_data
        save_users(users)
        
        return jsonify({"status": "success", "data": streak_data})

# === API: Daily Check-in (ตรวจสอบรายวัน) ===
@app.route('/api/checkin', methods=['GET', 'POST'])
def handle_checkin():
    if not session.get('logged_in'):
        return jsonify({"error": "กรุณาเข้าสู่ระบบก่อน"}), 401
    
    username = session.get('username')
    users = load_users()
    
    if username not in users:
        return jsonify({"error": "ไม่พบข้อมูลผู้ใช้"}), 404
    
    if request.method == 'GET':
        checkin_data = users[username].get("user_data", {}).get("checkin_data", [])
        return jsonify(checkin_data)
    
    elif request.method == 'POST':
        data = request.json
        
        if "user_data" not in users[username]:
            users[username]["user_data"] = {}
        if "checkin_data" not in users[username]["user_data"]:
            users[username]["user_data"]["checkin_data"] = []
        
        checkin_entry = {
            "date": datetime.now().strftime("%Y-%m-%d"),
            "time": datetime.now().strftime("%H:%M:%S"),
            "mood": data.get("mood"),
            "energy": data.get("energy"),
            "stress": data.get("stress"),
            "sleep_quality": data.get("sleep_quality"),
            "note": data.get("note", "")
        }
        
        users[username]["user_data"]["checkin_data"].append(checkin_entry)
        save_users(users)
        
        return jsonify({"status": "success", "data": checkin_entry})

@app.route('/api/checkin/questions', methods=['GET'])
def get_checkin_questions():
    questions = {
        "mood": {
            "question": "วันนี้อารมณ์คุณเป็นอย่างไร?",
            "options": ["😊 ดีมาก", "🙂 ดี", "😐 ปกติ", "😔 แย่", "😢 แย่มาก"]
        },
        "energy": {
            "question": "ระดับพลังงานของคุณวันนี้?",
            "options": ["⚡ เต็มเปี่ยม", "💪 ดี", "😐 ปกติ", "😪 เหนื่อย", "🔋 หมดแรง"]
        },
        "stress": {
            "question": "ระดับความเครียดวันนี้?",
            "options": ["😌 ไม่เครียดเลย", "🙂 เครียดเล็กน้อย", "😐 ปานกลาง", "😟 เครียดมาก", "😰 เครียดมากๆ"]
        },
        "sleep_quality": {
            "question": "คุณภาพการนอนเมื่อคืน?",
            "options": ["😴 ดีมาก", "😊 ดี", "😐 ปกติ", "😔 แย่", "😩 แย่มาก"]
        }
    }
    return jsonify(questions)

# === API: Sleep Tracker (บันทึกการนอน) ===
@app.route('/api/sleep', methods=['GET', 'POST'])
def handle_sleep():
    if not session.get('logged_in'):
        return jsonify({"error": "กรุณาเข้าสู่ระบบก่อน"}), 401
    
    username = session.get('username')
    users = load_users()
    
    if username not in users:
        return jsonify({"error": "ไม่พบข้อมูลผู้ใช้"}), 404
    
    if request.method == 'GET':
        sleep_data = users[username].get("user_data", {}).get("sleep_data", [])
        return jsonify(sleep_data)
    
    elif request.method == 'POST':
        data = request.json
        
        if "user_data" not in users[username]:
            users[username]["user_data"] = {}
        if "sleep_data" not in users[username]["user_data"]:
            users[username]["user_data"]["sleep_data"] = []
        
        sleep_time = data.get("sleep_time")
        wake_time = data.get("wake_time")
        
        sleep_duration = None
        if sleep_time and wake_time:
            try:
                sleep_dt = datetime.strptime(sleep_time, "%H:%M")
                wake_dt = datetime.strptime(wake_time, "%H:%M")
                
                if wake_dt < sleep_dt:
                    wake_dt = wake_dt.replace(day=wake_dt.day + 1)
                
                duration = (wake_dt - sleep_dt).total_seconds() / 3600
                sleep_duration = round(duration, 1)
            except:
                sleep_duration = 0
        
        sleep_entry = {
            "date": data.get("date", datetime.now().strftime("%Y-%m-%d")),
            "sleep_time": sleep_time,
            "wake_time": wake_time,
            "duration": sleep_duration,
            "quality": data.get("quality"),
            "note": data.get("note", "")
        }
        
        users[username]["user_data"]["sleep_data"].append(sleep_entry)
        save_users(users)
        
        return jsonify({"status": "success", "data": sleep_entry})

# === API: Progress Dashboard (กราฟความคืบหน้า) ===
@app.route('/api/progress', methods=['GET'])
def get_progress():
    if not session.get('logged_in'):
        return jsonify({"error": "กรุณาเข้าสู่ระบบก่อน"}), 401
    
    username = session.get('username')
    users = load_users()
    user = users.get(username, {})
    user_data = user.get("user_data", {})
    
    progress_data = {
        "mood": user_data.get("mood_diary", []),
        "checkin": user_data.get("checkin_data", []),
        "sleep": user_data.get("sleep_data", []),
        "streak": user_data.get("streak_data", {
            "current_streak": 0,
            "longest_streak": 0,
            "total_days": 0,
            "last_checkin": None,
            "streak_history": []
        }),
        "insights": []
    }
    
    if progress_data["checkin"]:
        recent_checkins = progress_data["checkin"][-7:]
        valid_moods = [c for c in recent_checkins if c.get("mood")]
        if valid_moods:
            avg_mood = sum(["😊 ดีมาก", "🙂 ดี", "😐 ปกติ", "😔 แย่", "😢 แย่มาก"].index(c.get("mood", "😐 ปกติ")) for c in valid_moods) / len(valid_moods)
            
            if avg_mood < 1.5:
                progress_data["insights"].append("🎉 อารมณ์ของคุณดีขึ้นมากในสัปดาห์นี้!")
            elif avg_mood > 3.5:
                progress_data["insights"].append("💙 อารมณ์ดูจะไม่ค่อยดีนะ ลองพักผ่อนหรือทำกิจกรรมที่ชอบดูนะ")
    
    if progress_data["sleep"]:
        recent_sleep = progress_data["sleep"][-7:]
        avg_sleep = sum(s.get("duration", 0) for s in recent_sleep) / len(recent_sleep) if recent_sleep else 0
        
        if avg_sleep < 6:
            progress_data["insights"].append("😴 คุณนอนไม่เพียงพอ ควรนอน 7-8 ชั่วโมง/วัน")
        elif avg_sleep >= 7 and avg_sleep <= 9:
            progress_data["insights"].append("✨ คุณนอนหลับเพียงพอ ดีมาก!")
    
    if progress_data["streak"].get("current_streak", 0) >= 7:
        progress_data["insights"].append(f"🔥 เยี่ยมมาก! คุณติดต่อกันมา {progress_data['streak']['current_streak']} วันแล้ว")
    
    return jsonify(progress_data)

# === Static Files & Root Files ===
@app.route('/')
def index():
    return render_template('index.html')

@app.route('/static/<path:filename>')
def static_files(filename):
    return send_from_directory(STATIC_FOLDER, filename)

# Serve uploaded images
@app.route('/attached_assets/chat_images/<path:filename>')
def serve_chat_image(filename):
    return send_from_directory(IMAGES_FOLDER, filename)

# PWA assets - serve from static folder
@app.route('/sw.js')
def serve_sw():
    return send_from_directory(STATIC_FOLDER, 'sw.js')

@app.route('/manifest.json')
def serve_manifest():
    return send_from_directory(STATIC_FOLDER, 'manifest.json')

@app.route('/icon-192.png')
def serve_icon_192():
    return send_from_directory(BASE_DIR, 'icon-192.png')

@app.route('/icon-512.png')
def serve_icon_512():
    return send_from_directory(BASE_DIR, 'icon-512.png')


# === Health Check ===
@app.route('/health')
def health():
    return jsonify({
        "status": "healthy",
        "openrouter_api": bool(OPENROUTER_API_KEY),
        "youtube_api": bool(YOUTUBE_API_KEY != "your_youtube_api_key_here")
    })

# === Startup ===
def validate_setup():
    issues = []
    if not OPENROUTER_API_KEY:
        issues.append("OPENROUTER_API_KEY ยังไม่ได้ตั้งค่า")
    if YOUTUBE_API_KEY == "your_youtube_api_key_here":
        issues.append("YOUTUBE_API_KEY ยังไม่ได้ตั้งค่า (ไม่บังคับ)")
    return issues

if __name__ == '__main__':
    setup_issues = validate_setup()
    if setup_issues:
        print("\n⚠️  ปัญหาในการตั้งค่า:")
        for issue in setup_issues:
            print(f"   - {issue}")
        print("\nตัวอย่างการตั้งค่า:")
        print("   export OPENROUTER_API_KEY=sk-xxxxx")
        print("   export YOUTUBE_API_KEY=xxxxx\n")
    
    print("\n🧠 ระบบ 'SABAIJAI' — MAX EDITION")
    print("✅ OpenRouter API + โมเดลฟรีหลายตัว")
    print("✅ ฐานความรู้: กรมสุขภาพจิต, WHO, ศิริราช, จุฬา")
    print("✅ แบบประเมิน 6 แบบ + คำแนะนำเฉพาะตัว")
    print("✅ ระบบ Login/Register + Usage Tracking")
    print("\n🚀 กำลังรันที่ http://0.0.0.0:5000\n")

    app.run(host='0.0.0.0', port=5000, debug=False)
    #test